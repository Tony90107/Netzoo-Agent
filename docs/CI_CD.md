# CI/CD

How a change gets from the development checkout to users, and what checks it on the way.

```
development checkout (private)
  │  make check                         local: Python tests in the image, desktop TypeScript + Rust
  │  ./publish_public.sh --release NAME
  │     ├ stops on .env, API keys (scripts/scan_secrets.sh), files over 50 MB, new Chinese text
  │     ├ runs the same checks as make check on the tree it publishes
  │     └ pushes release/NAME and opens a pull request into main
  ▼
pull request on GitHub
  │  .github/workflows/check.yml        CI: python + desktop on Linux, Windows and macOS
  │  GitHub push protection             refuses a push that holds a known kind of secret
  ▼
main (protected: a pull request merges only when all four checks pass; a person merges it)
  │  git tag v0.1.0 && git push netzoo-agent v0.1.0
  ▼
.github/workflows/release.yml          CD
  ├ check.yml again on the tagged commit
  ├ agent image → ghcr.io/tony90107/netzoo-agent:<version> and :latest
  ├ desktop bundles for macOS, Windows, Linux → workflow artifacts (30 days)
  └ DRAFT release with generated notes → a person reads it and presses Publish
```

## What each layer stops

| Problem | Where it is stopped | Why there |
|---|---|---|
| API key, `.env` | `publish_public.sh` before the push; GitHub push protection at the push | Once pushed to a public repository a key counts as leaked, even if deleted |
| A failing test or a broken build | `make check`, `publish_public.sh`, CI on the pull request | On a release branch it harms no one; protection keeps it out of main |
| A failure only on Windows or Linux | CI only | The development machine is a Mac |
| A broken release | `release.yml` runs check.yml again; the release stays a draft until a person publishes it | Users install from releases |

## The checks

`make check` (local) and `check.yml` (GitHub) run the same things:

- **python**: builds `netzoo_agent:latest` from the Dockerfile and `netzoo_agent:test` on top, then
  `scripts/check.sh`: the switch registry, the workflow specs against the Python registry, the lean rules
  document, and the full pytest suite. No API key is given: every test is offline. Live model rounds cost money
  and are not deterministic, so they are never part of CI.
- **desktop**: `npm run build` (TypeScript type check + Vite build), `npm test` (vitest), and
  `cargo test` for the Tauri side (`desktop/src-tauri`).

A check that cannot fail is worth nothing, so the checks are tested too: `tests/test_secret_scan.py` feeds the key
scan a fake key of every kind the project uses and expects it to stop. When adding a check, break the thing it
guards on purpose once and make sure the check turns red.

## Publishing a change

```bash
make check                                   # optional: publish_public.sh runs the same checks
./publish_public.sh --release my-change      # add --allow-cjk only for Chinese-input keywords
```

Then open the pull request it printed, wait for the four checks, and merge it (squash). A red check: open it,
read the failing step's log, fix the cause in the development checkout, commit, and run the same
`publish_public.sh --release my-change` again; it adds a commit to the same pull request and CI runs again.

A direct push to the public main is refused; that is the protection working.

## Making a release

```bash
git fetch netzoo-agent main
git tag v0.2.0 FETCH_HEAD                    # tag the public main, not the private checkout
git push netzoo-agent v0.2.0
```

`release.yml` then checks, builds and pushes the image, packages the desktop app, and writes a draft release.
Read the draft on the Releases page and press Publish. Use versions in the form `vMAJOR.MINOR.PATCH`.

The desktop bundles are not attached to the release. The README asks users to build the app locally: an unsigned
download is quarantined on macOS, and the app finds `docker-compose.yml` by walking up from its own folder.

## Cost

The repository is public, so GitHub Actions minutes are free. A pull request's checks take roughly
the time of an image build plus the test suite; the image build is cached between runs.
