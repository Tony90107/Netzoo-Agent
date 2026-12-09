#!/bin/sh
# The desktop window's checks: the TypeScript type check and build (`npm run build`) and its unit tests
# (`npm test`, vitest). They run in the same Node image the Dockerfile builds the window with, on a copy of desktop/
# (the tree is mounted read-only; node_modules is never written into it). npm's download cache is kept in a named
# volume, so a repeat run does not download the packages again.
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
echo "desktop: OK"
