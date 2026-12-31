# Hosted Workspace release runbook

Use this for **acenta-ai/openagents-cloud**. One operator owns the release through
the observation window. Record UTC times, the previous and target commits, and
the running backend image on each node. Keep logs, host details and credentials private.

**A green [release workflow](.github/workflows/release.yml) confirms branch promotion only.**
Check each affected service independently. If a deployment times out, [reconcile its state](#recover)
before touching production again. A second rollout during rollback can compound database load.

## 1. Choose the exact change

Use a Bash shell with Git, authenticated GitHub CLI, curl and jq. Run from a clean
cloud checkout. The first block only reads remote state and fetches local refs.

```bash
repo=acenta-ai/openagents-cloud
cloud=https://github.com/$repo.git
git fetch "$cloud" main:refs/remotes/cloud/main release:refs/remotes/cloud/release
previous=$(git rev-parse refs/remotes/cloud/release)
target=$(git rev-parse refs/remotes/cloud/main)
printf 'release %s -> %s\n' "$previous" "$target"
git merge-base --is-ancestor "$previous" "$target" && echo 'Fast-forward possible'
git log --no-merges --oneline "$previous..$target"
git diff --name-status "$previous" "$target"
gh run list -R "$repo" -L 20 --json workflowName,headBranch,status,url \
  --jq '.[] | select(.status != "completed")'
```

- If upstream changes are needed, follow [upstream sync](AGENTS.md#bringing-open-source-changes-in)
  first. Review and pin the public `develop` SHA, sync into cloud `main`, then repeat
  the checks above. Preserve cloud deployment files. Never deploy from the public repo.
- Stop on fetch errors, missing fast-forward confirmation or an overlapping sync,
  release, deploy or rollback. Resolve divergence through a PR into `main`.
  Equal SHAs mean no push and no new deploy. Investigate any missing component separately.
- Check relevant tests and preview at [Workspace preview](https://workspace-preview.openagents.org).
  Confirm the build matches the candidate. Exercise the changed feature and thread loading.
  Web and desktop can arrive before the API. Split incompatible changes across releases.
- Review migrations against the **running database revision**. Obtain explicit agreement
  for production schema changes, backfills or repairs. Pending migrations must be backward
  compatible with the old image and marked accordingly. The [coordinator](workspace/operations/digitalocean/cd/README.md)
  verifies a private backup before migration. Stop if that fails. Host scripts require
  separate installation and testing.
- Get release authorization for the reviewed scope. Agree on a recovery owner and
  identify the previous working images and any feature switches before promotion.

## 2. Establish a baseline and keep watching

Suggested operator thresholds below are manual decisions. The workflows do not enforce them.
Start these probes in a second terminal **five minutes before promotion** and leave
them running through deployment and **ten minutes after the last affected service settles**.
Stop with Ctrl-C. Compare the status timestamp with UTC so stale green data is visible.

```bash
while true; do
  date -u '+%FT%TZ'
  curl -fsS --max-time 8 https://status.openagents.org/data/status.json |
    jq -er '.generatedAt, .overall, (.checks[] |
      [.id,.statusCode,.latencyMs,.slowAboveMs,.up,.slow] | @tsv)' || echo 'Status unavailable'
  curl -sS --max-time 10 -o /dev/null -w 'ready HTTP %{http_code} %{time_total}s\n' \
    https://workspace-endpoint.openagents.org/ready || echo 'Probe failed'
  sleep 30
done
```

Check [public status](https://status.openagents.org/) alongside production metrics.
Use equal five-minute windows and the same routes before and after. Record:

- Workspace API, thread history and message-send p95, request volume, 5xx and
  429 rates. Separate long polls from interactive requests. Record existing throttling
  and keep it unchanged. A fast readiness response can coexist with failing message reads.
- PostgreSQL connections versus capacity, pool waits, blocked queries, disk read
  latency and free space. Check Redis health and node CPU. Avoid overlapping
  bulk cleanup, backfills, heavy reports or index rebuilds. Use existing metrics
  rather than scanning the events table to measure the release.
- On every backend node check the running image and local readiness. Verify normal
  local routing, healthy load balancer membership and no active coordinator operation.
  With authorized host access, run the first two commands per node and the last on the primary.

```bash
docker inspect -f '{{.Config.Image}}' openagents-backend-1
curl -fsS --max-time 10 -o /dev/null -w 'local %{http_code} %{time_total}s\n' http://127.0.0.1:8000/ready
systemctl is-active openagents-auto-deploy.service
```

**Hold** if production is already slow, signals are missing, any node is unhealthy,
or database waits are building. During rollout, investigate any timeout immediately.
Freeze further changes for a failed user journey, repeated non-200 readiness, sustained
5xx/429 growth, or API p95 above twice baseline for two minutes. Treat widespread
message failures as an incident immediately. Do not wait for the observation window.

## 3. Promote once

Recheck for concurrent work. Run only after all checks pass in the original shell.
The SHA pin prevents unrelated changes from slipping into the release.

```bash
if [[ -n "$previous" && -n "$target" && "$previous" != "$target" ]] &&
   git merge-base --is-ancestor "$previous" "$target" &&
   [[ "$(gh api "repos/$repo/commits/release" --jq .sha)" == "$previous" ]] &&
   [[ "$(gh api "repos/$repo/commits/main" --jq .sha)" == "$target" ]]; then
  gh workflow run release.yml -R "$repo" --ref main -f ref="$target"
else
  echo 'Stop and review the branch tips again'
fi
```

Never push or open a PR directly to `release`. Find the dispatch by UTC time
and operator. Check the run summary for the intended old and new SHA.

```bash
gh run list -R "$repo" -w release.yml -L 3
# Set run_id to the matching numeric run ID before watching.
gh run watch "$run_id" -R "$repo" --exit-status
gh api "repos/$repo/commits/release" --jq .sha
gh run list -R "$repo" --branch release --commit "$target" -L 15
```

## 4. Verify delivery

Compare the returned branch SHA with the target. Watch each expected Actions run
by ID. Check for skipped jobs and missing triggers even if the workflow succeeded.

| Component | Expected trigger | Evidence to collect |
| --- | --- | --- |
| [Backend](.github/workflows/deploy-digitalocean.yml) | Changes under `workspace/backend/`, `workspace/operations/digitalocean/` or the deploy workflow | Coordinator reports `deployed` for target. Every node serves the target image, passes local checks and is healthy in the pool. If skipped by path, verify prior images remain healthy. |
| Web | Vercel production branch `release` | Confirm project `openagents-workspace` deployment and production alias for the candidate, or document an intentional skipped build. Test the live site. |
| [Desktop bundle](.github/workflows/workspace-bundle-publish.yml) | Workspace frontend, pack/check scripts, frontend dependency action or bundle workflow changes | Confirm publish step and signed feed commit. Check for an intentional unchanged bundle skip. Installed launchers poll every 30 minutes. Installer publishing is separate. |

```bash
curl -fsS --max-time 10 https://dl.openagents.org/workspace-bundle/desktop/latest.json |
  jq -r '.payload | fromjson | [.commit,.version] | @tsv'
```

The [rollout](workspace/operations/digitalocean/cd/rollout.py) migrates once if needed,
then drains and replaces one peer at a time, primary last. It verifies readiness,
Redis and an authenticated events read before restoring each node, then checks public
readiness and authenticated reads. Watch latency during **each** replacement.
In a designated test workspace, load existing history, exercise the changed feature
and, if authorized, send a test message and verify persistence after reload and delivery.
Record any untested paths.

## Recover

1. Stop new deployments and coordinate with the current operator. An Actions timeout
   or cancellation can leave the host coordinator running. Do not restart nodes,
   cancel the coordinator or retry blindly. Check the primary privately with
   `target` set to the full candidate SHA on that host.

   ```bash
   systemctl is-active openagents-auto-deploy.service
   jq '{release,status,timestamp,failed_nodes}' "/opt/openagents/cd/result-${target}.json"
   ```

2. Match the result timestamp to this attempt. Check private coordinator logs,
   per-node images, routing, pool membership and public probes. A missing result
   can mean failure before the coordinator started. A stale `running` result with
   an inactive unit needs investigation.

   | Result | Action |
   | --- | --- |
   | Running | Keep monitoring. Avoid a competing operation. |
   | Deployed but slow | Check database waits, disk pressure, Redis and user traffic. Avoid further restarts while the service recovers. |
   | Failed or rolled back | Confirm actual images, migration revision and health. The branch, web and desktop can still be ahead. Image rollback leaves schema and data in place. |
   | Interrupted, mixed images or rollback failed | Escalate to the infrastructure owner. Keep unhealthy nodes out of rotation. Resolve routing and capacity before attempting another release. |

3. After diagnosis, stable baseline and authorization, retry **only** a failed backend
   deployment with `gh workflow run deploy-digitalocean.yml -R "$repo" --ref release`
   after confirming the current release tip is still the intended SHA. For faulty code,
   merge a compatible fix or revert through a PR to `main` and repeat this runbook.
   A new bundle publish supersedes a bad desktop bundle. Never rewind the branch
   or automatically downgrade the database.

## Close the release

After ten stable minutes, record UTC window, previous and target SHAs, run links,
actual deployed versions or skips, migration result, smoke results, before/after
latency and error rates, database headroom and remaining risks. If anything is
unverified or rolled back, report the component explicitly and name the follow-up owner.
