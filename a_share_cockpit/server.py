"""Serve the reviewed separate-data build on loopback, without any writes.

Run from the workspace with ``python3 -B -m a_share_cockpit.server``.
Only the compiled build and an isolated market-read service are exposed.
No account, simulation, or legacy application modules are imported.
"""

import argparse
from collections.abc import Callable, Sequence
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
from socket import socket
import stat
from urllib.parse import parse_qsl, unquote, urlsplit


DEFAULT_ROOT = Path(__file__).resolve().parent.parent / "apps" / "a-share-cockpit" / "dist"
MANIFEST_NAME = "data-app-build.json"
MAX_ASSET_BYTES = 32 * 1024 * 1024
HASH_PATTERN = re.compile(r"[a-f0-9]{64}\Z")
MIME_TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
}
JSON_MIME = "application/json; charset=utf-8"


class BuildUnavailable(ValueError):
    """The compiled build could not be verified; never expose filesystem details."""


def _parts(name):
    if not isinstance(name, str) or not name or re.search(r"[\\:%\x00-\x1f\x7f]", name):
        raise BuildUnavailable()
    parts = name.split("/")
    if any(not part or part in (".", "..") or part.startswith(".") for part in parts):
        raise BuildUnavailable()
    return parts


def _read_file(root, name, limit=MAX_ASSET_BYTES):
    """Use directory descriptors and O_NOFOLLOW to prevent symlink races."""
    parts = _parts(name)
    descriptors = []
    try:
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        descriptors.append(directory)
        for part in parts[:-1]:
            directory = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
            descriptors.append(directory)
        file_descriptor = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        descriptors.append(file_descriptor)
        info = os.fstat(file_descriptor)
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise BuildUnavailable()
        with os.fdopen(os.dup(file_descriptor), "rb") as stream:
            payload = stream.read(limit + 1)
        if len(payload) > limit:
            raise BuildUnavailable()
        return payload
    except OSError as error:
        raise BuildUnavailable() from error
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


def _json_object(payload):
    def reject_constant(_value):
        raise BuildUnavailable()

    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise BuildUnavailable()
            result[key] = value
        return result

    def finite(value):
        if isinstance(value, float) and not math.isfinite(value):
            raise BuildUnavailable()
        if isinstance(value, dict):
            for child in value.values():
                finite(child)
        elif isinstance(value, list):
            for child in value:
                finite(child)

    try:
        value = json.loads(payload.decode("utf-8"), parse_constant=reject_constant, object_pairs_hook=unique_object)
        if not isinstance(value, dict):
            raise BuildUnavailable()
        finite(value)
        return value
    except (ValueError, UnicodeError, RecursionError) as error:
        raise BuildUnavailable() from error


def _is_hash(value):
    return isinstance(value, str) and HASH_PATTERN.fullmatch(value) is not None


def _read_build(root):
    manifest_bytes = _read_file(root, MANIFEST_NAME, 65536)
    manifest = _json_object(manifest_bytes)
    if (set(manifest) != {"version", "kind", "html", "snapshot", "runtimeSha256", "sourceSnapshotSha256"}
            or type(manifest["version"]) is not int or manifest["version"] != 1
            or manifest["kind"] != "separate-data-v1"
            or not _is_hash(manifest["runtimeSha256"])
            or not _is_hash(manifest["sourceSnapshotSha256"])):
        raise BuildUnavailable()
    for key in ("html", "snapshot"):
        descriptor = manifest[key]
        if (not isinstance(descriptor, dict) or set(descriptor) != {"path", "sha256", "bytes"}
                or not _is_hash(descriptor["sha256"])
                or type(descriptor["bytes"]) is not int
                or not 0 < descriptor["bytes"] <= MAX_ASSET_BYTES):
            raise BuildUnavailable()
    snapshot = manifest["snapshot"]
    if (manifest["html"]["path"] != "index.html"
            or snapshot["sha256"] != manifest["sourceSnapshotSha256"]
            or snapshot["path"] != f"snapshot.{snapshot['sha256']}.json"):
        raise BuildUnavailable()
    payloads = {}
    for key in ("html", "snapshot"):
        descriptor = manifest[key]
        payload = _read_file(root, descriptor["path"])
        if len(payload) != descriptor["bytes"] or hashlib.sha256(payload).hexdigest() != descriptor["sha256"]:
            raise BuildUnavailable()
        payloads[key] = payload
    _json_object(payloads["snapshot"])
    return manifest, manifest_bytes, payloads


class CockpitHTTPServer(ThreadingHTTPServer):
    """A loopback-only server; dist_root is configuration, never request input."""

    daemon_threads = True

    def __init__(self, port: int, dist_root: str | os.PathLike[str], market_service=None) -> None:
        self.dist_root = Path(dist_root).absolute()
        if market_service is None:
            from .market import MarketService
            market_service = MarketService()
        self.market_service = market_service
        from .industry_members import get_members
        self.industry_members_service = get_members
        super().__init__(("127.0.0.1", port), CockpitHandler)

    def handle_error(self, request: socket, client_address: tuple[str, int]) -> None:
        # Deliberately no logs or files, including traceback paths.
        pass


