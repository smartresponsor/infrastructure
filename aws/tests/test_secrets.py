import contextlib
import io
import json
import os
import pickle
import subprocess
import unittest
from unittest.mock import patch

from aws.transport.cli import AwsCli, AwsDiagnosticError
from aws.transport.secrets import AwsSecretReader

ACCOUNT = "123456789012"
ROLE = "ExampleReader"
REGION = "us-east-2"
REF = "example/service"
ARN = f"arn:aws:secretsmanager:{REGION}:{ACCOUNT}:secret:{REF}-abcdef"
VERSION = "00000000-0000-4000-8000-000000000001"
# Deliberate test-only marker, not a credential.
VALUE = "fixture-only-\u2603"


def plain(stdout="", code=0, stderr=""):
    return subprocess.CompletedProcess([], code, stdout, stderr)


def data(obj, code=0, stderr=""):
    return plain(json.dumps(obj), code, stderr)


def identity(account=ACCOUNT, role=ROLE):
    return data({"Account": account, "Arn": f"arn:aws:sts::{account}:assumed-role/{role}/session"})


def secret(stage="AWSCURRENT", **overrides):
    expected = {"ARN": ARN, "Name": REF, "VersionId": VERSION,
                "VersionStages": [stage], "SecretString": VALUE}
    expected.update(overrides)
    return data(expected)


