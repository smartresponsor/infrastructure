import json
import subprocess
import unittest
from unittest.mock import Mock, patch

from aws.identity.status import qualify
from aws.transport.cli import AwsCli, AwsDiagnosticError

ACCOUNT = "123456789012"
ROLE = "ExampleWorkloadReader"


def response(data, code=0, stderr=""):
    return subprocess.CompletedProcess([], code, json.dumps(data), stderr)


class AwsStatusTests(unittest.TestCase):
    def setUp(self):
        self.cli = AwsCli("example-profile", "us-east-2")

    @patch("aws.transport.cli.shutil.which", return_value="/test/aws")
    @patch("aws.transport.cli.subprocess.run")
    def test_identity_and_metadata_use_only_read_operations(self, run, which):
        run.side_effect = [
            response({"Account": ACCOUNT, "Arn": f"arn:aws:sts::{ACCOUNT}:assumed-role/{ROLE}/session"}),
            response({"VersionIdsToStages": {"a": ["AWSCURRENT"], "b": ["AWSPREVIOUS"]},
                      "RotationEnabled": True, "Unexpected": "must-not-be-displayed"}),
        ]
        report, code = qualify(self.cli, ACCOUNT, ROLE, ["example/reference"])
        self.assertEqual(code, 0)
        self.assertTrue(report["identity_verified"])
        self.assertFalse(report["secret_values_read"])
        self.assertEqual(report["metadata"][0]["previous_versions"], 1)
        self.assertNotIn("must-not-be-displayed", json.dumps(report))
        self.assertNotIn("example/reference", json.dumps(report))
        commands = [call.args[0] for call in run.call_args_list]
        self.assertEqual([command[1:3] for command in commands],
                         [["sts", "get-caller-identity"], ["secretsmanager", "describe-secret"]])
        for call in run.call_args_list:
            self.assertFalse(call.kwargs["shell"])
            self.assertEqual(call.kwargs["env"]["AWS_PAGER"], "")

    def test_wrong_account_role_and_principal_stop_before_metadata(self):
        for actual in [
            {"Account": "999999999999", "Arn": f"arn:aws:sts::{ACCOUNT}:assumed-role/{ROLE}/s"},
            {"Account": ACCOUNT, "Arn": f"arn:aws:sts::{ACCOUNT}:assumed-role/OtherRole/s"},
            {"Account": ACCOUNT, "Arn": f"arn:aws:iam::{ACCOUNT}:user/Example"},
        ]:
            cli = Mock()
            cli.caller_identity.return_value = actual
            report, code = qualify(cli, ACCOUNT, ROLE, ["example/reference"])
            self.assertEqual(code, 1)
            self.assertEqual(report["status"], "IDENTITY_MISMATCH")
            cli.describe_secret_metadata.assert_not_called()

    @patch("aws.transport.cli.shutil.which", return_value="/test/aws")
    @patch("aws.transport.cli.subprocess.run")
    def test_untrusted_certificate_error_sanitized(self, run, which):
        run.return_value = response({}, 255, "AccessDeniedException: Untrusted signing certificate; internal-detail")
        report, code = qualify(self.cli, ACCOUNT, ROLE, [])
        self.assertEqual(code, 1)
        self.assertEqual(report, {"ok": False, "status": "UNTRUSTED_SIGNING_CERTIFICATE"})

    @patch("aws.transport.cli.shutil.which", return_value=None)
    def test_missing_cli(self, which):
        with self.assertRaisesRegex(AwsDiagnosticError, "AWS_CLI_NOT_FOUND"):
            self.cli.caller_identity()

    @patch("aws.transport.cli.subprocess.run")
    def test_invalid_reference_or_operation_never_runs(self, run):
        for op, ref in [("metadata", "--bad; injected"), ("metadata", "--debug"), ("metadata", "file:///tmp/example"),
                        ("metadata", "fileb:///tmp/example"), ("metadata", "https://invalid.example"),
                        ("write", None), ("identity", "ref")]:
            with self.assertRaises(AwsDiagnosticError):
                self.cli._read(op, ref)
        run.assert_not_called()

    @patch("aws.transport.cli.shutil.which", return_value="/test/aws")
    @patch("aws.transport.cli.subprocess.run", side_effect=subprocess.TimeoutExpired([], 30))
    def test_timeout(self, run, which):
        with self.assertRaisesRegex(AwsDiagnosticError, "AWS_CLI_TIMEOUT"):
            self.cli.caller_identity()

    def test_metadata_failure_and_deleted_or_missing_stage(self):
        for metadata in [
            {"VersionIdsToStages": {}},
            {"VersionIdsToStages": {"a": ["AWSCURRENT"]}, "DeletedDate": "2027-01-01"},
            {"VersionIdsToStages": {"a": ["AWSCURRENT"], "b": ["AWSCURRENT"]}},
            {"VersionIdsToStages": {"a": "AWSCURRENT"}},
            {"VersionIdsToStages": {"a": ["AWSCURRENT", "AWSPREVIOUS"]}},
            {"VersionIdsToStages": {"a": ["AWSCURRENT", "AWSCURRENT"]}},
        ]:
            cli = Mock()
            cli.caller_identity.return_value = {
                "Account": ACCOUNT, "Arn": f"arn:aws:sts::{ACCOUNT}:assumed-role/{ROLE}/s"
            }
            cli.describe_secret_metadata.return_value = metadata
            report, code = qualify(cli, ACCOUNT, ROLE, ["example/reference"])
            self.assertEqual(code, 1)
            self.assertFalse(report["metadata"][0]["ok"])

    @patch("aws.transport.cli.shutil.which", return_value="/test/aws")
    @patch("aws.transport.cli.subprocess.run")
    def test_malformed_aws_output_does_not_leak(self, run, which):
        run.return_value = subprocess.CompletedProcess([], 0, "unexpected internal detail", "")
        report, code = qualify(self.cli, ACCOUNT, ROLE, [])
        self.assertEqual(code, 1)
        self.assertEqual(report, {"ok": False, "status": "INVALID_AWS_RESPONSE"})

    @patch("aws.transport.cli.shutil.which", return_value="/test/aws")
    @patch("aws.transport.cli.subprocess.run")
    def test_metadata_access_denied_distinct_from_sts(self, run, which):
        run.side_effect = [
            response({"Account": ACCOUNT, "Arn": f"arn:aws:sts::{ACCOUNT}:assumed-role/{ROLE}/session"}),
            response({}, 254, "AccessDeniedException: internal details"),
        ]
        report, code = qualify(self.cli, ACCOUNT, ROLE, ["example/reference"])
        self.assertEqual(code, 1)
        self.assertTrue(report["identity_verified"])
        self.assertEqual(report["metadata"], [{"target": 1, "ok": False, "status": "ACCESS_DENIED"}])

    def test_metadata_arn_account_and_region_mismatch_do_not_query_metadata(self):
        cli = Mock()
        cli.region = "us-east-2"
        cli.caller_identity.return_value = {
            "Account": ACCOUNT, "Arn": f"arn:aws:sts::{ACCOUNT}:assumed-role/{ROLE}/s"
        }
        refs = [
            "arn:aws:secretsmanager:us-east-2:999999999999:secret:example-abcdef",
            f"arn:aws:secretsmanager:us-west-2:{ACCOUNT}:secret:example-abcdef",
        ]
        report, code = qualify(cli, ACCOUNT, ROLE, refs)
        self.assertEqual(code, 1)
        self.assertEqual([row["status"] for row in report["metadata"]],
                         ["SECRET_IDENTITY_MISMATCH", "SECRET_IDENTITY_MISMATCH"])
        cli.describe_secret_metadata.assert_not_called()

    def test_invalid_expected_identity(self):
        cli = Mock()
        report, code = qualify(cli, "bad", ROLE, [])
        self.assertEqual(code, 2)
        cli.caller_identity.assert_not_called()

    def test_invalid_cli_options(self):
        for args in [("--other", "us-east-2", 30), ("example", "invalid", 30), ("example", "us-east-2", 0)]:
            # Leading dash must not be interpreted as a CLI option.
            with self.assertRaises(AwsDiagnosticError):
                AwsCli(*args)


if __name__ == "__main__":
    unittest.main()
