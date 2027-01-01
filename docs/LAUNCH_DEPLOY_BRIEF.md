# Launch deploy brief: cardinerary.app (for Kiro, 2027-01-01)

This brief takes the merged launch work to a public site at https://cardinerary.app. Each step has
**Do**, **Check** and **Undo**. Stop at the first check that fails and report it; do not improvise
around it. The runbook ([AWS_OPERATIONS_RUNBOOK.md](AWS_OPERATIONS_RUNBOOK.md)) has the longer
background; section numbers below point there.

Rules that hold for every step:

- Region `us-east-2`; only ACM, CloudFront and Route 53 records use `us-east-1`.
- Never print, log or commit a secret. Secret values go in the AWS console (Parameter Store) or the
  git-ignored `infra/terraform/terraform.tfvars`, never on a command line or in chat.
- Never `terraform destroy`, delete the database, or remove `prevent_destroy`.
- Anything that spends money, accepts terms or makes the site public waits for the owner's yes.

## 0. Before you start (owner)

These are the owner's, not Kiro's:

1. **Merge #119** with "Create a merge commit", after changing its base branch to `main` (Edit next
   to the title). #112 to #118 are already in `main`.
2. **Sign-up is open to anyone** (owner, 2027-01-01). What protects the site is email verification
   and bot protection in Clerk (step 3), plus the per-person and site-wide limits on AI spend and
   live searches (step 5).
3. **Decide and say yes to:**
   - Claude spend: a prepaid Anthropic key with auto-reload off, and the caps in step 5.
   - The live providers' terms for a public site: Kiwi, Trivago and Seats.aero.
   - Let's Encrypt's Subscriber Agreement: the first deploy in step 6 accepts it for the origin
     certificate.
4. **cardinerary.app is registered at Name.com.** Keep its nameserver page open for step 2b.

**Check:** `git log origin/main --oneline -1` is the merge of #119; CI on `main` is green.

## 1. Variables

**Do:** on the owner's computer, at `main`, use the owner's AWS profile `kiro` for every command:
`export AWS_PROFILE=kiro AWS_REGION=us-east-2`, then `aws login --region us-east-2 --profile kiro`.
`setup.sh` and plain `terraform` commands both read `AWS_PROFILE`, so keep it exported in that shell.
Add to `infra/terraform/terraform.tfvars` (git-ignored; `setup.sh` creates it on first use):

```
domain_name = "cardinerary.app"
acme_email  = "<owner's email for certificate notices>"
```

Create `origin_secret` with `openssl rand -hex 32 > /tmp/os && chmod 600 /tmp/os`, paste the file's
contents into the tfvars as `origin_secret = "<64 hex>"` with an editor, then `shred -u /tmp/os`.

Copy Clerk's production DNS records (Clerk dashboard, production instance, Domains: the five CNAMEs
and the `_dmarc` TXT, the same ones added at Name.com) into the tfvars, names under the domain, lower
case:

```
clerk_dns_records = {
  clerk             = "frontend-api.clerk.services"
  accounts          = "accounts.clerk.services"
  clkmail           = "<as shown>"
  "clk._domainkey"  = "<as shown>"
  "clk2._domainkey" = "<as shown>"
}
txt_records = {
  _dmarc = "<as shown>"
}
```

They must be in Route 53 before the name servers move in step 2b, or Clerk's sign-in and its mail
stop the moment they do.

