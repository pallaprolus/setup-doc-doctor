# MVP validation

Local validation on macOS arm64, Python 3.13.11, on December 14, 2026
(America/Chicago):

- 21 standard-library unit and CLI integration tests pass.
- The real CLI checks this repository's tagged README setup path successfully.
- `examples/working.md` passes with persistent directory/environment state and
  correct OS filtering.
- `examples/broken.md` returns exit 1, identifies `missing-config` at line 8,
  keeps its log, and does not execute the following step.
- A wheel and source distribution build with setuptools 80.9.0 from the local
  package cache. The wheel installs without dependencies into a fresh venv;
  the installed command passes the working example.
- Focused review reproduced and fixed late timeout completion, stdout closure,
  hanging EXIT traps, final nonzero shell exit, and process-group cleanup races.

Run checks yourself:

```sh
python3 -m unittest discover -s tests -v
python3 -m setup_doc_doctor check README.md --workspace . --execute
```

The CI workflow covers Ubuntu and macOS Intel with Python 3.10 and 3.13.
Workflow configuration alone does not establish a green hosted CI run: consult
the repository's Actions tab for actual results. Linux was not available locally
because Docker was not running. Local shell network access was restricted.

These checks establish MVP behavior on fixtures and the project's own guide.
Three independent real-world onboarding guides, broad toolchain compatibility,
and market demand remain unvalidated. The tool executes trusted commands;
temporary directories do not provide security isolation.
