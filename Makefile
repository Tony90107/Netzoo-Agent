# One command that checks the tree before a commit is pushed or published (architecture repair phase 8; the desktop
# and image checks added 2026-12-02).
#
#   make check          the test image must be current (built on today's netzoo_agent:latest), then the Python checks
#                       in it, then the desktop window's type check, build and unit tests in a Node container; run it
#                       from a normal checkout -- a git worktree's .git points outside the container, so one test
#                       that asks git fails there
#   make check-image    rebuild netzoo_agent:latest and netzoo_agent:test from this tree (Docker's cache makes an
#                       unchanged rebuild quick), then make check -- after a change to Dockerfile, Dockerfile.test,
#                       environment.yml or the pinned package refs
#   make check-local    the Python checks with the host's Python, then the desktop checks
#   make check-desktop  the desktop checks alone (TypeScript in a Node container, then the Rust tests with cargo)
#
# The Python checks (scripts/check.sh): the switch registry reads the environment, the workflow specs agree with the
# Python registry, the lean rules document is the registry's, and the full test suite passes. publish_public.sh runs
# the same three scripts on the tree it publishes.

APP_IMAGE ?= netzoo_agent:latest
TEST_IMAGE ?= netzoo_agent:test

.PHONY: check check-image check-local check-desktop

check:
	NETZOO_APP_IMAGE=$(APP_IMAGE) NETZOO_TEST_IMAGE=$(TEST_IMAGE) sh scripts/check_images.sh
	docker run --rm -v "$(CURDIR)":/work -w /work -e PYTHONPATH=/work/scripts:/opt/netZooPy:/opt/netzoo-harness \
		$(TEST_IMAGE) sh -c "(cd / && git config --global --add safe.directory /work); sh scripts/check.sh"
	sh scripts/check_desktop.sh

check-image:
	docker build -t $(APP_IMAGE) .
	docker build -f Dockerfile.test -t $(TEST_IMAGE) .
	$(MAKE) check

check-local:
	sh scripts/check.sh
	sh scripts/check_desktop.sh

check-desktop:
	sh scripts/check_desktop.sh
