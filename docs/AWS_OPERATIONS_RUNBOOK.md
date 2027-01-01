# AWS operations runbook (not yet executed against AWS)

**Status:** NOT YET EXECUTED AGAINST AWS. The deploy, rollback, backup and restore scripts (§§ 9, 10, 13, 14)
were rehearsed on 2026-12-22 on a local Docker host with a stand-in for AWS. Everything else is a plan
written on 2026-10-22. None has been run on AWS, and each needs real-world validation the first time it is performed; procedures marked
**[V]** carry a specific open question that must be answered then. Record the outcome, timing, and any
correction in the milestone report, and fix this runbook in the same change.

Architecture and reasoning: [AWS_DEPLOYMENT_PLAN.md](AWS_DEPLOYMENT_PLAN.md). Cost figures and
checkpoints: [AWS_COST_AND_CAPACITY.md](AWS_COST_AND_CAPACITY.md). Local stack behaviour, environment
variables, health checks, and the D1 backup script: [DEPLOYMENT.md](DEPLOYMENT.md) — this runbook
links to it rather than repeating it.

> **Version 2 (2027-01-01):** the plan now puts the database in RDS PostgreSQL with a planning queue, for 100 people and 50
> plans at once ([AWS plan § 0](AWS_DEPLOYMENT_PLAN.md#0-version-2-on-2027-01-01-100-users-50-plans-at-once-postgresql)).
> The SQLite backup, restore and export steps below still match the code as it is; they are rewritten with the move.

## Conventions

- Placeholders: `<account-id>`, `<your-domain>`, `<owner>/<repo>`, `<instance-id>`, `<digest>`,
  `<STAMP>`, `<bucket>`, `<elastic-ip>`. Never write a real value into this repository.
- Region: `us-east-2` unless stated.
- **Secrets:** no command may print, persist, or commit a secret. Never run
  `aws ssm get-parameter --with-decryption` in a terminal or an SSM session. Never pass a secret as a
  command-line argument. Enter secret values in the AWS or Anthropic console.
- **SSM output is visible to GitHub logs** (the deploy role can read command output). SSM documents never
  use shell tracing (`set -x`) and never print the environment file or a parameter value.
- **Compose project name:** `tripwise-d1`, the name the Makefile and `scripts/d1-backup.sh` use
  (`COMPOSE_PROJECT` overrides it in the backup script). Commands below written `docker compose …` mean
  `docker compose -p tripwise-d1 -f deploy/compose.yaml -f deploy/compose.aws.yaml`.
- **Destructive steps** (`delete`, `terminate`, `destroy`) appear only in teardown and incident
  procedures, and a human runs them after reading the target.
- Each procedure ends with a **Verify** step: the check to run and the expected observation.

---

## 1. Account bootstrap (D2)

**The owner's account uses the new AWS experience, so most of this section does not apply.** Read on 2026-12-22 from
AWS's [account guide](https://docs.aws.amazon.com/accounts/latest/reference/sign-up-for-aws.html):

- The project's region is `us-east-2` and cannot be changed. AWS refuses the server, buckets and topics elsewhere.
- People sign in through the browser with `aws login --region us-east-2`; there are no access keys. AWS manages
  their permissions, and an IAM administrator with a password cannot be created. Skip steps 1 and 4 below and the
  guardrail attachment.
- **Do not activate advanced features.** That permanently removes the option of a spend limit.
- See the plan, credit and end date without changing anything: `aws freetier get-account-plan-state --region us-east-1`.
- On the Paid plan, set a **spend limit** first (AWS Settings → Billing, minimum $20 a month). AWS pauses the project
  when it is reached, and deletes the project's data if nobody acts within 90 days.

The steps below are for an account opened through "Sign up for AWS (advanced)".

Prerequisite: the human has chosen Profile P or F
([plan § 4](AWS_DEPLOYMENT_PLAN.md#4-spend-controls-and-account-profiles)) and, for P, recorded the
approval and the accepted residual risk in `DEVIATIONS.md`.

1. Create a new, standalone account and select the **Paid** plan (Profile P) or the **Free** plan
   (Profile F). Do not join AWS Organizations, set up Control Tower, or enable IAM Identity Center's
   organization instance: on Profile F each upgrades the account to Paid.
2. **Root user:** enable MFA; create no root access keys; store root credentials offline; sign out.
3. **Alternate contacts** (Account settings): billing, operations, and security contacts set to an
   address the human monitors.
4. **Administrator:** one IAM user with console access only, MFA required, no access keys, the AWS
   managed `AdministratorAccess` policy plus the guardrail deny policy (plan § 4.2).
5. **Encryption:** in `us-east-2`, turn on EBS encryption by default.
6. Profile P: redeem the promotional credit on the Billing console's Credits page. Profile F: note the
   plan end date shown on the Billing home page.

**Verify:** the Billing console shows the expected plan and credit balances; the IAM credential report
shows root MFA enabled and no root access keys; `aws ec2 get-ebs-encryption-by-default` returns `true`.

**[V]** How the administrator gets short-lived CLI credentials without access keys: run Terraform in AWS
CloudShell under the MFA-authenticated console session, or use the AWS CLI's console-credential sign-in
if the installed version supports it. Choose one and record it.

## 2. Budget and credit notifications (D2)

Terraform creates these. The daily one emails when a day's usage passes $2 before credits; the planned setup uses
about $0.70. **If it arrives:** open Billing → Bills, find the service that grew, and delete what you did not plan.

1. **Notification budgets** (Billing → Budgets):
   - Monthly cost budget on spend **net of credits**, alert at $0.01 actual.
   - Monthly cost budget on **gross** spend, forecast alert at the planned monthly figure.
   - Credit-burn alerts at 50%, 75%, and 90% of the $125 allocation.
2. **Profile P only — budget action:** on the net-of-credit budget, add an action that stops
   `<instance-id>` when actual spend exceeds $1.
3. Put the checkpoint dates (days 120, 150, 165) and the teardown date in a calendar outside AWS.

**Verify:** the Budgets page lists each budget; alert subscriptions are confirmed by email. Budgets refresh
up to three times a day, so an alert can arrive hours after the spend. A budget is not a spending cap.

**[V]** The console option that includes or excludes credits from a budget's cost calculation.

## 3. Terraform state bootstrap (D2)

`infra/terraform/setup.sh plan` does this section. The manual steps are kept for reference.

1. Create the state bucket `<bucket>-tfstate` once, outside Terraform: Block Public Access on,
   versioning on, SSE-S3 default encryption, a policy that denies non-TLS requests and allows only the
   administrator.
2. Configure the S3 backend with native lock files:

```hcl
terraform {
  backend "s3" {
    bucket       = "<bucket>-tfstate"
    key          = "tripwise/prod.tfstate"
    region       = "us-east-2"
    encrypt      = true
    use_lockfile = true
  }
}
```

**Verify:** `terraform init` succeeds; `terraform plan` on an empty configuration shows no changes; a
second concurrent `plan` reports the lock.

**[V]** Confirm `use_lockfile` against HashiCorp's S3 backend documentation for the Terraform version in
use.

## 4. GitHub OIDC bootstrap and deploy role (D3)

1. Terraform creates the IAM OIDC provider for `https://token.actions.githubusercontent.com` with
   audience `sts.amazonaws.com`.
2. Determine the repository's real subject format before writing the trust policy, from the repository's
   OIDC customization settings and GitHub's documentation. Repositories created after 2026-07-15 may use
   immutable subject claims.
3. Trust policy, `StringEquals`: `token.actions.githubusercontent.com:aud` = `sts.amazonaws.com`;
   `token.actions.githubusercontent.com:sub` = the `production`-environment subject from step 2.
4. Deploy role permissions, and nothing else:
   - `ecr:GetAuthorizationToken`; push and pull actions on the two repositories.
   - `ssm:SendCommand` on the deploy document ARN and on instances tagged `tripwise:role=app`.
   - `ssm:GetCommandInvocation`, `ssm:ListCommandInvocations`.
5. In GitHub, create the `production` environment restricted to `main`. Store the role ARN as an
   environment variable (it is not sensitive). Both the build-and-push job and the deploy job declare
   `environment: production`; pull-request jobs never request an AWS role.

**Verify:** a dispatched workflow assumes the role (`aws sts get-caller-identity` prints the role ARN);
the same role receives `AccessDenied` for `ec2:RunInstances`, `ssm:GetParameter`, and `s3:DeleteObject`.

## 5. ECR (D3)

1. Repositories `tripwise-backend` and `tripwise-frontend`: private, tag immutability on.
2. Lifecycle policy: untagged images expire after 1 day; keep the 5 most recent tagged images.

**Verify:** `aws ecr describe-repositories` shows `imageTagMutability: IMMUTABLE`; pushing an existing
tag again fails.

## 6. EC2, EBS, S3 (D2–D3)

1. **Network:** one VPC, one public subnet, an internet gateway; security group `tripwise-origin` with
   **no inbound rules** until D5 and outbound TCP 443 only.
2. **Instance:** the type chosen by the selection gate (plan § 9); Amazon Linux 2023; standard CPU-credit
   mode; IMDSv2 required with a response hop limit of 1, so containers cannot reach instance credentials;
   no key pair; tag `tripwise:role=app`; an instance profile with
   `AmazonSSMManagedInstanceCore`, the CloudWatch agent policy, `s3:PutObject` on
   `arn:aws:s3:::<bucket>-backups/backups/*`, read access to `/tripwise/prod/*` parameters, and ECR pull.
3. **Volumes:** 20 GiB gp3 root; 10 GiB gp3 data volume mounted at `/srv/tripwise/data` by UUID in
   `/etc/fstab` with `nofail`, owner `10001:10001`, mode 700.
4. **Swap:** a 1 GiB swap file on the root volume.
5. **Backups bucket** `<bucket>-backups`: Block Public Access on, versioning on, SSE-S3, TLS-only policy,
   lifecycle (noncurrent versions after 30 days, current backups after 60 days).
6. **Snapshots:** a Data Lifecycle Manager policy on the data volume's tag, daily, keep 7.
7. **Elastic IP:** only at D5. Until then the instance uses an automatic public address, which costs nothing
   while it is stopped.

**Verify:** `aws ec2 describe-instances --instance-ids <instance-id> --query "Reservations[].Instances[].MetadataOptions.[HttpTokens,HttpPutResponseHopLimit]"`
returns `required` and `1`; from inside the `proxy` container, a request to `169.254.169.254` gets no
token; `aws ec2 describe-security-groups --group-names tripwise-origin` shows no ingress
rules; `findmnt /srv/tripwise/data` on the host shows the data volume.

## 7. Systems Manager access (D2)

1. Start a session: `aws ssm start-session --target <instance-id>` (needs the Session Manager plugin).
2. Send session logs to CloudWatch Logs with 14-day retention.
3. Install Docker and the Compose plugin; enable Docker at boot.

**Verify:** `aws ssm describe-instance-information` lists `<instance-id>` as `Online`; no TCP 22 rule
exists; `docker compose version` succeeds in the session.

## 8. Private staging deployment (D2)

Follow [infra/terraform/README.md](../infra/terraform/README.md): apply Terraform, then run the **Deploy
to AWS** workflow. Terraform's first-boot script installs Docker, mounts the data volume, and enables the
backup and readiness timers, so nothing is installed by hand.

1. Install the place catalogs with `deploy/aws/install-catalogs.sh` (its header has the commands). They are
   not in the repository or the images; without them every region is reported as unsupported.
2. Reach the site through an SSM port-forwarding session, never a public port.
3. Measure memory under a scripted planning workload: `docker stats --no-stream`, `free -m`, `vmstat 5`.

**Verify:** the workflow ends with `DEPLOYED <commit>`; the site opens at http://localhost:8080 through the
session; memory figures are recorded for the plan § 9 decision.

## 9. Deploy by immutable digest (D3 onward)

Run the **Deploy to AWS** workflow (`.github/workflows/deploy-aws.yml`). It accepts only a commit that is on
`main` and passed CI, builds the images if the registry lacks them, and starts the SSM deploy document. The
host checks again that the commit is on `main`, then `deploy/aws/deploy.sh`:

1. Takes a verified backup to S3. If that fails, nothing changes.
2. Reads configuration from Parameter Store (`/tripwise/prod/env/NAME` becomes `NAME`).
3. Pulls both images by digest. If that fails, the running release is untouched.
4. Starts the release, waits for health, and runs `deploy/aws/smoke.sh`, which creates no data.
5. On any failure in step 4, puts the previous release and its configuration back and reports the deploy as
   failed.

**Verify:** the workflow is green and its log ends with `DEPLOYED <commit>`. Details are in the root-only
`/var/log/tripwise/deploy-*.log` on the host. They are kept out of the workflow log because this repository,
and so its workflow logs, are public.

**Expected effect:** the site is unavailable during the restart and in-flight planning jobs are lost (§ 15).

## 10. Rollback to an earlier release

A failed deploy rolls itself back (§ 9). To go back on purpose, run the workflow again with the older
commit's SHA; the registry keeps the last five releases. If the release being undone changed the database
schema, restore its pre-deployment backup afterwards (§ 14). The accounts store uses additive migrations;
check the release notes regardless.

**Verify:** the log ends with `DEPLOYED <older commit>`.

## 11. Reboot recovery

1. `aws ec2 reboot-instances --instance-ids <instance-id>`, or observe an unplanned reboot.
2. Wait for SSM `Online`; systemd starts Docker and the stack.

**Verify:** readiness passes without intervention; a known account still signs in; a planning job created
before the reboot returns 404 (expected, § 15). If the data volume did not mount, `findmnt` shows nothing
and readiness fails: mount it, then restart the stack.

## 12. Public edge (D5; requires explicit human approval for public deployment)

1. **DNS:** create the Route 53 public hosted zone for `<your-domain>`; set the registrar's name servers
   to the zone's four name servers.
2. **Viewer certificate:** request a public ACM certificate in `us-east-1` for `<your-domain>` and
   `www.<your-domain>`; validate through DNS.
3. **Origin certificate:** create `origin.<your-domain>` → `<elastic-ip>`. Obtain the ACME DNS-01
   certificate with permissions limited to the `_acme-challenge.origin` record; install it for nginx;
   schedule renewal. **[V]** The Route 53 IAM condition keys that restrict which records can change.
4. **Origin header secret:** create it as a `SecureString` in the Parameter Store console; the deploy
   script writes it into nginx's environment; Terraform reads it for the distribution.
5. **Distribution:** origin `origin.<your-domain>`, HTTPS only; viewer HTTP redirected to HTTPS; cache
   behaviours per [plan § 18](AWS_DEPLOYMENT_PLAN.md#18-edge-route-53-cloudfront-acm-origin-restriction-caching);
   attach the custom origin header; set the origin response timeout to 60 seconds. nginx takes the visitor's address from
   the last `X-Forwarded-For` entry. Pay-as-you-go pricing: this account cannot use a flat-rate plan.
6. **Open the origin:** add the only inbound rule — TCP 443 from prefix list
   `com.amazonaws.global.cloudfront.origin-facing`.
7. Create ALIAS records for `<your-domain>` and `www.<your-domain>` → the distribution.

**Verify:**
- `curl -sI https://<your-domain>/` → `200` through CloudFront.
- `curl -sI http://<your-domain>/` → redirect to HTTPS.
- `curl -sk --max-time 5 https://<elastic-ip>/` from outside AWS → timeout.
- A request reaching nginx without the origin header → `403`.
- `/api/*` and HTML responses are never cache hits; `/_next/static/*` is a hit on repeat.

### 12a. The public edge as built (2027-01-01)

Set `domain_name`, `origin_secret` (`openssl rand -hex 32`) and `acme_email` and apply. Then:

1. Set the four `name_servers` output values as the domain's name servers at its registrar, and wait until
   `dig NS <domain>` shows them.
2. Deploy. `deploy.sh` asks Let's Encrypt for the origin certificate first (this accepts its Subscriber
   Agreement); until the name servers point at Route 53 that fails and the site stays private.
3. **Verify:** `https://<domain>` loads; `curl -sI https://origin.<domain>` without the header gets 403;
   the response has `strict-transport-security`; a sign-in from a phone shows that phone's address in the
   rate-limit logs, not CloudFront's.

The `tripwise-origin-cert` timer renews the origin certificate 30 days before it expires. **Rotate the
origin secret** by changing `origin_secret` and applying, then deploying at once: until the deploy,
CloudFront sends the new value and nginx expects the old one.

## 13. SQLite backup to S3

`deploy/aws/backup-s3.sh` runs every 6 hours (systemd timer) and before every deploy. It works
whether or not the site is running, so a fix can be deployed while it is down. It copies and verifies
`accounts.sqlite` and, once a paid model has been configured, `llm_spend.sqlite3`, using SQLite's online backup; uploads each to
`s3://<bucket>-backups/backups/` with its SHA-256 as object metadata; deletes the local copies; and publishes
`BackupSucceeded=1`. The "no backup in 8 hours" alarm watches that metric.

**Verify:** the alarm is `OK`; the administrator (the instance role cannot list) sees the newest object in
`s3://<bucket>-backups/backups/` is under 6 hours old.

## 14. SQLite restore

The host cannot read its own backups, so the administrator lends it one file for five minutes.

1. In CloudShell, choose the backup, read its checksum, and create a short-lived link:
   `aws s3api head-object --bucket <bucket>-backups --key backups/accounts-<STAMP>.sqlite --query Metadata.sha256`
   and `aws s3 presign s3://<bucket>-backups/backups/accounts-<STAMP>.sqlite --expires-in 300`.
2. In a Session Manager session as root, download it without putting the link in the shell history or
   process list: `umask 077; read -rs URL; printf 'url = "%s"\n' "$URL" | curl -fsS -K - -o /srv/tripwise/backup-staging/restore.sqlite`.
3. `/srv/tripwise/current/deploy/aws/restore.sh accounts /srv/tripwise/backup-staging/restore.sqlite <sha256>`

The script checks the file before it stops anything, moves the current database aside instead of deleting it,
and puts it back if the stack does not pass its checks on the restored one.

**The Claude spend ledger** is restored the same way with `restore.sh llm-spend`, but only if the live file was
lost. An older copy forgets recent spending, so the application would allow that amount again.

**Verify:** the script prints `RESTORED`; a known account signs in; elapsed time is recorded against the
60-minute RTO target. Delete the downloaded file and the `replaced-*` directory only after the human confirms
the restore.

**From a snapshot:** create a volume from the latest data-volume snapshot, attach it, mount it read-only at
a test path, and use its `app/accounts.sqlite` in step 3.

### 14a. PostgreSQL backup and restore (RDS, 2027-01-01)

With `TRIPWISE_DATABASE_URL` set, `backup-s3.sh` takes a `pg_dump` of the whole database instead: accounts,
trips, sessions, planning jobs, and every spend and live-search ledger (each in its own schema). It runs the
client in a container that matches the server's major version, reads the dump back with `pg_restore --list`,
refuses a dump without the `users` table, and uploads `postgres-<STAMP>.dump` with its SHA-256. S3 keeps
60 days; RDS itself keeps 1 day of automatic backups on the Free plan.

To restore, follow steps 1 and 2 above with a `postgres-<STAMP>.dump` file, then:
`/srv/tripwise/current/deploy/aws/restore.sh postgres /srv/tripwise/backup-staging/restore.dump <sha256>`

The script loads the dump into a new database first, stops the stack, renames the live database to
`tripwise_replaced_<STAMP>` and the new one to `tripwise`, and starts the stack. If the stack fails its
checks, the original database is renamed back. Nothing is dropped: once a known account signs in, drop the
replaced database from a Session Manager session with `psql`.

**Drill before launch:** restore the newest dump on staging and time it against the 60-minute target.

## 15. Lost process-local jobs (expected behaviour)

Planning jobs live in one process's memory. A restart, deploy, rollback, or reboot loses them, and their
status endpoint returns 404
([DEPLOYMENT.md § 9](DEPLOYMENT.md#9-restart-behaviour-measured-by-the-smoke-not-assumed)). Accounts,
wallets, saved trips, and planning sessions persist in SQLite. **Response:** none needed; users start the
plan again. Deploy at low traffic and tell invited users about planned windows. Frequent recurrence is a
scaling trigger (plan § 25).

## 16. Claude API key rotation and revocation (L1 onward)

**Rotation (scheduled, or on any suspicion):**

1. Create a new key in the Anthropic Console, in the TripWise workspace.
2. Update `/tripwise/prod/env/ANTHROPIC_API_KEY` in the Parameter Store console.
3. Deploy the current commit again (§ 9) so the stack reads the new value.
4. Run one bounded live plan and confirm a new ledger row.
5. Disable the old key in the Console.

**Revocation (suspected leak):** disable the key in the Console **first**, then set the application kill
switch (§ 17), then rotate. Compare the Console's usage page with the ledger for unexplained calls.

**Verify:** the old key is no longer active in the Console; the ledger shows calls only after the redeploy.

## 17. Turning Claude on and off

**On** (needs the owner's approval to spend the credit): in the Parameter Store console, create `SecureString`
parameters under `/tripwise/prod/env/`, then deploy the current commit (§ 9). `deploy/.env.example` lists the
names: `TRIPWISE_LLM_PROVIDER` = `anthropic`, `ANTHROPIC_API_KEY`, the prepaid confirmation, and the five
limits. The backend refuses to start if any is missing, and the deploy then rolls back. While the provider
is set, the deploy also starts the relay in `deploy/compose.claude.yaml`, the backend's only way out, which
reaches `api.anthropic.com` and nothing else.

**Off**, two independent ways:

1. **Provider (immediate):** disable the API key in the Anthropic Console. With auto-reload off, a zero balance
   stops calls the same way.
2. **Application:** delete the `TRIPWISE_LLM_PROVIDER` parameter and deploy the current commit. The relay is
   removed too, so the backend has no route out even if the key is still present.

With Claude off, new plans fail with a clear "not configured" message. There is no degraded plan without a
model today.

**Verify (off):** `docker ps` on the host shows no `egress` container; the ledger shows no new rows.
**Verify (on):** the `/tripwise/egress` log shows only `name="api.anthropic.com"`. Any other name is something
in the backend trying to reach another site: treat it as § 21.

## 18. Disk pressure

Trigger: the data-volume (80%) or root-volume (85%) alarm.

1. In a session: `df -h /srv/tripwise/data /` and `du -sh /srv/tripwise/data/*`.
2. Data volume: the likely cause is `/data/traces`, which is unbounded until D4. Move old trace files off
   the host; never touch `accounts.sqlite` or its journal.
3. Root volume: `docker image prune` (removes only images no container uses); check log sizes.
4. If space cannot be freed: grow the gp3 volume (`aws ec2 modify-volume --volume-id … --size …`) and
   extend the filesystem. **[V]** The filesystem type and grow command on the chosen AMI.

**Verify:** usage below the threshold; the alarm returns to `OK`.

## 19. Excessive Claude spend

Trigger: the daily-cost alarm, a ledger anomaly, or the Console balance falling faster than planned.

1. Set the application kill switch (§ 17, step 1).
2. Query the ledger by role and hour: find the route, the role, and whether `max_tokens` or repeated calls
   are responsible. The ledger holds no prompt content; do not start logging it.
3. Check for abuse: requests per account and per client address in the nginx logs.
4. Fix the quota, ceiling, prompt, or routing through a normal change; then re-enable.

**Verify:** cost per completed plan is back within the conservative scenario in the
[cost model](AWS_COST_AND_CAPACITY.md#64-per-plan-scenarios-estimated).

## 20. Origin-header secret rotation

1. Create the new value in the Parameter Store console.
2. Deploy nginx accepting **both** the old and new values.
3. Change the distribution's custom header to the new value (`terraform apply`) and wait for it to deploy.
4. Deploy nginx accepting only the new value.

**Verify:** the site serves normally; a request carrying the old value receives 403.

## 21. Compromised instance (suspected)

1. **Contain:** remove the security group's inbound rule (the site goes offline); disable the Anthropic
   key (§ 16). Keep the instance running for evidence unless it is causing spend; then stop it.
2. **Preserve:** snapshot the root and data volumes and tag them `evidence`.
3. **Rotate:** the Anthropic key, the origin-header secret, and the ACME account key.
4. **Rebuild:** launch a new instance with Terraform; restore the latest backup taken **before** the
   suspected compromise (§ 14); deploy known-good digests. Restoring from an earlier backup also discards
   any sessions created after it.
5. **Review:** CloudTrail event history, the IAM credential report, ECR digests against CI records, and
   Billing for unexplained resources.
6. **Users:** if account data may have been read, tell invited users what happened and what was exposed.

**Verify:** the new instance serves known-good digests; no unexplained resources remain; the old instance
is terminated once the human confirms the evidence is no longer needed.

## 22. Final data export before the credit period ends

Run at day 150 and again at day 165 ([cost model § 3.3](AWS_COST_AND_CAPACITY.md#32-monthly-totals)).

1. Take a fresh backup (§ 13); download it and the newest S3 object to an encrypted location outside AWS
   that the human controls.
2. Check SHA-256 and `PRAGMA integrity_check` on the downloaded copy; restore it into a local D1 stack
   ([DEPLOYMENT.md § 12](DEPLOYMENT.md#12-backups)) and sign in with a known account.
3. Export non-secret evidence: dashboard screenshots, drill timings, alarm history, the content-free usage
   ledger, Terraform outputs.
4. Offer invited users their privacy export before the end date.

**Verify:** the local restore passes smoke; evidence files are stored with the milestone report.

## 23. Full teardown

Run only after § 22 is verified and the human approves. Profile F accounts close six months after opening;
tear down earlier anyway, so nothing depends on that.

1. Disable the Anthropic key and set the kill switch.
2. Disable, then delete, the CloudFront distribution; delete the ALIAS records.
3. `terraform destroy` for the application stack. Read the plan output, which lists every resource,
   before confirming.
4. Check for anything outside Terraform: Elastic IPs, snapshots (including `evidence`), AMIs, ECR images,
   S3 objects and versions, CloudWatch log groups, Parameter Store parameters, the ACM certificate, the
   hosted zone.
5. Empty and delete the backups bucket (all versions) only after the off-AWS export is confirmed.
6. Delete the Terraform state bucket last.
7. Profile P: confirm in Billing that the forecast net of credits is $0.00, then close the account if no
   further use is planned.

**Verify:** Cost Explorer shows no new usage in the following days; Billing shows no new usage lines; the
off-AWS export still opens.
