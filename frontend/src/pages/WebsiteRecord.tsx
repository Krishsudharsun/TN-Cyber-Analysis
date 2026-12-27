import { useEffect, useState } from "react";
import { api, loadSession, message } from "../api";
import { useGet } from "../hooks";
import { Loading, Table } from "../ui";
import { RiskReview } from "./RiskReview";

type EvidenceFile = {
  id: number;
  kind: string;
  suffix: string;
  sha256: string;
  captured_at: string;
};
type Visit = {
  id: number;
  state: string;
  url: string;
  final_url: string;
  redirects: string[];
  http_status: number | null;
  failure_reason: string;
  title: string;
  text: string;
  findings: {
    forms?: string[];
    sensitive_fields?: string[];
    contacts?: { type: string; value: string }[];
    claims?: string[];
  };
  blocked: { host: string; detail: string }[];
  accessed_at: string;
  evidence: EvidenceFile[];
  keeps_review: boolean;
};
type Intel = {
  registration: Record<string, unknown>;
  dns: Record<string, string[]>;
  hosting: { addresses?: Record<string, string>[]; cdn?: string };
  ssl: Record<string, unknown>;
  source: string;
  looked_up_at: string;
};
type Record_ = {
  lookups_enabled: boolean;
  watched: boolean;
  visits: Visit[];
  intel: Intel | null;
  blacklist: {
    result: string;
    matches: { value: string; source: string; category: string; reliability: string; date: string }[];
    takedowns: { value: string; source: string; date: string }[];
  };
  related: { domain: string; reasons: string[] }[];
};

const utc = (time: string) => `${time.slice(0, 19).replace("T", " ")} UTC`;

/** Evidence needs the login token, so it is fetched and then shown from memory. */
async function fetchFile(id: number) {
  const response = await fetch(`/api/evidence/${id}/file`, {
    headers: { Authorization: `Bearer ${loadSession()?.token}` },
  });
  if (!response.ok) throw new Error("The evidence file could not be loaded");
  return response.blob();
}

function Screenshot({ id }: { id: number }) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    let created = "";
    fetchFile(id).then(
      (blob) => {
        if (!live) return;
        created = URL.createObjectURL(blob);
        setUrl(created);
      },
      (e) => live && setError(message(e)),
    );
    return () => {
      live = false;
      if (created) URL.revokeObjectURL(created);
    };
  }, [id]);
  if (error) return <p className="error">{error}</p>;
  if (!url) return <p className="muted">Loading screenshot…</p>;
  return (
    <div className="shot">
      <img src={url} alt="Screenshot of the suspect page" />
    </div>
  );
}

function Evidence({ item }: { item: EvidenceFile }) {
  const [check, setCheck] = useState("");

  async function download() {
    try {
      const url = URL.createObjectURL(await fetchFile(item.id));
      const link = document.createElement("a");
      link.href = url;
      const image = item.kind === "screenshot" || item.kind === "qr";
      // Officer files keep the type they were uploaded with.
      const suffix = item.kind === "officer" ? item.suffix : image ? "png" : "txt";
      link.download = `evidence-${item.id}.${suffix}`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      setCheck(message(e));
    }
  }

  async function verify() {
    try {
      const result = await api<{ match: boolean }>(`/evidence/${item.id}/verify`);
      setCheck(result.match ? "Hash matches" : "HASH DOES NOT MATCH");
    } catch (e) {
      setCheck(message(e));
    }
  }

  return (
    <tr>
      <td>{item.kind}</td>
      <td className="value">{item.sha256}</td>
      <td>
        <button onClick={download}>Download</button> <button onClick={verify}>Verify</button>{" "}
        <span role="status">{check}</span>
      </td>
    </tr>
  );
}

function Facts({ rows }: { rows: [string, unknown][] }) {
  return (
    <dl className="facts">
      {rows.map(([name, value]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>
            {value === undefined || value === null || value === ""
              ? "Unavailable"
              : Array.isArray(value)
                ? value.join(", ") || "Unavailable"
                : String(value)}
          </dd>
        </div>
      ))}
    </dl>
  );
}

function VisitView({ visit: v }: { visit: Visit }) {
  const shot = v.evidence.find((e) => e.kind === "screenshot");
  const f = v.findings;
  if (v.state !== "done") return <p className="muted">Visit {v.state}…</p>;
  return (
    <>
      <p>
        {v.failure_reason ? (
          <span className="badge danger">{v.failure_reason}</span>
        ) : (
          <span className="badge ok">Page read</span>
        )}{" "}
        {utc(v.accessed_at)}
      </p>
      <Facts
        rows={[
          ["Original URL", v.url],
          ["Final URL", v.final_url],
          ["Redirects", v.redirects.join(" → ") || "None"],
          ["HTTP status", v.http_status],
          ["Page title", v.title],
          ["Forms", f.forms?.join(", ") || "None found"],
          ["Sensitive fields", f.sensitive_fields?.join(", ") || "None found"],
          ["Contacts on page", f.contacts?.map((c) => c.value).join(", ") || "None found"],
        ]}
      />
      {!!f.claims?.length && (
        <>
          <h3>Suspicious claims</h3>
          <ul>
            {f.claims.map((claim) => (
              <li key={claim}>{claim}</li>
            ))}
          </ul>
        </>
      )}
      {v.blocked.length > 0 && (
        <p className="error">
          Blocked requests: {v.blocked.map((b) => `${b.host} (${b.detail})`).join("; ")}
        </p>
      )}
      {shot && <Screenshot id={shot.id} />}
      {v.text && (
        <details>
          <summary>Visible text</summary>
          <p className="text">{v.text}</p>
        </details>
      )}
      {v.evidence.length > 0 && (
        <Table head={["Evidence", "SHA-256", ""]}>
          {v.evidence.map((item) => (
            <Evidence key={item.id} item={item} />
          ))}
        </Table>
      )}
    </>
  );
}

