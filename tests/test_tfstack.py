"""Tests for tfstack. Run with: PYTHONPATH=src python3 -m unittest discover -s tests -v"""

import contextlib
import io
import re
import tempfile
import unittest
from pathlib import Path

from tfstack import cli
from tfstack.render import render_generated, seed_files
from tfstack.spec import SpecError, new_spec, validate_spec

try:
    import hcl2
except ImportError:  # python-hcl2 is an optional test dependency
    hcl2 = None


def spec_with(services, env="dev"):
    return new_spec("demo-app", env, "eu-central-1", {name: dict(cfg or {}) for name, cfg in services.items()})


class SpecValidationTests(unittest.TestCase):
    def test_valid_spec_passes(self):
        validate_spec(spec_with({"vpc": {}, "lambda": {"in_vpc": True}, "apigw": {}, "s3": {}}))

    def test_unknown_service_is_rejected(self):
        with self.assertRaisesRegex(SpecError, "unknown service 'rds'"):
            validate_spec(spec_with({"rds": {}}))

    def test_apigw_needs_lambda(self):
        with self.assertRaisesRegex(SpecError, "needs lambda"):
            validate_spec(spec_with({"apigw": {}}))

    def test_lambda_in_vpc_needs_vpc(self):
        with self.assertRaisesRegex(SpecError, "needs vpc"):
            validate_spec(spec_with({"lambda": {"in_vpc": True}}))

    def test_bad_cidr_is_rejected(self):
        with self.assertRaisesRegex(SpecError, "cidr"):
            validate_spec(spec_with({"vpc": {"cidr": "10.0.0.1/16"}}))

    def test_unknown_option_is_rejected(self):
        with self.assertRaisesRegex(SpecError, "unknown option 'size'"):
            validate_spec(spec_with({"s3": {"size": 3}}))


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.files = render_generated(spec_with({"vpc": {}, "lambda": {"in_vpc": True}, "apigw": {}, "s3": {}}))

    def test_every_variable_reference_is_declared_and_assigned(self):
        text = "\n".join(self.files.values())
        used = set(re.findall(r"\bvar\.([a-z0-9_]+)", text))
        declared = set(re.findall(r'variable "([a-z0-9_]+)"', self.files["tfstack_variables.tf"]))
        assigned = set(re.findall(r"^([a-z0-9_]+) = ", self.files["tfstack.auto.tfvars"], re.M))
        self.assertEqual(used - declared, set())
        self.assertEqual(declared - assigned, set())

    def test_every_local_reference_is_defined(self):
        text = "\n".join(self.files.values())
        used = set(re.findall(r"\blocal\.([a-z_]+)", text))
        locals_block = re.search(r"^locals \{\n(.*?)^\}", self.files["tfstack_main.tf"], re.M | re.S).group(1)
        defined = set(re.findall(r"^\s+([a-z_]+)\s+=", locals_block, re.M))
        self.assertEqual(used - defined, set())

    def test_generated_files_are_valid_hcl(self):
        if hcl2 is None:
            self.skipTest("python-hcl2 is not installed")
        for name, content in self.files.items():
            if name.endswith(".tf"):
                hcl2.loads(content)

    def test_lambda_in_vpc_gets_its_own_security_group(self):
        main = self.files["tfstack_main.tf"]
        self.assertIn('resource "aws_security_group" "lambda"', main)
        self.assertIn("aws_security_group.lambda.id", main)
        self.assertNotIn("default_security_group_id", main)

    def test_prod_bucket_is_protected_from_destroy(self):
        prod = render_generated(spec_with({"s3": {}}, env="prod"))["tfstack_main.tf"]
        dev = render_generated(spec_with({"s3": {}}))["tfstack_main.tf"]
        self.assertIn("prevent_destroy = true", prod)
        self.assertNotIn("prevent_destroy", dev)

    def test_lambda_code_is_seeded_only_when_lambda_is_present(self):
        self.assertIn("src/lambda/app.py", seed_files(spec_with({"lambda": {}})))
        self.assertNotIn("src/lambda/app.py", seed_files(spec_with({"s3": {}})))


class CliTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "stack"

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["-C", str(self.dir), *argv])
        return code, out.getvalue(), err.getvalue()

    def test_init_writes_spec_generated_and_user_files(self):
        code, _, _ = self.run_cli("init", "--project", "demo-app", "--services", "vpc,lambda,apigw,s3", "--defaults")
        self.assertEqual(code, 0)
        for name in ["infra.yaml", "tfstack_main.tf", "tfstack.auto.tfvars", "custom.tf", "backend.tf", "src/lambda/app.py"]:
            self.assertTrue((self.dir / name).exists(), name)

    def test_add_pulls_in_required_service(self):
        self.assertEqual(self.run_cli("init", "--project", "demo-app", "--services", "s3", "--defaults")[0], 0)
        self.assertEqual(self.run_cli("add", "apigw", "--defaults")[0], 0)
        spec_text = (self.dir / "infra.yaml").read_text(encoding="utf-8")
        self.assertIn("lambda:", spec_text)
        self.assertIn("apigw:", spec_text)

    def test_remove_refuses_when_something_depends_on_it(self):
        self.assertEqual(self.run_cli("init", "--project", "demo-app", "--services", "apigw", "--defaults")[0], 0)
        code, _, err = self.run_cli("remove", "lambda")
        self.assertEqual(code, 1)
        self.assertIn("apigw", err)

    def test_generate_never_touches_user_files(self):
        self.assertEqual(self.run_cli("init", "--project", "demo-app", "--services", "lambda", "--defaults")[0], 0)
        custom_text = 'resource "aws_sqs_queue" "mine" {}\n'
        code_text = "# my handler\n"
        (self.dir / "custom.tf").write_text(custom_text, encoding="utf-8")
        (self.dir / "src/lambda/app.py").write_text(code_text, encoding="utf-8")
        self.assertEqual(self.run_cli("generate")[0], 0)
        self.assertEqual((self.dir / "custom.tf").read_text(encoding="utf-8"), custom_text)
        self.assertEqual((self.dir / "src/lambda/app.py").read_text(encoding="utf-8"), code_text)


if __name__ == "__main__":
    unittest.main()
