import json
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from pathlib import Path
from unittest.mock import patch

import team_server as team
import canvas_accounts


class NativeStudioSessionTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        data = patch.object(team, "DATA", Path(temporary.name))
        data.start()
        self.addCleanup(data.stop)
        self.server = team.LocalServer(("127.0.0.1", 0), team.Team)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.cookies = ""

    def request(self, path, body=None, expected=None):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        headers = {"Host": team.HOST, "Origin": "https://" + team.HOST,
                   "Content-Type": "application/json", "Cookie": self.cookies}
        if expected:
            headers["X-Canvas-Expected-User"] = expected
        try:
            conn.request("GET" if body is None else "POST", path,
                         None if body is None else json.dumps(body), headers)
            res = conn.getresponse()
            jar = SimpleCookie()
            for key, value in res.getheaders():
                if key.lower() == "set-cookie":
                    jar.load(value)
            self.response_cookies = jar
            if jar:
                self.cookies = "; ".join(k + "=" + v.value for k, v in jar.items())
            return res.status, json.load(res)
        finally:
            conn.close()

    @patch("canvas_accounts.member_login", return_value="test-native")
    @patch("canvas_accounts.call")
    @patch("director_service.summaries", return_value=[{"id": "draft"}])
    def test_invite_shared_workspace_and_native_identity(self, summaries, native, login):
        invite = team.issue("test-editor")
        status, data = self.request("/api/auth/studio-invite", {"invite": invite})
        self.assertEqual((status, data["code"]), (200, 0))
        self.assertEqual(self.response_cookies[team.COOKIE]['samesite'], 'Lax')
        status, data = self.request("/api/auth/studio-invite", {"invite": invite})
        self.assertEqual((status, data["code"]), (403, 403))
        native.return_value = ({"user": {"id": "user-one", "username": "fh-" + team.digest("test-editor")[:20]}}, "")
        status, data = self.request("/api/studio/director", expected="user-one")
        self.assertEqual((status, data["data"]), (200, [{"id": "draft"}]))
        self.assertEqual(self.request("/api/studio/director", expected="other")[0], 403)
        native.return_value = ({"user": {"id": "user-two", "username": "other-member"}}, "")
        self.assertEqual(self.request("/api/studio/director")[0], 403)
        self.assertEqual(self.request("/api/studio/settings")[0], 404)
        summaries.assert_called_once()

    def test_guest_reads_and_writes_require_an_invitation(self):
        for path, body in [("/api/studio/providers", None), ("/api/studio/providers/runs", {"confirm": True})]:
            status, data = self.request(path, body)
            self.assertEqual((status, data["code"], data["data"]), (401, 401, None))

    @patch("canvas_accounts.member_login", return_value="current-native")
    @patch("canvas_accounts.login", return_value="renewed-native")
    @patch("canvas_accounts.saved")
    @patch("canvas_accounts.call")
    def test_resume_is_bound_to_a_live_workspace_member(self, native, saved, login, provision):
        endpoint = "/api/auth/studio-resume"
        self.cookies = canvas_accounts.NATIVE_COOKIE + "=current-native"
        self.assertEqual(self.request(endpoint, {})[1]["data"], {"authenticated": False})
        native.assert_not_called()
        self.request("/api/auth/studio-invite", {"invite": team.issue("reader")})
        self.assertEqual(len(self.response_cookies),2)
        username = "fh-" + team.digest("reader")[:20]
        native.return_value = ({"user": {"username": username, "role": "user"}}, "")
        self.assertTrue(self.request(endpoint, {})[1]["data"]["authenticated"])
        login.assert_not_called()
        self.assertTrue(self.response_cookies[team.COOKIE]["secure"])
        self.assertTrue(self.response_cookies[team.COOKIE]["httponly"])
        native.return_value = ({"user": {"username": "other", "role": "user"}}, "")
        self.assertEqual(self.request(endpoint, {})[0],403)
        login.assert_not_called()
        native.return_value = ({"user": None}, "")
        saved.return_value = {"username": username, "password": "test-only"}
        self.assertTrue(self.request(endpoint, {})[1]["data"]["authenticated"])
        self.assertEqual(self.response_cookies[canvas_accounts.NATIVE_COOKIE].value, "renewed-native")
        login.assert_called_once_with(saved.return_value)
        with team.authdb() as db:
            db.execute("DELETE FROM sessions WHERE name=?", ("reader",))
        self.assertEqual(self.request(endpoint, {})[1]["data"], {"authenticated": False})
        self.assertFalse(self.response_cookies)
