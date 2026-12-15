# Example onboarding

Create a small project and persist shell state across blocks.

```bash doctor id=prepare timeout=10
mkdir -p sample-app
cd sample-app
export GREETING='Hello, new contributor'
printf '%s\n' "$GREETING" > greeting.txt
```

Verify the setup from the directory established above.

```bash doctor id=verify timeout=10
test "$GREETING" = 'Hello, new contributor'
test "$(cat greeting.txt)" = "$GREETING"
printf 'Setup verified: %s\n' "$GREETING"
```

An ordinary code block is never executed:

```bash
exit 99
```

```bash doctor id=linux-check os=linux
test "$(uname -s)" = Linux
```

```bash doctor id=macos-check os=macos
test "$(uname -s)" = Darwin
```
