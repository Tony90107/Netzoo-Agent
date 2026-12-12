#!/bin/sh
# The desktop window's checks: the TypeScript type check and build (`npm run build`) and its unit tests
# (`npm test`, vitest). They run in the same Node image the Dockerfile builds the window with, on a copy of desktop/
# (the tree is mounted read-only; node_modules is never written into it). npm's download cache is kept in a named
# volume, so a repeat run does not download the packages again.
#
# Then the Rust side's unit tests (desktop/src-tauri, `cargo test`). They run on the host, because the Tauri crate
# compiles against the host's own webview libraries. Each checkout builds into its own desktop/src-tauri/target: a
# target directory shared between two checkouts let cargo reuse a test binary built from the other checkout's source
# (the result then belongs to the other source), so publish_public.sh's temporary clone compiles from scratch
# (about 30 s). Without cargo the check stops; set NETZOO_SKIP_RUST_TESTS=1 to skip these tests knowingly.
#
# Usage: sh scripts/check_desktop.sh [repository root]   (default: the current directory)
set -e
ROOT="$(cd "${1:-.}" && pwd)"
NODE_IMAGE="${NETZOO_NODE_IMAGE:-node:20-bookworm-slim}"
docker run --rm -v "$ROOT/desktop":/src:ro -v netzoo-npm-cache:/root/.npm "$NODE_IMAGE" sh -ec '
  mkdir /ui && cd /src && tar --exclude=./node_modules --exclude=./dist --exclude=./src-tauri -cf - . | tar -xf - -C /ui
  cd /ui
  npm ci --no-audit --no-fund --loglevel=error
  npm run build
  npm test'
echo "desktop TypeScript: OK"

CARGO="$(command -v cargo || true)"
if [ -z "$CARGO" ] && [ -x "$HOME/.cargo/bin/cargo" ]; then CARGO="$HOME/.cargo/bin/cargo"; fi
if [ "${NETZOO_SKIP_RUST_TESTS:-0}" = 1 ]; then
  echo "desktop Rust tests: SKIPPED (NETZOO_SKIP_RUST_TESTS=1)"
elif [ -z "$CARGO" ]; then
  echo "desktop Rust tests: cargo not found; install Rust, or set NETZOO_SKIP_RUST_TESTS=1 to skip them knowingly" >&2
  exit 1
else
  # tauri::generate_context! needs the built window (frontendDist, ../dist) to exist; the build above ran in the
  # container, so a clean tree has none. An empty stand-in is enough for the unit tests.
  MADE_DIST=0
  if [ ! -d "$ROOT/desktop/dist" ]; then mkdir "$ROOT/desktop/dist"; MADE_DIST=1; fi
  status=0
  env -u CARGO_TARGET_DIR "$CARGO" test --quiet --manifest-path "$ROOT/desktop/src-tauri/Cargo.toml" || status=$?
  if [ "$MADE_DIST" = 1 ]; then rmdir "$ROOT/desktop/dist"; fi
  [ "$status" = 0 ] || exit "$status"
  echo "desktop Rust tests: OK"
fi
echo "desktop: OK"
