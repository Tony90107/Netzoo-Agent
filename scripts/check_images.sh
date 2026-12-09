#!/bin/sh
# Refuse to test in a stale test image. netzoo_agent:test is Dockerfile.test on top of netzoo_agent:latest; when
# :latest is rebuilt and :test is not, `make check` would test the old environment. :test is current exactly when
# :latest's layers are the first layers of :test.
set -e
APP_IMAGE="${NETZOO_APP_IMAGE:-netzoo_agent:latest}"
TEST_IMAGE="${NETZOO_TEST_IMAGE:-netzoo_agent:test}"
hint="build it with: docker build -f Dockerfile.test -t $TEST_IMAGE .   (or: make check-image)"
docker image inspect "$APP_IMAGE" >/dev/null 2>&1 || { echo "no $APP_IMAGE image; run: make check-image" >&2; exit 1; }
docker image inspect "$TEST_IMAGE" >/dev/null 2>&1 || { echo "no $TEST_IMAGE image; $hint" >&2; exit 1; }
app="$(docker image inspect "$APP_IMAGE" --format '{{range .RootFS.Layers}}{{.}} {{end}}')"
test="$(docker image inspect "$TEST_IMAGE" --format '{{range .RootFS.Layers}}{{.}} {{end}}')"
case "$test" in
  "$app"*) echo "test image: built on the current $APP_IMAGE" ;;
  *) echo "$TEST_IMAGE was not built on the current $APP_IMAGE (stale); re$hint" >&2; exit 1 ;;
esac
