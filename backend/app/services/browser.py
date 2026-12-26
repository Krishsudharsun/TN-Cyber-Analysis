"""Open one public page read-only and collect evidence (FR-12 to FR-16)."""
import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

from .. import config
from .netguard import GuardProxy

MAX_TEXT = 100_000
MAX_HTML = 2_000_000
MAX_HEIGHT = 8000

_PHRASES = (
    ("CAPTCHA", r"verify (?:that )?you(?: are|'re) (?:a )?human|checking your browser before|"
                r"complete the captcha|are you a robot"),
    ("Suspended", r"(?:account|site|website|page) (?:has been |is )?suspended"),
    ("Private", r"this account is private|this (?:content|page) is private"),
    ("Geo-blocked", r"not available in your (?:country|region)"),
    ("Expired domain", r"domain (?:name )?has expired"),
    ("Login required", r"(?:log|sign) ?in to (?:continue|view|see)|you must (?:log|sign) ?in"),
)

_DOM_SCRIPT = """() => {
  const fields = (root) => Array.from(root.querySelectorAll('input,select,textarea'))
    .filter(e => !['hidden','submit','button'].includes(e.type)).slice(0, 40)
    .map(e => [e.type, e.name, e.id, e.placeholder, e.autocomplete].join(' ').toLowerCase());
  const forms = Array.from(document.forms).slice(0, 20).map(f => ({
    action: f.getAttribute('action') || '', method: (f.method || 'get').toLowerCase(),
    fields: fields(f)}));
  const loose = fields(document).length && !forms.length ? fields(document) : null;
  if (loose) forms.push({action: '', method: '', fields: loose});
  const meta = {};
  for (const m of Array.from(document.querySelectorAll('meta')).slice(0, 40)) {
    const key = m.getAttribute('name') || m.getAttribute('property');
    if (key) meta[key] = (m.getAttribute('content') || '').slice(0, 500);
  }
  const links = [];
  for (const el of Array.from(document.querySelectorAll(
      'a[href],script[src],iframe[src],form[action]')).slice(0, 400)) {
    const raw = el.getAttribute('href') || el.getAttribute('src') || el.getAttribute('action');
    try { links.push(new URL(raw, document.baseURI).href.slice(0, 500)); } catch { /* skip */ }
  }
  return {forms, meta, links, language: document.documentElement.lang || '',
          text: document.body ? document.body.innerText : '',
          height: document.documentElement.scrollHeight};
}"""


@dataclass
class Visit:
    final_url: str = ""
    redirects: list[str] = field(default_factory=list)
    http_status: int | None = None
    failure_reason: str = ""
    title: str = ""
    text: str = ""
    html: str = ""
    meta: dict = field(default_factory=dict)
    forms: list[dict] = field(default_factory=list)
    screenshot: bytes | None = None
    blocked: list[dict] = field(default_factory=list)


def classify_failure(status: int | None, text: str, has_password: bool) -> str:
    """Reason a page could not be read properly, or '' if it was read."""
    # Phrases count only on short pages, so a normal site that mentions them is not mislabelled.
    if len(text) < 2500:
        for reason, pattern in _PHRASES:
            if re.search(pattern, text, re.I):
                if reason == "Login required" and has_password:
                    continue  # a visible login form is evidence, not a failure
                return reason
    if status == 401:
        return "Login required"
    if status == 451:
        return "Geo-blocked"
    if status in (403, 429):
        return "Access denied"
    if status is not None and status >= 400:
        return "Unavailable"
    return ""


def _network_reason(failure: dict | None, message: str) -> str:
    if failure:
        return {"blocked": "Blocked: private or disallowed address", "dns": "DNS failure"}.get(
            failure["kind"], "Unavailable"
        )
    if "ERR_NAME_NOT_RESOLVED" in message:
        return "DNS failure"
    return "Unavailable"


def visit(url: str) -> Visit:
    result = Visit(final_url=url)
    timeout = config.VISIT_TIMEOUT * 1000
    with GuardProxy() as proxy, sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            chromium_sandbox=config.BROWSER_SANDBOX,
            # "<-loopback>" sends localhost through the guard too.
            proxy={"server": proxy.url, "bypass": "<-loopback>"},
            args=[
                "--disable-quic",
                "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                "--dns-prefetch-disable",
            ],
        )
        try:
            # A new context each time: no cookies or saved logins.
            context = browser.new_context(
                accept_downloads=False,
                service_workers="block",
                ignore_https_errors=True,
                viewport={"width": 1280, "height": 800},
            )
            # Read only: nothing that sends data to the site (FR-16).
            context.route(
                "**/*",
                lambda route: route.continue_()
                if route.request.method in ("GET", "HEAD", "OPTIONS")
                else route.abort(),
            )
            context.route_web_socket("**/*", lambda socket: socket.close())
            page = context.new_page()
            context.on("page", lambda popup: popup.close() if popup != page else None)
            navigations: list[str] = []
            statuses: list[int] = []

            def on_request(request) -> None:  # type: ignore[no-untyped-def]
                if request.is_navigation_request() and request.frame == page.main_frame:
                    navigations.append(request.url)

            def on_response(response) -> None:  # type: ignore[no-untyped-def]
                request = response.request
                if request.is_navigation_request() and request.frame == page.main_frame:
                    statuses.append(response.status)

            page.on("request", on_request)
            page.on("response", on_response)
            error_message = ""
            try:
                page.goto(url, timeout=timeout, wait_until="load")
                page.wait_for_load_state("networkidle", timeout=5000)
            except PlaywrightTimeout:
                if not statuses:
                    result.failure_reason = "Timeout"
            except PlaywrightError as error:
                error_message = str(error)

            last = navigations[-1] if navigations else url
            target = urlsplit(last)
            address = (target.hostname or "", target.port or (443 if target.scheme == "https" else 80))
            result.redirects = navigations[:-1][:20]
            result.final_url = last
            result.http_status = statuses[-1] if statuses else None
            result.blocked = [f for f in proxy.failures if f["kind"] == "blocked"]
            refused = next(
                (f for f in proxy.failures if (f["host"], f["port"]) == address), None
            )
            if refused or error_message:
                # The guard's own error page must not be saved as evidence of the site.
                result.failure_reason = _network_reason(refused, error_message)
                result.http_status = None if refused else result.http_status
                return result
            if result.failure_reason:
                return result

            try:
                dom = page.evaluate(_DOM_SCRIPT)
                result.title = page.title()[:500]
                result.text = dom["text"][:MAX_TEXT]
                result.html = page.content()[:MAX_HTML]
                result.meta = {**dom["meta"], "language": dom["language"], "links": dom["links"]}
                result.forms = dom["forms"]
                height = min(max(dom["height"], 800), MAX_HEIGHT)
                result.screenshot = page.screenshot(
                    full_page=True,
                    clip={"x": 0, "y": 0, "width": 1280, "height": height},
                    timeout=timeout,
                )
            except PlaywrightError:
                result.failure_reason = "Page could not be captured"
                return result
            has_password = any(f.startswith("password") for x in result.forms for f in x["fields"])
            result.failure_reason = classify_failure(result.http_status, result.text, has_password)
        finally:
            browser.close()
    return result
