"""Acceptance tests for the public CLI and executable Markdown contract."""

import json
import os
from pathlib import Path
import platform
import shlex
import subprocess
import sys
import tempfile
import time
import unittest

from setup_doc_doctor import parse_markdown


REPO = Path(__file__).resolve().parents[1]


class MarkdownTests(unittest.TestCase):
    def test_only_explicit_doctor_blocks_are_selected(self):
        document = """# Setup

```bash
touch should-not-run
```

```bash doctor id=install os=linux,macos timeout=2.5
echo installed
```
"""
        steps = parse_markdown(document, source="docs/setup.md")
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0].id, "install")
        self.assertEqual(steps[0].command.strip(), "echo installed")
        self.assertEqual(set(steps[0].platforms), {"linux", "macos"})
        self.assertEqual(steps[0].timeout, 2.5)

    def test_source_line_is_the_first_command_line(self):
        steps = parse_markdown("# Setup\n\n```bash doctor id=one\necho hi\n```\n")
        self.assertEqual(steps[0].line, 4)

    def test_tilde_fences_and_sh(self):
        steps = parse_markdown("~~~sh doctor id=one\necho hi\n~~~\n")
        self.assertEqual(steps[0].id, "one")

    def test_rejects_ambiguous_or_invalid_annotations(self):
        invalid = [
            "```bash doctor\necho hi\n```\n",
            "```bash doctor id=a mystery=true\necho hi\n```\n",
            "```bash doctor id=a os=windows\necho hi\n```\n",
            "```bash doctor id=a timeout=0\necho hi\n```\n",
            "```bash doctor id=a timeout=nan\necho hi\n```\n",
            "```bash doctor id=a timeout=inf\necho hi\n```\n",
            "```bash doctor id=a\necho hi\n",
            "```bash doctor id=a\n```\n",
            "```bash doctor id=a\necho hi\n```\n```bash doctor id=a\necho two\n```\n",
            "# No tagged setup steps\n",
        ]
        for document in invalid:
            with self.subTest(document=document):
                with self.assertRaises(ValueError):
                    parse_markdown(document)


class CLITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="doctor-test-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.workspace = self.root / "project"
        self.workspace.mkdir()
        self.output = self.root / "report"

    def run_doctor(self, markdown, *arguments, document="README.md", extra_env=None):
        (self.workspace / "README.md").write_text(markdown, encoding="utf-8")
        env = dict(os.environ)
        env["PYTHONPATH"] = str(REPO)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [sys.executable, "-m", "setup_doc_doctor", "check", document,
             "--workspace", str(self.workspace), "--output", str(self.output),
             *arguments],
            cwd=REPO, env=env, text=True, capture_output=True, timeout=20,
        )

    def report(self):
        return json.loads((self.output / "report.json").read_text(encoding="utf-8"))

    def artifacts(self):
        return "\n".join(
            path.read_text(encoding="utf-8", errors="replace")
            for path in sorted(self.output.rglob("*")) if path.is_file()
        )

    def test_plan_does_not_execute_commands(self):
        marker = self.root / "executed"
        result = self.run_doctor(
            f"```bash doctor id=one\ntouch {shlex.quote(str(marker))}\n```\n"
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertFalse(marker.exists())
        self.assertIn("one", result.stdout + self.artifacts())
        self.assertEqual(self.report()["status"], "planned")

    def test_persistent_shell_and_fresh_workspace(self):
        original = self.workspace / "state.txt"
        original.write_text("original", encoding="utf-8")
        document = """# Onboarding

```bash doctor id=prepare
printf 'changed' > state.txt
mkdir project
cd project
export DOCTOR_TEST_STATE=retained
```

```bash doctor id=verify
test "$DOCTOR_TEST_STATE" = retained
test "$(cat ../state.txt)" = changed
test "$HOME" != "$PWD"
test -d "$HOME"
printf 'STATE_AND_DIRECTORY_PERSISTED\\n'
printf 'DOCTOR_HOME=%s\\n' "$HOME"
```
"""
        document = document.replace('test -d "$HOME"',
                                    'test -d "$HOME"\ntest "$HOME" != ' + shlex.quote(os.environ.get("HOME", "")))
        result = self.run_doctor(document, "--execute")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(original.read_text(encoding="utf-8"), "original")
        self.assertFalse((self.workspace / "project").exists())
        self.assertIn("STATE_AND_DIRECTORY_PERSISTED", self.artifacts())
        self.assertEqual(self.report()["status"], "passed")
        self.assertEqual([step["status"] for step in self.report()["steps"]], ["passed", "passed"])
        self.assertTrue((self.output / "report.md").is_file())

    def test_first_failure_retains_logs_and_skips_later_commands(self):
        marker = self.root / "should-not-exist"
        result = self.run_doctor(
            "# Setup\n\n```bash doctor id=broken\n"
            "echo FIRST_FAILURE_STDOUT\necho FIRST_FAILURE_STDERR >&2\nexit 7\n```\n\n"
            f"```bash doctor id=after\ntouch {shlex.quote(str(marker))}\n```\n",
            "--execute",
        )
        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        self.assertFalse(marker.exists())
        artifacts = self.artifacts()
        self.assertIn("FIRST_FAILURE_STDOUT", artifacts)
        self.assertIn("FIRST_FAILURE_STDERR", artifacts)
        report = self.report()
        self.assertEqual(report["first_failure"], "broken")
        self.assertEqual(report["steps"][0]["exit_code"], 7)
        self.assertEqual(report["steps"][0]["line"], 4)
        self.assertEqual(report["steps"][1]["status"], "not_run")

    def test_pipeline_failure_stops_the_block(self):
        marker = self.root / "should-not-exist"
        result = self.run_doctor(
            "```bash doctor id=pipe\nfalse | cat\n"
            f"touch {shlex.quote(str(marker))}\n```\n", "--execute",
        )
        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        self.assertFalse(marker.exists())

    def test_all_annotations_are_validated_before_any_execution(self):
        marker = self.root / "should-not-exist"
        result = self.run_doctor(
            f"```bash doctor id=one\ntouch {shlex.quote(str(marker))}\n```\n"
            "```bash doctor id=one\necho duplicate\n```\n", "--execute",
        )
        self.assertEqual(result.returncode, 2, result.stderr + result.stdout)
        self.assertFalse(marker.exists())

    def test_nonmatching_platform_is_skipped(self):
        excluded = "linux" if platform.system() == "Darwin" else "macos"
        result = self.run_doctor(
            f"```bash doctor id=foreign os={excluded}\nexit 91\n```\n"
            "```bash doctor id=local\necho LOCAL_STEP_RAN\n```\n", "--execute",
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("LOCAL_STEP_RAN", self.artifacts())
        self.assertEqual(self.report()["steps"][0]["status"], "skipped")

    def test_timeout_terminates_descendant_processes(self):
        marker = self.root / "escaped-child"
        child = f"import time; time.sleep(1); open({str(marker)!r}, 'w').write('escaped')"
        parent = (
            "import subprocess, sys, time; "
            f"subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(10)"
        )
        command = f"{shlex.quote(sys.executable)} -c {shlex.quote(parent)}"
        result = self.run_doctor(
            f"```bash doctor id=slow timeout=0.2\n{command}\n```\n", "--execute",
        )
        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        time.sleep(1.2)
        self.assertFalse(marker.exists(), "A timed-out command left a child running")
        self.assertEqual(self.report()["first_failure"], "slow")
        self.assertEqual(self.report()["steps"][0]["status"], "timeout")

    def test_timeout_stays_failed_if_step_finishes_during_shutdown_grace(self):
        result = self.run_doctor(
            "```bash doctor id=late timeout=0.1\n"
            "trap '' TERM\nsleep 0.15\necho COMPLETED_TOO_LATE\n```\n", "--execute",
        )
        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        self.assertEqual(self.report()["status"], "failed")
        self.assertEqual(self.report()["first_failure"], "late")
        self.assertEqual(self.report()["steps"][0]["status"], "timeout")

    def test_timeout_still_applies_after_command_closes_stdout(self):
        started = time.monotonic()
        result = self.run_doctor(
            "```bash doctor id=closed-output timeout=0.1\n"
            "exec >/dev/null 2>&1\nsleep 3\n```\n", "--execute",
        )
        elapsed = time.monotonic() - started
        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        self.assertLess(elapsed, 1.5, "Closed stdout must not bypass the step deadline")
        self.assertEqual(self.report()["steps"][0]["status"], "timeout")

    def test_last_step_exit_trap_cannot_bypass_its_deadline(self):
        started = time.monotonic()
        result = self.run_doctor(
            "```bash doctor id=exit-trap timeout=0.1\n"
            "trap 'sleep 3' EXIT\necho DONE\n```\n", "--execute",
        )
        elapsed = time.monotonic() - started
        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        self.assertLess(elapsed, 1.5, "Last-step EXIT hooks must remain bounded")
        self.assertEqual(self.report()["first_failure"], "exit-trap")
        self.assertEqual(self.report()["steps"][0]["status"], "timeout")

    def test_host_credentials_are_not_forwarded_to_commands(self):
        result = self.run_doctor(
            "```bash doctor id=credentials\n"
            'test -z "${DOCTOR_TEST_SECRET+x}"\necho ENVIRONMENT_IS_CLEAN\n```\n',
            "--execute", extra_env={"DOCTOR_TEST_SECRET": "host-only-test-value"},
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("ENVIRONMENT_IS_CLEAN", self.artifacts())
        self.assertNotIn("host-only-test-value", self.artifacts())

    def test_internal_symlink_targets_are_rewritten_into_the_fresh_copy(self):
        target = self.workspace / "original.txt"
        target.write_text("original", encoding="utf-8")
        (self.workspace / "linked.txt").symlink_to(target)
        result = self.run_doctor(
            "```bash doctor id=symlink\n"
            "test \"$(cat linked.txt)\" = original\nprintf changed > linked.txt\n"
            "test \"$(cat original.txt)\" = changed\n```\n", "--execute",
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(target.read_text(encoding="utf-8"), "original")

    def test_external_symlinks_are_rejected_before_commands_run(self):
        target = self.root / "private.txt"
        target.write_text("private", encoding="utf-8")
        (self.workspace / "linked.txt").symlink_to(target)
        marker = self.root / "executed"
        result = self.run_doctor(
            f"```bash doctor id=one\ntouch {shlex.quote(str(marker))}\n```\n", "--execute",
        )
        self.assertEqual(result.returncode, 2, result.stderr + result.stdout)
        self.assertFalse(marker.exists())
        self.assertEqual(target.read_text(encoding="utf-8"), "private")

    def test_document_outside_workspace_is_rejected(self):
        outside = self.root / "outside.md"
        outside.write_text("```bash doctor id=one\necho hi\n```\n", encoding="utf-8")
        result = self.run_doctor("", "--execute", document=str(outside))
        self.assertEqual(result.returncode, 2, result.stderr + result.stdout)

    def test_final_shell_failure_is_attributed_with_its_cleanup_log(self):
        result = self.run_doctor(
            "```bash doctor id=first\necho FIRST\n```\n"
            "```bash doctor id=last\ntrap 'echo CLEANUP_FAILURE >&2; exit 7' EXIT\necho LAST\n```\n",
            "--execute",
        )
        self.assertEqual(result.returncode, 1, result.stderr + result.stdout)
        report = self.report()
        self.assertEqual(report["first_failure"], "last")
        self.assertEqual(report["steps"][-1]["exit_code"], 7)
        log = self.output / report["steps"][-1]["log"]
        self.assertIn("CLEANUP_FAILURE", log.read_text())

    def test_large_command_output_is_bounded_and_marked_truncated(self):
        command = f"{shlex.quote(sys.executable)} -c \"print('x' * 2000000)\""
        result = self.run_doctor(f"```bash doctor id=noisy\n{command}\n```\n", "--execute")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        step = self.report()["steps"][0]
        log = self.output / step["log"]
        self.assertTrue(step["log_truncated"])
        self.assertLessEqual(log.stat().st_size, 1024 * 1024)
        self.assertGreater(log.stat().st_size, 0)

    def test_rerun_replaces_report_without_deleting_unrelated_output(self):
        self.output.mkdir()
        notes = self.output / "user-notes.txt"
        notes.write_text("keep these notes", encoding="utf-8")
        failed = self.run_doctor("```bash doctor id=broken\nexit 9\n```\n", "--execute")
        self.assertEqual(failed.returncode, 1, failed.stderr + failed.stdout)
        passed = self.run_doctor("```bash doctor id=recovered\necho RECOVERED\n```\n", "--execute")
        self.assertEqual(passed.returncode, 0, passed.stderr + passed.stdout)
        report = self.report()
        self.assertEqual(report["status"], "passed")
        self.assertIsNone(report["first_failure"])
        self.assertEqual([step["id"] for step in report["steps"]], ["recovered"])
        self.assertEqual(notes.read_text(encoding="utf-8"), "keep these notes")


if __name__ == "__main__":
    unittest.main()
