"""POSIX execution in a temporary working copy, with one persistent Bash."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import selectors
import shlex
import shutil
import signal
import subprocess
import tempfile
import time

from .parser import Step

LOG_LIMIT = 1024 * 1024


def platform_name() -> str:
    import sys
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("linux"):
        return "linux"
    raise ValueError("execution is supported on Linux and macOS only")


def snapshot(workspace: Path, destination: Path, output: Path) -> None:
    """Copy without Git/build caches; rewrite internal absolute symlinks."""
    excluded = {".git", ".venv", "venv", "node_modules", "__pycache__", ".setup-doc-doctor", ".pytest_cache"}

    def ignore(directory: str, names: list[str]) -> set[str]:
        return {name for name in names if name in excluded or Path(directory, name).absolute() == output}

    shutil.copytree(workspace, destination, symlinks=True, ignore=ignore)
    for directory, folders, files in os.walk(destination, followlinks=False):
        for name in folders + files:
            link = Path(directory, name)
            if not link.is_symlink():
                continue
            relative = link.relative_to(destination)
            original = workspace / relative
            try:
                target = original.resolve(strict=True).relative_to(workspace)
            except (ValueError, OSError) as exc:
                raise ValueError(f"workspace symlink points outside the workspace or is broken: {relative}") from exc
            link.unlink()
            link.symlink_to(os.path.relpath(destination / target, link.parent))


def terminate_group(process: subprocess.Popen, *, immediate: bool = False) -> None:
    """Clean up ordinary child/background processes, even if Bash exited."""
    if getattr(process, "_doctor_group_terminated", False):
        process.wait()
        return
    deadline = time.monotonic() + 0.1
    while True:
        try:
            # One successful group signal is sufficient: SIGKILL cannot be
            # trapped. A zombie-only group can transiently raise EPERM on macOS.
            os.killpg(process.pid, signal.SIGKILL)
            break
        except ProcessLookupError:
            break
        except PermissionError:
            # Once Bash has exited, give orphan zombies a brief chance to be
            # reaped. Confirm disappearance or successful signaling; do not
            # silently swallow a persistent permission denial.
            if process.poll() is None or time.monotonic() >= deadline:
                raise
            time.sleep(0.01)
    process._doctor_group_terminated = True
    process.wait()


def execute(steps: list[Step], workspace: Path, source: str, output: Path,
            timeout: float, *, run: bool = True) -> dict:
    platform = platform_name()
    report = {
        "schema_version": 1,
        "status": "planned",
        "source": source,
        "platform": platform,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "first_failure": None,
        "isolation": "temporary working copy and HOME; not a security sandbox",
        "steps": [dict(id=s.id, line=s.line, command=s.command,
                       platforms=list(s.platforms), timeout=s.timeout or timeout,
                       status="planned" if platform in s.platforms else "skipped",
                       exit_code=None, duration_seconds=0.0, log=None,
                       log_truncated=False) for s in steps],
    }
    active = [i for i, s in enumerate(steps) if platform in s.platforms]
    if not active:
        raise ValueError(f"no tagged steps match platform {platform}")
    if not run:
        return report
    bash = shutil.which("bash")
    if bash is None:
        raise ValueError("Bash is required but was not found on PATH")
    run_id = secrets.token_hex(8)
    log_directory = output / "logs" / run_id
    log_directory.mkdir(parents=True, exist_ok=False)
    buffers = {i: bytearray() for i in active}
    current: int | None = None
    step_started = 0.0
    completed: set[int] = set()
    timed_out = False
    interrupted = False
    timeout_step: int | None = None
    last_started: int | None = None

    with tempfile.TemporaryDirectory(prefix="setup-doc-doctor-") as temporary:
        root = Path(temporary)
        copy = root / "workspace"
        snapshot(workspace, copy, output)
        home, temp = root / "home", root / "tmp"
        home.mkdir()
        temp.mkdir()
        marker = ("\x00DOCTOR_" + secrets.token_hex(16) + ":").encode()
        script = ["set -Ee -o pipefail"]
        for i in active:
            block = root / f"step-{i}.bash"
            block.write_text(steps[i].command + "\n", encoding="utf-8")
            start = shlex.quote((marker + f"START {i}\x00".encode()).decode())
            end = shlex.quote((marker + f"END {i}\x00".encode()).decode())
            # A literal NUL cannot be put in a shell script. printf octal escapes
            # carry the markers; the random token is not supplied to doc commands.
            start = start.replace("\x00", "\\000")
            end = end.replace("\x00", "\\000")
            script += ["set -Ee -o pipefail", f"printf {start}",
                       f"source {shlex.quote(str(block))}", f"printf {end}"]
        harness = root / "run.bash"
        harness.write_text("\n".join(script) + "\n", encoding="utf-8")
        env = {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(home),
               "TMPDIR": str(temp), "TMP": str(temp), "TEMP": str(temp),
               "LANG": "C.UTF-8", "USER": "doctor", "LOGNAME": "doctor"}
        process = subprocess.Popen([bash, "--noprofile", "--norc", str(harness)],
                                   cwd=copy, env=env, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   start_new_session=True)
        assert process.stdout is not None
        selector = selectors.DefaultSelector()
        selector.register(process.stdout, selectors.EVENT_READ)
        pending = bytearray()

        def append(data: bytes) -> None:
            if not data:
                return
            index = current if current is not None else last_started if last_started is not None else active[0]
            buffer = buffers[index]
            available = max(0, LOG_LIMIT - len(buffer))
            buffer.extend(data[:available])
            if len(data) > available:
                report["steps"][index]["log_truncated"] = True

        def consume(*, final: bool = False) -> None:
            nonlocal current, step_started, last_started
            while pending:
                position = pending.find(marker)
                if position < 0:
                    keep = 0 if final else min(len(pending), len(marker) - 1)
                    amount = len(pending) - keep
                    append(bytes(pending[:amount]))
                    del pending[:amount]
                    return
                append(bytes(pending[:position]))
                del pending[:position]
                closing = pending.find(b"\x00", len(marker))
                if closing < 0:
                    if final:
                        append(bytes(pending))
                        pending.clear()
                    return
                event = bytes(pending[len(marker):closing]).decode("ascii", "replace")
                del pending[:closing + 1]
                kind, _, index_text = event.partition(" ")
                if not index_text.isdigit() or int(index_text) not in active:
                    continue
                index = int(index_text)
                if timed_out or interrupted:
                    # A command may emit END while TERM is being handled. Once
                    # its deadline passed, later output cannot turn it into a pass.
                    continue
                if kind == "START":
                    current, step_started = index, time.monotonic()
                    last_started = index
                    report["steps"][index]["status"] = "running"
                elif kind == "END" and current == index:
                    report["steps"][index].update(status="passed", exit_code=0,
                        duration_seconds=round(time.monotonic() - step_started, 4))
                    completed.add(index)
                    current = None

        # A start marker should arrive immediately; include a bootstrap deadline.
        bootstrap_deadline = time.monotonic() + timeout
        try:
            while selector.get_map() or process.poll() is None:
                deadline_step = current if current is not None else last_started
                if deadline_step is not None and process.poll() is None and time.monotonic() - step_started > report["steps"][deadline_step]["timeout"]:
                    timed_out = True
                    timeout_step = deadline_step
                    completed.discard(timeout_step)
                    break
                if current is None and not completed and time.monotonic() > bootstrap_deadline:
                    timed_out = True
                    current, step_started = active[0], bootstrap_deadline - timeout
                    timeout_step = current
                    break
                events = selector.select(0.03)
                for key, _ in events:
                    chunk = os.read(key.fileobj.fileno(), 65536)
                    if not chunk:
                        selector.unregister(key.fileobj)
                    else:
                        pending.extend(chunk)
                        consume()
                if process.poll() is not None:
                    # Descendants may retain stdout; kill them rather than hang.
                    terminate_group(process)
            if timed_out:
                # Do not give shell traps a grace window in which another
                # documented step could start after the timeout.
                terminate_group(process, immediate=True)
                # Preserve bytes already available, without waiting on descendants.
                os.set_blocking(process.stdout.fileno(), False)
                while True:
                    try:
                        chunk = os.read(process.stdout.fileno(), 65536)
                    except BlockingIOError:
                        break
                    if not chunk:
                        break
                    pending.extend(chunk)
            else:
                process.wait()
        except KeyboardInterrupt:
            interrupted = True
            terminate_group(process)
        finally:
            terminate_group(process)
            consume(final=True)
            selector.close()
            process.stdout.close()

        if process.returncode and len(completed) == len(active):
            # A failing EXIT trap belongs to the final step's shell lifecycle.
            completed.discard(active[-1])
        missing = [i for i in active if i not in completed]
        if missing:
            failed = timeout_step if timeout_step is not None else current if current is not None and current in missing else missing[0]
            code = process.returncode or 1
            report["steps"][failed].update(status="timeout" if timed_out else "failed",
                exit_code=124 if timed_out else (130 if interrupted else code),
                duration_seconds=round(max(0.0, time.monotonic() - step_started), 4))
            report["steps"][failed]["error"] = ("step exceeded its timeout" if timed_out else
                "interrupted" if interrupted else "Bash exited before the step completed")
            for i in missing:
                if i != failed:
                    report["steps"][i]["status"] = "not_run"
            report["status"] = "failed"
            report["first_failure"] = steps[failed].id
        else:
            report["status"] = "passed"
        for i in active:
            if report["steps"][i]["status"] == "not_run":
                continue
            log = log_directory / f"{steps[i].id}.log"
            log.write_bytes(bytes(buffers[i]))
            report["steps"][i]["log"] = log.relative_to(output).as_posix()
    return report


def write_reports(report: dict, output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    lines = ["# Setup-doc doctor", "", f"Status: **{report['status']}**", "",
             f"Source: `{report['source']}` | Platform: `{report['platform']}`", "",
             "| Step | Source line | Status | Seconds | Exit | Log |",
             "| --- | ---: | --- | ---: | ---: | --- |"]
    for step in report["steps"]:
        log = f"[log]({step['log']})" if step["log"] else "—"
        if step["log_truncated"]:
            log += " (truncated at 1 MiB)"
        lines.append(f"| {step['id']} | {step['line']} | {step['status']} | {step['duration_seconds']} | {step['exit_code'] if step['exit_code'] is not None else '—'} | {log} |")
    if report["first_failure"]:
        lines += ["", f"First failure: **{report['first_failure']}**. See its log above."]
    lines += ["", "Temporary working copy and HOME; **not a security sandbox**.",
              "Logs may contain command output or secrets; review before sharing.", ""]
    for name, text in (("report.json", json.dumps(report, indent=2) + "\n"),
                       ("report.md", "\n".join(lines))):
        # Replace only our report files; preserve previous per-run logs.
        with tempfile.NamedTemporaryFile("w", dir=output, encoding="utf-8", delete=False) as handle:
            handle.write(text)
            temporary = Path(handle.name)
        temporary.replace(output / name)