class AwsSecretReaderTests(unittest.TestCase):
    def setUp(self):
        self.reader = AwsSecretReader("example-profile", REGION, ACCOUNT, ROLE)

    @patch("aws.transport.cli.shutil.which", return_value="/test/aws")
    @patch("aws.transport.cli.subprocess.run")
    def test_local_text_read_and_redaction(self, run, which):
        with patch.dict(os.environ, {
            "UNRELATED_CONSUMER_TOKEN": VALUE,
            "AWS_ENDPOINT_URL": "https://invalid.example",
            "AWS_ENDPOINT_URL_SECRETS_MANAGER": "https://invalid.example",
            "AWS_CLI_HISTORY_FILE": "fixture-history",
            "AWS_DATA_PATH": "fixture-data",
            "AWS_CONFIG_FILE": "example-local-profile-file",
        }, clear=True):
            run.side_effect = [plain("disabled\n"), identity(), secret()]
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                result = self.reader.read_text(REF)
            self.assertEqual(out.getvalue(), "")
            self.assertEqual(err.getvalue(), "")
        self.assertEqual(result.value, VALUE)
        self.assertEqual(result.version_id, VERSION)
        self.assertEqual(result.stage, "AWSCURRENT")
        self.assertNotIn(VALUE, repr(result))
        self.assertNotIn(VALUE, str(result))
        with self.assertRaisesRegex(TypeError, "must not be serialized"):
            pickle.dumps(result)
        self.assertEqual([call.args[0][1:3] for call in run.call_args_list],
                         [["configure", "get"], ["sts", "get-caller-identity"],
                          ["secretsmanager", "get-secret-value"]])
        self.assertIn("cli_history", run.call_args_list[0].args[0])
        self.assertIn("--version-stage", run.call_args_list[2].args[0])
        self.assertIn("AWSCURRENT", run.call_args_list[2].args[0])
        for call in run.call_args_list:
            args = call.args[0]
            env = call.kwargs["env"]
            self.assertIn("--profile", args)
            self.assertIn("example-profile", args)
            self.assertIn("--no-cli-auto-prompt", args)
            self.assertNotIn("--debug", args)
            self.assertNotIn(VALUE, json.dumps(args))
            self.assertNotIn(VALUE, json.dumps(env))
            self.assertNotIn("UNRELATED_CONSUMER_TOKEN", env)
            self.assertNotIn("AWS_ENDPOINT_URL", env)
            self.assertNotIn("AWS_ENDPOINT_URL_SECRETS_MANAGER", env)
            self.assertNotIn("AWS_CLI_HISTORY_FILE", env)
            self.assertNotIn("AWS_DATA_PATH", env)
            self.assertEqual(env["AWS_CONFIG_FILE"], "example-local-profile-file")
            self.assertEqual(env["AWS_IGNORE_CONFIGURED_ENDPOINT_URLS"], "true")
            self.assertFalse(call.kwargs["shell"])
            self.assertEqual(call.kwargs["stdin"], subprocess.DEVNULL)
            self.assertTrue(call.kwargs["capture_output"])
        self.assertEqual(which.call_args.args[0], "aws.exe" if os.name == "nt" else "aws")

    @patch("aws.transport.cli.shutil.which", return_value="C:\\Program Files\\Amazon\\AWSCLIV2\\aws.exe")
    @patch("aws.transport.cli.subprocess.run")
    def test_windows_executable_and_case_insensitive_environment(self, run, which):
        run.side_effect = [plain("disabled\r\n"), identity(), secret()]
        windows_env = {"Path": "C:\\Program Files\\Amazon\\AWSCLIV2",
                       "SystemRoot": "C:\\Windows", "USERPROFILE": "C:\\Users\\Example",
                       "AWS_CONFIG_FILE": "C:\\Users\\Example\\.aws\\config",
                       "UNRELATED_TOKEN": VALUE}
        with patch("aws.transport.cli.os.name", "nt"), patch.dict(os.environ, windows_env, clear=True):
            self.assertEqual(self.reader.read_text(REF).value, VALUE)
        self.assertEqual(which.call_args.args[0], "aws.exe")
        for call in run.call_args_list:
            self.assertEqual(call.args[0][0], "C:\\Program Files\\Amazon\\AWSCLIV2\\aws.exe")
            actual = {k.upper(): v for k, v in call.kwargs["env"].items()}
            self.assertEqual(actual["SYSTEMROOT"], windows_env["SystemRoot"])
            self.assertEqual(actual["USERPROFILE"], windows_env["USERPROFILE"])
            self.assertEqual(actual["AWS_CONFIG_FILE"], windows_env["AWS_CONFIG_FILE"])
            self.assertNotIn("UNRELATED_TOKEN", actual)

    @patch("aws.transport.cli.shutil.which", return_value="/test/aws")
    @patch("aws.transport.cli.subprocess.run")
    def test_previous_is_explicit_and_each_read_rechecks_identity(self, run, _which):
        run.side_effect = [plain("disabled"), identity(), secret("AWSPREVIOUS"),
                           plain("disabled"), identity(), secret("AWSCURRENT")]
        self.assertEqual(self.reader.read_text(ARN, "AWSPREVIOUS").stage, "AWSPREVIOUS")
        self.assertEqual(self.reader.read_text(REF).stage, "AWSCURRENT")
        self.assertEqual(run.call_count, 6)
        self.assertIn("AWSPREVIOUS", run.call_args_list[2].args[0])
        self.assertIn(ARN, run.call_args_list[2].args[0])

    @patch("aws.transport.cli.shutil.which", return_value="/test/aws")
    @patch("aws.transport.cli.subprocess.run")
    def test_history_must_be_explicitly_disabled(self, run, _which):
        for response in [plain("enabled"), plain("", 1), plain("unknown"),
                         plain(VALUE, 254, VALUE)]:
            run.reset_mock()
            run.return_value = response
            with self.assertRaisesRegex(AwsDiagnosticError, "^CLI_HISTORY_NOT_DISABLED$") as cm:
                self.reader.read_text(REF)
            self.assertNotIn(VALUE, str(cm.exception))
            self.assertEqual(run.call_count, 1)

    @patch("aws.transport.cli.shutil.which", return_value="/test/aws")
    @patch("aws.transport.cli.subprocess.run")
    def test_wrong_caller_never_reads_value(self, run, _which):
        for bad in [identity("999999999999"), identity(role="OtherRole"),
                    data({"Account": ACCOUNT, "Arn": f"arn:aws:iam::{ACCOUNT}:user/Example"})]:
            run.reset_mock()
            run.side_effect = [plain("disabled"), bad]
            with self.assertRaisesRegex(AwsDiagnosticError, "^IDENTITY_MISMATCH$"):
                self.reader.read_text(REF)
            self.assertEqual(run.call_count, 2)

    @patch("aws.transport.cli.subprocess.run")
    def test_bad_references_and_stage_never_start_cli(self, run):
        for ref, stage, code in [
            ("--debug", "AWSCURRENT", "INVALID_SECRET_REFERENCE"),
            ("file:///tmp/config", "AWSCURRENT", "INVALID_SECRET_REFERENCE"),
            ("bad; injected", "AWSCURRENT", "INVALID_SECRET_REFERENCE"),
            (None, "AWSCURRENT", "INVALID_SECRET_REFERENCE"),
            (REF, "AWSPENDING", "INVALID_SECRET_STAGE"),
            (REF, None, "INVALID_SECRET_STAGE"),
            (ARN.replace(ACCOUNT, "999999999999"), "AWSCURRENT", "SECRET_IDENTITY_MISMATCH"),
            (ARN.replace(REGION, "us-west-2"), "AWSCURRENT", "SECRET_IDENTITY_MISMATCH"),
            ("arn:aws:sts:us-east-2:123456789012:assumed-role/example/session",
             "AWSCURRENT", "INVALID_SECRET_REFERENCE"),
        ]:
            with self.subTest(ref=ref, stage=stage):
                with self.assertRaisesRegex(AwsDiagnosticError, "^" + code + "$"):
                    self.reader.read_text(ref, stage)
        run.assert_not_called()

    @patch("aws.transport.cli.shutil.which", return_value="/test/aws")
    @patch("aws.transport.cli.subprocess.run")
    def test_bad_response_identity_reference_stage_or_value(self, run, _which):
        cases = [
            (secret(ARN=ARN.replace(ACCOUNT, "999999999999")), "SECRET_IDENTITY_MISMATCH"),
            (secret(ARN=ARN.replace(REGION, "us-west-2")), "SECRET_IDENTITY_MISMATCH"),
            (secret(ARN="invalid"), "INVALID_SECRET_ARN"),
            (secret(Name="example/another"), "SECRET_REFERENCE_MISMATCH"),
            (secret(VersionStages=["AWSPREVIOUS"]), "INVALID_SECRET_VERSION"),
            (secret(VersionStages="AWSCURRENT"), "INVALID_SECRET_VERSION"),
            (secret(VersionStages=["AWSCURRENT", "AWSPREVIOUS"]), "INVALID_SECRET_VERSION"),
            (secret(VersionStages=["AWSCURRENT", "AWSCURRENT"]), "INVALID_SECRET_VERSION"),
            (secret(VersionId="short"), "INVALID_SECRET_VERSION"),
            (secret(SecretBinary="test-binary"), "SECRET_BINARY_UNSUPPORTED"),
            (secret(SecretString=None), "SECRET_TEXT_UNAVAILABLE"),
            (secret(SecretString=""), "SECRET_TEXT_UNAVAILABLE"),
            (secret(SecretString=VALUE * 8000), "INVALID_SECRET_TEXT"),
            (secret(SecretString="\ud800"), "INVALID_SECRET_TEXT"),
        ]
        for response, code in cases:
            run.reset_mock()
            run.side_effect = [plain("disabled"), identity(), response]
            with self.assertRaisesRegex(AwsDiagnosticError, "^" + code + "$") as cm:
                self.reader.read_text(REF)
            self.assertNotIn(VALUE, str(cm.exception))
            self.assertEqual(run.call_count, 3)

    @patch("aws.transport.cli.shutil.which", return_value="/test/aws")
    @patch("aws.transport.cli.subprocess.run")
    def test_full_arn_mismatch_denied(self, run, _which):
        run.side_effect = [plain("disabled"), identity(), secret(ARN=ARN.replace("abcdef", "123abc"))]
        with self.assertRaisesRegex(AwsDiagnosticError, "^SECRET_REFERENCE_MISMATCH$"):
            self.reader.read_text(ARN)

    @patch("aws.transport.cli.shutil.which", return_value="/test/aws")
    @patch("aws.transport.cli.subprocess.run")
    def test_raw_cli_stderr_and_malformed_json_never_returned(self, run, _which):
        for result, code in [(plain(VALUE, 254, "AccessDeniedException " + VALUE), "ACCESS_DENIED"),
                             (plain(VALUE), "INVALID_AWS_RESPONSE"),
                             (subprocess.TimeoutExpired([], 30, VALUE, VALUE), "AWS_CLI_TIMEOUT")]:
            run.side_effect = [plain("disabled"), identity(), result]
            with self.assertRaisesRegex(AwsDiagnosticError, "^" + code + "$") as cm:
                self.reader.read_text(REF)
            self.assertNotIn(VALUE, str(cm.exception))
            self.assertIsNone(cm.exception.__context__)
            self.assertIsNone(cm.exception.__cause__)

    @patch("aws.transport.cli.subprocess.run")
    def test_metadata_cli_never_exposes_secret_operation(self, run):
        with self.assertRaisesRegex(AwsDiagnosticError, "^OPERATION_NOT_ALLOWED$"):
            AwsCli("example-profile", REGION)._read("secret_text", REF)
        run.assert_not_called()
