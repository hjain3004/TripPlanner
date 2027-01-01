# TripWise on AWS: hosting, sign-in and launch research

Version 1: Dec 30, 2026. **Version 2: Jan 1, 2027** (section 0), for 100 users and 50 trip plans at once on PostgreSQL. Written by a research agent from [the brief](AWS_RESEARCH_BRIEF.md). **Research, not decisions:** what was
checked and accepted is in [the deployment plan, § 0](AWS_DEPLOYMENT_PLAN.md#0-version-2-on-2027-01-01-100-users-50-plans-at-once-postgresql). Section 0 replaces sections 1–12 wherever the two differ.

## 0. Version 2 (2027-01-01): re-plan for 100 users, 50 plans at once and PostgreSQL

Run one `t4g.small` EC2 server (2 vCPU, 2 GiB) plus an RDS PostgreSQL `db.t4g.micro` on the Free plan, about **$33.46 a month** from credit, and prove 100 users and 50 plans with a load test before launch. No EKS, no ECS: on one server they only add fixed fees. Version 1 (sections 1–12 below) assumed 50 accounts, 20 people at once and 2 plans at once, numbers copied from background files the owner had never reviewed. Section 0 replaces them wherever the two differ.

Same rules as version 1: official sources, read on 2027-01-01 unless noted, prices for `us-east-2` from the AWS Price List files. Evidence is in the research worker files `F1-aws-at-new-size.md` and `F2-capacity-limits.md` (kept outside this repository). Nothing here has been tested.

### 0.1 What changed from version 1

| Topic | Version 1 (2026-12-30) | Version 2 (2027-01-01) |
| --- | --- | --- |
| Target | 50 accounts, 20 at once, 2 plans at once | **100 users at once, 50 plans at once** |
| Database | SQLite, hourly backup | **PostgreSQL on RDS `db.t4g.micro`** (PostgreSQL 17) |
| Backend processes | Exactly one | Several become possible; job queue and counters move to PostgreSQL |
| Monthly cost (always on) | $19.48 | **$33.46** |
| Credit | $100 | \~$200 once the five activities are done |
| CPU credit mode | `standard` | **`unlimited` with an alarm**, because a new T4g has no CPU credits and 50 plans would be throttled on day one |
| Planning slots | 2 in total | A durable queue; start at **10 running**, raise to 50 only after the load test |
| Claude daily cap | $0.21 | Cannot cover one 50-plan burst ($1.74 typical); your choice (0.8) |
| Film alarm | 600 GB a day | **30 GB an hour**: 100 people can use the free 1 TB in about 7 hours |
| Background “guardrail” policy | Blocks RDS and names `us-east-1` | Must allow RDS and name `us-east-2` |

### 0.2 EC2, ECS or EKS?

**EC2, with Docker Compose as today.** EKS charges **$0.10 an hour per cluster** before any server runs: $73 a month ([EKS pricing](https://aws.amazon.com/eks/pricing/), copy of 2026-12-31). That alone explains most of your earlier $150 (Calculated: two months × $73 = $146). EKS setups also commonly add a NAT gateway and a load balancer (Likely), each another fixed fee. This account would allow EKS (`eks:*` is in the Free plan’s allow list, Confirmed), so nothing would stop the same thing happening again.

| Option | Monthly, always on | Fixed fees before any traffic | Fit for this app |
| --- | --- | --- | --- |
| **EC2 `t4g.small` + RDS micro** | **$33.46** | Server, database, one IPv4 address, disks, DNS zone | Good: one host, Compose already written |
| ECS on EC2 (same server) | \~$33.46 | Same; ECS itself adds no fee on EC2 (Likely) | Works, but more parts for one host; learning value only |
| ECS on Fargate (2 vCPU, 8 GB Arm) + load balancer | \~$96 (68.07 + ALB \~24 + IPv4 3.65) | Tasks, load balancer, IPv4 per zone | Poor: 3× the cost, and Fargate is allowed but not needed |
| EKS, one small node | \~$142 (73 + 12.26 + NAT 32.85 + ALB \~24) | Cluster fee, node, NAT, load balancer | Poor: the cluster fee alone is twice the whole plan |

**Every fixed fee, so nothing burns credit while idle** (us-east-2, Confirmed prices; “idle month” = 730 hours with no traffic):

| Item | Fixed fee | Idle month | In this plan? |
| --- | --- | --- | --- |
| EKS cluster | $0.10/h ($0.60/h on extended support) | $73 ($438) | **No** |
| NAT gateway | $0.045/h + $0.045/GB | $32.85 | **No** |
| Load balancer (ALB) + 2 IPv4 | $0.0225/h + LCU + $0.01/h | \~$24 | **No** |
| Aurora Serverless v2 with a connection open | 0.5 ACU × $0.12/h | $43.80 | **No** |
| Interface VPC endpoint | $0.01/h per zone | $7.30 each | **No** |
| ElastiCache Serverless minimum | 100 MB × $0.084/GB-h | \~$6.13 | **No** |
| WAF | $5/ACL + $1/rule (from 2027-02-01: $0.01/h per protected resource) | $7.30+ | **No** |
| Secrets Manager, customer KMS key | $0.40/secret, $1/key | — | **No** (Parameter Store, AWS-managed keys) |
| EC2 `t4g.small` | $0.0168/h while running | $12.26 | Yes |
| RDS `db.t4g.micro` | $0.016/h while running | $11.68 | Yes |
| Public IPv4 address | $0.005/h, in use or idle | $3.65 | Yes, one |
| EBS 30 GB + RDS storage 20 GB | $0.08 and $0.115 per GB-month, even when stopped | $4.70 | Yes |
| Route 53 hosted zone | $0.50/month | $0.50 | Yes |
| CloudWatch alarms above 10 | $0.10 each | — | Keep 10 or fewer |

### 0.3 What the Free plan allows at this size

- **EC2: only 2-vCPU types.** The eligible list is `t3.micro`, `t3.small`, `t4g.micro`, `t4g.small`, `t8i`/`t9g` micro and small, `c7i-flex.large` (4 GiB) and `m7i-flex.large` (8 GiB) ([EC2 Free Tier](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html)). Other types are refused with “not eligible for Free Tier” (Likely, strong: EC2’s own error text and user reports; AWS’s docs do not say it). So `t4g.medium` and anything with 4 vCPU need the Paid plan. On the Free plan a bigger box buys memory, not more CPU.
- **RDS PostgreSQL: only `db.t3.micro` or `db.t4g.micro`** (1 GiB) on the Free plan (Confirmed, [RDS Free plan](https://aws.amazon.com/rds/free/)). Bigger classes are refused (Likely, user reports). Backup retention above **1 day** is reported refused (Likely), so keep your own `pg_dump` to S3 as well.
- **Aurora Serverless** is capped at 4 ACU and 1 GiB of storage per cluster; **Aurora DSQL** is free up to 100,000 DPU and 1 GiB but is not drop-in PostgreSQL (3,000 rows per transaction, one DDL per transaction, no `TRUNCATE`). Neither fits.
- **Use PostgreSQL 16 or 17.** PostgreSQL 14 goes into paid Extended Support on 2027-03-01, about $146 a month extra on 2 vCPU (Calculated from [RDS PostgreSQL pricing](https://aws.amazon.com/rds/postgresql/pricing/)).
- **RDS T-class databases always run in unlimited CPU mode** at $0.075 per surplus vCPU-hour. A runaway query pegging it all month would cost $98.55 (Calculated). Add an RDS CPU alarm.

### 0.4 The five credit activities: do them now, in this order

There are 7 activities at $20 each; at most $100 can be earned, so five count ([earning credits](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans-activities.html), copy of 2027-01-01). Your deployment plan names only the Bedrock one, so it covers them only in part.

1. **Set up a cost budget with AWS Budgets:** $0. Use it for the real budget alerts.
2. **Create a table with DynamoDB:** about $0 (always free); delete the table after.
3. **Create a web app with Lambda (function URL):** about $0; delete the function URL after, because it is public.
4. **Launch an EC2 instance and terminate it:** under $0.01 with a throwaway `t4g.micro` for 10 minutes. It must be **terminated**, so never use the real server.
5. **Create a database with RDS:** about $0.02, or make this the real `db.t4g.micro`.

All five cost under $0.10 of credit (Calculated). Spares: Bedrock playground, Amplify. Rules: finish within 6 months of opening the account (about 2027-04-23); activity credits expire 12 months after opening; they can be earned on the Paid plan too, but **never after activating advanced features, joining AWS Organizations or setting up Control Tower**; leftover credit carries over on upgrade (all Confirmed). **Finish all five on the Free plan and check each one posts on the Credits page before any upgrade.**

### 0.5 What breaks first at 50 plans at once

1. **The app’s own settings.** On `main`, the code allows 2 Claude calls at a time and 2 planning jobs in total. With those, plan 50 waits about 21 minutes (Calculated, assuming 40 s planner and 10 s explainer calls). These are settings; the code review covers them.
2. **Anthropic’s usage tier.** Tiers are now Evaluation, Start, Build and Scale, and “There’s no deposit or purchase that moves you up” ([rate limits](https://platform.claude.com/docs/en/api/rate-limits), read 2027-01-01). Evaluation limits are not published; check your tier in the Console. At Start, 50 plans in one minute fit the two-call design (about 170,000 input and 135,000 output Sonnet tokens a minute against 2,000,000 and 400,000). The old multi-call design does not. Sudden bursts can still get 429 “ramp” errors, so start plans gradually.
3. **Claude money.** One burst of 50 plans costs $1.74 typical, $8.04 bad, $13.03 at the ceiling. Fifty plans running all the time would cost about $52 an hour, so “50 at once” can only be a peak the site survives (Calculated from the LLM research’s per-plan figures).
4. **Film traffic.** 100 people opening a new city every 15 minutes use the free 1 TB in about 7.4 hours, then cost $11.60–$15.00 an hour (Calculated).
5. **Database connections**, if each plan holds a session during its Claude call. `db.t4g.micro` allows about 112 connections by AWS’s formula, fewer in practice. Never hold a session across a Claude call. RDS Proxy is not needed.
6. **CPU.** 50 plans need about 25 × T seconds on 2 vCPUs, or 50 × T if the solvers hold Python’s GIL, where T is CPU-seconds per plan. T has never been measured.
7. **Memory.** Unmeasured. It decides between 2 and 4 GiB.

CloudFront cuts off requests after 30 seconds, so plans must stay “start a job, then poll”.

### 0.6 Rate limits and abuse protection at this size

Changes to section 5, D4; everything else there stands.

| Route or resource | Counted by | Limit (starting value) | Layer | Visitor sees |
| --- | --- | --- | --- | --- |
| `POST /plan` | User ID | 1 running + 1 queued per user; 5 plans per user per day | FastAPI + PostgreSQL | “You already have a plan running” / “Daily plan limit reached” |
| Refinements of one plan | Plan ID | 3 per plan | FastAPI + PostgreSQL | “No refinements left for this plan” |
| Running plans, whole site | — | 10 at first; 50 after the load test passes | PostgreSQL job queue (`SELECT … FOR UPDATE SKIP LOCKED`) | “Busy, you’re #N” with an estimated wait |
| Queue length, whole site | — | 100 waiting; cancel after 10 minutes | PostgreSQL | 503 “planner busy” with `Retry-After` |
| Claude calls | Whole site | At most 5 new Sonnet calls a second, then ramp | App dispatch gate | Nothing; the plan just waits |
| Claude spend | Whole site and per user | Daily cap (your choice, 0.8); $0.50 per user per day; Anthropic Console spend limit as a second stop | PostgreSQL ledger + Console | A labelled simpler plan without AI text |
| `/api/*`, signed in | User ID | 600 a minute | FastAPI | 429 with `Retry-After` |
| `/api/*`, anonymous | Real address | 10 a second, burst 20; 300 a minute | nginx + FastAPI | 429 |
| Sign-up | Address + bot check | 30 an hour per address (a class can join together) | Clerk | Clerk’s message |
| Films | Distribution bytes | Email at 10 GB an hour; stop at 30 GB an hour | Watcher + stop switch | “Films paused” picture |

Counters that protect money or last over a minute go in PostgreSQL. Redis (ElastiCache) and SQS are allowed but not needed at this size.

### 0.7 Cost and how long $200 lasts

Fixed lines as version 1: IPv4 3.65 + disks 2.40 + snapshots 0.25 + ECR 0.33 + S3 0.08 + DNS 0.50 = $7.21 a month. Runway counted from 2027-01-15 to the Free plan’s end on 2027-04-23 (98 days, 3.22 months). All Calculated.

| Setup | Plan | $/month | Needed to 2027-04-23 | $200 lasts until |
| --- | --- | --- | --- | --- |
| **`t4g.small` + RDS `db.t4g.micro`** | Free | **$33.46** | $107.80 | Past 04-23, about $92 left |
| `t4g.small` + PostgreSQL on the same server | Free | $20.52 | $66.10 | Past 04-23; **the only option if the activity credit never arrives** |
| `c7i-flex.large` (4 GiB) + PostgreSQL on it | Free | $70.16 | $226.05 | 2027-04-11: account suspended 12 days early |
| `t4g.medium` (4 GiB) + RDS micro | Paid | $45.72 | $147.28 | Past 04-23 |
| `t4g.large` (8 GiB) + RDS `db.t4g.small` | Paid | $81.93 | $263.97 | About 2027-03-30 |
| `t4g.xlarge` (4 vCPU, 16 GiB) + RDS `db.t4g.small` | Paid | $130.98 | $421.99 | About 2027-03-02 |

Not included: CPU surplus (at most $0.064 a fully busy hour on the server), film traffic above 1 TB, the load-test machine. The \~$92 left on the recommended setup is the buffer for those.

### 0.8 Free or Paid plan

**Stay Free while the load test passes.** The Paid plan is needed only if the test shows 2 vCPU or 2 GiB is not enough, or to keep the site up after 2027-04-23. Upgrading is permanent and puts a card on file; the spend limit (at least $20 or AWS’s estimate) counts cost before credits, so set it above the monthly cost; near the limit AWS blocks new resources and Lambda calls (Confirmed, version 1 section 2). The \~$125 promotional credit works only on Paid. **Order:** all five activities posted → load test → upgrade only if needed → resize.

### 0.9 Load test before launch

Use k6 ([thresholds](https://grafana.com/docs/k6/latest/using-k6/thresholds/)) with the app’s `replay` Claude mode plus an artificial delay of 30–45 s for the planner and 5–10 s for the explainer, so the test spends no Claude credit. Run from your laptop through CloudFront, and do not download films in the test.

1. One plan alone, five times: record wall time and CPU-seconds (T).
2. 100 virtual users browsing for 30 minutes.
3. At the same time, 50 plans started within one minute; repeat with the cap at 10, 25 and 50.
4. 75 plans: 50 run, 25 queue with correct positions, none lost. 160 plans: the extra get “planner busy”.
5. Restart the API mid-test: queued jobs resume or fail cleanly.
6. Live: 5, then 10 real plans (about $0.35 typical).

**Pass:** errors under 1%; p95 under 1 s on non-plan API calls; no job lost; database connections under 70% of the maximum; server memory under 75% with no swapping; no 429 from Claude at 10 at once.

### 0.10 Trying to disprove the pick

- **“2 GiB is too small for 50 plans.”** Not disproved; nothing is measured. The capacity worker recommended 4 GiB (`t4g.medium`), but the Free plan Likely refuses it. If memory fails: lower the running cap first, then upgrade to Paid and use `t4g.medium` ($45.72/month).
- **“PostgreSQL on the server is cheaper than RDS.”** True: $20.52 against $33.46. RDS keeps the database apart from solver CPU bursts, patches itself and is good interview material, but on the Free plan its backups reportedly keep only 1 day, so you need your own dumps anyway. If the activity credit does not arrive, self-host.
- **“2 vCPU cannot run 50 solves.”** Possible if T is large: with T = 16 s, a burst queues about 7 minutes. Nothing on the Free plan adds CPU; that needs the Paid plan and `t4g.xlarge`.
- **“`unlimited` credits can overspend.”** A pegged server for a whole month costs at most $46.72 extra. The alarm on surplus credits catches it within an hour.
- **“50 at once is the wrong goal.”** The money caps limit the site long before the servers do. A cap of 10–20 running plans with a visible queue would serve 100 people almost as well; raise to 50 to prove it, not to run it all day.

### 0.11 Decisions for you (version 2)

| # | Decision | My recommendation | Latest sensible date |
| --- | --- | --- | --- |
| 1 | Finish the five credit activities on the Free plan | Yes, in the order in 0.4 | 2027-01-15 |
| 2 | RDS `db.t4g.micro` or PostgreSQL on the server | RDS, plus your own daily dump to S3; self-host if the credit does not arrive | Before D2 |
| 3 | Daily Claude cap | $2 a day during testing (57 typical plans); $5 on launch day (143 plans); your Claude credit is the real limit | Before the live test |
| 4 | Running-plan cap at launch | 10, raised to 50 only after the load test | Before launch |
| 5 | Film stop threshold | 30 GB an hour | Before D5 |
| 6 | Upgrade to Paid | Only if the load test fails, after all five credits post | 2027-03-24 |

**Also check:** your Anthropic tier in the Console, and the Credits page for the real balance.

### 0.12 Your account check (2027-01-01) and the 4 GiB servers

Your read-only check of the real account (your own tool, 2027-01-01) shows the pick fits the Free plan. Nothing in it forces the Paid plan.

- **Offered in `us-east-2`:** `t4g.small` and `db.t4g.micro` with PostgreSQL 16.16. PostgreSQL 17 was not reported, so use 16 unless 17 shows as orderable.
- **Quotas:** 16 running vCPU, not the default 5 assumed earlier. RDS, CloudFront and IP quotas are far above what one server and one database need.
- **Alarms:** readable in both regions; creating one was not tested. The AWS policy for this account type allows only read-only CloudWatch in `us-east-1` (version 1, D0), so the traffic watcher in `us-east-2` stays. Creating and deleting one test alarm in `us-east-1` would settle it at $0; that step is yours.
- **Guardrail policy:** could not be read. Confirm it allows RDS and names `us-east-2` before building.
- **Free plan end date:** AWS ends the Free plan six months after the account opened, or earlier when credits run out (Confirmed, [free account plans](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html), read 2027-01-01). The date 2027-04-23 is what your console showed on 2026-12-22, as your deployment plan records; the account check did not read it. The Billing home page shows it.

**Is a 4 GiB Free-plan server a better fit? Not now.** Prices from the [AWS Price List for EC2](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/current/us-east-2/index.json), `us-east-2`, file published 2026-12-29, read 2027-01-01. Monthly totals include RDS `db.t4g.micro`, its storage and the $7.21 of fixed lines (Calculated).

|  | `t4g.small` | `c7i-flex.large` | `m7i-flex.large` |
| --- | --- | --- | --- |
| vCPU, memory | 2, 2 GiB | 2, 4 GiB | 2, 8 GiB |
| CPU | Arm; 20% baseline, full speed with paid surplus at $0.04 per vCPU-hour | x86; 40% baseline, full speed 95% of each day, no surplus charge ([instance types](https://docs.aws.amazon.com/ec2/latest/instancetypes/instance-types.html)) | Same as `c7i-flex.large` |
| Price per hour | $0.0168 | $0.08479 | $0.09576 |
| Month with RDS | **$33.46** | $83.09 | $91.10 |
| $200 lasts until | Past 2027-04-23, about $92 left | About 2027-03-29 | About 2027-03-22 |

- All three have 2 vCPUs, so 50 solves queue about as long on each. The flex servers add memory, not CPU.
- `t4g.small` running flat out for a whole month costs $58.98 with surplus, still less than `c7i-flex.large`.
- Either flex server kept to 2027-04-23 runs out of credit first, and the account is suspended.
- Flex servers are x86, so the images need an `amd64` build as well as Arm.
- **If the load test shows 2 GiB is too small,** resize late: `t4g.small` to 2027-03-15, then `c7i-flex.large` to 2027-04-23, costs about $171 with RDS (Calculated), leaving about $29 for films and surplus. The other way is the Paid plan with `t4g.medium` at $45.72 a month.

**Changes to this repository's docs (made in the same pull request):**

1. `AWS_DEPLOYMENT_PLAN.md`, the guardrail list (§ near line 256): it still denies RDS and every Region but `us-east-1`. Allow RDS `db.t4g.micro` and name `us-east-2`; keep EKS, NAT gateways, load balancers and ElastiCache denied.
2. `AWS_DEPLOYMENT_PLAN.md`, line 382: “would consume the credit in under two months” holds only for $100. On $200, `c7i-flex.large` lasts to about 2027-03-29 with RDS, or 2027-04-11 with PostgreSQL on the server. Add the late resize.
3. `AWS_DEPLOYMENT_PLAN.md`, line 101: “No alarm can be created in `us-east-1`” should read “Likely cannot (AWS allows read-only CloudWatch there); not tested”.
4. PostgreSQL version: the docs say 17; your check confirmed 16.16. Write “16 or 17, whichever is orderable”.
5. Add the 16-vCPU quota where quotas are listed.

## 1. One-page answer

*Version 1 (2026-12-30). Section 0 replaces the size, database, cost, CPU credit mode and film alarm below.*

Launch TripWise on one small AWS server behind CloudFront, with the films in a private S3 bucket and Clerk for sign-in. AWS costs you $0 out of pocket until 2027-04-23, because the $100 credit pays. The only new spending is a domain, about $11 a year, and that needs your approval.

Everything here was read, not tested. Six research passes (five builders and one reviewer who tried to break the results) read about 300 pages on 2026-12-30. Labels: **Confirmed** (official page read today), **Calculated** (sum shown), **Likely** (indirect evidence), **Unknown** (says how to find out).

### The recommended setup

- **Server:** one EC2 `t4g.small` (Arm, 2 vCPU, 2 GiB) in `us-east-2`, running your three containers as today. Set its CPU credit mode to `standard`, because the default (`unlimited`) can add up to $46.72 a month.
- **Front door:** CloudFront in front of everything, with a free ACM certificate requested in `us-east-1`. Films and pictures under `/media/*` come straight from a private S3 bucket.
- **Origin lock:** keep the existing plan. The server has a public IPv4 address but accepts only CloudFront’s address list plus a secret header, and holds a free Let’s Encrypt certificate. A fully private server (CloudFront VPC origin) is an optional upgrade after a one-hour test.
- **Sign-in:** Clerk, used **only in the browser**. FastAPI checks every request offline with Clerk’s public key. Invite-only mode for about 50 people. The Next.js server does no Clerk work, so the containers keep their no-internet rule.
- **Data:** SQLite on its own disk, backed up to S3 every hour (today: every 6 hours), plus a daily disk snapshot.
- **Film bill guard:** a small scheduled job in `us-east-2` reads CloudFront’s traffic every 10 minutes, emails you and switches off `/media/*` above a limit you choose. A normal alarm is impossible here: this account cannot create alarms in `us-east-1`.
- **Not used:** load balancer, NAT gateway, WAF, RDS, ECS.
- **Name and domain:** rename before a public launch. First choice **SwipeTrail**, reserve **TripCardly**, after a 20-minute trademark check. Buy the `.com` at Porkbun or Cloudflare. DNS in Route 53.

### What it costs

| Period | Out of pocket | Paid by AWS credit |
| --- | --- | --- |
| Now to 2027-04-23 (Free plan) | $0 for AWS; \~$11 for a `.com` (or $0 with a free first-year `.app`) | $19.48 a month always on, about $73 by 2027-04-23 if the $100 is unspent |
| After 2027-04-23, option A: let the account close | $0 | Site offline; export the data first |
| After 2027-04-23, option B: Paid plan, $25 spend limit, \~$125 promotional credit | Likely $0 for about 6 months, then up to $19.48 a month (capped at $25 plus tax) | Needs a card on file and your explicit approval |

### The three biggest risks

1. **Film traffic.** A popular day can use up the credit. On the Free plan that suspends the account early: no card charge, but the site goes down. This account cannot use WAF on CloudFront or a flat-rate plan, so the stop switch is the guard.
2. **The calendar.** The Free plan ends on 2027-04-23, or earlier if the credit runs out. AWS keeps the data 90 days, then deletes it. Decide by 2027-03-24 whether to export and close or upgrade.
3. **Nothing has run on AWS yet.** 2 GiB under load, the certificate on this account type, the security policy with WebAssembly and Clerk, and Clerk without server code are all untested. Each has a test and a fallback in the checklist (section 9).

### What to do this week

1. **You:** open AWS Billing → Credits. Note the balance and each credit’s expiry date. Check whether AWS stored a payment method.
2. **You:** copy the films to Google Drive and one more drive. Today they exist only on your Mac.
3. **You:** switch on the free GitHub protections: a ruleset on `main`, Dependabot alerts and security updates, CodeQL default setup (section 5, D9).
4. **You:** decide on Clerk and the four project rules it changes (section 10, decision 1). Run the SwipeTrail trademark check (section 5, D8).
5. **An AI agent:** update the Terraform and scripts: `standard` CPU credits, log retention, hourly backups, the traffic watcher, and Clerk token checks in FastAPI with test keys.

## 2. Answers to the “could stop the plan” questions (D0)

None of the four questions stops the plan. Two answers change it: Clerk must stay out of the Next.js server, and the CloudFront traffic alarm must be built as a small scheduled job.

### D0.1 Can this account launch publicly? Yes

Your account is a **project** in the new AWS experience (launched 2026-09-16). AWS attaches fixed policies to every project that you cannot change. They deny everything outside `us-east-2`, except a short list of global-service actions in `us-east-1` ([project SCPs](https://docs.aws.amazon.com/accounts/latest/reference/scps-and-rcps-for-projects.md), read 2026-12-30, copy of 2026-12-24). The region is fixed: “You cannot modify your AWS Region” ([sign-up comparison](https://docs.aws.amazon.com/accounts/latest/reference/sign-up-for-aws.html)).

| Needed for launch | Available? | Evidence | Label |
| --- | --- | --- | --- |
| CloudFront distribution | Yes | `cloudfront:*` allowed in `us-east-1`; CloudFront is on the Free plan service list | Confirmed |
| ACM certificate in `us-east-1` | Yes | `acm:*` is on the `us-east-1` allow list. Uploading your own certificate to IAM is denied, so ACM is the only custom-domain path, which shows AWS means it to work | Likely (strong); test it free on day 1 |
| Route 53 hosted zone | Yes | `route53:*` allowed | Confirmed |
| Route 53 DNSSEC | No | Needs a KMS key in `us-east-1`; `kms:CreateKey` is not allowed there | Confirmed (policy text) |
| CloudFront Functions and KeyValueStore (for the stop switch) | Yes | Only Lambda@Edge is excluded | Likely |
| CloudWatch alarm on CloudFront’s metrics (they live in `us-east-1`) | **No** | Only read actions (`cloudwatch:Get*`, `List*`, `Describe*`) are allowed in `us-east-1` | Confirmed (policy text) and confirmed by the AWS engineers who built it |
| Reading those metrics from `us-east-2` | Yes | `cloudwatch:Get*` is allowed in `us-east-1` | Likely (strong) |
| WAF on CloudFront | Unknown | AWS’s own pages disagree; the policy allows it. Not needed, and testing it spends credit | Unknown — do not test |
| CloudFront flat-rate plans ($0 / $15 / $200) | **No** | “Free Tier accounts cannot use CloudFront Flat-Rate Plans”; the API is also missing from the Paid plan’s policy | Confirmed |
| Exportable ACM certificate | No | Denied by policy (`DenyExportCerts`) | Confirmed |
| GuardDuty, Security Hub, Access Analyzer (except policy checks), Identity Center, Organizations | No | “Not supported” without advanced features | Confirmed |

**One conflict, and how it was settled.** AWS’s Free plan page says “Multi-Region or cross-Region features are not supported for any services”. The enforced policy still allows ACM, CloudFront and Route 53 in `us-east-1`. A post by two AWS principal engineers who built the feature says regional services are allowed in `us-east-1` “when it is supporting a global service” ([AWS Builder Center, 2026-11-21](https://builder.aws.com/content/3MOL0DocCoCqS7ET4RglTGMpU9y/why-one-region-is-the-way-to-start-and-how-we-made-it-work)). I trust the enforced policy plus the engineers. **Request the certificate with the CLI or Terraform pinned to `us-east-1`.** The console sends you back to your own region when you switch service.

**“Advanced features” are a one-way door.** They need the Paid plan first, cannot be undone, and remove the spend limit forever: “You cannot create a spend limit if you activate advanced features” ([activate advanced features](https://docs.aws.amazon.com/accounts/latest/reference/activate-advanced-features.md)). A second region is only possible through them. **Do not activate them.**

**Cleanest way out if the certificate is ever refused:** serve the app on your own domain directly from the server with its Let’s Encrypt certificate, and keep the films on CloudFront’s default `*.cloudfront.net` name. Clerk still works, and nothing becomes permanent. Putting Cloudflare’s free proxy in front of CloudFront does not work: changing the Host header is an Enterprise-only Cloudflare feature.

### D0.2 What happens on 2027-04-23?

The Free plan “ends after six months or when your credits are fully used, whichever occurs first”. The account is then suspended. AWS keeps your content 90 days, and you can upgrade to Paid in that window; otherwise everything is erased ([Free plan](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html), [Free Tier FAQ](https://aws.amazon.com/free/free-tier-faqs/), both read 2026-12-30). 2027-04-23 is six months after an account opened around 2026-10-23 (Calculated), so the brief’s date is right.

|  | A. Let it close | B. Upgrade to Paid with a spend limit | C. Move elsewhere |
| --- | --- | --- | --- |
| Site after 2027-04-23 | Offline | Keeps running | Runs where moved |
| Out of pocket | $0 | $0 while credit lasts, then up to the limit each month plus tax | Depends |
| Card on file | No | **Yes** (your approval) | Depends |
| Can be undone | Yes, upgrade within 90 days | **No**, the upgrade is permanent | Yes |
| Work | Export runbook | Minutes | Days |

**How the spend limit works** ([create a spend limit](https://docs.aws.amazon.com/accounts/latest/reference/create-spend-limit.md), Paid plan, read 2026-12-30):

- The minimum is “the greater of $20 or a conservative estimate of your likely spend”. The brief’s “$20 minimum” is incomplete.
- “Spend limits exclude credits”: the limit is compared with the cost before credits. A $20 limit would pause the $19.48 design in a busy month, so set about **$25**.
- At the limit AWS “pauses your project and stops all resources. Your data is preserved.” After 90 paused days without action, AWS deletes the project’s data.
- **What still bills during a pause** is not documented. An AWS engineer writes that AWS does not charge more than the limit even if it reacts late ([Builder Center, 2026-11-20](https://builder.aws.com/content/3MLDoBjPk7FQXmNxwy3fPZ08DwM/how-aws-built-spend-limits-turning-cost-alerts-into-cost-enforcement)). Likely: the pause protects your wallet from a CloudFront bill. Unknown: whether it turns CloudFront off. Ask AWS Support before relying on it.
- **Trap:** close to the limit, AWS also blocks `lambda:InvokeFunction`. On the Paid plan the traffic watcher stops exactly when it matters, so keep a manual stop step as well.

**Credits.** Sign-up: $100, but the FAQ gives both 6 and 12 months for its expiry, so trust the Billing console. Activities: $20 each, up to $100, done before 2027-04-23 (budget, EC2 launch and Lambda activities fit this plan). Promotional \~$125: Paid plan only (“Free account plans are not eligible for other promotional credits”); its expiry is in its own terms. AWS uses the credit that expires soonest first.

**Recommendation:** stay on the Free plan, launch before mid-March, and decide by **2027-03-24** between A and B.

### D0.3 Can Clerk run with this app? Yes, with one design change

| Question | Answer | Label |
| --- | --- | --- |
| FastAPI decides who is signed in | Works. FastAPI checks Clerk’s session token itself, with Clerk’s public key (PEM), and needs **no network** for that | Confirmed ([manual JWT verification](https://clerk.com/docs/guides/sessions/manual-jwt-verification)) |
| Backend container without internet | Only admin calls (deleting a user at Clerk) need `api.clerk.com`. One deliberate relay opening, or none if deletion runs through Clerk’s webhook | Confirmed |
| Next.js container without internet | **Only if Next.js does no Clerk work on the server.** Clerk’s middleware completes a “handshake” by calling `api.clerk.com` with your secret key; without it, returning visitors look signed out | Confirmed by reading the SDK source (`@clerk/backend` 3.41.0) and [Clerk’s IP allowlist guide](https://clerk.com/docs/guides/secure/secret-key-ip-allowlist.md) |
| Strict security policy | Needs Clerk’s own subdomain, Cloudflare Turnstile and Clerk’s fraud-check hosts added (section 7) | Confirmed ([Clerk CSP guide](https://clerk.com/docs/guides/secure/best-practices/csp-headers)) |
| No `localStorage` rule | **Broken.** Clerk’s browser code writes five `localStorage` items, none of them the session token | Confirmed from the published package source; not in Clerk’s docs |
| Tokens not readable by scripts | **Broken.** The `__session` cookie is readable by design; it lives 60 seconds | Confirmed |
| Production needs an owned domain | Yes. The app may sit on a subdomain | Confirmed ([production guide](https://clerk.com/docs/guides/development/deployment/production)) |
| Private staging at `http://localhost:8080` | Works with a Clerk **development** instance. Production keys refuse `localhost` | Confirmed |

**The design change:** use `ClerkProvider` and the sign-in components in the browser only. No `clerkMiddleware`, no server-side `auth()`. Product pages fetch their data from FastAPI with the token in an `Authorization` header, and FastAPI stays the only gate, as it is today. This is Likely to work and must be tested: sign in, wait 2 minutes, reload `/plan`.

### D0.4 Is the existing design still the right shape? Yes

One EC2 server behind CloudFront, with films in a private S3 bucket, is the cheapest shape this account can run. It is the only AWS shape that keeps SQLite on a local disk and one worker process. Five changes follow from D0.1 to D0.3:

1. CPU credits `standard`, on the instance and as the account default.
2. A scheduled traffic watcher in `us-east-2` replaces the planned `us-east-1` alarm.
3. Clerk only in the browser; CloudFront forwards the `Authorization` header on `/api/*`.
4. Drop the hopes of a flat-rate plan and of WAF on CloudFront.
5. Hourly database backups instead of every 6 hours.

## 3. Final architecture

*Version 1. Version 2 adds RDS PostgreSQL `db.t4g.micro` ($11.68/month + $2.30 storage) and `unlimited` CPU credits; see section 0.*

Every visitor request enters through CloudFront; only CloudFront can reach the server, and the containers still reach nothing on the internet except Claude through the relay.


+ Visitor's browser · Bearer token on /api
+ Clerk · sign-in, in the browser
+ Route 53 · alias to CloudFront
+ CloudFront (highlighted)
  + Certificate from us-east-1
  + /media/\* to S3, cached 1 year
  + /\_next/static/\* cached
  + /api/\* and pages, not cached
  + Headers policy: HSTS and more
  + Function: stop switch for films
  + TLSv1.2\_2021, HTTP/2 and HTTP/3
+ Traffic watcher, us-east-2 · Lambda every 10 minutes · Reads CloudFront bytes, emails · Flips the films stop switch
+ S3 bucket, private · Films and pictures, OAC
+ EC2 t4g.small, us-east-2
  + 443 only from CloudFront
  + nginx: secret header, limits
  + Next.js and FastAPI, no internet
  + SQLite on its own 10 GB disk
  + Hourly backup to S3, daily snapshot
  + Relay: Claude and Clerk API only
+ Claude API, Clerk API · Only outbound route, via relay
+ GitHub Actions · OIDC, ECR, Systems Manager
+ Visitor's browser → CloudFront
+ Visitor's browser ↔ Clerk
+ Route 53 → CloudFront
+ CloudFront → S3 bucket, private
+ CloudFront → EC2 t4g.small, us-east-2
+ Traffic watcher, us-east-2 → CloudFront
+ EC2 t4g.small, us-east-2 → Claude API, Clerk API
+ GitHub Actions → EC2 t4g.small, us-east-2: deploy by image digest

The browser talks to Clerk for sign-in and to CloudFront for everything else. Films come from S3; pages and the API come from the one server, which accepts only CloudFront and reaches only Claude and Clerk.

Prices are for `us-east-2` (or global), read 2026-12-30 from the AWS price list files and pricing pages. A Free-plan account has **only the Always Free offers**: there are no 750 free server hours and no 12-month trials, so everything else is paid from the credit ([Free Tier docs](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html)).

| Part | Job | Why it is needed | Price | Free allowance | Above the allowance |
| --- | --- | --- | --- | --- | --- |
| EC2 `t4g.small` (Arm, 2 GiB) | Runs nginx, Next.js, FastAPI and the Claude relay | One worker and SQLite need one host | $0.0168/h = $12.26/month | None on this plan | `unlimited` mode adds $0.04 per vCPU-hour; set `standard` |
| Public IPv4 address | Lets CloudFront reach the server | No NAT, no load balancer | $0.005/h = $3.65/month, in use or idle | None | — |
| EBS gp3, 20 GB root + 10 GB data | Disks; data apart for snapshots | SQLite needs a local disk | $0.08/GB-month = $2.40 | None | — |
| EBS snapshots, daily, 7 kept | Second copy of the data | Fast restore | $0.05/GB-month ≈ $0.25 | None | Grows with data |
| S3: films + hourly backups | Serves films; keeps backups | Films must not pass through the server | $0.023/GB-month ≈ $0.08 | Trial not active on Free plan | $0.005 per 1,000 uploads |
| ECR | Container images | Deploy by digest | $0.10/GB-month ≈ $0.33 | Trial not active | Lifecycle rule keeps 5 images |
| CloudFront (pay-as-you-go) | HTTPS, caching, routing | One front door for site and films | $0 | 1 TB out, 10 M requests, 2 M function runs a month | $0.085/GB US and Europe, $0.109 India, $0.110 Middle East |
| ACM certificate in `us-east-1` | Visitor HTTPS | CloudFront needs it there | $0 | — | — |
| Let’s Encrypt certificate on the server | CloudFront-to-server HTTPS | Exportable ACM certificates are blocked here | $0 | — | — |
| CloudFront Function + KeyValueStore | Film stop switch; `www` redirect | The only fast brake on film traffic | $0 | 2 M runs a month | $0.10 per million |
| Lambda + EventBridge Scheduler (`us-east-2`) | Traffic watcher every 10 minutes | Alarms in `us-east-1` are blocked | Likely $0 (about 4,400 runs a month) | Likely inside Always Free; check | — |
| CloudWatch | Logs, up to 10 alarms, 3 memory and disk metrics, 1 dashboard | Know when it breaks | $0 | 10 alarms, 10 metrics, 5 GB logs, 3 dashboards | $0.10 per alarm, $0.30 per metric, $0.50/GB logs |
| Route 53 hosted zone | DNS for site, certificates, Clerk | Bare domain must point at CloudFront | $0.50/month | Alias queries to CloudFront free | $0.40 per million other queries |
| Parameter Store (standard) | Clerk and Claude keys, origin secret | No keys in images or git | $0 | — | — |
| Systems Manager | Shell and deploys, no SSH | No open ports | $0 | — | — |
| CloudTrail trail, Budgets, Cost Anomaly Detection | Audit and money alerts | Spot stolen access and bills | $0 (cents of S3) | First trail free | — |
| Clerk (Hobby) | Sign-up, sign-in, invitations, email | Owner’s choice (section 7) | $0, no card | 50,000 retained users a month | — |
| Domain `.com` | The site’s name | Clerk production and ACM need it | \~$11.08/year (Porkbun) | — | Renewal same price |
| GitHub Actions (public repo) | CI and native Arm builds | Already built | $0 | Unmetered on standard runners | Larger runners are billed: never use them |

**Total:** $19.48 a month running all the time, paid from credit (Calculated: 12.264 + 3.650 + 2.400 + 0.250 + 0.330 + 0.083 + 0.500). The brief’s $20.39 included a $1 monitoring contingency and missed S3.

## 4. Decision table

Fourteen decisions, each with the option that came second and what would flip it.

| Topic | Recommendation | Best alternative | Why it lost | Confidence | What would change the answer |
| --- | --- | --- | --- | --- | --- |
| Compute | One EC2 `t4g.small`, `standard` credits | Lightsail 2 GB, \~$12.9/month | No instance role, so the server would need a stored access key | High | Moving to Paid with a $10–15 cap after 2027-04-23 |
| Origin access | Public IPv4 + CloudFront address list + secret header + Let’s Encrypt | CloudFront VPC origin, private server, IPv6-only egress | Session Manager over IPv6 is undocumented; a failure removes deploys and shell together; the files for the public design already exist | Medium | Passing the one-hour IPv6 test in section 5, D1 |
| Load balancer | None | Internal ALB, \~$16.7/month | One target gives no failover; the app cannot run twice | High | A second backend copy, or abuse that needs a regional WAF |
| Film delivery | Private S3 + same CloudFront, one-year cache | Films through the server | Slow and bloats images | High | — |
| Film bill guard | Scheduled watcher + KeyValueStore stop switch | Daily budget email only | Budgets lag up to a day; one fast downloader can pull \~1 TB a day | Medium (untested) | AWS allowing alarms in `us-east-1` for projects |
| WAF | None | WAF on CloudFront (\~$7.90/month from 2027-02-01) | Availability Unknown on this account; counts requests, not bytes | Medium | Abuse in the nginx logs, and a budget |
| Sign-in | Clerk, browser only, FastAPI checks tokens offline | Keep the home-made system + invite codes | Owner prefers Clerk; Clerk adds email verification, reset, Google sign-in and bot checks without running email | Medium | Owner declines the four rule changes |
| Token transport | `Authorization: Bearer` header | Clerk’s `__session` cookie | A header cannot be forged cross-site, so the CSRF token can go | High | — |
| Database | SQLite, hourly backup + daily snapshot | Litestream to S3 | Beta software, a fourth process, changes checkpoint settings | High | Losing an hour of edits becomes unacceptable |
| Viewer TLS | `TLSv1.2_2021`, HTTP/2 and HTTP/3 | `TLSv1.2_2025` | Both safe; 2021 matches the Intermediate profile and CloudFront’s own fallback | High | — |
| Domain | `.com` at Porkbun or Cloudflare, \~$11/year | Free first-year `.app` at Name.com | Needs a transfer before renewal; 5-year cost only $4 lower | Medium | Owner keeps the $0 rule strictly |
| DNS | Route 53 ($0.50/month) | Cloudflare free DNS | Let’s Encrypt on the server needs a DNS record that only Route 53 can limit to one name | Medium | Switching to the VPC origin (no server certificate) |
| Name | Rename; SwipeTrail, reserve TripCardly | Keep TripWise | Four App Store apps and a live US mark use it | Medium | A trademark hit for SwipeTrail |
| After 2027-04-23 | Decide by 2027-03-24: export and close, or Paid + $25 limit | Move to another provider | Days of work for little gain | Medium | Credit expiry dates in the console |

## 5. The ten topics (D1–D10)

Each topic gives the answer first, then reasons, steps, traps and the main sources. The worker files in `/mnt/project-files/tripwise-aws/` hold the full evidence.

### D1. Best use of AWS

**Answer:** keep the EC2 design. It is the only AWS option on this account that keeps SQLite on a local disk, uses an instance role instead of stored keys, and costs under $20 a month.

| Option | On this account? | Monthly (730 h) | Main problem |
| --- | --- | --- | --- |
| **EC2 `t4g.small` (existing)** | Yes | **$19.48** | Memory under load not yet measured |
| Lightsail 2 GB | Yes | \~$12.9 | No instance role, so a stored access key |
| ECS Fargate + ALB | Yes | \~$56 + LCU | Task disks are deleted on replacement; EFS can corrupt SQLite ([sqlite.org](https://www.sqlite.org/useovernet.html)) |
| ECS Express Mode | Yes | \~$56+ | Always creates an ALB; canary deploys and up to 20 tasks run several FastAPI copies on one file |
| App Runner | **No** | — | Closed to new customers; not in the account’s allow list |
| Amplify or Vercel for Next.js + small EC2 | Amplify yes | ≥ $13.5 | Two origins, two pipelines; Next.js gets internet access; Vercel Hobby pauses the account above its limits |
| Oracle Always Free (non-AWS reference) | n/a | $0 | Card at sign-up; idle servers can be reclaimed |

**Reasons and checks:**

- **2 GiB:** Likely enough (idle was \~195 MB; planning is capped at 2 jobs), but unmeasured. Measure peak memory per container (`memory.peak`), host `MemAvailable`, swap-in (`vmstat`), OOM kills and CPU credit balance during the load test. Gate: 15% headroom and almost no swap-in. If it fails, the Free plan has no affordable 4 GiB size (`t4g.medium` is not eligible; `c7i-flex.large` is $61.90/month).
- **Arm is safe:** OR-Tools 9.15, pydantic-core, argon2, uvloop, numpy, Next.js SWC and sharp all ship `aarch64` Linux builds (PyPI and npm, read 2026-12-30). OR-Tools has no Alpine build: use Debian-based images. Make sure the hashed lock file holds the Arm hashes and the base images are pinned to their multi-arch digest. Build on GitHub’s free `ubuntu-24.04-arm` runners.
- **SQLite:** fine at 50 users. SQLite’s own guide says sites under 100,000 hits a day work fine ([when to use](https://www.sqlite.org/whentouse.html)). Back up with the online backup API, never a file copy, because the `-wal` file holds committed data. Run it hourly. Litestream (v0.5.21, still beta) can come later; set its sync interval to 1 minute, or constant writes could cost up to $13 a month in S3 requests (Calculated). Move to PostgreSQL only on measured signs: `database is locked` errors, a second process, or p95 above 1 s after tuning.
- **Latency from India:** Ohio is at least \~130 ms round trip by the speed of light, Likely 200–260 ms in practice (Calculated floor; AWS publishes no figure). Expect about 0.35 s to the first byte of an API call through CloudFront on a warm connection, and tens of milliseconds for cached pages and films. To cut it: cache the public pages at the edge, raise CloudFront’s origin keep-alive from 5 s towards 60 s, and make fewer calls per page. Origin Shield does not help here.
- **CloudFront cuts off any request after 30 s** by default. Planning must be “start a job, then poll”, end to end.

**First-week traps on a new AWS account** (each Confirmed on an AWS page; full list of 20 in worker file A2):

- `unlimited` CPU credits are the default on T4g ([burstable instances](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/burstable-performance-instances-unlimited-mode-concepts.html)). Set the account default to `standard` too.
- A public IPv4 address bills $0.005/h even when the server is stopped.
- Log groups never expire by default. Set 14–30 days on each.
- More than 10 alarms or 10 custom metrics starts billing.
- Snapshots, images and AMIs pile up; add lifecycle rules.
- Customer-managed KMS keys cost $1 a month each; use AWS-managed keys.
- A NAT gateway costs about $33 a month before any data. Never create one.
- Budgets data updates at least once a day, so it is an alert, not a brake.
- Never press Upgrade or activate advanced features without a decision.

**CloudFront VPC origin (optional upgrade).** CloudFront can reach an EC2 server in a private subnet, so the server needs no public address, no address-list rule, no secret header and no certificate ([VPC origins](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/private-content-vpc-origins.html)). Outbound traffic would use IPv6 through a free egress-only gateway, plus a free S3 gateway endpoint. ECR, CloudWatch Logs, Claude (`2607:6bc0::/48`) and Clerk’s API accept IPv6. Interface endpoints (\~$43.80/month) and a NAT gateway (\~$32.85/month) are too expensive. **Why it is not the default:** AWS lists Systems Manager as “IPv6 only: No”, and Session Manager over IPv6 is undocumented. If it fails you lose deploys and shell together. The hop from CloudFront to the server would be plain HTTP inside AWS. **Try it only after D3 works**, and only if all pass: Run Command and Session Manager, `docker pull` from ECR, OS updates, the relay to Claude and Clerk, CloudWatch agent, S3 backups. Write down the way back first: add a `0.0.0.0/0` route and an Elastic IP.

**For your résumé (separate from what the site needs):** EC2 with an instance role, security groups, EBS and a timed restore drill; CloudFront with S3 Origin Access Control; GitHub OIDC to ECR to Systems Manager deploys; CloudWatch and Budgets; the line-by-line cost table with the $47 credit-mode trap. These map to Solutions Architect Associate (SAA-C03), Developer Associate (DVA-C03, which replaced DVA-C02 on 2026-12-01) and CloudOps Associate (SOA-C03). ALB and ECS are learning-only exercises here.

### D2. Sign-up and sign-in

**Answer:** use Clerk, with no real blocker found, in the browser only. Section 7 has the full plan.

| Option | Cost | Project rules broken | Main weakness |
| --- | --- | --- | --- |
| **Clerk (Hobby, or free Student plan)** | $0, no card | 4 (section 7) | Personal data at a US processor; outages; scripts and `localStorage` from Clerk |
| Home-made + invite codes, verification, reset | $0 | None | Needs email sending (SES sandbox: verified recipients only, 200 a day); no Google sign-in, MFA or bot check |
| Amazon Cognito (Essentials) | 10,000 users free | Same as Clerk | **The user pool lives in this AWS account, which closes on 2027-04-23** |
| Better Auth (self-hosted) | $0 | None for processors | Puts a database and outbound email into the Next.js container |

**Strongest case against Clerk:** for a 50-person invite-only beta, the home-made system already works and breaks no rule. An invite code emailed to a known address already proves that address. If you value the rules more than Google sign-in and self-service reset, keeping it is a fully valid choice.

### D3. Security

**Answer:** the existing controls are good. Close seven gaps before launch.

| Threat | What protects it today | Gap | Action |
| --- | --- | --- | --- |
| Account takeover | Argon2id, lockout, server sessions | No MFA, email check or reset; lockout by address hits shared networks | Clerk; count failures per account; remove `'unsafe-inline'` where Clerk runs |
| Reading another person’s trips | FastAPI checks sign-in | No proof every query filters by user | One test per object route: user B asks for user A’s trip, wallet, export, delete and gets 404 |
| Running up the Claude bill | Limits on disk, kill switch | Limits keyed by address until the real-IP fix; no daily prose-refresh limit | Key limits by Clerk user ID; add the refresh limit |
| Running up the traffic bill | $2/day budget email | Films never reach nginx; budgets lag a day | Traffic watcher + stop switch; `Cross-Origin-Resource-Policy: same-origin` on `/media/*` |
| Stolen AWS access | No keys, OIDC, Systems Manager | OIDC trust may admit every branch | Trust only `repo:<owner>/TripPlanner:environment:production`; required reviewer on that environment |
| Stolen GitHub access, poisoned package | Secret scanning, hashed Python lock, pinned images | No ruleset; Dependabot off; Actions not pinned | Ruleset on `main`; read-only default token; pin Actions to commit SHAs; monthly grouped Dependabot updates |
| Hidden instructions in travel text | Text cleaned; containers have no internet | Unknown whether model output is shown as links | Pass outside text in a labelled block; validate output against a schema; show model output as plain text ([OWASP LLM01:2026](https://genai.owasp.org/llm2026/llm012026-prompt-injection/)) |
| Denial of service | Shield Standard (free), size and time limits, 2 planning slots | All HTML uncached | Cache public pages at the edge; nginx `limit_req`; Uvicorn `--limit-concurrency` |

**OWASP gaps (ASVS 5.0 level 1 and API Top 10 2023; read from a community translation, so Likely):** HSTS not sent; app cookies lack the `__Host-` prefix; FastAPI serves `/docs` and `/openapi.json` by default, so turn them off in production; no written anti-automation document (the rate-limit table in D4 is that document); legacy `/plan` and `/places/search` routes must be removed or listed.

**Security policy (CSP) in Next.js 16:** nonces force pages to render on every request ([Next.js CSP guide](https://nextjs.org/docs/app/guides/content-security-policy), updated 2026-11-16). The experimental hash option covers script files but not the inline scripts App Router adds, so it Likely cannot remove `'unsafe-inline'` alone. **Use a split policy:** product and sign-in pages (already per user) get a nonce and `'strict-dynamic'`; the public 3D pages stay static and cacheable with `'unsafe-inline'`. Add `'wasm-unsafe-eval'` everywhere and a `frame-src` line. Today’s policy has no `frame-src`, so Clerk’s Turnstile frame would be blocked. Current MapLibre needs only `worker-src 'self'`; keep `blob:` until you confirm the version.

**Headers, and which layer sends them:** one custom CloudFront response headers policy with “override origin” on, because only CloudFront also covers `/media/*` and cached files. The CSP stays at the origin, because CloudFront limits it to 1,783 characters and cannot add a nonce. Do not use AWS’s managed `SecurityHeadersPolicy`, which the media plan uses: it sends `X-XSS-Protection` and no `includeSubDomains`.

| Header | Value |
| --- | --- |
| `Strict-Transport-Security` | Start `max-age=300`, then a week, then a month; final `max-age=63072000; includeSubDomains`. No `preload` |
| `X-Content-Type-Options` | `nosniff` |
| `X-Frame-Options` | `DENY` |
| `Referrer-Policy` | `strict-origin-when-cross-origin` |
| `Permissions-Policy` | `camera=(), microphone=(), geolocation=(), payment=(), usb=()` |
| `Cross-Origin-Opener-Policy` | `same-origin` (or `same-origin-allow-popups` if Google sign-in uses a popup) |
| `Cross-Origin-Resource-Policy` | `same-origin` on `/media/*`, `same-site` elsewhere |
| `Cache-Control` | `no-store` on `/api/*` and signed-in pages (origin) |

**WAF:** not worth paying for in the $0 plan, and its availability on this account is Unknown. It counts requests, not bytes, so it cannot cap the film bill. Its price changes on 2027-02-01 to $0.01 per hour per protected resource plus $0.60 per million requests, with rules and Bot Control Common included ([WAF pricing](https://aws.amazon.com/waf/pricing/), updated 2026-12-16).

**AWS security services:** use the free ones: CloudTrail event history, one management-events trail to a locked S3 bucket, Budgets and Cost Anomaly Detection. GuardDuty, Security Hub and Access Analyzer’s external-access check are **not available** on this account. Config ($0.003 per item) and Inspector are not worth it at this size.

**Secrets:** keep Parameter Store standard SecureString ($0). Secrets Manager costs $0.40 per secret a month, and its rotation does not cover Clerk or Anthropic keys. Rotate each key every 90 days and at once after a suspected leak: new key, store, redeploy, test, revoke the old one.

**Monthly update routine (about 25 minutes, estimated):** Dependabot version updates, monthly and grouped per ecosystem (npm, pip, docker, docker-compose, github-actions, terraform), with a 3–7 day cooldown. Merge the green pull requests, rebuild, deploy through Systems Manager; the automatic rollback covers failures. Test once whether Dependabot bumps `@sha256:` image digests; Renovate is the fallback.

**Public repository:** never commit `.env` files, `*.tfvars` with values, Terraform state (it holds the CloudFront origin secret), ACME keys, Clerk `sk_` keys or webhook secrets, Anthropic keys, SQLite files, invitation lists or Adobe Stock source files. Before launch, scan **all history and branches** with gitleaks or trufflehog. If anything turns up, rotate first; rewriting history comes second.

**Legal minimum (not legal advice; ⚖ = ask a lawyer):**

- **India (DPDP Act 2023, Rules 2025):** Likely applies. Full duties from about 13 May 2027 (Likely). Give a contact person and answer requests within 90 days.
- **CCPA:** does not apply. It covers for-profit businesses above thresholds ([CPPA FAQ](https://cppa.ca.gov/faq.html)).
- **GDPR and UAE PDPL:** ⚖. GDPR reaches services offered to people in the EU even when free (Art. 3(2)).
- **Cookies:** use only strictly necessary cookies (sign-in, security). They need no consent banner under UK guidance, Likely the same in the EU. List each cookie anyway.
- **Privacy notice:** who runs it and a contact email; what is collected and why; processors and where data goes (AWS in the US, Clerk in the US, Cloudflare Turnstile, Anthropic, and what is sent to Claude); retention; rights; “for people 18 and over”; the date.
- **Terms:** non-commercial student project, no warranty, card facts may be out of date, **“not financial advice; check with your bank”**, acceptable use.
- **Card and bank names:** plain text only to identify cards, no logos or card art, and “not affiliated with any bank or card network”. ⚖ for nominative use in India, the US and the UAE.

### D4. Rate limiting and abuse protection

**Answer:** count signed-in people by their Clerk user ID, count anonymous visitors generously by real address, and protect films with the stop switch. B6’s limit of 10 sign-ins per 15 minutes per **address** is stricter than needed and hurts classrooms and Indian mobile networks behind one address.

| Route | Who is counted | Limit | Layer | Visitor sees |
| --- | --- | --- | --- | --- |
| Everything | — | Shield Standard only | CloudFront | — |
| `/media/*` | Whole distribution’s bytes | Email above 10 GB/hour; stop above your hard limit (suggested 40 GB/hour or 600 GB/day) | Watcher + CloudFront Function | “Films paused” picture or 503 |
| Public pages | Real address | 20 per second, burst 50 | nginx `limit_req` | 429 |
| `/api/*` | Real address | 10 per second, burst 20; existing 600 a minute | nginx + FastAPI | 429 JSON with `Retry-After` |
| Sign-up, sign-in | Account, device, address | Clerk’s own limits and Turnstile on sign-up | Clerk | Clerk’s message |
| `POST /plan` | Clerk user ID | 10 an hour, 1 at a time, 2 in total (existing) | FastAPI | 429 or “planner busy” |
| Model-backed calls | User ID | 40 an hour + daily, monthly, total $ caps (existing, on disk) | FastAPI | “Daily limit reached” |
| `/places/search` | User ID | 60 a minute (existing) | FastAPI | 429 |
| Export, delete account | User ID | 5 an hour | FastAPI | 429 |
| Clerk webhooks | Signature | 64 KB body cap | nginx + FastAPI | 400 or 401 |

**Guidance checked:** NIST SP 800-63B-4 (final 2025-07-31) caps consecutive failed sign-ins at 100 per account ([NIST](https://csrc.nist.gov/pubs/sp/800/63/b/4/final)). OWASP says to count per account, not per address, and warns that lockout can itself be a denial of service ([Authentication cheat sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html)).

**Real visitor address:** CloudFront appends the connecting address to `X-Forwarded-For` after anything the visitor sent (Confirmed). So nginx takes the **last** entry with the `realip` module (`real_ip_header X-Forwarded-For; real_ip_recursive off;`), only after the secret-header check, and then **overwrites** the header it passes on. Uvicorn trusts only nginx’s container address (`--forwarded-allow-ips`), never `*`. Test it: send a fake `X-Forwarded-For: 1.2.3.4` through CloudFront; the log must show your real address. AWS does not document the IPv6 format or spoofing behaviour of `CloudFront-Viewer-Address`, which the deployment plan uses.

**When memory counting is not enough:** for limits over a day or more, or after a second process. Cheapest durable option: a small SQLite table `rate_counters(key, window_start, count)`, used only for daily or costly limits. nginx’s zones are shared across workers but cleared on restart.

**Films:** WAF, signed cookies and CloudFront Functions do not cap bytes. One person on a 100 Mbit/s line can pull about 1.08 TB a day, about $92–118 a day once the free 1 TB is used (Calculated). The watcher reacts in 10–20 minutes plus the metric delay (Unknown; measure). Keep the stop flag in a CloudFront KeyValueStore, so the job changes one key rather than redeploying.

**Bot protection at sign-up:** Clerk’s built-in Turnstile check is on every plan and on by default, for sign-ups only. Turnstile alone is free but needs a server-side check, which means one more internet opening.

### D5. Load balancer

**Answer:** no load balancer. The current answer holds.

- **Cost in `us-east-2`:** $0.0225 an hour ($16.43 a month) plus $0.008 per LCU-hour. An internet-facing ALB needs two zones and two public addresses: about **$24 a month**, more than the whole design. An internal one is about $16.7.
- **What it would add:** health checks (one target, nowhere to fail over), a free certificate (not needed), zero-downtime deploys (impossible while the backend can run only once), and **regional WAF** — the one real gain, since WAF on CloudFront is uncertain here.
- **Before two servers make sense:** PostgreSQL with migrations; a durable job queue; shared locks; shared rate-limit counters; the Claude ledger in the shared database; nothing important on a host’s disk. **Measured triggers:** memory above 75% or swap-in, CPU above 60% average or the credit balance falling, p95 above 1 s on non-LLM routes, `database is locked` errors. The first answer to any of them is a bigger server, not two.
- **Shorter downtime with one server:** pull images before stopping anything; start the new Next.js container beside the old one and switch nginx with a graceful reload; drain planning jobs, then swap the backend; a CloudFront custom error page hides the gap.
- **Learning exercise (for interviews):** an internal ALB in two private subnets pointing at the existing server, about **$0.09 for 3 hours** (Calculated). Clean-up, in order: CloudFront test origin, listeners, load balancer, target group, its security group, extra subnets, test certificate, test DNS record, alarms. Check Cost Explorer the next day for any `LoadBalancerUsage` line. Do it before 2027-04-23, while credit pays.

### D6. Domain

**Answer:** buy a `.com` at Porkbun or Cloudflare Registrar for about $11 a year, with your approval. The $0 option is the Student Pack’s free first-year `.app` at Name.com, moved to an at-cost registrar before it renews. Avoid the free `.tech`: it renews at $50.98–$59.48 a year.

| Plan | 1 year | 3 years | 5 years |
| --- | --- | --- | --- |
| `.com` at Porkbun from day 1 | $11.08 | $33.24 | $55.40 |
| Free `.app` (Name.com), then Porkbun at $14.93 | $0 | $29.86 | $59.72 |
| Free `.me` (Namecheap), then Porkbun at $17.27 | $0 | $34.54 | $69.08 |
| Free `.tech`, then Porkbun at $50.98 | $0 | $101.96 | $203.92 |
| `.in` at Porkbun | $7.83 | $23.49 | $39.15 |

Calculated from [Porkbun’s price list](https://porkbun.com/llms/pricing) (USD, copy of 2026-10-26) and the pack offers ([education.github.com/pack](https://education.github.com/pack), copy of 2026-12-23).

**Endings:** `.com` is the most familiar in India and the US. `.app` and `.dev` force HTTPS in every browser, which suits this site. `.travel` is only for travel businesses. `.in` is open to anyone but has no privacy at Route 53 and is not sold by Cloudflare. `.us` allows no privacy. **AWS credits cannot pay for Route 53 domain registration**, so never register a domain inside the AWS account.

**Registrar:** Porkbun charges the same at renewal, gives free privacy, and supports security keys and passkeys. Cloudflare Registrar charges cost price, but forces Cloudflare DNS. Switch on 2FA with a security key, auto-renew and the transfer lock. A new domain cannot move registrar for 60 days.

**DNS:** Route 53 ($0.50 a month). The server’s Let’s Encrypt certificate needs a DNS record that Route 53 can limit to one name. A Cloudflare token could edit the whole zone. If you later move to the VPC origin, switch DNS to Cloudflare’s free plan, which also survives the AWS account closing. Make `www` the main host and redirect the bare domain to it with a CloudFront Function.

**Every DNS record the design needs:**

| Name | Type | Points to | Purpose |
| --- | --- | --- | --- |
| `@` | Alias A + AAAA | CloudFront distribution | Bare domain, redirects to `www` |
| `www` | Alias A + AAAA | CloudFront distribution | The site |
| `_<hash>` and `_<hash>.www` | CNAME | `_<hash>.acm-validations.aws.` | ACM checks. **Keep forever**: ACM renews only while they exist |
| `origin` | A | Server’s Elastic IP | CloudFront’s origin name |
| `_acme-challenge.origin` | TXT (written by the server) | — | Let’s Encrypt check, the only record the server may change |
| `clerk` | CNAME | `frontend-api.clerk.services` (copy from Clerk’s dashboard) | Clerk sign-in |
| `accounts` | CNAME | `accounts.clerk.services` | Clerk’s hosted pages |
| `clkmail`, `clk._domainkey`, `clk2._domainkey` (+ Clerk’s second mail set) | CNAME | From Clerk’s dashboard | Clerk’s email (SPF, DKIM) |
| `_dmarc` | TXT | `v=DMARC1; p=none;` then `p=quarantine` after reading reports | Stops others faking your mail |
| `@` | MX | Only if you want `contact@` mail forwarded (free at Porkbun or Cloudflare) | Contact address for the legal pages |
| CAA | — | **None at launch.** A CAA record allowing only `amazon.com` blocks Clerk’s certificates (Let’s Encrypt or Google Trust Services) and the server’s | — |

**Subdomains to reserve:** `www`, `clerk`, `accounts`, `origin`, `staging`, `status`, `api`, `media`. **Staging should not be public:** test at `http://localhost:8080` with Clerk’s development instance. If you ever host it, put it behind a login and send `X-Robots-Tag: noindex`.

**If the domain expires:** registrars must break DNS for at least the last 8 days of the renewal window ([ICANN ERRP](https://www.icann.org/resources/pages/errp-2013-02-28-en)). The site goes offline, `clerk.<domain>` stops resolving, so sign-in stops, and certificate renewals fail. After deletion there is a 30-day restore period at a high fee, then anyone can register it.

### D7. SSL/TLS certificates

**Answer:** ACM for visitors, Let’s Encrypt on the server, policy `TLSv1.2_2021`, HTTP/3 on, no HSTS preload yet.

- **ACM at CloudFront:** free; must be requested in `us-east-1`; validated by DNS; lasts at most 198 days since 2026-02-18 and renews by itself 45 days before expiry while the CNAME stays ([ACM DNS validation](https://docs.aws.amazon.com/acm/latest/userguide/dns-validation.html), [ACM pricing](https://aws.amazon.com/certificate-manager/pricing/)).
- **CloudFront to the server:** a Let’s Encrypt certificate for `origin.<domain>`, renewed with a DNS-01 check through Route 53, using a client that supports ARI (renewal hints). Exportable ACM certificates are blocked on this account (their price is now $0, not the background files’ $7). A VPC origin removes the need for this certificate (D1).
- **Shorter lifetimes:** the CA/Browser Forum cut the maximum from 398 days to 200 (2026-03-15), then 100 (2027-03-15) and 47 days (2029-03-15) ([ballot SC-081v3](https://cabforum.org/2025/04/11/ballot-sc081v3-introduce-schedule-of-reducing-validity-and-data-reuse-periods/); intermediate steps Likely). Let’s Encrypt’s default goes to 64 days on 2027-02-10 and 45 days on 2028-02-16 ([Let’s Encrypt](https://letsencrypt.org/2025/12/02/from-90-to-45.html)). So renewal must be automatic, and you need an alert: the daily watcher also checks the ACM certificate (allowed read call) and the server’s certificate, and emails if fewer than 14 days remain or a renewal failed.
- **TLS policy:** `TLSv1.2_2021`. It allows TLS 1.2 and 1.3 with modern ciphers only and matches the Intermediate profile. `TLSv1.2_2025` is equally safe; it only drops ChaCha20. TLS 1.3-only could shut out office networks that inspect traffic. Post-quantum key exchange is on automatically with TLS 1.3 ([CloudFront ciphers](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/secure-connections-supported-viewer-protocols-ciphers.html)).
- **HTTP/3:** turn on; browsers fall back by themselves if UDP is blocked. Turn on IPv6 too.
- **HSTS preload is a mistake** while the domain might lapse, change hands or need plain HTTP on a subdomain. Removal takes 6–12 weeks in Chrome alone ([hstspreload.org](https://hstspreload.org/)). `.app` and `.dev` are already HTTPS-only.
- **Clerk’s certificate:** Clerk issues the `clerk.<domain>` certificate itself through Let’s Encrypt or Google Trust Services. Clerk asks you to keep CAA records off the domain.

### D8. Website name

**Answer: rename before a public launch.** First choice **SwipeTrail**, reserve **TripCardly**. Keep “TripWise” as an internal code name if you like.

**Why TripWise is risky** (a risk screen, not legal advice):

- Four App Store apps are called TripWise, three of them AI trip planners ([one example](https://apps.apple.com/us/app/tripwise/id6741593886)).
- A live US registration: TRIPWISE, Reg. 7793067, class 36 (travel insurance), registered 2025-05-13 (USPTO TSDR, read 2026-12-30).
- `tripwise.com` is parked at a domain marketplace; `tripwise.app` is taken.
- “Wise” is also a large money-transfer brand with a travel card.
- India, EU, WIPO and UAE registers could not be searched automatically: their search tools need a browser. The UAE has no free public search (the Ministry sells one for AED 350).

**Fifteen names:**

| Group | Names | Note |
| --- | --- | --- |
| Keeps TripWise | TripWise Cards, MyTripWise, TripWise Planner, GoTripWise, TripWise Points | Keep every conflict above |
| Close to it | TripSwipe, **TripCardly**, TripTally, TripPerk, SwipeAtlas | Most `.com`s taken |
| New | **SwipeTrail**, CardCompass, PointPath, Swipeway, Roamcard | Short two-word `.com`s are nearly all taken |

**Best five**, checked by registry RDAP on 2026-12-30. “Not registered” is not the same as “for sale”: premium status does not show in RDAP.

|  | SwipeTrail | TripCardly | TripSwipe | CardCompass | PointPath |
| --- | --- | --- | --- | --- | --- |
| `.com` | Not registered | Not registered | Registered, for sale | Registered, parked | Registered 2003 |
| `.app` | Not registered | Not registered | Registered 2026-10-31 | Registered 2026-05-29 | — |
| Other endings | `.dev`, `.in`, `.tech` not registered | `.in` not registered | — | — | — |
| Price (Porkbun `.com`) | $11.08 / renew $11.08 | same | Marketplace price | Marketplace price | — |
| Similar products, marks (web search only) | None found | “Cardly” greeting cards and a US CARDLY mark | Unknown app on `.app` | Compass Card transit app | Points Path tool (direct conflict) |
| Social handles | Unknown (sites refuse automated reads) | Unknown | Unknown | Unknown | Unknown |
| Unwanted meanings | “Swipe” is also slang for “steal” and hints at payments | Spelling may drift (“Cardley”) | Dating-app feel | None known | None known |

Hindi and Arabic: no unwanted meaning known for any of the five, but that is my judgement. Ask one native speaker of each to hear the name once.

**Before you decide, about 20 minutes, typing only the candidate name into each official search box:** [USPTO](https://tmsearch.uspto.gov) (`swipetrail`, Live, classes 9, 35, 36, 39, 42) · IP India public search (Wordmark and Phonetic, classes 9, 39, 42) · TMview (EU) · WIPO Global Brand Database · the social handles in a browser.

### D9. GitHub Student Developer Pack

**Answer:** the pack matters mainly for **Clerk** (a free Pro-level Student plan) and for a free first-year domain. Nothing in it covers AWS. GitHub Pro adds almost nothing for a public repository.

**See your pack:** GitHub → Settings → **Education benefits** (`github.com/settings/education/benefits`) shows your status, then `education.github.com/pack` lists the offers. Student status must be re-checked **every 2 years**, and Copilot re-checks eligibility monthly ([pack terms](https://docs.github.com/en/education/about-github-education/github-education-for-students/github-terms-and-conditions-for-the-student-developer-pack)). There is no page that lists offers you already used: check each partner’s account and your mailbox.

**GitHub Pro for this public repository:** Actions on standard runners, including Linux Arm, are free and unmetered for public repositories (Arm since 2025-08-07). Rulesets, required reviewers, CodeQL, secret scanning, push protection and artifact attestations are free for public repositories too. Pro adds 60 Codespaces hours. The background files’ 3,000 minutes apply only to private repositories.

| Offer | Value and length | Card? | Use here? |
| --- | --- | --- | --- |
| **Clerk** Student plan | Pro-level features, 50,000 users, no SMS, while a student | Unknown | **Yes, at launch**, only after reading what happens at graduation |
| **Name.com** | Free first-year `.app`, `.dev` and others | Unknown | $0 domain option |
| Namecheap `.me` | 1 year; renews $23.98 | No (for the `.me` alone) | Second choice |
| `.TECH` | 1 year; renews $50.98+ | Unknown | **No** |
| **Sentry** | 50K errors, 1 year, renewable, on-demand billing disabled | Unknown | Later |
| Microsoft Azure | $100 credit, 12 months, no card | No | Maybe after 2027-04-23 |
| 1Password | 2 years | — | Yes, for your own accounts |
| LambdaTest | 1 year | — | Maybe, one Safari and Edge check |
| SimpleAnalytics | 1 year | — | Maybe later |
| Datadog, New Relic, Honeybadger, Doppler, Heroku, MongoDB, Appwrite, BrowserStack | Various | — | No: each adds an outside service or does not fit |

Copilot for students is now “Copilot Student”, not Copilot Pro (since 2026-03-12). **Start these clocks only near launch:** the domain year (2–4 weeks before launch), Sentry, SimpleAnalytics, LambdaTest, Clerk Student.

**Free GitHub settings to switch on now:**

1. **Ruleset on `main`** (Settings → Rules → Rulesets): block deletion and force pushes, require a pull request with **0 approvals** (you cannot approve your own), require the CI checks after each has run once.
2. **Dependabot** alerts and security updates on; version updates monthly, grouped.
3. **CodeQL** default setup; **private vulnerability reporting** on; keep secret scanning and push protection on.
4. **Environment `production`** with you as required reviewer; leave “Prevent self-review” off; `main` only. Pin the AWS OIDC trust to this environment.
5. **Actions:** allow only GitHub and selected actions; require full-SHA pinning; default token read-only; no `pull_request_target`.
6. **Artifact attestations** on image builds (free for public repositories), verified before each deploy.
7. Keep **no payment method** on GitHub, so nothing can bill.

### D10. What you did not ask about

| Item | Verdict | Why and what to do |
| --- | --- | --- |
| Sending email | **Not needed** | Clerk sends verification, reset and invitation mail and sets up SPF and DKIM. SES would add a sandbox review, DNS records and an internet opening |
| Error tracking | Later | At launch: a CloudWatch Logs filter on errors with one alarm. Sentry (pack) later, with personal data scrubbed, because it needs an opening and receives IPs |
| Uptime checks | **Needed at launch** | UptimeRobot free: 50 monitors, 5-minute checks ([pricing](https://uptimerobot.com/pricing/)) on the home page and `/api/health` |
| Public status page | Not needed | 50 invited people |
| Visitor statistics | Later | CloudFront standard logs to S3 with 30-day expiry are free apart from storage and set no cookies |
| Film backups and a restore test | **Needed before launch** | Drive master + S3 copy + one offline drive, with a SHA-256 manifest. Restore one city each quarter. Deep Archive is Paid-plan only here |
| Search and sharing | **Needed, cheap** | Titles and descriptions, one 1200×630 share image, `robots.ts`, sitemap of public pages, canonical host, `noindex` on anything not production |
| Accessibility, slow connections | **Needed before launch** | WCAG 2.2 SC 2.2.2 (Level A) requires pause or stop for motion longer than 5 s ([W3C](https://www.w3.org/WAI/WCAG22/Understanding/pause-stop-hide.html)). Add “Skip the film” on every film page, still frames under `prefers-reduced-motion`, the city’s size and a progress bar before it loads. Quality stays the same, just opt-in |
| Clean shutdown | **Needed, write it before D2** | Order: disable CloudFront, terminate EC2, release the IP, delete volumes, snapshots and AMIs, empty and delete buckets (state last), ECR, log groups, alarms, Route 53 zone. Done when Cost Explorer shows $0.00 three days in a row |
| Adobe Stock licence | **Needed: check, don’t assume** | Standard licence allows web use with unlimited views, but §5.1(A) forbids letting others download an asset “as a stand-alone file”; Unmetered-plan assets must be deleted 30 days after the plan ends ([licence terms](https://stock.adobe.com/license-terms)). List each clip’s asset ID, licence type and how much it was changed. A nearly unedited clip served as its own file is the risky case. Add “Includes footage from Adobe Stock” |
| Incident plan | **Needed before launch** | Below |

**One-page incident plan:**

1. **Bill jumps:** flip the `/media/*` stop switch; check Cost Explorer by service and usage type; if it is not traffic, treat it as step 2.
2. **A key leaks:** revoke or rotate at the issuer first (AWS deactivate, Clerk and Anthropic rotate, GitHub revoke); update Parameter Store and redeploy. For AWS also check IAM, CloudTrail and resources in all regions.
3. **Site down:** check the uptime alert and `/api/health`; check alarms; open Session Manager; roll back to the previous image digests. Check domain expiry, DNS records and Clerk’s status page.
4. **Your own accounts taken over:** registrar first, then GitHub, AWS and Clerk. Security keys on all four prevent most of this.

## 6. Review of the existing design

Most of Part C holds. The changes come from this account’s rules and from Clerk.

| Part C row | Verdict | Reason |
| --- | --- | --- |
| Server: one EC2 `t4g.small` | **Change** | Keep it, but set `standard` CPU credits on the instance and as the account default |
| Disk: 10 GB data + 20 GB root gp3 | Keep | Separate data disk keeps snapshots and rebuilds simple |
| Access: no SSH, Systems Manager only | Keep | Free on EC2 |
| No inbound rule until launch, then 443 from CloudFront’s list | Keep | VPC origin is an optional later upgrade |
| Proof of CloudFront: secret header in nginx | Keep | Needed because the address list admits every CloudFront distribution, including other accounts’ |
| Certificates: ACM at CloudFront | Keep | Request it with CLI or Terraform pinned to `us-east-1` |
| Free ACME certificate on the server | Keep | The exportable ACM fallback is blocked on this account |
| Secrets in Parameter Store, standard | Keep | $0; add the Clerk keys and webhook secret |
| Films: S3 + Origin Access Control, release folders, one-year cache | Keep | Use a custom headers policy, not the managed `SecurityHeadersPolicy` |
| Backups: every 6 hours | **Change** | Hourly, same script, cents of S3 |
| Daily disk snapshots | Keep | Through Data Lifecycle Manager, 7 kept |
| Deploys by hand, automatic rollback | Keep | Add attestation check and image pre-pull |
| 7 CloudWatch alarms (deploy plan lists 9) | **Change** | Add memory, swap, data-disk and CPU-credit alarms; stay at 10 or fewer |
| Budgets, daily email above $2 | Keep | It lags up to a day: an alert, not a brake |
| Planned CloudFront traffic alarm in `us-east-1` | **Remove** | Not allowed; replaced by the watcher in `us-east-2` |
| “Flat-rate Free plan if the console allows it; WAF if flat-rate” | **Remove** | Flat-rate is blocked; WAF on CloudFront uncertain and not needed |
| No load balancer, NAT, RDS, ElastiCache, ECS/EKS, WAF | Keep | Confirmed by cost and by the app’s single process |
| Terraform with state in S3 | Keep | State holds the origin secret: keep the bucket private |
| Home-made sign-in, CSRF token, invitation codes (planned) | **Change** | Clerk invitations, Bearer header, offline token check |
| **Add:** log retention 14–30 days on every log group | Add | Default is never expire |
| **Add:** ECR and S3 lifecycle rules | Add | Storage grows silently |
| **Add:** S3 gateway endpoint | Add | Free; backups reach S3 without the internet |
| **Add:** CloudTrail trail, Cost Anomaly Detection | Add | Free audit and money alerts |
| **Add:** traffic watcher + KeyValueStore stop switch | Add | The only fast brake on the film bill |

### Where the brief and the background files are wrong or out of date

The brief wins over the background files; these are the points where a file, or the brief itself, does not match what the sources say today.

1. **Brief C1, “Free plan ends 2027-04-23”:** it also ends earlier if the credit runs out, so a traffic spike can suspend the account before that date.
2. **Brief C1, “spend limit minimum $20”:** the minimum is the greater of $20 or AWS’s estimate of your spend, and the limit counts cost before credits.
3. **Cost file, prices for `us-east-1`:** rechecked for `us-east-2`; every rate is the same. The Middle East CloudFront rate ($0.110/GB) was missing.
4. **Cost file, “$100 credit lasts about 6 months”:** consistent with the brief’s end date. The FAQ still gives both 6 and 12 months for the credit’s expiry; trust the console.
5. **Cost file, “per-activity credit amounts not stated”:** each activity is $20, up to $100.
6. **Cost file and Part C:** `unlimited` CPU credits are missing; worst case +$46.72 a month.
7. **Cost file §4, “GitHub Pro via the Student Pack, 3,000 Actions minutes”:** the pack does include GitHub Pro while you are a student, but the minutes apply only to private repositories. The repository is public, so standard and Arm runners are free and unmetered.
8. **Deployment plan §14 and risk table, “GitHub Pro lacks required reviewers”:** required reviewers are free for public repositories.
9. **Media plan §6, “flat-rate Free plan refused to Free Tier accounts”:** correct, and it is also missing from the Paid plan’s policy.
10. **Media plan, alarm in `us-east-1`:** cannot be created on this account. Its daily alarm would also be too slow.
11. **Media plan, managed `SecurityHeadersPolicy` on `/media/*`:** weak values; use a custom policy.
12. **Cost file and deployment plan, exportable ACM certificate at $7:** now $0, and blocked on this account anyway.
13. **Deployment plan §4.2, one IAM administrator, not Identity Center:** written for a classic account. In the new experience AWS runs the Organization and Identity Center for you; you sign in with the browser login.
14. **Deployment plan §6 and §18, “cookie and CSRF design unchanged”:** changes with Clerk.
15. **Deployment plan §18, WAF at $5 per ACL + $1 per rule:** right until 2027-01-31; new pricing from 2027-02-01.
16. **Deployment plan §18, `CloudFront-Viewer-Address`:** its IPv6 format and spoofing behaviour are undocumented; use the last `X-Forwarded-For` entry.
17. **Brief B6, “limits kept in memory per process”:** nginx’s zones are shared across workers, but still cleared on restart.
18. **Brief B6, today’s CSP:** it has no `frame-src`, so Clerk’s Turnstile frame would be blocked.
19. **Brief B3, Next.js 16.2:** 16.5.3 is current (npm, 2026-12-30); upgrade within 16.x.
20. **Brief D2, “check the issuer”:** Clerk’s guide does not list an `iss` check. Add it anyway.
21. **Brief B5, “no `proxy.ts`”:** unchanged with the recommended browser-only Clerk.
22. **Background on Clerk counting users:** the free allowance rose to 50,000 retained users on 2026-02-05.

**Gaps in the brief itself (A4, step 1):** it does not mention that the Student Pack includes a free Clerk plan, that this account type cannot create alarms in `us-east-1`, that T4g defaults to `unlimited` credits, that CloudFront cuts requests off after 30 seconds, or that Clerk’s terms forbid storing card or personal financial data in Clerk. None of these needed a question to you.

## 7. Clerk plan

Clerk runs only in the browser; FastAPI checks every token offline and stays the only gate. Start on the free Hobby plan; the Student plan is optional.

### Sign-in, step by step

1. The visitor opens `/sign-in`. `ClerkProvider` and Clerk’s `<SignIn/>` load `clerk-js` from `clerk.<domain>` (a CNAME to Clerk).
2. In invite-only mode, only someone with an invitation link can sign up. Clerk sends the invitation email itself.
3. After sign-in, Clerk sets `__client` (HttpOnly, on `clerk.<domain>`, long-lived) and `__session` (60-second token on your domain, readable by scripts).
4. `clerk-js` refreshes the 60-second token about every 50 seconds, from the browser. The Next.js server is never involved.

### Each API call, step by step

1. The page calls `getToken()` and sends `Authorization: Bearer <token>` on every `fetch` to `/api/*` (one wrapper in the TanStack Query client).
2. CloudFront forwards the `Authorization` header on `/api/*` (add it to the origin request policy) and adds the secret origin header.
3. nginx checks the secret header, takes the real address, applies limits and passes the call to FastAPI.
4. FastAPI checks the token **with no network call**: algorithm is `RS256` (never `none`); signature with the pinned PEM key; `exp` and `nbf` with up to 5 seconds of leeway; `azp` is your exact origin, and a missing `azp` is refused; `iss` is your Clerk Frontend API address; `sts` is not `pending`; with the Python SDK, `accepts_token=["session_token"]` (its default is `any`).
5. FastAPI finds the internal user by `sub` (the Clerk user ID). If none exists, it creates one now. It refuses users marked disabled or deleting, and session IDs on the short logout deny list.

Test the whole path before building on it: sign in, wait 2 minutes, reload `/plan`. The page must still load your trips.

### Settings

- **Instances:** a development instance for `localhost` and staging; a production instance at launch. Keys, users and public keys differ between them.
- **Access mode:** Invite-only (`restricted`). No paid badge appears on Clerk’s pages, so it is Likely free. Fallback: Waitlist, Confirmed free, where you approve each person.
- **Sign-in methods:** email with code or password, plus Google if you want it (production needs its own Google OAuth client). Email verification required, so Clerk links a Google sign-in to the same person instead of creating two.
- **Bot protection:** on (the default). **Telemetry:** off (`NEXT_PUBLIC_CLERK_TELEMETRY_DISABLED=1`).
- **Custom session claim:** the email, if you keep a local copy. Keep claims under about 1.2 KB.
- **Never put card, points or travel data in Clerk.** Clerk’s terms say “Customer may not send or store any credit card data or personal financial data in the Service” ([Clerk terms](https://clerk.com/legal/standard-terms.md), updated 2026-10-01).
- **Plan:** Hobby, $0, no card, 50,000 retained users a month, session fixed at 7 days, Clerk branding shown, no MFA or passkeys ([pricing](https://clerk.com/pricing), read 2026-12-30). The Student plan adds MFA, passkeys and allowlists while you are a student; what happens at graduation (May 2027) is Unknown. Claim it only after reading its claim screen, and never with a card unless you approve it.

### Security policy (CSP) lines to add

From Clerk’s own guide ([CSP headers](https://clerk.com/docs/guides/secure/best-practices/csp-headers), updated 2026-12-18). Replace `clerk.example.com` with your real `clerk.` host. For the product pages, combine these with the nonce policy in D3.

```text
script-src  ... https://clerk.example.com https://challenges.cloudflare.com https://*.protect.clerk.com
connect-src ... https://clerk.example.com https://*.protect.clerk.com:*
img-src     ... https://img.clerk.com
worker-src  'self' blob:
frame-src   'self' blob: https://challenges.cloudflare.com https://*.protect.clerk.com
style-src   'self' 'unsafe-inline'
```

No `'unsafe-eval'` in production; Next.js needs it only in development. On staging, add `https://*.clerk.accounts.dev` to `script-src` and `connect-src`. Do not use Clerk’s “default” CSP preset: it also allows Stripe and Google Maps.

### DNS records

`clerk` and `accounts` CNAMEs, the `clkmail` and two `_domainkey` mail CNAMEs (plus Clerk’s second mail set), and `_dmarc` (section 5, D6). Copy the exact values from Clerk’s dashboard → Domains. All work in Route 53. None may point at CloudFront. No CAA record.

### Tests

- **API and CI tests, no secrets:** the tests create a throwaway key pair and sign their own tokens, including bad ones (wrong key, expired, wrong `azp`, missing `azp`, `alg: none`, `sts: pending`). No Clerk account, no network.
- **Frontend against the mocked API:** put Clerk behind a small auth adapter, so the mock build can pretend to be signed in without loading `clerk-js`.
- **Browser tests against the development instance:** `@clerk/testing` with Playwright, Testing Tokens, and test users with `+clerk_test` addresses and code `424242`. This needs the development secret key as a CI secret for that one job; run it on `main` or by hand, never on pull requests from forks.
- **Production:** check sign-in by hand after each deploy. Clerk warns that a production testing key “gives full access to your production users”.

### Deletion and export

1. You ask to delete your account. FastAPI marks you `deleting`, so every later request is refused at once.
2. FastAPI calls Clerk’s `DELETE /v1/users/{id}` through the relay (one opening to `api.clerk.com`, next to Claude).
3. On success or “not found”, FastAPI removes all your local records. On failure you stay `deleting`; a retry job repeats step 2, and you get an alarm after a few failures.
4. Clerk’s `user.deleted` webhook is a backstop: it removes local data, safely if done twice. Webhooks arrive through CloudFront at `/api/webhooks/clerk`. FastAPI checks the signature offline and uses `svix-id` to ignore repeats. Clerk retries for about 27 hours.

If you prefer **no opening at all**, let people delete at Clerk and let the webhook clean up. The risk: if webhooks fail for more than 27 hours, local data stays until you resend them. Export stays as today for local data; Clerk’s part (email, sign-in methods, sessions) is shown in Clerk’s profile screen.

### Logout and disabled accounts

A token keeps working until it expires, at most about 65 seconds after logout (60 s plus leeway). To keep the rule “logout ends the session on the server” true, the logout button also calls `POST /api/auth/logout`; FastAPI keeps that session ID on a deny list for 2 minutes. The local status check makes disabling a user instant.

### When Clerk is down

Clerk had three outages in early 2026: about 2 hours (DNS, 10 Feb), about 1.5–2.5 hours (19 Feb) and 26 minutes (10 Mar) ([postmortems](https://clerk.com/blog/2026-02-19-system-outage-postmortem)). April to December 2026 is Unknown: check `status.clerk.com/incidents`. Public pages and films keep working. New sign-ins stop, and signed-in people drop out after about a minute. Show a short “sign-in is unavailable” message when `clerk-js` fails to load, and demo from an already-open tab.

### Project rules Clerk breaks (B5)

| Rule | With Clerk | New wording to approve |
| --- | --- | --- |
| No hosted provider or social login without your approval | Clerk is a hosted provider | Your written approval |
| No personal data to outside processors | Email, IP, device and browser data go to Clerk in the US | “Only Clerk, as processor under its DPA, for sign-in” |
| Never use `localStorage` or `sessionStorage` | `clerk-js` writes five `localStorage` items, none a credential | “Our code never uses web storage; Clerk’s SDK may, for non-credential data” |
| Session tokens not readable by scripts | `__session` is readable; it lives 60 s | “Long-lived credentials are HttpOnly; script-readable tokens live 60 s or less” |
| Logout ends the session on the server | Kept with the deny list | — |
| Deletion removes everything | Clerk keeps logs for 1 day (Hobby) and backups up to 90 days | Say so in the privacy notice |

### Order of work

1. You approve the rule changes and record them in `DEVIATIONS.md`.
2. Create the Clerk development instance (you): email, optional Google, Invite-only, telemetry off.
3. FastAPI: new token check, `clerk_user_id` column, create-on-first-request, logout deny list, tests with self-made keys. All existing API tests must still pass.
4. Frontend: `ClerkProvider`, Clerk’s sign-in components, the Bearer wrapper. No `clerkMiddleware`, no `proxy.ts`.
5. nginx: CSP lines (development hosts on staging only).
6. Deletion through Clerk’s API, the webhook and the retry job; relay allows `api.clerk.com` for the backend only.
7. Remove: register, login, password change, Argon2id, the session table, the lockout counter, the CSRF token. Keep `/auth/me` (now reading the token), export and delete. Tag the last commit with the home-made system.
8. Staging on `http://localhost:8080` with the real no-internet networks.
9. At launch: domain, production instance, DNS records, keys in Parameter Store, webhook endpoint.
10. Invite the first people.

### Way back

The internal user ID stays the key of every table, and there are no outside users yet. To leave Clerk: restore the tagged home-made system, and either import Clerk’s exported password hashes (dashboard CSV only) or ask the \~50 people to set a new password. Watch Clerk’s planned post-quantum token change (“Planned” for Q1 2027): keep the token check in one function, so a second algorithm is a small change.

## 8. Costs

*Version 1. For the new size, section 0.7 replaces these sums.*

Until 2027-04-23 every tier costs the same on AWS: $0 out of pocket. The tiers differ after that date and by whether you buy a domain. All sums are Calculated from the `us-east-2` prices in section 3; the `.com` is $11.08 a year = $0.92 a month.

| Tier | Until 2027-04-23 | After 2027-04-23 | Monthly out of pocket | What you get |
| --- | --- | --- | --- | --- |
| **$0** | Free plan; free first-year `.app` | Export, let the account close | $0 | Full site until 2027-04-23, then offline |
| **Up to $5** | Free plan; `.com` | Paid plan, $25 spend limit, \~$125 promotional credit pays | $0.92 while credit lasts (about 6 months: 125 ÷ 19.48 = 6.4) | Full site to about October 2027 |
| **Up to $10** | as above | After credit: server 8 hours a day | 4.03 + IPv4 1.20 + disks 2.40 + snapshots 0.25 + ECR 0.33 + S3 0.08 + DNS 0.50 + domain 0.92 = **$9.72** | Site up 8 hours a day |
| **Up to $25** | as above | After credit: always on | 19.48 + 0.92 = **$20.40**; $4.60 left for traffic above 1 TB | Full site |

**About the $5 tier after the credit runs out:** the cheapest useful mode is the server on for demos only (100 hours a month), with a smaller root disk and no snapshots: 1.68 + 0.50 + 1.76 + 0.33 + 0.08 + 0.50 = $4.85, plus the domain = **$5.77**. Moving DNS to Cloudflare saves $0.50 ($5.27). So $5 does not quite cover it. Also, a spend limit cannot be set below $20, so the card can be charged up to $20 a month plus tax if something goes wrong.

**Can the $0 tier really not charge?** AWS: “The Free account plan ensures you won’t incur any charges” ([Free plan](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html), Confirmed). It can still cost money in exactly these ways, so each becomes a rule:

1. **Route 53 domain registration** is allowed on this account and cannot be paid by credit. What the Free plan does then is undocumented. Never register a domain in AWS.
2. **Upgrade or advanced features** are one click and permanent. Never press them without a decision.
3. **A payment method may be on file** if AWS asked for one at sign-up. Check AWS Settings → payment method.
4. **The free `.app`** renews at the registrar’s price if auto-renew and a card are on. Transfer it, or turn auto-renew off.
5. **Anthropic** stays prepaid only if auto-reload stays off.
6. **GitHub larger runners** are billed even on public repositories. Use only standard runners and keep no payment method.

**Credit use on the $0 tier:** running all the time from 2026-12-30 to 2027-04-23 (3.75 months) uses 19.48 × 3.75 = **$73**, leaving about $27 for traffic above the free 1 TB, if the $100 is still unspent. Running 8 hours a day until launch saves about $10 a month.

### The 10,000-visitor day

Assumes nothing else used the free 1 TB that month (1 TB = 1,024 GB); US rate $0.085/GB, India $0.109/GB.

| What visitors do | Data out | Above 1 TB | Cost that day |
| --- | --- | --- | --- |
| All open the seat page (24 MB) | 240 GB | 0 | $0 |
| … and 10% open one city (340 MB) | 580 GB | 0 | $0 |
| … and 30% open one city | 1,260 GB | 236 GB | $20–$26 |
| … and all open one city | 3,640 GB | 2,616 GB | $222–$285 |

Requests stay far below the free 10 million (about 81 requests per city, Calculated from the average file size). The server is fine if the public pages are cached at CloudFront.

**What happens on that day:** on the **Free plan**, the last two rows use up the remaining credit, the Free plan ends early, and AWS suspends the account: no card charge, but the site goes down. On the **Paid plan**, the spend limit pauses the project at $25. In both cases the stop switch keeps the rest of the site up: set its hard limit at about **600 GB a day** (or 40 GB an hour) so the free 1 TB is never passed in one day. That threshold is your call (section 10).

## 9. Launch checklist

Twenty-eight steps in order, from this week to the first invitation. **Owner** = only you can do it. **Agent** = an AI coding agent can do it in the repository or with your temporary AWS session. **Approval** = it spends money, changes a rule or is public, so it waits for your explicit yes.

| # | Step | Who | How to check it is done | How to undo it |
| --- | --- | --- | --- | --- |
| 1 | Read the Billing → Credits page; check for a stored payment method | Owner | Balance and expiry dates written in the runbook | — |
| 2 | Back up the films: Drive + one offline drive, with a SHA-256 manifest | Owner | File count, size and one film’s hash match | Delete the copies |
| 3 | GitHub: ruleset on `main`, Dependabot, CodeQL, private reporting, Actions SHA pinning, read-only token | Owner | A direct push to `main` is refused | Disable the ruleset |
| 4 | Decide on Clerk and the four rule changes; record in `DEVIATIONS.md` | Approval | Entry exists | Revert the entry |
| 5 | Scan all git history for secrets (gitleaks or trufflehog) | Agent (owner installs the tool) | Zero findings, or every finding rotated | — |
| 6 | Terraform: `standard` credits (instance + account default), log retention, lifecycle rules, S3 gateway endpoint, hourly backups, 10 alarms or fewer | Agent | `terraform plan` shows them; console shows credit spec `standard` | `terraform apply` of the previous commit |
| 7 | D2: create the private staging server; measure memory under the load test | Agent + owner’s session | 15% headroom, swap-in near zero, no OOM kills | `terraform destroy` of the instance |
| 8 | D3: ECR, OIDC deploy role pinned to `environment:production`, Systems Manager deploys, restore and rollback drills | Agent | Drill timings recorded; deploy role denied extra actions | Revert workflow; destroy role |
| 9 | Clerk development instance: Invite-only, telemetry off | Owner (new account) | Sign-in works on `localhost:3000` | Delete the instance |
| 10 | FastAPI token check, create-on-first-request, deny list, tests with self-made keys | Agent | All API tests pass; bad-token tests fail closed | Revert the pull request |
| 11 | Frontend: Clerk in the browser only, Bearer wrapper; no `clerkMiddleware` | Agent | “Sign in, wait 2 minutes, reload `/plan`” passes on the no-internet network | Revert the pull request |
| 12 | CSP: split policy, `'wasm-unsafe-eval'`, `frame-src`, Clerk hosts; first as Report-Only | Agent | No CSP errors on every 3D page, sign-in and `/plan` | Switch back to the old header |
| 13 | Deletion through Clerk’s API + webhook + retry; relay opens `api.clerk.com` for the backend only | Agent | Deleting a staging user leaves no rows and no Clerk user | Close the relay opening |
| 14 | Remove the home-made sign-in; tag the last commit | Agent | Old routes return 404 | Check out the tag |
| 15 | Real-address handling in nginx and Uvicorn; limits keyed by user ID; FastAPI docs off in production | Agent | Forged `X-Forwarded-For` does not change the logged address | Revert |
| 16 | Accessibility and slow connections: “Skip the film”, reduced motion, size and progress before a city | Agent | Keyboard and reduced-motion check passes | Revert |
| 17 | Privacy notice, terms, “not financial advice”, contact address; Adobe Stock clip list checked | Owner (agent drafts) | Pages live on staging; every clip has a licence type | Edit the pages |
| 18 | Pick the name; run the trademark searches | Owner | No conflicting hit in classes 9, 39, 42 | — |
| 19 | Buy the domain (about $11) at Porkbun or Cloudflare, 2FA, auto-renew, transfer lock | Approval | Registrar shows the domain and 2FA | Let it lapse (cannot be refunded) |
| 20 | Route 53 zone; set the registrar’s name servers to it | Agent | `dig NS` shows Route 53 | Point name servers back |
| 21 | ACM certificate in `us-east-1` via CLI or Terraform; validation CNAMEs | Agent | Certificate status “Issued” | Delete the certificate |
| 22 | Let’s Encrypt certificate on the server with DNS-01; expiry check in the watcher | Agent | Valid certificate for `origin.<domain>` | Revoke and delete |
| 23 | D5: CloudFront with `/media/*` (S3, Origin Access Control), `/_next/static/*`, `/api/*` (forward `Authorization`), custom headers policy, `TLSv1.2_2021`, HTTP/3, IPv6 | Agent | Direct origin requests fail; requests without the secret get 403; caching per path verified | Disable the distribution |
| 24 | Traffic watcher + KeyValueStore stop switch; test both | Agent | A test flag blocks `/media/*` within minutes; email arrives | Remove the schedule; clear the flag |
| 25 | Upload films (M3); compare hashes through CloudFront | Owner (from your Mac) | All five cities match the masters | Delete the release folder |
| 26 | Clerk production instance, DNS records, keys in Parameter Store, webhook endpoint | Owner + agent | Clerk shows the domain verified; production sign-in by hand works | Delete the production instance |
| 27 | Uptime check (UptimeRobot), CloudTrail trail, Cost Anomaly Detection, HSTS at `max-age=300` | Owner + agent | Test alert arrives | Delete the monitors |
| 28 | Public launch and the first invitations | Approval | Invitations accepted; first users created | Switch the distribution off; revoke invitations |

After launch: raise HSTS step by step to two years over about six weeks; reconsider the VPC origin after D3 has been stable; decide by 2027-03-24 what happens after 2027-04-23.

## 10. Decisions for you

*Version 1. Section 0.11 adds six decisions for the new size; decisions 4 and 8 here are superseded by 0.11 decisions 5 and 6.*

Nine decisions, in the order the work needs them. Dates are the latest that still leaves time to launch before 2027-04-23.

| # | Decision | My recommendation | Latest sensible date |
| --- | --- | --- | --- |
| 1 | Use Clerk, accepting four project rule changes (section 7) | Yes, browser-only Clerk on the free Hobby plan. If the rules matter more to you, keeping the home-made system is a valid choice | 2027-01-10 |
| 2 | Rename before the public launch | Yes: SwipeTrail, reserve TripCardly, after your trademark check. Keep TripWise as a code name | 2027-02-01 |
| 3 | Domain: pay about $11 a year for a `.com`, or take the free first-year `.app` | Pay for the `.com` (needs your yes: it charges a card) | 2027-02-15 |
| 4 | Hard limit for the film stop switch | 600 GB a day (or 40 GB an hour); email from 10 GB an hour | Before D5 |
| 5 | Which films ship at launch | Ship all five cities if the Adobe Stock check passes; drop any city with a nearly unedited stock clip until it is re-edited | Before upload (M3) |
| 6 | Claim Clerk’s Student plan | Not at launch. Claim it only if you need MFA or passkeys, after reading what happens at graduation, and never with a card unless you approve it | At D5 or later |
| 7 | Try the private server (VPC origin) | Only after D3 is stable, and only if the one-hour IPv6 test passes; good interview material, not needed by the site | 2027-03-01 |
| 8 | After 2027-04-23: export and close ($0), or upgrade to Paid with a $25 spend limit | Close and export unless you want the site live for interviews after April. Upgrading needs a card on file and is permanent | **2027-03-24** |
| 9 | Talk to a lawyer about GDPR, UAE and India DPDP before any UAE- or EU-facing promotion | Not needed for an invite-only beta; yes before marketing to the UAE or EU | Before any public promotion |

## 11. Still unknown

Each of these could change a part of the plan; none blocks starting D2.

| Unknown | How to find out | What it could change |
| --- | --- | --- |
| Remaining AWS credit and each credit’s expiry | Billing → Credits | How long the server can run always on |
| Whether AWS stored a payment method | AWS Settings → payment method | How strictly the $0 rules matter |
| ACM certificate in `us-east-1` actually issues | Request it right after buying the domain (free) | Fallback: app served from the server, films on `*.cloudfront.net` |
| Whether `t4g.small` launches on the Free plan | `run-instances --dry-run`; check the vCPU quota | Server choice |
| Memory and CPU under load | The D2/D3 load test | Instance size; maybe the Paid plan |
| Clerk browser-only mode with no server code | Sign in, wait 2 minutes, reload `/plan` | Frontend needs an `api.clerk.com` opening |
| Invite-only free in Clerk production | Clerk dashboard → Access mode | Use Waitlist instead |
| Clerk Student plan after graduation; card needed | The claim screen; Clerk support | Whether to claim it |
| Clerk outages April–December 2026 | `status.clerk.com/incidents` | How much to warn before demos |
| Clerk’s post-quantum token change (Q1 2027) | Clerk’s changelog | Token check code |
| Experimental SRI removes `'unsafe-inline'` | Build with it and check the console | The CSP split |
| Which 3D libraries need WebAssembly or `SharedArrayBuffer`; MapLibre version | Report-Only CSP on each page; `package.json` | CSP and isolation headers |
| CloudFront metric delay and distribution change time | Time a test of the watcher | Stop-switch threshold |
| What still bills during a spend-limit pause, and whether CloudFront is switched off | AWS Support (free basic support) | Safety of the Paid option |
| WAF on CloudFront for this account | Not needed; do not test (it spends credit) | Only if abuse appears |
| Session Manager and ECR over IPv6 only | The one-hour test | The VPC-origin upgrade |
| Trademark hits in India, EU, WIPO; social handles | The manual searches (D8) | The name |
| Name.com renewal price and card requirement | Read the cart before checkout | The $0 domain |
| India DPDP gazette text and dates | e-Gazette, G.S.R. 843–846(E) | Legal timing |
| Mumbai to Ohio latency | Console: Network Manager → Infrastructure performance; testers’ browser timings | How much to cache at the edge |
| Whether Dependabot updates image digests | One test pull request | Renovate or not |

## 12. Sources

The 67 sources the recommendations rest on are below; all 368 pages read are listed in `/mnt/project-files/tripwise-aws/sources-all.md`. “Read” is 2026-12-30 unless noted; where the fetch tool served a stored copy, its date is in brackets. **Official** = the publisher’s own documentation, price list, terms or a standards body.

| Source | Publisher | Read (copy) | Region or plan | Used for | Official |
| --- | --- | --- | --- | --- | --- |
| [SCPs and RCPs for projects](https://docs.aws.amazon.com/accounts/latest/reference/scps-and-rcps-for-projects.md) | AWS | (2026-12-24) | Free and Paid plan | What the account may do in each region; spend-limit policies | Yes |
| [Supported services, new experience](https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.md) | AWS | (2026-12-29) | Free and Paid plan | Service list and exclusions | Yes |
| [Project regions](https://docs.aws.amazon.com/accounts/latest/reference/project-regions.md) | AWS | 2026-12-30 | `us-east-2` | Fixed region, global services | Yes |
| [Sign up for AWS](https://docs.aws.amazon.com/accounts/latest/reference/sign-up-for-aws.html) | AWS | (2026-12-29) | New vs advanced | Region cannot change | Yes |
| [Activate advanced features](https://docs.aws.amazon.com/accounts/latest/reference/activate-advanced-features.md) | AWS | (2026-12-29) | New experience | Irreversible, removes spend limits | Yes |
| [Upgrade account](https://docs.aws.amazon.com/accounts/latest/reference/upgrade-account.md) | AWS | (2026-12-29) | Free to Paid | Upgrade is permanent | Yes |
| [Create a spend limit](https://docs.aws.amazon.com/accounts/latest/reference/create-spend-limit.md) | AWS | (2026-12-29) | Paid plan | Minimum, credits excluded, pause, 90 days | Yes |
| [Why one Region is the way to start](https://builder.aws.com/content/3MOL0DocCoCqS7ET4RglTGMpU9y/why-one-region-is-the-way-to-start-and-how-we-made-it-work) | AWS engineers, Builder Center | (2026-12-12) | New experience | `us-east-1` use for global services; no cross-region alarms | Semi (staff post) |
| [How AWS built spend limits](https://builder.aws.com/content/3MLDoBjPk7FQXmNxwy3fPZ08DwM/how-aws-built-spend-limits-turning-cost-alerts-into-cost-enforcement) | AWS engineer, Builder Center | 2026-12-30 | Paid plan | Never charged above the limit | Semi (staff post) |
| [Free and Paid account plans](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html) | AWS | (2026-12-29) | Free plan | 6 months or credit, closure, 90 days, no charges | Yes |
| [Free Tier FAQ](https://aws.amazon.com/free/free-tier-faqs/) | AWS | (2026-12-29) | Free plan | Credit expiry (6 vs 12 months), suspension, card at sign-up | Yes |
| [Earning credits](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans-activities.html) | AWS | (2026-12-27) | Free and Paid | $20 per activity | Yes |
| [EC2 Free Tier usage](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html) | AWS | (2026-12-29) | Free plan | Eligible types; credits, not hours | Yes |
| [Unlimited mode](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/burstable-performance-instances-unlimited-mode-concepts.html) | AWS | (2026-12-21) | All | T4g default and surplus charges | Yes |
| AWS Price List, EC2 `us-east-2` (`pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/.../us-east-2/index.json`) | AWS | 2026-12-30 (published 2026-12-29) | `us-east-2` | Server, credit, disk and snapshot prices | Yes |
| [Price List, VPC `us-east-2`](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonVPC/current/us-east-2/index.json) | AWS | 2026-12-30 (published 2026-12-14) | `us-east-2` | IPv4 address, endpoints | Yes |
| [Price List, ELB `us-east-2`](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AWSELB/current/us-east-2/index.json) | AWS | 2026-12-30 (published 2026-12-10) | `us-east-2` | ALB and LCU | Yes |
| [Price List, CloudWatch `us-east-2`](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonCloudWatch/current/us-east-2/index.json) | AWS | 2026-12-30 | `us-east-2` | Alarms, metrics, logs | Yes |
| [VPC pricing](https://aws.amazon.com/vpc/pricing/) | AWS | (2026-12-29) | `us-east-2` | NAT gateway, gateway endpoints | Yes |
| [CloudFront pay-as-you-go](https://aws.amazon.com/cloudfront/pricing/pay-as-you-go/) | AWS | (2026-12-29; updated 2026-12-16) | Global | 1 TB and 10 M free; per-GB by area | Yes |
| [CloudFront flat-rate plans](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/flat-rate-pricing-plan.html) | AWS | (2026-12-29) | Flat-rate | Allowances, Free Tier block | Yes |
| [Pricing Plan Manager plans](https://docs.aws.amazon.com/PricingPlanManager/latest/UserGuide/plans.html) | AWS | (2026-12-25) | Flat-rate | “Free Tier accounts cannot use” | Yes |
| [CloudFront VPC origins](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/private-content-vpc-origins.html) | AWS | 2026-12-30 | `us-east-2` | Private server option | Yes |
| [IPv6 support by service](https://docs.aws.amazon.com/vpc/latest/userguide/aws-ipv6-support.html) | AWS | (2026-12-18) | — | Systems Manager not IPv6-only | Yes |
| [ACM pricing](https://aws.amazon.com/certificate-manager/pricing/) | AWS | (2026-12-27; updated 2026-12-16) | — | Free public and exportable certificates | Yes |
| [ACM DNS validation](https://docs.aws.amazon.com/acm/latest/userguide/dns-validation.html) | AWS | (2026-12-27) | — | Renewal needs the CNAME | Yes |
| [CloudFront security policies](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/secure-connections-supported-viewer-protocols-ciphers.html) | AWS | (2026-12-26) | — | TLS policies, post-quantum | Yes |
| [WAF pricing](https://aws.amazon.com/waf/pricing) | AWS | 2026-12-29 (updated 2026-12-16) | Global | Price change on 2027-02-01 | Yes |
| [SQLite: when to use](https://www.sqlite.org/whentouse.html) | SQLite | (2026-12-29; page 2025-05-31) | — | 100,000 hits a day | Yes |
| [SQLite over a network](https://www.sqlite.org/useovernet.html) | SQLite | (2026-12-29) | — | EFS corruption risk | Yes |
| [Litestream tips](https://litestream.io/tips/) | Litestream | (2026-12-29) | v0.5 | Caveats | Maintainer |
| [Clerk pricing](https://clerk.com/pricing) | Clerk | (2026-12-29) | All plans | Hobby limits, no card, Waitlist | Yes |
| [Manual JWT verification](https://clerk.com/docs/guides/sessions/manual-jwt-verification) | Clerk | (2026-12-29) | All | Offline checks, `azp`, `sts` | Yes |
| [Clerk CSP](https://clerk.com/docs/guides/secure/best-practices/csp-headers) | Clerk | 2026-12-30 (updated 2026-12-18) | All | CSP lines | Yes |
| [Restricting access](https://clerk.com/docs/guides/secure/restricting-access) | Clerk | (2026-12-29) | All | Invite-only, allowlist paid | Yes |
| [Secret key IP allowlist](https://clerk.com/docs/guides/secure/secret-key-ip-allowlist.md) | Clerk | 2026-12-30 | All | Middleware calls Clerk’s API; API accepts IPv6 | Yes |
| [Production deployment](https://clerk.com/docs/guides/development/deployment/production) | Clerk | (2026-12-29) | Production | Owned domain, CAA | Yes |
| [Post-quantum cryptography](https://clerk.com/docs/guides/how-clerk-works/security/post-quantum-cryptography) | Clerk | 2026-12-30 (updated 2026-12-18) | All | Q1 2027 token change | Yes |
| [Standard terms](https://clerk.com/legal/standard-terms.md) | Clerk | 2026-12-30 (updated 2026-10-01) | All | No card or financial data | Yes |
| [Data processing agreement](https://clerk.com/legal/dpa) | Clerk | 2026-12-30 (DPA 2024-11-26) | All | Processor terms, US transfer | Yes |
| [Outage postmortem 2026-02-19](https://clerk.com/blog/2026-02-19-system-outage-postmortem) | Clerk | (2026-12-29) | — | Outage history | Yes |
| [New plans, more value](https://clerk.com/changelog/2026-02-05-new-plans-more-value) | Clerk | (2026-12-29) | All | 50,000 retained users | Yes |
| [Next.js CSP guide](https://nextjs.org/docs/app/guides/content-security-policy) | Next.js | 2026-12-29 (updated 2026-11-16) | v16 | Nonces, SRI, WebAssembly | Yes |
| [NIST SP 800-63B-4](https://csrc.nist.gov/pubs/sp/800/63/b/4/final) | NIST | 2026-12-30 | — | 100 failed attempts | Yes |
| [OWASP Authentication cheat sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html) | OWASP | 2026-12-29 | — | Per-account counting | Yes |
| [OWASP HTTP headers cheat sheet](https://cheatsheetseries.owasp.org/cheatsheets/HTTP_Headers_Cheat_Sheet.html) | OWASP | 2026-12-29 | — | Header values | Yes |
| [OWASP ASVS](https://asvs.owasp.org/) | OWASP | 2026-12-29 | 5.0.0 | Current version (IDs from a community translation) | Yes |
| [OWASP LLM01:2026](https://genai.owasp.org/llm2026/llm012026-prompt-injection/) | OWASP | 2026-12-29 | 2026 list | Prompt injection | Yes |
| [CA/B Forum ballot SC-081v3](https://cabforum.org/2025/04/11/ballot-sc081v3-introduce-schedule-of-reducing-validity-and-data-reuse-periods/) | CA/Browser Forum | (2026-12-29) | — | Certificate lifetimes | Yes |
| [From 90 to 45 days](https://letsencrypt.org/2025/12/02/from-90-to-45.html) | Let’s Encrypt | 2026-12-29 | — | 64- and 45-day dates | Yes |
| [HSTS preload](https://hstspreload.org/) | Chromium | 2026-12-29 | — | Preload rules, removal time | Yes |
| [CCPA FAQ](https://cppa.ca.gov/faq.html) | California Privacy Protection Agency | 2026-12-29 | California | For-profit businesses only | Yes |
| [DPDP Rules release](https://pib.gov.in/PressReleasePage.aspx?PRID=2190655) | Government of India (PIB) | 2026-12-30 | India | Rules and phasing | Yes |
| [Strictly necessary exception](https://ico.org.uk/for-organisations/direct-marketing-and-privacy-and-electronic-communications/guidance-on-the-use-of-storage-and-access-technologies/what-are-the-exceptions/) | UK ICO | (updated 2026-04-29) | UK | No banner for sign-in cookies | Yes |
| [Student Developer Pack offers](https://education.github.com/pack/offers) | GitHub | (2026-12-23) | Students | Clerk, domains, Sentry | Yes |
| [Pack terms](https://docs.github.com/en/education/about-github-education/github-education-for-students/github-terms-and-conditions-for-the-student-developer-pack) | GitHub | (2026-12-23) | Students | 2-year re-verification | Yes |
| [Actions runner pricing](https://docs.github.com/en/billing/reference/actions-runner-pricing) | GitHub | (2026-12-25) | All | Free for public repositories | Yes |
| [Arm runners for public repositories](https://github.blog/changelog/2025-08-07-arm64-hosted-runners-for-public-repositories-are-now-generally-available/) | GitHub | (2026-12-01) | Public | Free Arm builds | Yes |
| [About rulesets](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets) | GitHub | (2026-11-27) | Free | Rulesets on public repositories | Yes |
| [OIDC in AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws) | GitHub | 2026-12-19 | — | Pin the `sub` claim | Yes |
| [Porkbun prices](https://porkbun.com/llms/pricing) | Porkbun | (2026-10-26) | — | Domain prices | Yes |
| [ICANN ERRP](https://www.icann.org/resources/pages/errp-2013-02-28-en) | ICANN | 2026-12-30 | gTLDs | Expiry rules | Yes |
| [USPTO TSDR, TRIPWISE](https://tsdr.uspto.gov/statusview/sn98800193) | USPTO | 2026-12-30 | US | Trademark status | Yes |
| [App Store: TripWise](https://apps.apple.com/us/app/tripwise/id6741593886) | Apple | (2026-10-29 to 2026-11-27) | US store | Same-name apps | Yes |
| [Adobe Stock licence terms](https://stock.adobe.com/license-terms) | Adobe | (2026-10-26) | — | Web use, stand-alone files | Yes |
| [WCAG 2.2, Pause, Stop, Hide](https://www.w3.org/WAI/WCAG22/Understanding/pause-stop-hide.html) | W3C | (2026-12-29) | WCAG 2.2 | Moving content | Yes |
| [Claude API IP addresses](https://platform.claude.com/docs/en/api/ip-addresses) | Anthropic | 2026-12-30 | — | IPv6 range | Yes |

Worker files with the full evidence, claim labels and disagreements: `A1-account-edge-certs-lb.md`, `A2-compute-pricing-data.md`, `B-clerk-auth.md`, `C-security-ratelimit-tls.md`, `D-domain-name-pack-extras.md` and the reviewer’s `E-red-team.md`, all in `/mnt/project-files/tripwise-aws/`.
