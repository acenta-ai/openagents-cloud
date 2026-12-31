# OpenAgents Cloud — notes for coding agents

This is the **cloud repo** (`acenta-ai/openagents-cloud`): the hosted openagents.org product. It is public since
2026-12-23 (so builds run on GitHub's free machines), but it is not the open-source project: issues, contributions
and core work belong in `openagents-org/openagents`. Nothing secret may be committed here.
It is the open-source project (`openagents-org/openagents`, branch `develop`) **plus the cloud-only layer**.
It was split off the public repo's `openagents-release` branch on 2026-12-22; that branch is frozen.

## Two repos

| Repo | Branch | What it is | What a push does |
|---|---|---|---|
| `openagents-org/openagents` (public) | `develop` | The open-source, self-hostable mainline. Core work lands there first. | Preview, npm publish of the agent connector, core tests. |
| `openagents-org/openagents` (public) | `release` | Self-hosted release track, tagged `workspace-vX.Y.Z`. | Nothing deploys. |
| this repo (private) | `main` | Where PRs and open-source pulls land. Default branch. | Nothing deploys. |
| this repo (private) | `release` | Hosted openagents.org production. | Deploys production (see below). |

## What belongs where

- **Core work goes to the public repo first**, as a PR into its `develop`. Then pull it in here (next section). Don't
  build core features here and copy them out.
- **Cloud-only code lives only here**, as PRs into `main` (merge commit, no squash): OpenAgents Jam (share links,
  guest links on threads, cloud copies), the API credits campaign and pilot grants, analytics and tracking,
  growth and marketing tools, hosted-only integrations, and the production deploy tooling
  (`workspace/operations/digitalocean/`, removed from the public repo on 2026-12-30: when a pull from `develop`
  conflicts there or would delete it, keep this repo's side), and the internal operations notes
  (`docs/for_agents/llmnotes/`, removed from the public repo on 2026-12-31; same rule).
- **Never copy cloud-only code into the public repo**, and never push this repo's branches there.
- Keep cloud code in separate modules, and keep its hooks into core files small. Every public change then merges
  in cleanly. 100 shared files already differ, so this matters.
- Don't delete or rewrite alembic migrations. The chain is linear and production databases depend on it.

## Bringing open-source changes in

1. Check what will come in: `git fetch https://github.com/openagents-org/openagents.git develop && git log --no-merges main..FETCH_HEAD`.
2. Run `gh workflow run sync-upstream.yml -R acenta-ai/openagents-cloud` (optional `-f ref=<develop sha>`).
   It merges that public `develop` commit into `main` and pushes with the sync deploy key. It does not deploy; release afterwards.
   - If the merge conflicts, nothing is pushed. Open a PR into `main` that merges that commit and resolves the
     conflicts, keeping this repo's side for cloud paths. Never use `merge -s ours`.
   - The cloud-layer guard (`CLOUD_LAYER_FILES` in the workflow) fails the run if a cloud-only file would be missing.
     Update the list whenever you add or retire a cloud module.
3. Production schema changes, migrations, backfills and data repair need the user's explicit agreement first.

## Shipping to production

Follow the [hosted release runbook](RELEASE.md) for preflight checks, monitoring and recovery.

`main` does not deploy. To ship what is on `main`, run
`gh workflow run release.yml -R acenta-ai/openagents-cloud` (optional `-f ref=<sha on main>`). It fast-forwards
`release` to that commit. Never push to `release` directly, and don't open PRs into it: if `release` ever gets a
commit that is not on `main`, the release job stops until that commit is merged into `main`.
Release only on the user's word.

A push to `release` then deploys:

- **Backend:** `deploy-digitalocean.yml` rolls out to the DigitalOcean nodes (secondary, then primary; see
  `workspace/operations/digitalocean/cd/README.md`), **only when** `workspace/backend/**` or the deployment files
  changed. Retry by hand: `gh workflow run deploy-digitalocean.yml --ref release`.
- **Front end:** Vercel project `openagents-workspace` (production branch `release`; other branches get preview builds).
- **Desktop bundle:** when `workspace/frontend` changed, `workspace-bundle-publish.yml` signs the bundle and publishes
  it to the R2 feed installed launchers update from (checked every 30 minutes). To pull a bad bundle, revert the
  change on `main` and release; the revert's publish supersedes it.
- Confirm after a release: `gh run list --workflow deploy-digitalocean.yml`, the Vercel deployment for `release`, and
  `gh run list --workflow workspace-bundle-publish.yml`.

## Preview

workspace-preview.openagents.org follows this repo's `main` (droplet 164.92.127.159, checked every two minutes, read-only
deploy key on the host). So a change merged into `main` shows on the preview site before it is released. Preview has
its own database and runs its migrations by itself; see `workspace/AGENTS.md`.

## Builds and tests here

- The repo is public, so GitHub's standard build machines are free here. Pull requests from outside need an
  approval before any job runs; never use `pull_request_target`, and keep secrets in the two environments
  (usable from `release` only).
- The core test suites run in the public repo. Here only the Jam tests and the desktop bundle check run.
- Linux jobs take their runner from the repository variable `LINUX_RUNNER` (our own machine) and fall back to
  GitHub's machines when it is unset. Write new workflows the same way.
- **No branch rule protects `main` or `release`** (not available on this plan). Do not push to either directly: use a
  PR or the sync workflow for `main`, and the release workflow for `release`.

## Releasing a launcher installer

Installers are built, signed and published by the **public** repo (`openagents-org/openagents`, tag `launcher-vX.Y.Z`
on `develop`), not here. A tagged build there packs the hosted Workspace front end that this repo last published to
the bundle feed (`workspace-bundle-publish.yml`, on a release that changed `workspace/frontend`). So:

1. Pull open source and release here as usual; check that the bundle publish ran if the front end changed.
2. Tag in the public repo.

Don't push `launcher-v*` tags here. `desktop-build.yml` in this repo is manual-only, for test builds from this
repo's source; it publishes nothing.

## Repo conventions

- Commits must not contain `Co-Authored-By:` lines; CI rejects them.
- Push over HTTPS with `gh`.
- The Python SDK lives in `openagents-org/openagents-sdk`; CI rejects an `sdk/` folder here.
