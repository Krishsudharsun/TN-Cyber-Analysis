"""Keeps suspect pages away from this machine and the local network (NFR-03).

All browser traffic goes through GuardProxy. It resolves each name itself, refuses anything that
is not a public address, and connects to the address it checked. This covers redirects, page
resources and DNS rebinding in one place.
"""
import ipaddress
import select
import socket
import socketserver
import threading
from urllib.parse import urlsplit

from .. import config

ALLOWED_PORTS = {80, 443, 8080, 8443}
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


class Blocked(Exception):
    pass


class DnsFailure(Exception):
    pass


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address):
        if ip in _NAT64:
            return False
        if embedded := ip.ipv4_mapped or ip.sixtofour:
            ip = embedded
    return ip.is_global and not ip.is_multicast


def resolve_public(host: str, port: int) -> str:
    """Return an address that is safe to connect to, or raise."""
    allowed = f"{host}:{port}" in config.ALLOW_HOSTS
    if port not in ALLOWED_PORTS and not allowed:
        raise Blocked(f"port {port} is not allowed")
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as error:
        raise DnsFailure(host) from error
    addresses = [str(info[4][0]) for info in infos]
    if not allowed and not all(is_public(a) for a in addresses):
        raise Blocked(f"{host} points to a private or local address")
    return addresses[0]


def _pipe(a: socket.socket, b: socket.socket) -> None:
    sockets = [a, b]
    while True:
        readable, _, errored = select.select(sockets, [], sockets, 60)
        if errored or not readable:
            return
        for source in readable:
            data = source.recv(65536)
            if not data:
                return
            (b if source is a else a).sendall(data)


class _Handler(socketserver.BaseRequestHandler):
    server: "GuardProxy"

    def _reply(self, status: str) -> None:
        self.request.sendall(
            f"HTTP/1.1 {status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n".encode()
        )

    def handle(self) -> None:
        client = self.request
        client.settimeout(30)
        buffer = b""
        try:
            while b"\r\n\r\n" not in buffer:
                chunk = client.recv(65536)
                if not chunk or len(buffer) > 65536:
                    return
                buffer += chunk
            head, rest = buffer.split(b"\r\n\r\n", 1)
            lines = head.decode("latin-1").split("\r\n")
            method, target, version = lines[0].split(" ", 2)
            tunnel = method == "CONNECT"
            parts = urlsplit("//" + target if tunnel else target)
            host, port = parts.hostname or "", parts.port or (443 if tunnel else 80)
        except (ValueError, OSError):
            return
        try:
            address = resolve_public(host, port)
            upstream = socket.create_connection((address, port), timeout=15)
        except Blocked as error:
            self.server.record(host, port, "blocked", str(error))
            return self._reply("403 Forbidden")
        except DnsFailure:
            self.server.record(host, port, "dns", "name does not resolve")
            return self._reply("502 Bad Gateway")
        except OSError as error:
            self.server.record(host, port, "connect", type(error).__name__)
            return self._reply("502 Bad Gateway")
        with upstream:
            try:
                if tunnel:
                    client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
                    upstream.sendall(rest)
                else:
                    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
                    headers = [
                        h for h in lines[1:]
                        if h.split(":")[0].lower() not in ("connection", "proxy-connection")
                    ]
                    request = [f"{method} {path} {version}", *headers, "Connection: close"]
                    upstream.sendall("\r\n".join(request).encode("latin-1") + b"\r\n\r\n" + rest)
                _pipe(client, upstream)
            except OSError:
                return


class GuardProxy(socketserver.ThreadingTCPServer):
    daemon_threads = True
    block_on_close = False

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.failures: list[dict] = []
        threading.Thread(target=self.serve_forever, daemon=True).start()

    def record(self, host: str, port: int, kind: str, detail: str) -> None:
        entry = {"host": host, "port": port, "kind": kind, "detail": detail}
        if entry not in self.failures and len(self.failures) < 100:
            self.failures.append(entry)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"

    def __exit__(self, *args: object) -> None:
        self.shutdown()
        self.server_close()