**Check:** `aws sts get-caller-identity` shows the owner's account; `grep -c origin_secret
terraform.tfvars` is 1; `git status` does not list the file.

**Undo:** remove the lines.

## 2. Database, edge and DNS (Terraform)

### 2a. See where AWS stands

**Do:** `infra/terraform/setup.sh plan`. It refuses any account not on the Free plan, prepares
Terraform's state bucket and shows a plan; it creates nothing else. If the plan creates
`aws_instance.app`, nothing was applied before: also follow
[infra/terraform/README.md](../infra/terraform/README.md) "First setup" steps 3–7 after step 2c.
Otherwise a server already exists.

**Check:** the plan shows no destroy or replace except budget amounts.

**Undo:** nothing changed.

### 2b. The hosted zone first

The certificate can't be validated until the registrar points at Route 53, so the zone goes first.

**Do:** in `infra/terraform`:
`terraform apply -target=aws_route53_zone.main -target=aws_route53_record.clerk -target=aws_route53_record.txt`,
read the plan (the zone, five CNAMEs, one TXT), approve. Check each one answers from Route 53 before
moving anything: `dig @$(terraform output -json name_servers | jq -r '.[0]') CNAME clerk.cardinerary.app +short`
prints Clerk's target. Then `terraform output name_servers`. At **Name.com** (the registrar): open
cardinerary.app, go to its nameservers, and replace Name.com's defaults with those four `awsdns` names. Add no records
at Name.com: from then on every record lives in Route 53 and Terraform writes them (the certificate's
validation records, the apex and `www` pointing at CloudFront, `origin.cardinerary.app`, the origin
certificate's `_acme-challenge` records and Clerk's records). Moving the name servers is what makes
this work: the apex can't point at CloudFront without Route 53, and the origin certificate proves the
domain by writing to Route 53. The hosted zone costs US$0.50 a month against the credits.

No certificate is bought: ACM issues CloudFront's for free, and Let's Encrypt issues the origin's.

**Check:** within an hour, `dig NS cardinerary.app +short` lists the four `awsdns` servers.

**Undo:** set Name.com's default name servers back; `terraform apply -destroy -target=aws_route53_zone.main`
only while nothing else uses the zone.

### 2c. Everything else

**Do:** `infra/terraform/setup.sh plan` again. Read it. Expect, besides what 2a showed: two database subnets, a
subnet group, the `tripwise-database` security group and its two rules, a parameter group, the
`aws_db_instance.main` (db.t4g.micro, 20 GB gp3, not public, single-AZ), the
`/tripwise/prod/env/TRIPWISE_DATABASE_URL` parameter, three database alarms, the ACM certificate and its
validation records, the Elastic IP and `origin.cardinerary.app`, the CloudFront rule on port 443, four
`/tripwise/prod/edge/` parameters, the `tripwise-acme` role policy, the HSTS policy, the distribution and
the apex and `www` records. Nothing should be destroyed or replaced except budget amounts. Then
`setup.sh apply`. The database takes about 10 minutes, CloudFront up to 20.

**Check:**
- `aws rds describe-db-instances --db-instance-identifier tripwise --query 'DBInstances[0].[DBInstanceStatus,DBInstanceClass,PubliclyAccessible,StorageEncrypted]'`
  → `available`, `db.t4g.micro`, `false`, `true`.
- `terraform output cloudfront_domain` prints a `*.cloudfront.net` name.
- `aws ssm get-parameters-by-path --path /tripwise/prod/edge/ --query 'Parameters[].Name'` lists four
  names (names only; never add `--with-decryption`).

**Undo:** the site is still private here. To remove the edge, set `domain_name = ""` and apply. The
database has deletion protection on purpose: leave it; it is inside the Free plan's allowance.

## 3. Clerk production instance (owner or Kiro, in the Clerk dashboard)

The Clerk application **Cardinerary** has a development instance
(`dashing-flamingo-6324.clerk.accounts.dev`, `pk_test_…`) for trying sign-in on a laptop, and a
production instance for cardinerary.app (Frontend API `https://clerk.cardinerary.app`). Production
refuses a `pk_test_` key, and the public site's security policy allows only `clerk.cardinerary.app`.

**Do:**
1. **Domains:** its DNS records are already in Route 53 (steps 1 and 2b). Press Verify.
2. **Sessions → Customize session token:**
   `{"email": "{{user.primary_email_address}}", "email_verified": "{{user.email_verified}}"}`.
   Without these the backend refuses every sign-in on purpose.
3. **Restrictions → Sign-up mode: Public** (anyone can sign up). Turn on **Block disposable email
   addresses** there if the plan offers it.
4. **User & authentication → Email:** email address required, **Verify at sign-up** on. The backend
   refuses any account whose email isn't verified, so this must stay on.
5. **Attack protection:** **Bot sign-up protection** on (Cloudflare's check, which the site's security
   policy already allows).
6. **Paths:** sign-in URL `https://cardinerary.app/sign-in`.

**Check:** Clerk shows every DNS record verified; `dig CNAME clerk.cardinerary.app +short` answers.

**Undo:** remove the records from the tfvars and apply; the instance stays in Clerk. To close sign-up
in a hurry, set the sign-up mode to Restricted: existing people still sign in.

## 4. Sign-in settings (Parameter Store console, SecureString, `/tripwise/prod/env/`)

