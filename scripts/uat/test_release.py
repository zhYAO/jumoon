"""Release guard tests. No Docker socket, cloud credentials or network access needed."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import invoke

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "ops" / "uat"))
import release

SHA = "a" * 40
DIGEST = "sha256:" + "b" * 64
ENV = {
    "GITHUB_REPOSITORY": "zhYAO/jumoon", "GITHUB_EVENT_NAME": "push", "GITHUB_REF": "refs/heads/uat",
    "RELEASE_ENABLED": "true", "GITHUB_SHA": SHA, "APP_DIGEST": DIGEST,
    "UAT_DOMAIN": "uat.zimage.store", "UAT_REGION": "cn-shanghai", "UAT_PLATFORM": "linux/amd64",
    "UAT_ROLE_ARN": "acs:ram::123:role/jumoon-uat-deploy",
    "UAT_OIDC_PROVIDER_ARN": "acs:ram::123:oidc-provider/github-actions-jumoon",
    "UAT_BACKEND_REPO": "crpi-test.cn-shanghai.personal.cr.aliyuncs.com/test/jumoon-backend",
    "UAT_INSTANCE_ID": "i-example", "UAT_COMMAND_ID": "c-example",
}


class Guards(unittest.TestCase):
    @patch("invoke.subprocess.check_output")
    def test_only_enabled_uat_head(self, tip):
        for key, value in (("GITHUB_REF", "refs/heads/release/setup-uat"), ("GITHUB_REF", "refs/heads/main"),
                           ("GITHUB_EVENT_NAME", "pull_request"), ("GITHUB_REPOSITORY", "fork/jumoon"),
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

    def test_issuer_and_host_contract(self):
        args = invoke.cli(invoke.invocation(ENV))
        for key, value in (("--InstanceId.1", "i-example"), ("--RegionId", "cn-shanghai")):
            self.assertEqual(args[args.index(key) + 1], value)
        params = json.loads(args[args.index("--Parameters") + 1])
        self.assertEqual(params, {"sha": SHA, "app_digest": DIGEST})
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


if __name__ == "__main__":
    unittest.main()
