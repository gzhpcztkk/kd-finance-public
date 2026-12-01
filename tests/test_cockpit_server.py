"""HTTP boundary tests for the isolated, read-only cockpit service."""

import hashlib
import http.client
import importlib
import json
from pathlib import Path
import tempfile
import threading
import unittest

try:
    cockpit = importlib.import_module("a_share_cockpit.server")
except ModuleNotFoundError:
    cockpit = None


class CockpitServerTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(cockpit, "The isolated cockpit service must exist")
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.workspace = Path(self.temporary.name)
        self.root = self.workspace / "dist"
        self.root.mkdir()
        self.html = b"<!doctype html><title>KD historical research</title>"
        (self.root / "index.html").write_bytes(self.html)
        self.snapshot = b'{"title":"KD","queries":{"historical":{"rows":[{"value":null}]}}}\n'
        self.install_snapshot(self.snapshot)
        (self.root / "assets").mkdir()
        (self.root / "assets" / "app.js").write_text("console.log('read-only');")
        (self.root / "assets" / "app.css").write_text("body { color: black }")
        (self.workspace / "private.json").write_text('{"private":"must not leak"}')
        self.server = cockpit.create_server(port=0, dist_root=self.root)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        self.thread.start()
        self.addCleanup(self.close_server)

    def close_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def install_snapshot(self, payload):
        digest = hashlib.sha256(payload).hexdigest()
        self.snapshot_path = self.root / f"snapshot.{digest}.json"
        self.snapshot_path.write_bytes(payload)
        self.manifest = {
            "version": 1, "kind": "separate-data-v1",
            "html": {"path": "index.html", "sha256": hashlib.sha256(self.html).hexdigest(), "bytes": len(self.html)},
            "snapshot": {"path": self.snapshot_path.name, "sha256": digest, "bytes": len(payload)},
            "runtimeSha256": "a" * 64, "sourceSnapshotSha256": digest,
        }
        self.save_manifest()

    def save_manifest(self):
        (self.root / "data-app-build.json").write_text(json.dumps(self.manifest))

    def request(self, path="/api/cockpit/snapshot", method="GET", host=None, extra_headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            headers = {} if host is None else {"Host": host}
            headers.update(extra_headers or {})
            connection.request(method, path, headers=headers)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def test_snapshot_exact_bytes_and_no_cors(self):
        status, headers, body = self.request()
        self.assertEqual(status, 200)
        self.assertEqual(body, self.snapshot)
        self.assertEqual(headers["Content-Type"], "application/json; charset=utf-8")
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertNotIn("Access-Control-Allow-Origin", headers)

    def test_head_returns_get_headers_without_body(self):
        for path in ("/", "/api/cockpit/snapshot", "/api/cockpit/health", "/assets/app.css"):
            with self.subTest(path=path):
                status, headers, body = self.request(path, "HEAD")
                get_status, get_headers, get_body = self.request(path)
                self.assertEqual(status, get_status)
                self.assertEqual(headers["Content-Length"], str(len(get_body)))
                self.assertEqual(headers["Content-Type"], get_headers["Content-Type"])
                self.assertEqual(body, b"")

    def test_health_is_bounded_and_has_no_paths(self):
        status, _, body = self.request("/api/cockpit/health")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"status": "ok", "readOnly": True, "scope": "build_integrity", "snapshot": "verified"})
        self.assertNotIn(str(self.workspace).encode(), body)

    def test_market_get_and_head_have_separate_refresh_semantics(self):
        calls = []
        class FakeMarket:
            def get(self, refresh=True):
                calls.append(refresh)
                return {"readOnly": True, "status": "degraded", "components": []}
        self.server.market_service = FakeMarket()
        status, _, body = self.request("/api/cockpit/market")
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["readOnly"])
        self.assertEqual(self.request("/api/cockpit/market", "HEAD")[2], b"")
        self.assertEqual(calls, [True, False])

    def test_industry_members_get_only_exact_query_and_no_cross_site_reads(self):
        calls=[]
        self.server.industry_members_service=lambda code: calls.append(code) or dict(readOnly=True,code=code,state='unavailable',fetchedAt=None,asOf=None,rows=[],note='成员未验证')
        route='/api/cockpit/industry-members'
        status,_,body=self.request(route+'?code=881101.TI')
        self.assertEqual(status,200);self.assertEqual(json.loads(body)['code'],'881101.TI')
        for suffix in ('','?code=sh600000','?code=881101.TI&code=881102.TI','?code=881101.TI&url=http://evil','?code=881101.TI%0A','?code=881101.TI;curl'):
            self.assertEqual(self.request(route+suffix)[0],400)
        self.assertEqual(self.request(route+'?code=881101.TI','HEAD')[0],405)
        self.assertEqual(self.request(route+'?code=881101.TI',extra_headers={'Sec-Fetch-Site':'cross-site'})[0],403)
        self.assertEqual(calls,['881101.TI'])

    def test_market_rejects_parameters_and_nonread_methods(self):
        for path in ("/api/cockpit/market?url=https://example.com", "/api/cockpit/market?force=1"):
            self.assertEqual(self.request(path)[0], 400)
        self.assertEqual(self.request("/api/cockpit/market", "POST")[0], 405)

    def test_cross_site_market_cannot_initiate_source_reads(self):
        class MustNotRun:
            def get(self, refresh=True):
                raise AssertionError("source must not run")
        self.server.market_service = MustNotRun()
        for site in ("cross-site", "same-site"):
            self.assertEqual(self.request("/api/cockpit/market", extra_headers={"Sec-Fetch-Site":site})[0],403)

    def test_market_errors_are_sanitized(self):
        class BrokenMarket:
            def get(self, refresh=True):
                raise RuntimeError("secret credential path")
        self.server.market_service = BrokenMarket()
        status, _, body = self.request("/api/cockpit/market")
        self.assertEqual(status, 503)
        self.assertEqual(json.loads(body), {"error": "market_unavailable"})

    def test_market_rejects_nonfinite_response(self):
        class InvalidMarket:
            def get(self, refresh=True):
                return {"price": float("nan")}
        self.server.market_service = InvalidMarket()
        self.assertEqual(self.request("/api/cockpit/market")[0], 503)

    def test_non_read_methods_are_405(self):
        for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS", "TRACE", "CONNECT", "PROPFIND"):
            for path in ("/", "/api/cockpit/snapshot", "/not-found"):
                with self.subTest(method=method, path=path):
                    status, headers, _ = self.request(path, method)
                    self.assertEqual(status, 405)
                    self.assertEqual(headers["Allow"], "GET, HEAD")

    def test_unknown_api_is_not_static_or_spa_fallback(self):
        for path in ("/api/accounts", "/api/cockpit", "/api/cockpit/snapshot/", "/api"):
            self.assertEqual(self.request(path)[0], 404)

    def test_static_allowlist_and_mime(self):
        for path, mime in (("/", "text/html; charset=utf-8"), ("/assets/app.js", "text/javascript; charset=utf-8"), ("/assets/app.css", "text/css; charset=utf-8"), ("/data-app-build.json", "application/json; charset=utf-8")):
            with self.subTest(path=path):
                status, headers, _ = self.request(path)
                self.assertEqual(status, 200)
                self.assertEqual(headers["Content-Type"], mime)
        self.assertEqual(self.request("/" + self.snapshot_path.name)[2], self.snapshot)

    def test_sources_private_files_and_directory_listing_are_denied(self):
        (self.root / "private.json").write_text("private")
        (self.root / "assets" / "secret.py").write_text("private")
        (self.root / "assets" / "app.js.map").write_text("private")
        for path in ("/src/data.json", "/AGENTS.md", "/private.json", "/assets/", "/assets/secret.py", "/assets/app.js.map", "/.env", "/missing"):
            with self.subTest(path=path):
                self.assertEqual(self.request(path)[0], 404)

    def test_traversal_is_denied(self):
        for path in ("/../private.json", "/assets/../../private.json", "/%2e%2e/private.json", "/assets/%2e%2e/%2e%2e/private.json", "/%252e%252e/private.json", "/assets%5c..%5cprivate.json", "/assets/%00app.js"):
            with self.subTest(path=path):
                status, _, body = self.request(path)
                self.assertEqual(status, 404)
                self.assertNotIn(b"must not leak", body)

    def test_escaped_asset_symlinks_are_denied(self):
        (self.root / "assets" / "escape.js").symlink_to(self.workspace / "private.json")
        (self.root / "assets" / "linked").symlink_to(self.workspace, target_is_directory=True)
        (self.workspace / "external.js").write_text("private")
        for path in ("/assets/escape.js", "/assets/linked/external.js"):
            self.assertEqual(self.request(path)[0], 404)

    def test_snapshot_symlink_is_unavailable(self):
        self.snapshot_path.unlink()
        outside = self.workspace / "outside.json"
        outside.write_bytes(self.snapshot)
        self.snapshot_path.symlink_to(outside)
        self.assertEqual(self.request()[0], 503)

    def test_manifest_symlink_is_unavailable(self):
        path = self.root / "data-app-build.json"
        outside = self.workspace / "manifest.json"
        outside.write_bytes(path.read_bytes())
        path.unlink()
        path.symlink_to(outside)
        self.assertEqual(self.request()[0], 503)

    def test_missing_snapshot_and_health_are_unavailable(self):
        self.snapshot_path.unlink()
        self.assertEqual(self.request()[0], 503)
        status, _, body = self.request("/api/cockpit/health")
        self.assertEqual(status, 503)
        self.assertEqual(json.loads(body)["snapshot"], "unavailable")
        self.assertNotIn(str(self.workspace).encode(), body)

    def test_missing_and_corrupt_manifest_are_unavailable(self):
        path = self.root / "data-app-build.json"
        for value in (None, b"not json", b"[]", b"{}"):
            with self.subTest(value=value):
                if value is None:
                    path.unlink()
                else:
                    path.write_bytes(value)
                self.assertEqual(self.request()[0], 503)

    def test_changed_snapshot_fails_integrity_for_api_and_static(self):
        self.snapshot_path.write_bytes(self.snapshot.replace(b'"KD"', b'"XX"'))
        self.assertEqual(self.request()[0], 503)
        self.assertEqual(self.request("/" + self.snapshot_path.name)[0], 503)

    def test_snapshot_length_and_source_hash_are_checked(self):
        for field in ("bytes", "sourceSnapshotSha256"):
            with self.subTest(field=field):
                self.install_snapshot(self.snapshot)
                if field == "bytes":
                    self.manifest["snapshot"]["bytes"] += 1
                else:
                    self.manifest[field] = "b" * 64
                self.save_manifest()
                self.assertEqual(self.request()[0], 503)

    def test_manifest_cannot_select_workspace_source(self):
        for path in ("../private.json", str(self.workspace / "private.json"), "assets/../private.json"):
            with self.subTest(path=path):
                self.manifest["snapshot"]["path"] = path
                self.save_manifest()
                self.assertEqual(self.request()[0], 503)

    def test_corrupt_or_nonfinite_json_rejected_even_with_matching_hash(self):
        for payload in (b"invalid", b'{"value":NaN}', b'{"value":Infinity}', b'{"value":-Infinity}', b'{"value":1e999}', b'[]', b'null', b'{"queries":{},"queries":{}}'):
            with self.subTest(payload=payload):
                self.install_snapshot(payload)
                self.assertEqual(self.request()[0], 503)

    def test_changed_html_is_not_served_as_verified_build(self):
        (self.root / "index.html").write_text("changed")
        self.assertEqual(self.request("/")[0], 503)
        self.assertEqual(self.request()[0], 503)

    def test_nonloopback_host_is_rejected(self):
        for host in ("evil.test", "127.0.0.1.evil.test", "localhost.evil.test", "127.0.0.2", "user@127.0.0.1", "127.0.0.1:99999"):
            with self.subTest(host=host):
                self.assertEqual(self.request(host=host)[0], 403)
        self.assertEqual(self.request(host="localhost")[0], 200)

    def test_binds_only_loopback(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_reads_do_not_change_files(self):
        def state():
            return {str(path.relative_to(self.workspace)): (path.read_bytes(), path.stat().st_mtime_ns) for path in self.workspace.rglob("*") if path.is_file()}
        before = state()
        for path in ("/", "/api/cockpit/snapshot", "/api/cockpit/health", "/assets/app.js", "/api/accounts"):
            self.request(path)
        self.request(method="POST")
        self.assertEqual(state(), before)


if __name__ == "__main__":
    unittest.main()