class CockpitHandler(BaseHTTPRequestHandler):
    server: CockpitHTTPServer
    server_version = "KDReadOnly"
    sys_version = ""

    def log_message(self, format: str, *args: object) -> None:
        pass

    def __getattr__(self, name: str) -> Callable[[], None]:
        if name.startswith("do_"):
            return self._method_not_allowed
        raise AttributeError(name)

    def _respond(
        self, status: int, body: bytes, content_type: str = JSON_MIME, allow: bool = False
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if allow:
            self.send_header("Allow", "GET, HEAD")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _error(self, status: int, code: str) -> None:
        self._respond(status, json.dumps({"error": code}, separators=(",", ":")).encode())

    def _method_not_allowed(self) -> None:
        self._respond(405, b'{"error":"method_not_allowed"}', allow=True)

    def _valid_host(self) -> bool:
        values = self.headers.get_all("Host", [])
        if len(values) != 1:
            return False
        match = re.fullmatch(r"(127\.0\.0\.1|localhost)(?::([0-9]{1,5}))?", values[0], re.IGNORECASE)
        return bool(match and (match[2] is None or int(match[2]) == self.server.server_port))

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        if not self._valid_host():
            self._error(403, "loopback_host_required")
            return
        try:
            parsed = urlsplit(self.path)
            if parsed.scheme or parsed.netloc or not self.path.startswith("/"):
                raise BuildUnavailable()
            path = unquote(parsed.path, encoding="utf-8", errors="strict")
            if path == "/":
                name = "index.html"
            else:
                name = path[1:]
                _parts(name)
        except (ValueError, UnicodeError):
            self._error(404, "not_found")
            return
        if path == "/api" or path.startswith("/api/"):
            if path == "/api/cockpit/industry-members":
                from .industry_members import valid_code
                try:
                    params = parse_qsl(parsed.query, keep_blank_values=True, strict_parsing=True, max_num_fields=2)
                    if len(params) != 1 or params[0][0] != 'code' or not valid_code(params[0][1]):
                        raise ValueError()
                except ValueError:
                    self._error(400, "invalid_parameters")
                    return
                if self.command != 'GET':
                    self._error(405, "get_only")
                    return
                if (self.headers.get("Sec-Fetch-Site", "") not in ("", "none", "same-origin") or
                        self.headers.get('Origin') not in (None, 'http://' + self.headers.get('Host',''))):
                    self._error(403, "same_origin_required")
                    return
                if self.headers.get('Transfer-Encoding') or self.headers.get('Content-Length','0') != '0':
                    self._error(400, "invalid_request")
                    return
                try:
                    body = json.dumps(self.server.industry_members_service(params[0][1]), ensure_ascii=False, allow_nan=False).encode('utf-8')
                except Exception:
                    self._error(503, "members_unavailable")
                    return
                self._respond(200, body)
                return
            if path == "/api/cockpit/market":
                if parsed.query:
                    self._error(400, "parameters_not_supported")
                    return
                if self.headers.get("Sec-Fetch-Site", "") not in ("", "none", "same-origin"):
                    self._error(403, "same_origin_required")
                    return
                try:
                    result = self.server.market_service.get(refresh=self.command != "HEAD")
                    body = json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8")
                except Exception:
                    self._error(503, "market_unavailable")
                    return
                self._respond(200, body)
                return
            if path not in ("/api/cockpit/snapshot", "/api/cockpit/health"):
                self._error(404, "not_found")
                return
            try:
                _, _, payloads = _read_build(self.server.dist_root)
            except BuildUnavailable:
                if path.endswith("/health"):
                    self._respond(503, b'{"status":"degraded","readOnly":true,"scope":"build_integrity","snapshot":"unavailable"}')
                else:
                    self._error(503, "build_unavailable")
                return
            if path.endswith("/health"):
                self._respond(200, b'{"status":"ok","readOnly":true,"scope":"build_integrity","snapshot":"verified"}')
            else:
                self._respond(200, payloads["snapshot"])
            return
        if name in ("index.html", MANIFEST_NAME) or re.fullmatch(r"snapshot\.[a-f0-9]{64}\.json", name):
            try:
                manifest, manifest_bytes, payloads = _read_build(self.server.dist_root)
            except BuildUnavailable:
                self._error(503, "build_unavailable")
                return
            if name == "index.html":
                self._respond(200, payloads["html"], "text/html; charset=utf-8")
            elif name == MANIFEST_NAME:
                self._respond(200, manifest_bytes)
            elif name == manifest["snapshot"]["path"]:
                self._respond(200, payloads["snapshot"])
            else:
                self._error(404, "not_found")
            return
        suffix = Path(name).suffix.lower()
        if name.startswith("assets/") and suffix in MIME_TYPES:
            try:
                payload = _read_file(self.server.dist_root, name)
            except BuildUnavailable:
                self._error(404, "not_found")
                return
            self._respond(200, payload, MIME_TYPES[suffix])
            return
        self._error(404, "not_found")


def create_server(
    port: int = 8876, dist_root: str | os.PathLike[str] = DEFAULT_ROOT, market_service=None
) -> CockpitHTTPServer:
    """Construct an unstarted server; no host override is intentionally offered."""
    return CockpitHTTPServer(port, dist_root, market_service)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Local read-only KD research cockpit")
    parser.add_argument("--port", type=int, default=8876)
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    with create_server(port=args.port) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
