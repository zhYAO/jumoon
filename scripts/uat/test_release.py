"""Release guard tests. No Docker socket, cloud credentials or network access needed."""
from contextlib import ExitStack, redirect_stdout
from io import BytesIO, StringIO
from itertools import product
import json
import os
from pathlib import Path
import socket
import ssl
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import DEFAULT, call, patch
from urllib.error import HTTPError, URLError

import grant
import invoke

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ops" / "uat"))
import release

SHA = "a" * 40
DIGEST = "sha256:" + "b" * 64
ENV = {
    "GITHUB_REPOSITORY": "zhYAO/jumoon", "GITHUB_EVENT_NAME": "push", "GITHUB_REF": "refs/heads/uat",
    "RELEASE_ENABLED": "true", "GITHUB_REF_PROTECTED": "true", "GITHUB_SHA": SHA, "APP_DIGEST": DIGEST,
    "PULL_GRANT": "x" * 120,
    "UAT_DOMAIN": "uat.zimage.store", "UAT_REGION": "cn-shanghai", "UAT_PLATFORM": "linux/amd64",
    "UAT_ROLE_ARN": "acs:ram::123:role/jumoon-uat-deploy",
    "UAT_OIDC_PROVIDER_ARN": "acs:ram::123:oidc-provider/github-actions-jumoon",
    "UAT_BACKEND_REPO": "crpi-test.cn-shanghai.personal.cr.aliyuncs.com/test/jumoon-backend",
    "UAT_INSTANCE_ID": "i-example", "UAT_APP_COMMAND_ID": "c-example",
}


