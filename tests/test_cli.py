"""Offline regression tests. No real accounts, keychain operations or HTTP connections."""
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import aicloud_cas_client as auth
import check_task_status as tasks
import list_storage as files


def response(data=None, status=200, code=0):
    r = Mock(status_code=status, url=auth.CAS_LOGIN)
    r.json.return_value = {"message": {"code": code}, "data": data}
    return r


def form():
    page = response()
    page.text = ('<form id="pwdFromId"><input id="pwdEncryptSalt" value="abcdefghijklmnop">'
                 '<input type="hidden" name="execution" value="first"></form>')
    return page


class TestCLI(unittest.TestCase):
    def setUp(self):
        for mocker in (patch.dict(os.environ, {}, clear=False), patch.object(auth, "vault"),
                       patch.object(auth.requests, "Session")):
            mocker.start()
            self.addCleanup(mocker.stop)
        for name in ("SZU_AICLOUD_CONFIG", "SZU_AICLOUD_TOKEN"):
            os.environ.pop(name, None)
        self.store = auth.vault.return_value
        self.store.get_password.return_value = None
        self.http = auth.requests.Session.return_value
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = Path(tmp.name) / "personal" / "config.yaml"
        auth.init_config(self.config)
        os.environ["SZU_AICLOUD_CONFIG"] = str(self.config)

    def invoke(self, main, *args):
        output = io.StringIO()
        with patch.object(sys, "argv", ["test", *args]), redirect_stdout(output):
            main()
        return output.getvalue()

    def test_init_no_clobber(self):
        self.assertEqual(auth.read_config(self.config)["password"], "")
        with self.assertRaises(auth.ClientError):
            auth.init_config(self.config)
        if os.name == "posix":
            self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)

    def test_doctor_does_not_reveal_values(self):
        self.config.write_text("username: '00001'\npassword: 'demo # : string'\n", encoding="utf-8")
        out = self.invoke(auth.main, "doctor")
        self.assertNotIn("00001", out)
        self.assertNotIn("demo", out)
        self.http.get.assert_not_called()
        self.store.get_password.assert_not_called()

    def test_malformed_yaml(self):
        self.config.write_text("password: 'hidden", encoding="utf-8")
        with self.assertRaises(auth.ClientError) as err:
            auth.read_config(self.config)
        self.assertNotIn("hidden", str(err.exception))

    def test_login_redirect_then_verify_once_and_reuse(self):
        self.config.write_text("username: '00001'\npassword: 'demo # : string'\n", encoding="utf-8")
        self.http.get.return_value = form()
        redirect = response(status=302)
        redirect.headers = {"Location": auth.CONSOLE + "/?token=sample-test-value"}
        self.http.post.return_value = redirect
        self.http.request.return_value = response()
        out = self.invoke(auth.main, "login")
        self.store.set_password.assert_called_once_with(auth.VAULT, auth.SLOT, "sample-test-value")
        self.store.get_password.return_value = "sample-test-value"
        out += self.invoke(auth.main, "login") + self.invoke(auth.main, "status")
        self.assertNotIn("sample-test-value", out)
        self.assertNotIn("demo", out)
        self.http.post.assert_called_once()
        self.assertNotEqual(self.http.post.call_args.kwargs["data"]["password"], "demo # : string")
        self.assertFalse(self.http.request.call_args.kwargs["allow_redirects"])

    def test_login_challenge_and_external_redirect_stop(self):
        self.http.get.return_value = form()
        for code in (200, 302):
            r = response(status=code)
            r.headers = {"Location": "https://example.org/?token=hidden"}
            self.http.post.return_value = r
            with self.assertRaises(auth.ClientError):
                auth._cas_login("test", "dummy")
        self.assertEqual(self.http.get.call_count, 2)
        self.assertEqual(self.http.post.call_count, 2)
        self.store.set_password.assert_not_called()

    def test_cached_token_failure_does_not_trigger_cas(self):
        self.store.get_password.return_value = "test"
        for status in (302, 401, 403):
            self.http.request.return_value = response(status=status)
            with self.assertRaises(auth.ClientError):
                self.invoke(auth.main, "login")
        self.http.post.assert_not_called()
        self.http.get.assert_not_called()
        self.store.set_password.assert_not_called()

    def test_no_implicit_login(self):
        for main, args in ((auth.main, ["status"]), (tasks.main, ["--cluster-id", "c"]), (files.main, [])):
            with self.assertRaises(auth.ClientError):
                self.invoke(main, *args)
        self.http.get.assert_not_called()
        self.http.post.assert_not_called()

    def test_renew_keeps_old_cache_on_verification_failure(self):
        self.store.get_password.return_value = "previous"
        self.http.request.return_value = response(status=401)
        new_client = auth.AicloudClient(self.http, "new")
        with patch.object(auth, "login", return_value=new_client) as login:
            with self.assertRaises(auth.ClientError):
                self.invoke(auth.main, "login", "--renew")
            login.assert_called_once()
        self.store.set_password.assert_not_called()
        self.store.delete_password.assert_not_called()

    def test_no_vault_and_one_time_query(self):
        auth.vault.return_value = None
        with self.assertRaises(auth.ClientError):
            self.invoke(auth.main, "login")
        self.http.get.assert_not_called()
        self.http.request.return_value = response([{"id": 7, "name": "test"}])
        with patch.object(auth, "login", return_value=auth.AicloudClient(self.http, "temp")) as login:
            out = self.invoke(auth.main, "clusters", "--cas-once")
            login.assert_called_once()
        self.assertIn('"id": "7"', out)
        self.store.set_password.assert_not_called()

    def test_logout_only_clears_local_token(self):
        self.store.get_password.return_value = "previous"
        before = self.config.read_bytes()
        self.invoke(auth.main, "logout")
        self.store.delete_password.assert_called_once_with(auth.VAULT, auth.SLOT)
        self.assertEqual(before, self.config.read_bytes())
        self.http.request.assert_not_called()

    def test_env_token_and_cluster_override(self):
        os.environ["SZU_AICLOUD_TOKEN"] = "sample-test-value"
        self.http.request.return_value = response({"total": 0, "list": []})
        out = self.invoke(tasks.main, "--cluster-id", "test-cluster")
        self.assertNotIn("sample-test-value", out)
        self.assertIn("test-cluster", out)
        self.store.get_password.assert_not_called()
        self.http.post.assert_not_called()

    def test_tasks_multi_id_and_duplicate_names(self):
        client = Mock()
        pages = [{"list": [{"id": k, "jobName": "run", "state": "Running", "startedTime": k}],
                  "total": 101} for k in (0, 1)]
        client.request.side_effect = pages
        data = tasks.jobs(client, "c", ["0", "1", "2"])
        self.assertEqual(data["missing_ids"], ["2"])
        self.assertEqual([j["instance_started"] for j in data["jobs"]], [False, True])
        self.assertEqual(client.request.call_count, 2)
        client.request.side_effect = pages
        with self.assertRaises(auth.ClientError):
            tasks.jobs(client, "c", name="run")

    def test_storage_scope_and_headers(self):
        client = auth.AicloudClient(self.http, "platform-only")
        self.http.request.side_effect = [response([{"id": 1}]),
            response({"list": [{"id": 2, "bucketPath": "/bucket/root"}], "total": 1}),
            response("file-only")]
        self.http.get.return_value = response({"fileList": [{"fileName": "a"}, {"fileName": "b"}],
                                              "totalCount": 2}, code=200)
        storage = files.storages(client)[0]
        result = files.directory(client, storage, "logs", 1)
        self.assertEqual(result["shown"], 1)
        self.assertEqual(self.http.request.call_args.kwargs["json"]["pathList"], ["root/logs/"])
        call = self.http.get.call_args.kwargs
        self.assertEqual(call["headers"], {"Authorization": "Bearer file-only"})
        self.assertFalse(call["allow_redirects"])
        self.assertNotIn("file-only", str(result))

    def test_storage_boundaries(self):
        for path in ("../outside", "a/../../b", "/share/other/root", "root/*"):
            with self.assertRaises(auth.ClientError):
                files.resolve_directory("/share/test/root", path)
        self.assertEqual(files.resolve_directory("/share/test/root", "/share/test/root/a"), ("test", "root/a/"))


if __name__ == "__main__":
    unittest.main()
