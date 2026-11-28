import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch

import mac_release as release
import mac_update as updater


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.releases = self.root / "releases"
        self.releases.mkdir()
        patches = {
            "BASE": self.root, "DEPLOY": self.root, "RELEASES": self.releases,
            "CURRENT": self.root / "current", "SHARED": self.root / "components",
            "LIVE": self.root / "live.json", "PENDING": self.root / "pending.json",
            "PLISTS": self.root,
        }
        p = patch.multiple(release, **patches)
        p.start()
        self.addCleanup(p.stop)

    def test_failed_activation_restores_previous_commit_and_data(self):
        old, new = "a" * 40, "b" * 40
        for sha in (old, new):
            (self.releases / sha).mkdir()
        release.point(release.CURRENT, self.releases / old)
        updater.write_json(release.LIVE, {"commit": old})
        (self.root / "team").mkdir()
        data = self.root / "team/private"
        data.write_text("kept")
        with patch.object(release, "healthy", side_effect=[RuntimeError("cold start"), None]) as ready:
            with self.assertRaisesRegex(RuntimeError, "cold start"):
                release.activate(new, old, [])
        self.assertEqual([call.args[0] for call in ready.call_args_list], [new, old])
        self.assertEqual(release.CURRENT.resolve(), self.releases / old)
        self.assertEqual(updater.read_json(release.LIVE)["commit"], old)
        self.assertFalse(release.PENDING.exists())
        self.assertEqual(data.read_text(), "kept")

    def test_public_marker_replacement_does_not_change_previous_version(self):
        old, new = self.releases / "old", self.releases / "new"
        old.mkdir()
        updater.write_json(old / "studio-version.json", {"commit": "first"})
        release.clone_tree(old, new)
        updater.write_json(new / "studio-version.json", {"commit": "second"})
        self.assertEqual(json.loads((old / "studio-version.json").read_text())["commit"], "first")

    def test_readiness_uses_real_http_and_configured_host(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                valid = self.path == "/api/health/ready" and self.headers["Host"] == release.HOST
                self.send_response(200 if valid else 400)
                self.end_headers()
                self.wfile.write(b"ready")

            def log_message(self, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.handle_request, daemon=True)
            thread.start()
            self.assertEqual(release.local_get(server.server_port, "/api/health/ready"), (200, b"ready"))
            thread.join(5)

    def test_python_working_directory_survives_multiple_documentation_releases(self):
        key = "5" * 64
        versions = [self.releases / (c * 40) for c in "abc"]
        first = versions[0]
        (first / "app").mkdir(parents=True)
        (first / "app/readme").write_text("runtime")
        release.share_runtime(first, {"team": key}, {"team"})
        physical = (first / "app").resolve()
        for version in versions:
            version.mkdir(exist_ok=True)
            updater.write_json(version / "components.json", {"team": key})
            if version != first:
                (version / "app").symlink_to(physical)
        release.prune({versions[1].name, versions[2].name})
        release.prune_runtime()
        self.assertFalse(first.exists())
        self.assertEqual((physical / "readme").read_text(), "runtime")

    def test_low_disk_defers_before_changing_live_files(self):
        sha = "a" * 40
        keys = dict.fromkeys(release.COMPONENTS, "key")
        with patch.object(release, "git", return_value=sha), patch.object(release, "component_keys", return_value=keys), \
                patch.object(release.shutil, "disk_usage") as usage, patch.object(release, "trim_cache"), \
                patch.object(release, "build") as build, patch.object(release, "activate") as activate:
            usage.return_value.free = release.MIN_FREE - 1
            self.assertEqual(release.deploy(sha), 75)
        build.assert_not_called()
        activate.assert_not_called()

    def test_active_jobs_leave_built_candidate_and_live_version_untouched(self):
        sha = "a" * 40
        (self.releases / sha).mkdir()
        with patch.object(release, "git", return_value=sha), \
                patch.object(release, "component_keys", return_value=dict.fromkeys(release.COMPONENTS, "key")), \
                patch.object(release, "active_jobs", return_value=True), patch.object(release, "activate") as activate:
            self.assertEqual(release.deploy(sha), 75)
        activate.assert_not_called()
        self.assertTrue((self.releases / sha).exists())


if __name__ == "__main__":
    unittest.main()