class PublicHTTPS(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.summary = Path(folder.name) / "summary"
        self.env = {"GITHUB_SHA": SHA, "GITHUB_STEP_SUMMARY": str(self.summary)}
        self.health = json.dumps({"ready": True, "revision": "0021_import_creator_matches", "version": SHA}).encode()

    @patch("invoke.call")
    @patch("invoke.time.sleep")
    @patch("invoke.urllib.request.urlopen")
    def test_unreachable_runner_warns_per_url_without_cloud_access(self, fetch, sleep, cloud):
        fetch.side_effect = [ConnectionResetError(), URLError(ConnectionResetError()),
                             TimeoutError(), TimeoutError(), URLError(socket.gaierror()), socket.gaierror()]
        with redirect_stdout(StringIO()) as output:
            invoke.main(["--public"], self.env)
        self.assertEqual(output.getvalue().count("::warning"), 3)
        self.assertNotIn("Verified https://", output.getvalue())
        self.assertEqual(fetch.call_count, 6)
        self.assertEqual(sleep.call_count, 3)
        self.assertEqual(self.summary.read_text().count("Unverified"), 3)
        cloud.assert_not_called()

    @patch("invoke.time.sleep")
    @patch("invoke.urllib.request.urlopen")
    def test_bad_certificate_http_or_unknown_error_still_fails(self, fetch, sleep):
        blocked = HTTPError("https://example.invalid", 403, "blocked", {}, None)
        self.addCleanup(blocked.close)
        for error in (ssl.SSLCertVerificationError(), URLError(ssl.SSLCertVerificationError()),
                      ssl.SSLError(), blocked, URLError("unknown"), OSError("unknown")):
            fetch.side_effect = error
            with self.subTest(error=error), redirect_stdout(StringIO()), self.assertRaises(type(error)):
                invoke.main(["--public"], self.env)
        sleep.assert_not_called()

    @patch("invoke.public_get")
    def test_connection_warning_cannot_hide_wrong_version_page_or_unhealthy_neighbor(self, fetch):
        for data, error in (([self.health.replace(SHA.encode(), b"c" * 40)], "version mismatch"),
                            ([None, b"maintenance"], "invalid public login"),
                            ([None, b"/umi.js", b'{"status":"error"}'], "ZImage not ready")):
            fetch.side_effect = data
            with self.subTest(error=error), redirect_stdout(StringIO()), self.assertRaisesRegex(RuntimeError, error):
                invoke.main(["--public"], self.env)

    @patch("invoke.public_get")
    def test_only_verified_checks_record_success(self, fetch):
        responses = [self.health, b"/umi.js", b'{"status":"ok"}']
        for verified in product((True, False), repeat=3):
            self.summary.write_text("")
            fetch.side_effect = [result if ok else None for ok, result in zip(verified, responses)]
            with self.subTest(verified=verified), redirect_stdout(StringIO()) as output:
                invoke.main(["--public"], self.env)
                self.assertIn(ssl.OPENSSL_VERSION, output.getvalue())
                self.assertEqual(output.getvalue().count("Verified https://"), sum(verified))
                self.assertEqual(self.summary.read_text().count("Verified"), sum(verified))
                self.assertEqual(self.summary.read_text().count("Unverified"), 3 - sum(verified))

    @patch("invoke.time.sleep")
    @patch("invoke.urllib.request.urlopen")
    def test_reset_then_verified_response_recovers_without_warning(self, fetch, sleep):
        url = "https://uat.zimage.store/admin-api/healthz"
        response = fetch.return_value.__enter__.return_value
        response.status, response.url = 200, url
        response.read.return_value = self.health
        fetch.side_effect = [URLError(ConnectionResetError()), DEFAULT]
        with redirect_stdout(StringIO()) as output:
            self.assertEqual(invoke.public_get(url), self.health)
        sleep.assert_called_once_with(2)
        self.assertEqual(fetch.call_args_list, [call(url, timeout=15)] * 2)
        self.assertNotIn("::warning", output.getvalue())


class Guards(unittest.TestCase):
    @patch("invoke.subprocess.check_output")
    def test_only_enabled_uat_head(self, tip):
        for key, value in (("GITHUB_REF", "refs/heads/release/setup-uat"), ("GITHUB_REF", "refs/heads/main"),
                           ("GITHUB_EVENT_NAME", "pull_request"), ("GITHUB_REPOSITORY", "fork/jumoon"),
                           ("GITHUB_REF_PROTECTED", "false"), ("UAT_APP_COMMAND_ID", ""),
                           ("UAT_ROLE_ARN", "acs:ram::123:role/other"), ("RELEASE_ENABLED", "false"),
                           ("UAT_BACKEND_REPO", "untrusted.invalid/x/y"), ("UAT_REGION", "wrong")):
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                invoke.validate({**ENV, key: value})
        tip.assert_not_called()
        tip.return_value = "c" * 40 + " refs/heads/uat"
        with self.assertRaisesRegex(RuntimeError, "superseded"):
            invoke.validate(ENV)
        tip.return_value = SHA + " refs/heads/uat"
        invoke.validate(ENV)

    def test_legacy_command_is_never_selected(self):
        legacy = dict(ENV)
        legacy["UAT_COMMAND_ID"] = legacy.pop("UAT_APP_COMMAND_ID")
        with self.assertRaisesRegex(RuntimeError, "UAT_APP_COMMAND_ID"):
            invoke.validate(legacy)

    @patch("invoke.call", side_effect=TimeoutError("response lost"))
    def test_timeout_never_resends_the_command(self, cloud):
        with self.assertRaises(TimeoutError):
            invoke.publish(ENV)
        cloud.assert_called_once()
        self.assertEqual(cloud.call_args.args[0][0], "InvokeCommand")

    def test_issuer_and_host_contract(self):
        args = invoke.cli(invoke.invocation(ENV))
        for key, value in (("--InstanceId.1", "i-example"), ("--RegionId", "cn-shanghai")):
            self.assertEqual(args[args.index(key) + 1], value)
        params = json.loads(args[args.index("--Parameters") + 1])
        self.assertEqual(params, {"sha": SHA, "app_digest": DIGEST + "." + ENV["PULL_GRANT"]})
        self.assertRegex(args[args.index("--ClientToken") + 1], r"^[0-9a-f-]{36}$")
        raw = f"{SHA}\n{DIGEST}\n"
        self.assertEqual(release.request(raw), {"sha": SHA, "digest": DIGEST})
        for invalid in (raw + "extra", raw.upper(), "main\n" + DIGEST, SHA + "\nlatest"):
            with self.assertRaises(RuntimeError):
                release.request(invalid)
        for invalid in ("latest", "sha256:123", "app@" + DIGEST):
            with self.assertRaises(RuntimeError):
                invoke.invocation({**ENV, "APP_DIGEST": invalid})

    def test_cloud_result_bound_to_single_invocation(self):
        def done(**changes):
            item = {"InvokeId": "t-example", "CommandId": "c-example", "InstanceId": "i-example",
                    "InvocationStatus": "Success", "ExitCode": 0, **changes}
            response = {"Invocation": {"InvocationResults": {"InvocationResult": [item]}}}
            return invoke.completed(response, ENV, "t-example")

        self.assertFalse(done(InvocationStatus="Running"))
        self.assertTrue(done())
        for key, value in (("InvocationStatus", "Timeout"), ("InvocationStatus", "Failed"), ("ExitCode", 1),
                           ("InstanceId", "other"), ("InvokeId", "other"), ("CommandId", "other")):
            with self.assertRaises(RuntimeError):
                done(**{key: value})

    @patch("release.sql")
    def test_unversioned_data_is_not_an_empty_database(self, sql):
        sql.side_effect = ["180007", "", "3"]
        with self.assertRaisesRegex(RuntimeError, "nonempty"):
            release.revision()

    @patch("release.sql")
    def test_unknown_postgres_version_stops(self, sql):
        sql.return_value = "170004"
        with self.assertRaisesRegex(RuntimeError, "major"):
            release.revision()

    def test_existing_volume_requires_initialized_pg18(self):
        with TemporaryDirectory() as root:
            data = Path(root) / "18/docker"
            (data / "global").mkdir(parents=True)
            for version in ("", "17", "18"):
                (data / "PG_VERSION").write_text(version)
                with self.assertRaisesRegex(RuntimeError, "cluster missing"):
                    release.check_cluster(root)
            (data / "global/pg_control").touch()
            release.check_cluster(root)

    @patch("release.inspect", return_value={"State": {"Pid": 234}})
    @patch("release.Path.read_text")
    def test_credit_only_the_private_anonymous_overlap_of_the_old_app(self, read, inspect):
        read.return_value = "Rss: 241624 kB\nPrivate_Dirty: 218004 kB\nAnonymous: 218004 kB\n"
        self.assertEqual(release.releasable_mib("old"), 189)
        inspect.assert_called_once_with("container", "old")
        read.return_value = "Rss: 240000 kB\nPrivate_Dirty: 20000 kB\nAnonymous: 5000 kB\n"
        self.assertEqual(release.releasable_mib("old"), 0)
        read.return_value = "Rss: 240000 kB\n"
        self.assertEqual(release.releasable_mib("old"), 0)
        read.side_effect = PermissionError()
        self.assertEqual(release.releasable_mib("old"), 0)

    @patch("release.dc")
    @patch("release.capacity", side_effect=RuntimeError("low memory"))
    def test_start_requires_actual_memory_after_stop(self, capacity, dc):
        with self.assertRaisesRegex(RuntimeError, "low memory"):
            release.switch({"sha": SHA})
        capacity.assert_called_once_with(464)
        dc.assert_not_called()

    @patch.dict(os.environ, APP_IMAGE="registry@" + DIGEST)
    @patch("release.Path.read_bytes", return_value=b"new config")
    @patch("release.inspect")
    def test_only_prior_versions_can_use_their_recorded_fingerprint(self, inspect, files):
        old = "0" * 64
        inspect.return_value = {
            "RepoDigests": [os.environ["APP_IMAGE"]], "Os": "linux", "Architecture": "amd64",
            "Config": {"Labels": {"io.jumoon.uat.host": old},
                       "Env": ["CURRENT_SHA=" + SHA, "TARGET_REV=" + release.REVISION]},
        }
        candidate = release.request(SHA + "\n" + DIGEST)
        self.assertEqual(release.verify_image(dict(candidate, config=old)), old)
        files.assert_not_called()
        with self.assertRaisesRegex(RuntimeError, "host mismatch"):
            release.verify_image(candidate)


class EphemeralPull(unittest.TestCase):
    def test_delivery_is_data_only(self):
        params = json.loads(invoke.invocation(ENV)[-1])
        wire = params["sha"] + "\n" + params["app_digest"] + "\n"
        version, sealed = release.parse_delivery(wire)
        self.assertEqual(version, {"sha": SHA, "digest": DIGEST})
        self.assertEqual(sealed, ENV["PULL_GRANT"])
        for invalid in (wire + "\n", wire + "extra", wire.replace(".", "\n"), wire.replace(".", ".;/"),
                        wire.replace(ENV["PULL_GRANT"], "a" * 7100), SHA + "\n" + DIGEST):
            with self.assertRaises(RuntimeError):
                release.parse_delivery(invalid)
        with self.assertRaises(RuntimeError):
            invoke.invocation({**ENV, "PULL_GRANT": "invalid"})

    @patch("grant.build_opener")
    def test_registry_never_sends_a_password_to_other_services_or_scopes(self, build):
        for challenge in ('Bearer realm="https://other.invalid/auth",service="registry.aliyuncs.com:cn-shanghai:1",scope="repository:test/jumoon-backend:pull"',
                          f'Bearer realm="{grant.REALM}",service="registry.aliyuncs.com:cn-shanghai:1",scope="repository:test/jumoon-backend:push"'):
            client = build.return_value
            client.open.reset_mock()
            client.open.side_effect = grant.HTTPError("unused", 401, "", {"WWW-Authenticate": challenge}, BytesIO())
            with self.assertRaisesRegex(RuntimeError, "unexpected ACR"):
                grant.pull_token(ENV["UAT_BACKEND_REPO"], DIGEST, "test", "fake")
            client.open.assert_called_once()
            self.assertFalse(client.open.call_args.args[0].has_header("Authorization"))

    @patch("grant.build_opener")
    def test_scope_only_pull_and_head_match(self, build):
        from unittest.mock import MagicMock
        challenge = f'Bearer realm="{grant.REALM}",service="registry.aliyuncs.com:cn-shanghai:1",scope="repository:test/jumoon-backend:pull"'
        for methods in (["pull"], ["pull", "push"]):
            claims = {"exp": grant.time.time()+300, "access": [
                {"type": "repository", "name": "test/jumoon-backend", "actions": methods}]}
            token = "header." + grant.base64.urlsafe_b64encode(json.dumps(claims).encode()).decode() + ".signature"
            response = MagicMock()
            response.__enter__.return_value.headers = {"Docker-Content-Digest": DIGEST}
            client = build.return_value
            client.open.reset_mock()
            client.open.side_effect = [
                grant.HTTPError("unused", 401, "", {"WWW-Authenticate": challenge}, BytesIO()),
                BytesIO(json.dumps({"token":token}).encode()), response]
            if "push" in methods:
                with self.assertRaisesRegex(RuntimeError, "pull access"):
                    grant.pull_token(ENV["UAT_BACKEND_REPO"], DIGEST, "test", "fake")
                self.assertEqual(client.open.call_count, 2)
            else:
                self.assertEqual(grant.pull_token(ENV["UAT_BACKEND_REPO"], DIGEST, "test", "fake"), token)
                self.assertIn("scope=repository%3Atest%2Fjumoon-backend%3Apull", client.open.call_args_list[1].args[0].full_url)

    @patch("release.command")
    def test_seal_open_and_expire_without_persisting_credentials(self, command):
        import subprocess
        import ssl
        with TemporaryDirectory() as folder, patch("release.ROOT", Path(folder)):
            cert = Path(folder) / "pull.crt"
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                            "-keyout", str(Path(folder) / "pull.key"), "-out", str(cert),
                            "-subj", "/CN=UAT-test"], check=True, capture_output=True)
            target = ENV["UAT_BACKEND_REPO"] + "@" + DIGEST
            grant_text = grant.seal(ssl.PEM_cert_to_DER_cert(cert.read_text()), SHA, target, "short-lived-test")
            command.return_value = '{"status":"OK"}'
            release.pull(target, SHA, grant_text)
            self.assertNotIn("short-lived-test", str(command.call_args))
            self.assertIn("/var/run/docker.sock", command.call_args.args)
            for destination, commit in ((target+"other", SHA), (target, "d"*40)):
                with self.assertRaisesRegex(RuntimeError, "wrong or expired"):
                    release.pull(destination, commit, grant_text)
            with patch("release.time.time", return_value=grant.time.time() + 930):
                with self.assertRaisesRegex(RuntimeError, "wrong or expired"):
                    release.pull(target, SHA, grant_text)
            with self.assertRaisesRegex(RuntimeError, "could not open"):
                release.pull(target, SHA, "A" + grant_text[1:])
            command.assert_called_once()
            command.return_value = '{"status":"Downloading"}\n{"error":"test"}'
            with self.assertRaisesRegex(RuntimeError, "Docker rejected"):
                release.pull(target, SHA, grant_text)


