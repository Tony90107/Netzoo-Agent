#!/bin/sh
# Reads a unified diff on standard input and prints every added line that looks like a real API key. Exits 1 when it
# finds one, 0 when it finds none. publish_public.sh runs it on what it is about to publish;
# tests/test_secret_scan.py checks that it still stops each kind of key the project uses and lets ordinary lines pass.
#
# Known gap: a key written in pieces (a prefix and the rest joined at run time) is not seen. This guards against
# pasting a key by accident, not against hiding one on purpose.
found="$(grep -E '^\+' \
  | grep -E 'sk-or-v1-[A-Za-z0-9]{20,}|sk-ant-[A-Za-z0-9_-]{20,}|sk-proj-[A-Za-z0-9_-]{20,}|tvly-[A-Za-z0-9]{16,}|ctx7sk-[A-Za-z0-9-]{16,}|ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,}' \
  | grep -v 'your-key-here' || true)"
[ -z "$found" ] && exit 0
printf '%s\n' "$found"
exit 1
