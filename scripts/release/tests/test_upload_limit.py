import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "configure-upload-limit.sh"


class UploadLimitTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="hs-upload-limit-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.log = self.root / "commands.log"
        commands = {
            "id": "printf '0\\n'",
            "nginx": 'printf "nginx %s\\n" "$*" >> "$TEST_LOG"\nif [ "${TEST_NGINX_FAIL:-0}" = 1 ]; then exit 1; fi',
            "systemctl": 'printf "systemctl %s\\n" "$*" >> "$TEST_LOG"',
        }
        for name, body in commands.items():
            path = self.bin / name
            path.write_text("#!/bin/bash\n" + body + "\n")
            path.chmod(0o755)

    def fixture(self, role="frontend"):
        state = self.root / role
        state.mkdir()
        stamp = state / "backup-verified.txt"
        stamp.write_text(f"state=verified\nkind={role}\n")
        (state / "SHA256SUMS").write_text(
            hashlib.sha256(stamp.read_bytes()).hexdigest() + "  backup-verified.txt\n"
        )
        conf = self.root / f"{role}.conf"
        location = "/api/" if role == "frontend" else "/"
        conf.write_text(
            "server {\n    root /old/dist;\n"
            f"    location {location} {{\n        proxy_pass http://localhost:8310;\n"
            "        client_max_body_size 12m;\n    }\n}\n"
        )
        return state, conf

    def run_script(self, state, conf, role="frontend", *args, **variables):
        env = {
            **os.environ,
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            "HS_NGINX_CONF": str(conf),
            "TEST_LOG": str(self.log),
            **variables,
        }
        return subprocess.run(
            ["bash", str(SCRIPT), "--role", role, "--state", str(state), *args],
            capture_output=True,
            text=True,
            env=env,
        )

    def test_dry_run_both_roles(self):
        for role in ("frontend", "backend"):
            state, conf = self.fixture(role)
            before = conf.read_bytes()
            result = self.run_script(state, conf, role)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("old=12m\nnew=101m", result.stdout)
            self.assertEqual(conf.read_bytes(), before)
            self.assertFalse(self.log.exists())

    def test_apply_restore_preserves_other_changes(self):
        state, conf = self.fixture()
        before = conf.read_text()
        result = self.run_script(state, conf, "frontend", "--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(conf.read_text(), before.replace("12m;", "101m;"))
        conf.write_text(conf.read_text().replace("/old/dist", "/new/dist"))
        result = self.run_script(state, conf, "frontend", "--restore")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(conf.read_text(), before.replace("/old/dist", "/new/dist"))
        self.assertEqual(self.log.read_text().count("systemctl reload nginx"), 2)

    def test_rejects_limit_drift_on_restore(self):
        state, conf = self.fixture()
        self.assertEqual(self.run_script(state, conf, "frontend", "--apply").returncode, 0)
        conf.write_text(conf.read_text().replace("101m;", "120m;"))
        result = self.run_script(state, conf, "frontend", "--restore")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("120m;", conf.read_text())

    def test_invalid_config_restores_snapshot(self):
        state, conf = self.fixture()
        before = conf.read_bytes()
        result = self.run_script(state, conf, "frontend", "--apply", TEST_NGINX_FAIL="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(conf.read_bytes(), before)

    def test_ambiguous_limit_refused(self):
        state, conf = self.fixture()
        conf.write_text(conf.read_text().replace("12m;", "12m;\n client_max_body_size 12m;"))
        result = self.run_script(state, conf, "frontend", "--apply")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(self.log.exists())

    def test_internal_auth_inherited_limit_and_rollback(self):
        state, conf = self.fixture()
        conf.write_text(conf.read_text().replace(
            '    root /old/dist;',
            '    root /old/dist;\n    location = /_study_auth {\n        internal;\n        proxy_pass http://localhost:8443;\n        proxy_pass_request_body off;\n    }',
        ))
        before = conf.read_text()
        result = self.run_script(state, conf, "frontend-auth", "--apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("old=inherit\nnew=101m", result.stdout)
        self.assertIn("location = /_study_auth {\n        client_max_body_size 101m;", conf.read_text())
        self.assertIn("client_max_body_size 12m;", conf.read_text())
        result = self.run_script(state, conf, "frontend-auth", "--restore")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(conf.read_text(), before)


if __name__ == "__main__":
    unittest.main()