class Upgrade(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch("release.print"))
        stack.enter_context(patch.dict(os.environ))
        for name in ("dc", "pull", "capacity", "command", "verify_image", "verify_config", "accept", "switch", "save",
                     "revision"):
            setattr(self, name, stack.enter_context(patch.object(release, name)))
        stack.enter_context(patch("release.shutil.disk_usage")).return_value.free = 4 * 1024**3
        self.releasable = stack.enter_context(patch("release.releasable_mib", return_value=0))
        self.revision.return_value = release.REVISION
        self.previous = {"sha": "c" * 40, "digest": "sha256:" + "d" * 64, "config": "0" * 64}
        self.candidate = {"sha": SHA, "digest": DIGEST}
        self.repo = ENV["UAT_BACKEND_REPO"]

    def deploy(self):
        release.deploy(self.candidate, {"current": self.previous}, self.repo)

    def approve_upgrade(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        marker = Path(folder.name) / "approved-0021"
        marker.write_text(SHA)
        override = patch.object(release, "UPGRADE_APPROVAL", marker)
        override.start()
        self.addCleanup(override.stop)
        self.previous["revision"] = release.LEGACY_REVISION
        return marker

    def test_upgrade_requires_approved_sha_before_stopping_worker(self):
        marker = self.approve_upgrade()
        marker.write_text("d" * 40)
        with self.assertRaisesRegex(RuntimeError, "explicit approval"):
            self.deploy()
        self.pull.assert_not_called()
        self.switch.assert_not_called()
        self.assertEqual(self.dc.call_count, 1)

    def test_upgrade_after_stop_preserves_previous_and_consumes_approval(self):
        marker = self.approve_upgrade()
        self.revision.side_effect = [release.LEGACY_REVISION, release.LEGACY_REVISION, release.REVISION]
        self.deploy()
        self.assertEqual(self.dc.call_args_list[-2:], [
            call("stop", "app"),
            call("--profile", "migration", "run", "--rm", "-T", "--no-deps", "--pull", "never",
                 "migrate", "alembic", "upgrade", release.REVISION, timeout=120)])
        self.assertFalse(marker.exists())
        self.assertEqual(self.save.call_args.args[0]["revision"], release.REVISION)
        self.assertEqual(self.save.call_args.args[1], self.previous)

    def test_upgrade_from_creator_schema_also_requires_matching_revision(self):
        marker = self.approve_upgrade()
        self.previous["revision"] = "0019_project_creators"
        self.revision.side_effect = ["0019_project_creators", "0019_project_creators", release.REVISION]
        self.deploy()
        self.assertFalse(marker.exists())
        self.assertEqual(self.save.call_args.args[0]["revision"], release.REVISION)

    def test_upgrade_from_payment_match_schema_also_requires_matching_revision(self):
        marker = self.approve_upgrade()
        self.previous["revision"] = "0020_payment_import_matches"
        self.revision.side_effect = ["0020_payment_import_matches", "0020_payment_import_matches", release.REVISION]
        self.deploy()
        self.assertFalse(marker.exists())
        self.assertEqual(self.save.call_args.args[0]["revision"], release.REVISION)

    def test_failed_upgrade_restores_only_compatible_image(self):
        marker = self.approve_upgrade()
        self.revision.return_value = release.LEGACY_REVISION
        with self.assertRaisesRegex(RuntimeError, "migration failed"):
            self.deploy()
        self.switch.assert_called_once_with(self.previous)
        self.assertTrue(marker.exists())
        self.save.assert_not_called()

    def test_failed_start_after_migration_never_exposes_deleted_data(self):
        self.approve_upgrade()
        self.revision.side_effect = [release.LEGACY_REVISION, release.LEGACY_REVISION,
                                     release.REVISION, release.REVISION]
        self.switch.side_effect = RuntimeError("start failed")
        with self.assertRaisesRegex(RuntimeError, "old image blocked"):
            self.deploy()
        self.switch.assert_called_once()
        self.save.assert_not_called()

    def test_retry_after_migration_requires_approval_and_skips_migration(self):
        marker = self.approve_upgrade()
        self.dc.return_value = ""
        self.deploy()
        self.assertEqual(self.dc.call_count, 1)
        self.switch.assert_called_once()
        self.assertFalse(marker.exists())

    def test_cross_revision_rollback_blocked_before_cutover(self):
        self.approve_upgrade()
        with self.assertRaisesRegex(RuntimeError, "cross-revision"):
            release.deploy(self.previous, {"current": self.candidate}, self.repo, rollback=True)
        self.switch.assert_not_called()
        self.assertEqual(self.dc.call_count, 1)

    def test_low_headroom_prevents_cutover(self):
        self.capacity.side_effect = [None, None, RuntimeError("low memory")]
        with self.assertRaisesRegex(RuntimeError, "low memory"):
            self.deploy()
        self.assertEqual(self.capacity.call_args, call(464))
        self.assertFalse(any(c.args[0] == "stop" for c in self.dc.call_args_list))
        self.switch.assert_not_called()
        self.save.assert_not_called()

    def test_running_worker_is_not_budgeted_twice(self):
        self.releasable.return_value = 189
        self.capacity.return_value = 424
        self.deploy()
        self.assertEqual(self.capacity.call_args_list, [call(128), call(128), call(275)])
        self.dc.assert_called_with("stop", "app")
        self.switch.assert_called_once()

    def test_failed_acceptance_restores_previous_and_marks_release_failed(self):
        self.switch.side_effect = [RuntimeError("bad login page"), None]
        with self.assertRaisesRegex(RuntimeError, "bad login"):
            self.deploy()
        self.assertEqual(self.switch.call_args_list[-1], call(self.previous))
        self.assertEqual(os.environ["APP_IMAGE"], self.repo + "@" + self.previous["digest"])
        self.save.assert_not_called()

    def test_shared_host_emergency_does_not_attempt_another_start(self):
        self.switch.side_effect = release.SharedHostAtRisk("ZImage")
        with self.assertRaises(release.SharedHostAtRisk):
            self.deploy()
        self.dc.assert_called_with("stop", "app", "db")
        self.switch.assert_called_once()
        self.save.assert_not_called()

    def test_schema_drift_blocks_switch(self):
        self.revision.return_value = "0019"
        with self.assertRaisesRegex(RuntimeError, "migrations blocked"):
            self.deploy()
        self.switch.assert_not_called()
        self.assertEqual(self.dc.call_count, 1)  # app status only

    def test_duplicate_request_rechecks_health_without_replacing_the_app(self):
        release.deploy(self.candidate, {"current": self.candidate}, self.repo)
        self.accept.assert_called_once()
        self.pull.assert_not_called()
        self.command.assert_not_called()
        self.switch.assert_not_called()
        self.save.assert_not_called()


if __name__ == "__main__":
    unittest.main()
