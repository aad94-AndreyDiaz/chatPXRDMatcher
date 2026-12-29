"""Private, loopback-only HTTP interface for the native matching engine."""
from __future__ import annotations

import argparse
import json
import multiprocessing
import secrets
import shutil
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PureWindowsPath
from urllib.parse import parse_qs, urlsplit
import webbrowser

from pxrd_backend.config.paths import project_root, resolve_project_path
from pxrd_frontend.web.session import LocalSession, traces


ASSETS = Path(__file__).parent / "assets"
MIME = {"/": ("index.html", "text/html; charset=utf-8"),
        "/app.js": ("app.js", "text/javascript; charset=utf-8"),
        "/styles.css": ("styles.css", "text/css; charset=utf-8")}


EXPERIMENTAL_EXTENSIONS = {".xy", ".dat", ".csv", ".txt"}
MAX_EXPERIMENTAL_BYTES = 64 * 1024 * 1024


def import_experimental(filename, source, size):
    """Store a browser-selected pattern without overwriting originals or prior imports."""
    if (not filename or filename in {".", ".."} or
            any(ord(c) < 32 or c in '<>:"/\\|?*' for c in filename) or
            PureWindowsPath(filename).is_reserved() or
            Path(filename).suffix.lower() not in EXPERIMENTAL_EXTENSIONS):
        raise ValueError("Select an experimental .xy, .dat, .csv or .txt file")
    if not 0 < size <= MAX_EXPERIMENTAL_BYTES:
        raise ValueError("Experimental pattern must be between 1 byte and 64 MiB")
    root = project_root() / "data" / "experimental_uploads"
    root.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="pattern-", dir=root))
    path = directory / filename
    try:
        with path.open("xb") as out:
            remaining = size
            while remaining:
                chunk = source.read(min(remaining, 1024 * 1024))
                if not chunk:
                    raise ValueError("Incomplete experimental file transfer")
                out.write(chunk)
                remaining -= len(chunk)
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    return {"path": str(path)}


def list_files(path, kind):
    base = resolve_project_path(path) if path else project_root()
    if not base.is_dir():
        raise ValueError("Directory does not exist")
    extensions = {"cache": {".npz"}, "composition": {".csv"}, "experimental": EXPERIMENTAL_EXTENSIONS}
    allowed = extensions.get(kind)
    entries = []
    for p in sorted(base.iterdir(), key=lambda x: x.name.casefold()):
        try:
            directory = p.is_dir()
            if directory or (p.is_file() and (allowed is None or p.suffix.lower() in allowed)):
                entries.append({"name": p.name, "path": str(p), "directory": directory})
        except OSError:
            pass
        if len(entries) >= 1000:
            break
    return {"path": str(base), "parent": str(base.parent), "home": str(Path.home()),
            "root": str(project_root()), "entries": entries}


class LocalHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, session=None, public_port=None):
        super().__init__(address, Handler)
        self.session = session or LocalSession()
        self.token = secrets.token_urlsafe(32)
        port = public_port or self.server_port
        self.allowed_hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # matching logs are surfaced in the application itself

    def send_bytes(self, data, content_type, status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self'; style-src 'self'; "
                         "img-src 'self' blob: data:; connect-src 'self'; frame-ancestors 'none'; "
                         "base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, value, status=200):
        self.send_bytes(json.dumps(value, allow_nan=False).encode(), "application/json", status)

    def authorize(self, api=False):
        # Reject DNS rebinding and cross-origin requests. No CORS is enabled.
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        if host not in self.server.allowed_hosts or (origin and origin != "http://" + host):
            raise PermissionError("Localhost requests only")
        if api and not secrets.compare_digest(self.headers.get("X-PXRD-Token", ""), self.server.token):
            raise PermissionError("Missing local session token")

    def handle_request(self, post=False):
        try:
            url = urlsplit(self.path)
            path = url.path
            self.authorize(path.startswith("/api/"))
            if not post and path in MIME:
                file, content_type = MIME[path]
                data = (ASSETS / file).read_bytes()
                if path == "/":
                    data = data.replace(b"__LOCAL_TOKEN__", self.server.token.encode())
                self.send_bytes(data, content_type)
                return
            session = self.server.session
            params = parse_qs(url.query)
            def get(key, default=""):
                return params.get(key, [default])[0]

            if post:
                size = int(self.headers.get("Content-Length", "0"))
                if path == "/api/experimental":
                    if self.headers.get_content_type() != "application/octet-stream":
                        raise ValueError("Expected experimental file bytes")
                    self.send_json(import_experimental(get("filename"), self.rfile, size))
                    return
                if not 0 < size <= 131072 or self.headers.get_content_type() != "application/json":
                    raise ValueError("Expected a small JSON request")
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict):
                    raise ValueError("Expected an object")
                if path == "/api/start":
                    self.send_json(session.start(body))
                elif path == "/api/stop":
                    self.send_json(session.stop(body))
                elif path == "/api/discover":
                    self.send_json(session.discover(body))
                elif path == "/api/save":
                    self.send_json(session.save(body))
                else:
                    self.send_json({"error": "Unknown endpoint"}, 404)
                return

            if path == "/api/config":
                self.send_json(session.initial())
            elif path == "/api/status":
                self.send_json(session.status())
            elif path == "/api/files":
                self.send_json(list_files(get("path"), get("kind")))
            elif path == "/api/rows":
                self.send_json(session.rows(int(get("run")), get("kind", "top"),
                                            int(get("offset", "0")), int(get("limit", "100"))))
            elif path == "/api/plot":
                self.send_json(traces(session.result(int(get("run"))), int(get("index")),
                                      get("x", "2theta"), get("y", "sqrt")))
            elif path == "/api/search":
                self.send_json(session.search(get("formula")))
            else:
                self.send_json({"error": "Not found"}, 404)
        except PermissionError as exc:
            self.send_json({"error": str(exc)}, 403)
        except (ValueError, TypeError, KeyError, OSError, RuntimeError) as exc:
            self.send_json({"error": str(exc)}, 400)

    def do_GET(self):
        self.handle_request()
    def do_POST(self):
        self.handle_request(post=True)


def main():
    multiprocessing.freeze_support()
    parser = argparse.ArgumentParser(description="PXRD Matcher local browser UI")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--container-network", action="store_true",
                        help="Bind inside an isolated Docker container; publish to host loopback only.")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    interface = "0.0.0.0" if args.container_network else "127.0.0.1"
    with LocalHTTPServer((interface, args.port)) as server:
        url = f"http://127.0.0.1:{args.port}"
        print(f"PXRD Matcher: {url} (Ctrl+C to stop)", flush=True)
        if not args.no_browser and not args.container_network:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("Stopping local interface; an active matching run will finish.", flush=True)


if __name__ == "__main__":
    main()
