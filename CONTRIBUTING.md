# Contributing

Use Python 3.10+ and Bash on Linux or macOS. The runtime and test suite use
only the Python standard library. From a checkout:

```sh
python3 -m unittest discover -s tests -v
python3 -m setup_doc_doctor check examples/working.md --workspace . --execute
```

Open an issue with a minimal tagged Markdown example, OS, Python/Bash versions,
and a redacted report. Add a regression test for behavior changes. Keep the
runtime dependency-free. Do not commit generated logs, credentials, or private
onboarding guides. Documentation examples should run without paid services.

The supported Markdown subset is intentionally small; changes to parsing,
shell-state semantics, or the report schema should be documented in the README.