export function WebsiteRecord({ id, social }: { id: string; social: boolean }) {
  const record = useGet<Record_>(`/indicators/${id}/record`, 4000);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [chosen, setChosen] = useState<number>();
  const d = record.data;
  if (!d) return <Loading error={record.error} />;

  async function run(action: "visit" | "lookup") {
    setBusy(true);
    setError("");
    try {
      await api(`/indicators/${id}/${action}`, { method: "POST" });
      setChosen(undefined);
      record.reload();
    } catch (e) {
      setError(message(e));
    }
    setBusy(false);
  }

  // Unchanged monitoring rechecks do not replace the visit that was reviewed.
  const current = d.visits.find((v) => !v.keeps_review) ?? d.visits[0];
  const visit = d.visits.find((v) => v.id === chosen) ?? current;

  async function toggleWatch() {
    setError("");
    try {
      await api(`/indicators/${id}/watch`, { method: d!.watched ? "DELETE" : "POST" });
      record.reload();
    } catch (e) {
      setError(message(e));
    }
  }
  const pending = d.visits.some((v) => v.state !== "done");
  const i = d.intel;

  return (
    <>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <section className="card">
        <h2>{social ? "Profile visit" : "Website visit"}</h2>
        {social && (
          <p className="muted">
            Social platforms often ask for a login. The app never logs in; add your own evidence
            in the review if needed.
          </p>
        )}
        <div className="filters">
          <button className="primary" disabled={busy || pending} onClick={() => void run("visit")}>
            {d.visits.length ? "Visit again" : "Visit website"}
          </button>
          <button onClick={() => void toggleWatch()}>
            {d.watched ? "Stop monitoring" : "Monitor this"}
          </button>
          {d.visits.length > 1 && (
            <select
              aria-label="Visit history"
              value={visit.id}
              onChange={(e) => setChosen(Number(e.target.value))}
            >
              {d.visits.map((v) => (
                <option key={v.id} value={v.id}>
                  {utc(v.accessed_at)}
                  {v.keeps_review ? " (recheck, nothing new to review)" : ""}
                </option>
              ))}
            </select>
          )}
        </div>
        {visit ? <VisitView visit={visit} /> : <p className="muted">Not visited yet.</p>}
      </section>

      {visit?.state === "done" && <RiskReview key={visit.id} websiteId={visit.id} />}

      {!social && (
      <section className="card">
        <h2>Domain and hosting</h2>
        <button disabled={busy || !d.lookups_enabled} onClick={() => void run("lookup")}>
          {busy ? "Working…" : "Look up domain"}
        </button>
        {!d.lookups_enabled && (
          <p className="muted">Internet lookups are off. An administrator can allow them.</p>
        )}
        {i && (
          <>
            <p className="muted">
              {utc(i.looked_up_at)} · Source: {i.source}
            </p>
            <Facts
              rows={[
                ["Registrar", i.registration.registrar],
                ["Created", i.registration.created],
                ["Expires", i.registration.expires],
                ["Age in days", i.registration.age_days],
                ["Status", i.registration.status],
                ["Abuse contact", i.registration.abuse_contact],
                ["Legal contact", i.registration.legal_contact],
                ["IP and hosting", i.hosting.addresses?.map((a) => Object.values(a).join(" / "))],
                ["CDN", i.hosting.cdn],
                ["Name servers", i.dns.NS],
                ["Mail servers", i.dns.MX],
                ["SSL issuer", i.ssl.issuer],
                ["SSL validity", i.ssl.valid_to && `${i.ssl.valid_from} to ${i.ssl.valid_to}`],
                ["SSL trusted", i.ssl.sha256 ? (i.ssl.trusted ? "Yes" : "No") : ""],
                ["Historical DNS/IP", "Unavailable (no authorised source set up)"],
              ]}
            />
          </>
        )}
      </section>
      )}

      <section className="card">
        <h2>Blacklist: {d.blacklist.result}</h2>
        {d.blacklist.matches.length > 0 && (
          <Table head={["Listed value", "Source", "Category", "Reliability", "Date"]}>
            {d.blacklist.matches.map((m) => (
              <tr key={`${m.value}-${m.source}`}>
                <td className="value">{m.value}</td>
                <td>{m.source}</td>
                <td>{m.category}</td>
                <td>{m.reliability}</td>
                <td>{m.date}</td>
              </tr>
            ))}
          </Table>
        )}
        <p>
          Past takedowns:{" "}
          {d.blacklist.takedowns.map((t) => `${t.date} (${t.source})`).join(", ") || "None recorded"}
        </p>
      </section>

      <section className="card">
        <h2>Related domains</h2>
        {d.related.length === 0 ? (
          <p className="muted">None found yet.</p>
        ) : (
          <ul>
            {d.related.map((r) => (
              <li key={r.domain}>
                <span className="value">{r.domain}</span>: {r.reasons.join("; ")}
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
