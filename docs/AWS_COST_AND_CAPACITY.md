# AWS and Claude cost and capacity (planned — estimates, not measurements)

**Status:** PLANNED, **version 2 (2027-01-01)**. Every figure here is an estimate computed from public pricing and from the
repository's recorded fixtures. **No figure has been measured on AWS or against the Anthropic API,
and nothing here is a capacity promise.** The load test in § 9 replaces the estimates with measurements.

**Target (owner, 2027-01-01):** at least **100 people using the site at once** and **50 trip plans running at once**, on
**PostgreSQL**. Version 1 of this page (2026-10-22, revised 2026-12-29) sized the site for 50 invited accounts, 20
people at once and 2 plans at once. Those numbers were copied from background files the owner had never reviewed, and
they are removed here. Source for the AWS side: [research report, § 0](AWS_RESEARCH_REPORT.md#0-version-2-2027-01-01-re-plan-for-100-users-50-plans-at-once-and-postgresql).

| | |
|---|---|
| Pricing research date | 2026-10-22; version 2 lines rechecked on 2027-01-01 |
| Region | US East (Ohio), `us-east-2`, where the project lives. Rows marked "(us-east-1)" still need a recheck there. |
| Month | 730 hours |
| Labels | **Exact** = the rate is quoted for this region or globally · **Estimated** = AWS shows only an example rate, or the figure depends on an assumption stated beside it · **Free-Tier-dependent** = $0 only within an allowance · **Usage-dependent** = scales with traffic |

> **Verify before provisioning.** Prices change. Recompute every AWS line in the
> [AWS Pricing Calculator](https://calculator.aws/) and check the Anthropic
> [pricing page](https://platform.claude.com/docs/en/about-claude/pricing) on the day you provision.

This is the canonical cost and capacity document. The architecture is in
[AWS_DEPLOYMENT_PLAN.md](AWS_DEPLOYMENT_PLAN.md); the account profiles P (Paid plan) and F (Free plan, the owner's choice
on 2026-12-22) are defined in [§ 4 there](AWS_DEPLOYMENT_PLAN.md#4-spend-controls-and-account-profiles).

---

## 1. The chosen setup

One EC2 **`t4g.small`** (Arm, 2 vCPU, 2 GiB) running the Docker Compose stack, plus one **RDS PostgreSQL `db.t4g.micro`**
(1 GiB, PostgreSQL 16 or 17, whichever is orderable; the account offered 16.16 on 2027-01-01), behind CloudFront, on the **Free plan**: about **$33.46 a month** from credit.

- **No EKS and no ECS.** EKS charges $0.10 an hour per cluster before any server runs ($73 a month); with a NAT gateway and a
  load balancer a one-node EKS setup is about $142 a month. ECS on Fargate with a load balancer is about $96. On one host
  neither buys anything. EKS is allowed on this account, so nothing stops it being created by mistake.
- **Planning goes through a durable PostgreSQL queue.** Start with **10 plans running** and raise the cap to **50 only after the
  load test passes** (§ 9).
- **CPU credit mode `unlimited`, with an alarm.** A new T4g has no CPU credits, so 50 plans in `standard` mode would be
  throttled on day one. A server pegged for a whole month costs at most $46.72 extra; the surplus-credit alarm catches it
  within an hour.
- **The Free plan allows only 2-vCPU servers** (`t3`/`t4g` micro and small, `t8i`/`t9g` micro and small, `c7i-flex.large`,
  `m7i-flex.large`) and only `db.t3.micro` or `db.t4g.micro` databases. Backup retention above 1 day is reported refused, so
  keep a daily `pg_dump` to S3 as well. Use PostgreSQL 16 or 17: 14 goes into paid Extended Support on 2027-03-01.
- **Account check (the owner's read-only check, 2027-01-01):** `t4g.small` and `db.t4g.micro` with PostgreSQL 16.16 are
  offered in `us-east-2`. The running-vCPU quota is **16**, not the default 5 assumed earlier; RDS, CloudFront and IP
  quotas are far above one server and one database. The guardrail policy could not be read. The Free plan end date of
  2027-04-23 is what the console showed on 2026-12-22; the check did not read it again (Billing home shows it).
- **The 4 GiB Free-plan servers are not a better fit now.** `c7i-flex.large` (4 GiB) and `m7i-flex.large` (8 GiB) also
  have 2 vCPUs, so 50 plans queue about as long on each; with RDS they cost about $83.09 and $91.10 a month and use up
  the ~$200 by about 2027-03-29 and 2027-03-22. `t4g.small` running flat out for a month costs $58.98 with surplus
  credits, still less. If 2 GiB proves too small, resize late (§ 3.2) or move to Paid and `t4g.medium`.

## 2. Budgets

| Budget | Amount | Rules |
|---|---|---|
| AWS sign-up credit | $100 | Free plan; the plan ends on 2027-04-23 |
| AWS activity credits | up to $100 | Seven activities at $20, five count. **Do all five before any plan upgrade** (§ 4) |
| AWS promotional credit | ~$125 | Redeemable only on the Paid plan |
| Anthropic API credit | prepaid | API calls stop at zero balance when auto-reload is off |
| Out-of-pocket | $0 | `DEVIATIONS.md` 2026-08-02; a Paid plan needs a recorded human exception |

With the five activities done the Free-plan credit is **about $200**.

## 3. AWS monthly scenarios

### 3.1 Line items (instances running 730 hours)

Rates for EC2 below were read for `us-east-1` on 2026-10-22; version 2 rechecked the ones it uses for `us-east-2` on 2027-01-01
(`t4g.small` $0.0168/h, EBS $0.08/GB-month, IPv4 $0.005/h, Route 53 $0.50).

| Line | Quantity | Rate | Monthly | Label | Source |
|---|---|---|---|---|---|
| `t4g.small` (Linux) | 730 h | $0.0168/h | $12.264 | Exact | [EC2 On-Demand](https://aws.amazon.com/ec2/pricing/on-demand/) ¹ |
| `t3.small` (Linux) | 730 h | $0.0208/h | $15.184 | Exact | same ¹ |
| `t4g.medium` (Linux) | 730 h | $0.0336/h | $24.528 | Exact | same ¹ |
| `c7i-flex.large` (Linux) | 730 h | $0.08479/h | $61.897 | Exact | same ¹ |
| `m7i-flex.large` (Linux) | 730 h | $0.09576/h | $69.905 | Exact | same ¹ |
| RDS PostgreSQL `db.t4g.micro` (PostgreSQL 16 or 17, whichever is orderable, `us-east-2`) | 730 h | $0.016/h | $11.680 | Exact (version 2, 2027-01-01); T-class databases always run in unlimited CPU mode at $0.075 per surplus vCPU-hour | [RDS PostgreSQL pricing](https://aws.amazon.com/rds/postgresql/pricing/) |
| RDS storage (gp2/gp3) | 20 GB | $0.115/GB-month | $2.300 | Exact (version 2) | same |
| Public IPv4 (Elastic IP) | 730 h | $0.005/h | $3.650 | Exact; charged while allocated, even with the instance stopped | [VPC pricing](https://aws.amazon.com/vpc/pricing/) |
| EBS gp3 root | 20 GB | $0.08/GB-month | $1.600 | Estimated (example rate) | [EBS pricing](https://aws.amazon.com/ebs/pricing/) |
| EBS gp3 data | 10 GB | $0.08/GB-month | $0.800 | Estimated (example rate) | same |
| EBS snapshots | ~5 GB-month (7 daily, incremental) | $0.05/GB-month | $0.250 | Estimated; usage-dependent | same |
| ECR storage | ~3.3 GB (5 image pairs; assumes compressed, layer-shared storage well below the 5.45 GB uncompressed total) | $0.10/GB-month | ~$0.330 | Estimated; compressed size unmeasured | [ECR pricing](https://aws.amazon.com/ecr/pricing/) |
| CloudWatch | logs, 1 dashboard, ≤ 10 alarms, agent metrics | — | $1.000 allowance | Free-Tier-dependent; likely $0 within 5 GB logs, 10 metrics, 10 alarms, 3 dashboards | [CloudWatch pricing](https://aws.amazon.com/cloudwatch/pricing/) |
| Route 53 hosted zone | 1 | $0.50/zone-month | $0.500 | Exact; ALIAS queries to CloudFront free | [Route 53 pricing](https://aws.amazon.com/route53/pricing/) |
| CloudFront (pay-as-you-go) | ≤ 1 TB out, ≤ 10 M requests | always-free tier | $0.000 | Free-Tier-dependent; usage-dependent above it | [pay-as-you-go](https://aws.amazon.com/cloudfront/pricing/pay-as-you-go/) |
| ACM public certificate (CloudFront) | 1 | — | $0.000 | Exact | [ACM pricing](https://aws.amazon.com/certificate-manager/pricing/) |
| SSM Session Manager, Run Command, Parameter Store Standard | — | — | $0.000 | Exact | [Systems Manager pricing](https://aws.amazon.com/systems-manager/pricing/) |
| KMS (AWS managed keys) | — | — | $0.000 | Free-Tier-dependent (20,000 requests/month) | [KMS pricing](https://aws.amazon.com/kms/pricing/) |
| AWS Budgets | ≤ 2 action-enabled | — | $0.000 | Exact | [Budgets pricing](https://aws.amazon.com/aws-cost-management/aws-budgets/pricing/) |
| S3 films and pictures (planned, [media plan](AWS_MEDIA_PLAN.md)) | ~2.6 GB per release kept | $0.023/GB-month | ~$0.060 | Estimated; recheck the rate for `us-east-2`. Not in the totals below | [S3 pricing](https://aws.amazon.com/s3/pricing/) |
| S3 backups | < 1 GB | — | ≈ $0.000 | Estimated; the rate was not readable from the pricing page | [S3 pricing](https://aws.amazon.com/s3/pricing/) |

¹ The EC2 pricing page renders prices with JavaScript. These rates were read on 2026-10-22 from the
public price file that page loads (publication date 2026-10-15T19:13:16Z). Confirm them in the
calculator.

**Not in the baseline:** AWS WAF pay-as-you-go ($5.00 per web ACL-month + $1.00 per rule-month +
$0.60 per million requests, [WAF pricing](https://aws.amazon.com/waf/pricing/)) — about $8–9 per
month for three rules; a NAT gateway (AWS's example: $0.045 per hour plus $0.045 per GB in US East
(Ohio), about $33 per month before data, [VPC pricing](https://aws.amazon.com/vpc/pricing/)); an ACM
exportable origin certificate (blocked on this account, checked 2026-12-29; earlier noted at $7 per FQDN per issuance or renewal) — the fallback to the free ACME
certificate.

### 3.2 Monthly totals

Fixed lines: IPv4 3.65 + disks 2.40 + snapshots 0.25 + ECR 0.33 + S3 0.08 + DNS 0.50 = **$7.21 a month**. Runway counted from
2027-01-15 to the Free plan's end on 2027-04-23 (98 days, 3.22 months). All Calculated.

| Setup | Plan | $/month | Needed to 2027-04-23 | $200 lasts until |
|---|---|---|---|---|
| **`t4g.small` + RDS `db.t4g.micro`** (chosen) | Free | **$33.46** | $107.80 | Past 04-23, about $92 left |
| `t4g.small` + PostgreSQL on the same server | Free | $20.52 | $66.10 | Past 04-23; the only option if the activity credit never arrives |
| `c7i-flex.large` (4 GiB) + RDS micro | Free | $83.09 | — | About 2027-03-29: account suspended before the plan ends |
| `m7i-flex.large` (8 GiB) + RDS micro | Free | $91.10 | — | About 2027-03-22 |
| `c7i-flex.large` (4 GiB) + PostgreSQL on it | Free | $70.16 | $226.05 | 2027-04-11: account suspended 12 days early |
| `t4g.small` to 2027-03-15, then `c7i-flex.large` to 2027-04-23, RDS throughout | Free | — | about $171 | Past 04-23, about $29 left |
| `t4g.medium` (4 GiB) + RDS micro | Paid | $45.72 | $147.28 | Past 04-23 |
| `t4g.large` (8 GiB) + RDS `db.t4g.small` | Paid | $81.93 | $263.97 | About 2027-03-30 |
| `t4g.xlarge` (4 vCPU, 16 GiB) + RDS `db.t4g.small` | Paid | $130.98 | $421.99 | About 2027-03-02 |

Not included: CPU surplus (at most $0.064 for a fully busy server hour), film traffic above 1 TB, the load-test machine.
The ~$92 left on the chosen setup is the buffer for those.

### 3.3 Fixed fees this plan avoids

| Item | Fixed fee | Idle month |
|---|---|---|
| EKS cluster | $0.10/h ($0.60/h on extended support) | $73 ($438) |
| NAT gateway | $0.045/h + $0.045/GB | $32.85 |
| Load balancer (ALB) + 2 IPv4 | $0.0225/h + LCU + $0.01/h | ~$24 |
| Aurora Serverless v2 with a connection open | 0.5 ACU × $0.12/h | $43.80 |
| Interface VPC endpoint | $0.01/h per zone | $7.30 each |
| ElastiCache Serverless minimum | 100 MB × $0.084/GB-h | ~$6.13 |
| WAF | $5/ACL + $1/rule (from 2027-02-01: $0.01/h per protected resource) | $7.30+ |
| Secrets Manager, customer KMS key | $0.40/secret, $1/key | — (Parameter Store and AWS-managed keys instead) |
| CloudWatch alarms above 10 | $0.10 each | — (keep 10 or fewer) |

Aurora Serverless on the Free plan is capped at 4 ACU and 1 GiB of storage; Aurora DSQL is not drop-in PostgreSQL. Neither fits.

## 4. Credit activities and the Free or Paid plan

Do these now, on the Free plan, in this order. Check each one posts on the Credits page before any upgrade.

1. Set up a cost budget with AWS Budgets: $0. Use it for the real budget alerts.
2. Create a table with DynamoDB: about $0; delete the table after.
3. Create a web app with Lambda (function URL): about $0; delete the function URL after, because it is public.
4. Launch an EC2 instance and terminate it: under $0.01 with a throwaway `t4g.micro` for 10 minutes. Never use the real server.
5. Create a database with RDS: about $0.02, or make this the real `db.t4g.micro`.

Together they cost under $0.10 of credit. Spares: Bedrock playground, Amplify. Finish within 6 months of opening the account
(about 2027-04-23); activity credits expire 12 months after opening; they can never be earned after activating advanced
features, joining AWS Organizations or setting up Control Tower; leftover credit carries over on upgrade.

**Stay on the Free plan while the load test passes.** The Paid plan is needed only if the test shows 2 vCPU or 2 GiB is not
enough, or to keep the site up after 2027-04-23. Upgrading is permanent and puts a card on file; its spend limit (at least $20
or AWS's estimate) counts cost before credits, so set it above the monthly cost. Order: five activities posted → load test →
upgrade only if needed → resize.

## 5. GitHub Actions

GitHub Pro (through the Student Developer Pack) includes **3,000 Actions minutes per month** for private
repositories. Standard runner list prices are $0.006 per minute for Linux x64 and $0.005 for Linux arm64
([runner pricing](https://docs.github.com/en/billing/reference/actions-runner-pricing)); check how
included minutes are counted per runner type on that page. D1's CI has never run on GitHub, so minutes
per run are not yet measured. Images go to ECR, not GitHub Packages. Keep no payment method with a
non-zero Actions budget on the account.

## 6. Claude cost model

> **Version 2 note.** §§ 6.3–6.5 price the older multi-call design (discovery loop and critic). The
> LLM research of 2026-12-30 (brief: [LLM_RESEARCH_BRIEF.md](LLM_RESEARCH_BRIEF.md)) moved planning to two calls (Sonnet planner, Haiku explainer) and
> estimates about **$0.035 a plan typical, $0.16 bad, $0.26 at the ceiling**. One burst of 50 plans is therefore about
> **$1.74 typical, $8.04 bad, $13.03 at the ceiling**, and 50 plans running all the time would cost about $52 an hour, so
> "50 at once" is a peak the site must survive, not a steady load. All of these are estimates until L1 measures `usage`.

### 6.1 Prices (Exact, per million tokens, [pricing](https://platform.claude.com/docs/en/about-claude/pricing))

| Model | Input | 5-min cache write | Cache read | Output | Batch input / output |
|---|---|---|---|---|---|
| `claude-sonnet-5-5` | $2.00 | $2.50 | $0.10 | $10.00 | $1.00 / $5.00 |
| `claude-haiku-5-5` (prompts ≤ 100k tokens) | $0.10 | $0.125 | $0.01 | $0.50 | $0.05 / $0.25 |

Thinking tokens are billed as output. Prompt caching needs a prefix of at least 512 tokens on both models.

### 6.2 Measured payload sizes (characters, from `backend/evals/recorded/`)

| Role | Recordings | Input median / max | Output median / max | `max_tokens` (`agents/config.yaml`) |
|---|---|---|---|---|
| Intake | 22 | 1,043 / 1,308 | 373 / 397 | 2,048 |
| Planner | 3 | 10,863 / 11,642 | 1,828 / 1,831 | 2,048 |
| Critic | 11 | 14,169 / 14,208 | 2,289 / 2,289 | 1,024 |
| Explainer | 9 | 1,071 / 1,433 | 469 / 918 | 2,048 |

These were recorded with other models, carry no token counts, and the planner has only three samples.
The CP3 interview has no comparable recordings.

### 6.3 Formula

Per call: `input_tokens = characters / k + overhead`; `output_tokens = characters / k + thinking`;

`cost = Σ calls × (uncached_in × p_in + cached_in × p_read + cache_write × p_write + out × p_out) / 10⁶`

- `k` = characters per token, an **assumption, not a published figure**. Anthropic states only that
  Claude 4.7 and later tokenizers produce "approximately 30% more tokens for the same text" than earlier
  models ([pricing](https://platform.claude.com/docs/en/about-claude/pricing)). Baseline uses `k = 2.5`
  and conservative scenarios `k = 2.0`, both chosen low to bias token counts upward. L1 replaces `k`
  with measured `usage` and the token-counting endpoint.
- `overhead` = 300 tokens per call for role framing, the tool description, and structured-output
  system content (assumed).
- Routing per [plan § 22.2](AWS_DEPLOYMENT_PLAN.md#222-model-routing-fixed).
- **Call structure (from the code):** one intake call; the planner runs a bounded discovery loop per
  draft — up to 3 rounds and 6 LLM calls (`agents/discovery/contracts.py`), each call returning either a
  `SearchIntent` for the `search_places` tool or a `DraftItinerary`, with the prompt growing as
  discovered candidates are appended; at most two critic passes with one re-plan between them
  (`MAX_CRITIC_REPLAN_LOOPS = 2` in `agents/pipeline.py`), so at most two drafts; one explainer call.
  The only overall bound today is the per-request ceiling `TRIPWISE_LLM_MAX_CALLS` (default 25).
- `growth` = planner input multiplier for later discovery rounds (assumed 1.25 in conservative
  scenarios; the recorded planner sizes come from only three samples).

### 6.4 Per-plan scenarios (Estimated)

| Scenario | Assumptions | Sonnet in / out tokens | Cost per plan | Plans on $25 | Plans on $50 |
|---|---|---|---|---|---|
| **Baseline** | Median sizes; `k` 2.5; planner ×2 (one search round, one draft), critic ×1; no thinking | 15,258 / 2,378 | **$0.0546** | 458 | 916 |
| **Conservative** | Max sizes; `k` 2.0; planner ×12 (full 6-call discovery for each of two drafts, input growth 1.25), critic ×2; +1,000 thinking tokens per Sonnet call | 105,723 / 27,275 | **$0.4847** | 52 | 103 |
| **Optimized** | Baseline with 40% of Sonnet input read from cache (the stable prefix; the candidate block changes each round). Ignores the one-time write premium | 15,258 / 2,378 | **$0.0430** | 581 | 1,162 |
| Ceiling, today's bound | 25 calls (`TRIPWISE_LLM_MAX_CALLS` default): intake 1, planner 21, critic 2, explainer 1; max sizes, growth 1.25; every output at `max_tokens` | 173,909 / 45,056 | $0.8006 | 31 | 62 |
| Ceiling, planned L1 bound | 10 calls: intake 1, planner 6, critic 2, explainer 1; otherwise as above | 60,266 / 14,336 | $0.2661 | 93 | 187 |

Sonnet planner and critic calls are over 99% of cost in every scenario; the Haiku roles are below
$0.001 per plan. A prose refresh (one Haiku explainer call) costs about $0.0002. The conservative critic
output (~1,145 tokens before thinking) exceeds the critic's current `max_tokens` of 1,024, so L1 raises
that limit or the estimate is capped by truncation.

**Implication.** Discovery dominates cost. L1 lowers the per-request ceiling from 25 to 10 calls (§ 7)
and measures the real number of discovery rounds; until measured, budget on the conservative row.

### 6.5 Anthropic credit allocation ($50)

| Allocation | Amount | Expected runs (baseline / conservative) |
|---|---|---|
| Native integration and bounded live verification (L1) | $5 | Capped at 10 live runs (≈ $0.55 / $4.85) |
| Batch evaluation corpus | $10 | ≈ 366 batched baseline plans, run in small rounds |
| Controlled demo traffic | $25 | 458 / 52 |
| Acceptance and interview reserve | $10 | 183 / 21 |

Purchased Anthropic credits expire one year after purchase; check this grant's expiry in the Console.

## 7. Capacity at 100 users and 50 plans

**None of these is measured.** § 9's load test replaces them.

| Measure | Plan | Basis |
|---|---|---|
| People using the site at once | **100** | Owner's target. Pages and non-plan API calls should hold p95 under 1 s |
| Plans running at once | **10 at first, 50 after the load test** | PostgreSQL job queue; further plans wait with a visible position |
| Plans waiting | 100; a plan waiting over 10 minutes is cancelled | Above that, 503 "planner busy" with `Retry-After` |
| CPU | Unknown | 50 plans need about 25 × T seconds on 2 vCPUs, or 50 × T if the solvers hold Python's lock, where T is CPU-seconds per plan. A warm plan without a model measured about 0.5 s of CPU on a laptop (2027-01-01); T on the server is unmeasured |
| Memory | Unknown | One backend process measured about 456 MB on a laptop (2027-01-01). Plans mostly wait on outside services, so one process can run many as threads; whether 2 GiB holds 50 is what the load test decides |
| Database connections | About 112 on `db.t4g.micro`, fewer in practice | Never hold a session across a Claude call; RDS Proxy is not needed |
| Claude | 50 plans in one minute fit the Start tier with the two-call design (about 170,000 input and 135,000 output Sonnet tokens a minute against 2,000,000 and 400,000) | [Rate limits](https://platform.claude.com/docs/en/api/rate-limits), read 2027-01-01. Sudden bursts can still get 429 "ramp" errors, so start plans gradually. Check the account's tier in the Console |
| Films | 100 people opening a new city every 15 minutes use the free 1 TB in about 7.4 hours, then cost $11.60–$15.00 an hour | [Media plan § 6](AWS_MEDIA_PLAN.md#6-cost-and-limits) |
| Request timeout | CloudFront cuts a request off after 30 seconds | Plans stay "start a job, then poll" |

**What breaks first today** is the app's own settings: `main` allows 2 Claude calls at a time, 2 planning jobs in total and 20
live price searches a day for everyone together. With those, plan 50 of a burst waits about 21 minutes. § 8 lists the code
that must change.

After our own limits, the next are outside services that publish no limits: the Kiwi (flights), Trivago (hotels) and
Seats.aero (award seats) services. Kiwi has answered `rate_limited` before. OpenStreetMap's Overpass service allows about
10,000 queries and 1 GB a day with a few parallel slots per address
(its usage guide on dev.overpass-api.de), which matters when many first-time places
are planned at once.

## 8. What the code must change (not started)

Read from the code on 2027-01-01. Each row is a limit that stops 50 plans at once today.

| # | Limit today | Where |
|---|---|---|
| 1 | 2 plans at once in total, 1 per user | `api/job_manager.py` (`TRIPWISE_MAX_PLANNING_JOBS`, `TRIPWISE_MAX_PLANNING_JOBS_PER_USER`) |
| 2 | One server process; plans run as threads inside the web process | `backend/docker-entrypoint.sh` (`--workers 1`), `api/main.py` |
| 3 | 2 model calls at once, process-wide | `agents/llm_factory.py` (`TRIPWISE_LLM_MAX_CONCURRENT_DISPATCH`) |
| 4 | 20 live price searches a day for everyone together (a plan uses about 3) | `gateway/travel/mcp_readonly.py` |
| 5 | The exact card solver runs one at a time | `api/access.py` |
| 6 | Request rate limits kept in one process's memory | `api/limits.py` |
| 7 | Plan jobs kept in memory; signed-in jobs also in SQLite; an interrupted job is never resumed | `api/job_manager.py` |
| 8 | SQLite for all live state: accounts, trips, sessions and jobs (SQLAlchemy, with SQLite-only SQL in `accounts/store.py`); the AI spend ledger, live-search ledgers and evidence stores use raw `sqlite3` with `BEGIN IMMEDIATE` | `accounts/`, `agents/llm_budget.py`, `gateway/travel/mcp_readonly.py`, `gateway/**/budget.py`, `gateway/evidence/store.py` |
| 9 | Place lists from OpenStreetMap use an in-process lock, and a failed fetch is not remembered, so every plan to that place waits on the map service again | `gateway/live_places.py` |

The card knowledge base (`core/db.py`) is a read-only SQLite file built from the seeds; it stays a file in the image.

**Work, in order (estimates):**

1. **PostgreSQL for all live state, 3 to 5 days.** One `TRIPWISE_DATABASE_URL`; Alembic migrations in place of the
   hand-written schema checks; replace the SQLite-only SQL (`BEGIN IMMEDIATE`, date maths on text columns, `INSERT OR ...`);
   move the spend and live-search ledgers to the same database with row locks. CI runs the suite against a PostgreSQL
   service container.
2. **A planning queue, 2 to 3 days.** The jobs table becomes the queue (`SELECT … FOR UPDATE SKIP LOCKED` with a lease); a
   separate worker service runs plans; the web process only starts and reads jobs; an interrupted job is picked up again
   when its lease ends. The per-user limit, rate limits, the model-call gate and the place-fetch lock move to PostgreSQL.
3. **Limits sized for 50, 1 to 2 days.** A per-user daily live-search quota instead of one global 20; per-provider
   concurrency caps with back-off on 429; remember failed place fetches for a while; spend caps as in § 10.
4. **Hosting.** The setup in § 1: Compose gains a worker service and points at RDS.
5. **Load test, 1 day** (§ 9).

About 1.5 to 2 weeks in all.

## 9. Load test before launch

Use k6 ([thresholds](https://grafana.com/docs/k6/latest/using-k6/thresholds/)) with the app's `replay` Claude mode plus an
artificial delay of 30–45 s for the planner and 5–10 s for the explainer, so the test spends no Claude credit. Run from a
laptop through CloudFront, and do not download films in the test.

1. One plan alone, five times: record wall time and CPU-seconds (T).
2. 100 virtual users browsing for 30 minutes.
3. At the same time, 50 plans started within one minute; repeat with the running cap at 10, 25 and 50.
4. 75 plans: 50 run, 25 queue with correct positions, none lost. 160 plans: the extra get "planner busy".
5. Restart the API mid-test: queued jobs resume or fail cleanly.
6. Live: 5, then 10 real plans (about $0.35 typical).

**Pass:** errors under 1%; p95 under 1 s on non-plan API calls; no job lost; database connections under 70% of the maximum;
server memory under 75% with no swapping; no 429 from Claude at 10 at once.

**If it fails:** lower the running cap first. If memory is the limit, upgrade to Paid and use `t4g.medium` ($45.72 a month).
If CPU is the limit (for example T = 16 s makes a burst queue about 7 minutes), nothing on the Free plan adds CPU: that needs
Paid and `t4g.xlarge`.

## 10. Runtime limits at this size

Changes to [plan § 21](AWS_DEPLOYMENT_PLAN.md#21-public-launch-security-and-abuse-prevention). Counters that protect money
or last over a minute live in PostgreSQL; Redis (ElastiCache) and SQS are allowed but not needed at this size.

| Route or resource | Counted by | Limit (starting value) | Layer | Visitor sees |
|---|---|---|---|---|
| `POST /plan` | User | 1 running + 1 queued per user; 5 plans per user per day | FastAPI + PostgreSQL | "You already have a plan running" / "Daily plan limit reached" |
| Changes to one trip | Trip | 5 (`TRIPWISE_REFINEMENTS_PER_TRIP`; the research report suggested 3) | FastAPI + PostgreSQL | "No changes left for this trip" |
| Running plans, whole site | — | 10 at first; 50 after the load test passes | PostgreSQL job queue | "Busy, you're #N" with an estimated wait |
| Queue length, whole site | — | 100 waiting; cancel after 10 minutes | PostgreSQL | 503 "planner busy" with `Retry-After` |
| Claude calls | Whole site | At most 5 new Sonnet calls a second, then ramp | App dispatch gate | Nothing; the plan just waits |
| Claude spend | Whole site and per user | Daily cap: $2 a day while testing (about 57 typical plans), $5 on launch day (about 143); $0.50 per user per day; the Anthropic Console spend limit as a second stop | PostgreSQL ledger + Console | A labelled simpler plan without AI text |
| `/api/*`, signed in | User | 600 a minute | FastAPI | 429 with `Retry-After` |
| `/api/*`, anonymous | Real address | 10 a second, burst 20; 300 a minute | nginx + FastAPI | 429 |
| Sign-up | Address + bot check | 30 an hour per address | Clerk | Clerk's message |
| Films | Distribution bytes | Email at 10 GB an hour; stop at 30 GB an hour | Watcher + stop switch | "Films paused" picture |
| Live price searches | User | A daily quota per user (value to choose) instead of today's 20 a day for everyone | PostgreSQL | A plan without that price, labelled |

The environment file examples in `deploy/.env.example` predate this page; set these values on deploy day.

## 11. Raising limits

Change one limit at a time, after the § 9 load test passes at the new value and after at least 7 days inside its thresholds,
and recompute § 7 with the measured cost per plan. Raise the running-plan cap 10 → 25 → 50.

## 12. Decisions for the owner

| # | Decision | Recommendation | Latest sensible date |
|---|---|---|---|
| 1 | Finish the five credit activities on the Free plan | Yes, in the order in § 4 | 2027-01-15 |
| 2 | RDS `db.t4g.micro` or PostgreSQL on the server | RDS, plus a daily dump to S3; self-host if the credit does not arrive | Before D2 |
| 3 | Daily Claude cap | $2 a day while testing; $5 on launch day; the Claude credit is the real limit | Before the live test |
| 4 | Running-plan cap at launch | 10, raised to 50 only after the load test | Before launch |
| 5 | Film stop threshold | 30 GB an hour | Before D5 |
| 6 | Upgrade to Paid | Only if the load test fails, after all five credits post | 2027-03-24 |
| 7 | Live price searches per user per day, and whether to ask Kiwi, Trivago and Seats.aero about their terms before 50 parallel plans reach them | Open | Before the live test |

Also check the Anthropic tier in the Console and the Credits page for the real balance.
