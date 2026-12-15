# Setup-doc doctor

Find the first broken step in a contributor's setup guide, with its Markdown
source line and captured logs. Mark the onboarding path in your existing docs,
review the plan, then run it in a fresh working copy on Linux or macOS.

**Alpha, v0.1.0.** Python 3.10+, Bash, zero runtime dependencies. MIT licensed.

## Try it

From a checkout, no installation is required:

```sh
python3 -m setup_doc_doctor check examples/working.md --workspace .
python3 -m setup_doc_doctor check examples/working.md --workspace . --execute
python3 -m setup_doc_doctor check examples/broken.md --workspace . --execute
```

The first command only prints a plan. The working example passes; the deliberately
broken example exits with status 1 and identifies `missing-config`. Reports are
written under `.setup-doc-doctor/`: `report.json`, `report.md`, and per-step
logs in a unique `logs/<run-id>/` directory.

Install the command from source if preferred:

```sh
python3 -m pip install .
setup-doc-doctor check README.md --workspace . --execute
```

Or install from the public repository with
`python3 -m pip install git+https://github.com/pallaprolus/setup-doc-doctor.git`.
There is no PyPI release at this stage.

## Mark your setup path

Only explicitly tagged, top-level shell fences execute. Use a unique `id` for
each step; optional `os=linux,macos` and `timeout=30` constrain it. All annotations
are checked before any commands run. Ordinary code fences remain examples.

These two blocks are this repository's executable onboarding path:

```bash doctor id=check-python timeout=10
python3 -c 'import sys; assert sys.version_info >= (3, 10); print(sys.version)'
```

```bash doctor id=run-tests timeout=60
python3 -m unittest discover -s tests -v
```

Use `bash` or `sh` as the language; both run with Bash. Blocks share a persistent
Bash session, so `cd`, shell variables, exports, and filesystem changes carry to
the next block. Shell failure handling enables `errexit` and `pipefail`; avoid
disabling them. Each block's source line is its first command line. Commands that
intentionally test failures should use ordinary Bash conditionals.

`--timeout SECONDS` sets the default per-step timeout (120 seconds); a block's
`timeout=` overrides it. OS-inapplicable blocks are reported as skipped. A guide
with no applicable steps is an error. Nested/list/blockquote Markdown fences,
PowerShell, interactive prompts and `$ ` prompt stripping are outside this MVP.

## Reports and exit codes

Each invocation atomically replaces the latest `report.json` and `report.md`;
previous per-run logs and unrelated output files are retained.
The terminal prints its report location. JSON contains ordered steps, status,
source location, duration, exit code, log path, and `first_failure`. Markdown is
readable in a CI artifact or job summary. Captured output is bounded per step;
truncation is indicated in the reports.

| Exit | Meaning |
| --- | --- |
| 0 | Plan validated, or all applicable steps passed |
| 1 | Setup step failed or timed out |
| 2 | Invalid guide, arguments, unsupported environment, or execution setup error |

Run against another project by selecting its workspace explicitly:

```sh
setup-doc-doctor check docs/SETUP.md --workspace /path/to/project --execute --output /tmp/doctor-reports
```

Relative guide paths resolve from `--workspace`. Only guides inside that workspace
are accepted. Relative output paths resolve from the invoking directory.

## Linux and macOS CI

This repository includes a [test matrix](.github/workflows/ci.yml) for Ubuntu and
macOS with Python 3.10 and 3.13, package-install smoke checks, the working example,
and the repository's own setup path. GitHub hosted jobs use fresh VMs with
preinstalled tools; they are not bare operating systems.

To check your own trusted repository, add this to a normal `push` or
`pull_request` workflow. Adapt the guide and output paths:

```yaml
permissions:
  contents: read
jobs:
  setup-guide:
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-latest, macos-latest]
    runs-on: ${{ matrix.os }}
    steps:
      - uses: actions/checkout@v7
        with:
          persist-credentials: false
      - uses: actions/setup-python@v7
        with:
          python-version: '3.13'
      - run: python -m pip install git+https://github.com/pallaprolus/setup-doc-doctor.git
      - run: setup-doc-doctor check docs/SETUP.md --workspace . --execute --output reports
      - uses: actions/upload-artifact@v7
        if: always()
        with:
          name: setup-doctor-${{ matrix.os }}
          path: reports/
```

Pin a reviewed commit in external CI integrations. Do not use
`pull_request_target` to execute pull request docs.

## Execution boundaries

**Run trusted commands only. This is not a security sandbox.** Execution copies
the workspace to a temporary directory and uses a fresh HOME and minimal
environment. It does not forward your shell's credentials. Files already present
in the workspace are still copied, subject to the exclusions below. Commands
retain your user's access to the host filesystem and network. Use disposable CI
VMs without secrets for onboarding checks.

Copies exclude `.git`, `.venv`, `venv`, `node_modules`, `__pycache__`, and the
selected output directory. Internal symlinks are preserved within the copy;
broken symlinks and symlinks pointing outside the workspace are rejected. Temporary workspaces are
removed when execution finishes. Tools from the host PATH remain available, so
a local pass alone does not prove a clean-machine install. `sudo`, services,
daemonized processes, system packages, and absolute paths can affect the host.
Timeout cleanup targets the process group; deliberately detached processes are
outside that boundary. Logs are not secret-redacted. See [SECURITY.md](SECURITY.md).

## Why this project

The scope is an onboarding-path check with actionable first-failure reporting.
Executable Markdown already has alternatives, including
[shelldoc](https://github.com/mirkoboehm/shelldoc),
[RunDOC](https://github.com/zombocom/rundoc), and
[mdsh](https://github.com/zimbatm/mdsh). Choose them if their output assertions or
documentation-generation model fits your workflow better.

This MVP was selected over a Playwright flake investigator and an internal-tool
inventory because it has a small, verifiable execution loop. This is engineering
judgment. A small self-selected Reddit sample did not establish demand. Testing
three independent real onboarding guides and gathering maintainer feedback are
still adoption-validation work.

Contributions: [CONTRIBUTING.md](CONTRIBUTING.md). License: [MIT](LICENSE).