| Name | Value |
|---|---|
| `TRIPWISE_AUTH_PROVIDER` | `clerk` |
| `TRIPWISE_CLERK_PUBLISHABLE_KEY` | `pk_live_Y2xlcmsuY2FyZGluZXJhcnkuYXBwJA` (public; production instance) |
| `TRIPWISE_CLERK_JWT_KEY` | API keys → JWT public key, PEM; line breaks written as `\n` |
| `TRIPWISE_CLERK_ISSUER` | `https://clerk.cardinerary.app` (must match the host the key names) |
| `TRIPWISE_CLERK_AUTHORIZED_PARTIES` | `https://cardinerary.app,https://www.cardinerary.app` |

Clerk's secret key (`sk_live_…`) is not needed anywhere: the backend checks tokens with the public
key alone. Don't put it in Parameter Store, and never paste it into a chat.

**Check:** the five names appear under `/tripwise/prod/env/`. The backend refuses to start with any
missing or malformed, and the deploy then rolls itself back, so step 6 is the real check.

**Undo:** delete `TRIPWISE_AUTH_PROVIDER` and deploy: sign-in goes back to the site's own form.

## 5. Capacity, Claude and live prices (Parameter Store, same path)

Set only what the owner said yes to in step 0. With sign-up open to anyone, these limits are what
bound the cost of a stranger or a script: `TRIPWISE_LLM_PAID_PLANS_PER_USER_PER_DAY` and
`TRIPWISE_LIVE_SEARCHES_PER_PERSON_PER_DAY` per person, and the per-day, per-month and lifetime AI
caps plus `TRIPWISE_LIVE_SEARCHES_PER_DAY` for the whole site. Set every one; none is optional on the
public site.

| Name | Value | Why |
|---|---|---|
| `TRIPWISE_WEB_WORKERS` | `2` | Two backend processes sharing the database |
| `TRIPWISE_ANONYMOUS_PLANNING` | `off` | Required with more than one process |
| `TRIPWISE_MAX_PLANNING_JOBS` | `10` | Raise toward 50 only after a load test |
| `TRIPWISE_LLM_PROVIDER` | `anthropic` | AI in the interview, chat and planner |
| `ANTHROPIC_API_KEY` | the prepaid key | Enter in the console only |
| `TRIPWISE_ANTHROPIC_PREPAID_NO_OVERAGE_CONFIRMED` | `1` | Only if auto-reload is off |
| `TRIPWISE_LLM_CAP_PER_PLAN_MICRO_USD`, `…_PER_DAY_…`, `…_PER_MONTH_…`, `…_LIFETIME_…`, `TRIPWISE_LLM_PAID_PLANS_PER_USER_PER_DAY` | the owner's caps | `deploy/.env.example` section 4 has the defaults |
| `TRIPWISE_GATEWAY_LIVE_ENABLED` | `1` | Lets plans ask live sources |
| `TRIPWISE_KIWI_LIVE_ENABLED`, `TRIPWISE_TRIVAGO_LIVE_ENABLED`, `TRIPWISE_SEATS_AERO_LIVE_ENABLED` | `1` | Only those whose terms the owner accepted |
| `TRIPWISE_LIVE_SEARCHES_PER_DAY` | `900` | Site-wide, all three services together: 100 people × 9 each. Seats.aero's free access allows 1,000 a day from one server address; Kiwi and Trivago publish no limit |
| `TRIPWISE_LIVE_SEARCHES_PER_PERSON_PER_DAY` | `9` | About three plans per person |

**Check:** the names are present. The backend refuses Tripadvisor, Gondola and Open-Meteo in
production; do not set them.

What is known about the live services (read 2027-01-01):
- **Seats.aero:** its free access reports 1,000 requests a day per address (its own capability answer,
  captured 2026-11-27). Its terms need written permission for any commercial use of its data, require
  a visible credit with a link to seats.aero, and allow no flights more than 60 days out to be shown
  (the app already stops at 60).
- **Kiwi:** no published limit or key. Its website terms bar commercial use, and it has been reported
  refusing some cloud servers' addresses with 403. A refusal trips the circuit breaker, and plans
  finish with a note.
- **Trivago:** free and keyless by its own page; no published limit; full terms not readable by a
  script.

Raise `TRIPWISE_LIVE_SEARCHES_PER_DAY` above 900 only after a written answer from the services, because
past Seats.aero's 1,000 a day its searches are refused for the rest of the day.

