"""A deliberately small fenced-Markdown annotation parser."""

from dataclasses import dataclass
import math
import re
import shlex


@dataclass(frozen=True)
class Step:
    id: str
    command: str
    line: int
    platforms: tuple[str, ...] = ("linux", "macos")
    timeout: float | None = None


def parse_markdown(text: str, source: str = "README.md") -> list[Step]:
    """Extract `bash doctor id=...` fences, validating the entire document.

    Step.line is the first source line inside the fence, including blank lines.
    Ordinary fences are skipped, including nested example fences inside them.
    """
    steps: list[Step] = []
    seen: set[str] = set()
    fence: str | None = None
    info = ""
    start = 0
    body: list[str] = []

    def fail(message: str, line: int) -> None:
        raise ValueError(f"{source}:{line}: {message}")

    def finish() -> None:
        try:
            tokens = shlex.split(info)
        except ValueError as exc:
            if "doctor" in info:
                fail(str(exc), start)
            return
        if "doctor" not in tokens:
            return
        if len(tokens) < 2 or tokens[0] not in ("bash", "sh") or tokens[1] != "doctor":
            fail("use 'bash doctor id=NAME' or 'sh doctor id=NAME'", start)
        options: dict[str, str] = {}
        for token in tokens[2:]:
            key, separator, value = token.partition("=")
            if not separator or key not in ("id", "os", "timeout") or key in options:
                fail(f"invalid or duplicate annotation: {token}", start)
            options[key] = value
        identifier = options.get("id", "")
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", identifier):
            fail("id is required; use 1–64 letters, digits, '_' or '-', starting with a letter", start)
        if identifier in seen:
            fail(f"duplicate step id: {identifier}", start)
        platforms = tuple(options.get("os", "linux,macos").split(","))
        if not platforms or any(p not in ("linux", "macos") for p in platforms) or len(set(platforms)) != len(platforms):
            fail("os must be linux, macos, or linux,macos", start)
        timeout = None
        if "timeout" in options:
            try:
                timeout = float(options["timeout"])
            except ValueError:
                fail("timeout must be a positive finite number of seconds", start)
            if not math.isfinite(timeout) or timeout <= 0:
                fail("timeout must be a positive finite number of seconds", start)
        command = "\n".join(body)
        if not command.strip():
            fail(f"step {identifier} has no command", start)
        seen.add(identifier)
        steps.append(Step(identifier, command, start + 1, platforms, timeout))

    for number, line in enumerate(text.splitlines(), 1):
        if fence is not None:
            if re.fullmatch(r" {0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}[ \t]*", line):
                finish()
                fence = None
            else:
                body.append(line)
            continue
        match = re.match(r"^ {0,3}(`{3,}|~{3,})(.*)$", line)
        if match:
            fence, info = match.groups()
            if line.startswith(" ") and "doctor" in info:
                fail("tagged fences must start in column 1, outside lists and blockquotes", number)
            start, body = number, []
    if fence is not None and "doctor" in info:
        fail("unterminated doctor fence", start)
    if not steps:
        raise ValueError(f"{source}: no tagged setup steps found")
    return steps
