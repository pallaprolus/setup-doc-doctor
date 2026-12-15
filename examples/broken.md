# Deliberately broken onboarding

```bash doctor id=prepare
printf 'Preparation succeeded\n'
```

```bash doctor id=missing-config
printf 'Expected config is missing\n' >&2
test -f config-that-does-not-exist.toml
```

This step must be skipped after the failure.

```bash doctor id=must-not-run
printf 'ERROR: should not execute\n'
exit 99
```