**Undo:** a provider: set `TRIPWISE_<NAME>_KILL_SWITCH=1` and deploy (it always wins). Claude: disable
the key in the Anthropic Console (immediate), or delete `TRIPWISE_LLM_PROVIDER` and deploy (runbook § 17).

## 6. Deploy

**Do:** run the **Deploy to AWS** workflow from `main` (runbook § 9). It takes a backup, renders the
settings, fetches the RDS certificate bundle, asks Let's Encrypt for the origin certificate (this
accepts its Subscriber Agreement), starts the release, migrates the database, and runs
`deploy/aws/smoke.sh`, which now knows the Clerk sign-in.

**Check:** the log ends with `DEPLOYED <commit>`. If it says the origin certificate failed, the name
servers from step 2b are not live yet: wait and run the workflow again. The site stays private until
then.

**Undo:** a failed deploy restores the previous release by itself. To go back later, run the workflow
with the older commit (runbook § 10).

## 7. Public checks

From any computer:

1. `curl -sI https://cardinerary.app/` → `200`, with `strict-transport-security`.
2. `curl -sI http://cardinerary.app/` → redirect to `https://`.
3. `curl -sI https://origin.cardinerary.app/` → `403` (no secret header).
4. `curl -s https://cardinerary.app/api/auth/config` → `{"provider":"clerk",…}`.
5. `curl -s https://cardinerary.app/api/health/ready` → ready.
6. In a browser: sign up with a real email, confirm the code, land signed in; `/account` shows the
   email. Plan one trip from a US, Indian or UAE city; it finishes with live prices or a clear note.
7. Sign out and back in. Delete the test account from `/account`, then delete the same user in
   Clerk's dashboard (deleting here does not delete the Clerk user).
8. The CloudWatch log group `/tripwise/egress` shows only these names: `api.anthropic.com`,
   `mcp.kiwi.com`, `mcp.trivago.com`, `seats.aero`, `overpass-api.de`, `overpass.kumi.systems` and
   `query.wikidata.org` (database connections carry no name). Anything else: runbook § 21.

**Undo:** to take the site private again at once, disable the CloudFront distribution in the console.

## 8. Backups and the restore drill

**Do:** in a Session Manager session, `sudo systemctl start tripwise-backup.service`; then follow runbook § 14a on a copy: restore the
newest `postgres-<STAMP>.dump` with `restore.sh postgres …` and time it.

**Check:** the backup log ends with the upload and its SHA-256; the restore finishes, the test sign-in
works, and the time is under 60 minutes. Drop `tripwise_replaced_<STAMP>` only after that sign-in works.

**Undo:** `restore.sh` renames the original back by itself when the stack fails its checks.

## 9. Certificate renewal on a server that existed before today

The daily `tripwise-origin-cert` timer is installed by the first-boot script, so a server created
before today lacks it. Every deploy also renews a certificate that is within 30 days of expiry, so
this matters only if nobody deploys for about two months.

**Do (quiet time, owner's yes):** `terraform apply -replace=aws_instance.app`, then deploy. The data
volume and the database are kept; the site is down for a few minutes.

**Check:** `systemctl list-timers tripwise-origin-cert.timer` shows the next run.

**Undo:** none needed; the previous server's data volume is reattached.

## Trying Clerk sign-in on a laptop

Use the development instance, never the production one, in the backend's local environment:

```
TRIPWISE_AUTH_PROVIDER=clerk
TRIPWISE_CLERK_PUBLISHABLE_KEY=pk_test_ZGFzaGluZy1mbGFtaW5nby02MzI0LmNsZXJrLmFjY291bnRzLmRldiQ
TRIPWISE_CLERK_ISSUER=https://dashing-flamingo-6324.clerk.accounts.dev
TRIPWISE_CLERK_AUTHORIZED_PARTIES=http://localhost:3000
TRIPWISE_CLERK_JWT_KEY="<development instance → API keys → JWT public key, PEM, line breaks as \n>"
```

Add the two custom session-token claims from step 3 to the development instance too.

## Not done yet (known gaps)

- Plans still run inside the web process: a deploy or crash stops the plans in progress.
- 100 people and 50 plans at once is a target, not a measurement. The server is still one
  t4g.small with standard CPU credits; keep `TRIPWISE_MAX_PLANNING_JOBS` at 10 until a load test.
- Deleting an account does not delete the Clerk user.
- The CSP allows Clerk only at `clerk.cardinerary.app`; a different Frontend API host needs a change
  in `deploy/aws/common.sh`.
