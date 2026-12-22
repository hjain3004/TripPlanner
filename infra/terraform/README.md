# TripWise on AWS: infrastructure code

Phases D2 and D3 of the [deployment plan](../../docs/AWS_DEPLOYMENT_PLAN.md): one private server, its
data volume, backups, image registry, deploy path, alarms and budgets. **Nothing here has been
applied yet.** The site it creates is private. Making it public (D5) and giving it
Claude access (L1) are separate changes.

Expected cost: about US$12 a month with the server running 8 hours a day, about US$20 running all
the time ([cost document](../../docs/AWS_COST_AND_CAPACITY.md), prices read 2026-10-22; recheck them
first).

## Check it without an account

```
terraform init -backend=false && terraform validate && terraform test
```

## While the app is still changing

These files deploy the app as it was on 2026-12-22. If any of these change, update the deployment in the same pull
request, because local development will not show the problem:

| Change in the app | What to update |
|---|---|
| A new database or file that must survive a deploy | Keep it in `TRIPWISE_DATA_DIR`; add it to `deploy/aws/backup-s3.sh`, `deploy/aws/restore.sh` and `scripts/d1-backup.sh` |
| A new required setting or key | `deploy/.env.example`; its value goes in Parameter Store on deploy day |
| The backend calls a new website or API | It will be blocked. Only Claude is reachable, through `deploy/egress/nginx.conf` |
| A new container, or a second backend worker | `deploy/compose.yaml` and `deploy/compose.aws.yaml`; the design allows one backend worker only |

`make d1-smoke` tests the running production-like stack locally ([DEPLOYMENT.md](../../docs/DEPLOYMENT.md)). It catches
blocked websites and missing settings that ordinary local development hides.

The Free plan ends on **2027-04-23** whether or not anything is deployed.

## First setup

On the owner's computer, with this repository checked out at `main`:

1. Log in: `aws login --region us-east-2 --profile tripwise`. Install Terraform (`brew install hashicorp/tap/terraform`).
2. `infra/terraform/setup.sh plan`. It refuses any account that is not on the Free plan, creates the private bucket
   for Terraform's records, asks for an alert address (kept in the git-ignored `terraform.tfvars`), and shows what
   would be created. Read it, then run `infra/terraform/setup.sh apply`.
3. Confirm the alert subscription from the email AWS sends.
4. Attach the policy in the `guardrail_policy_arn` output to the administrator user (not possible, and not needed,
   in the new AWS experience: AWS manages the owner's permissions).
5. In GitHub, create the environment `production`, allow only `main`, add yourself as a required
   reviewer, and set its variable `AWS_DEPLOY_ROLE_ARN` from the `deploy_role_arn` output.
6. Run the **Deploy to AWS** workflow from `main`.
7. Install the place catalogs once ([runbook § 8](../../docs/AWS_OPERATIONS_RUNBOOK.md#8-private-staging-deployment-d2)).
   Until then every region is reported as unsupported.

Until the first deploy succeeds, the readiness and backup alarms report a problem. That is correct.

## Open the private site

```
aws ssm start-session --profile tripwise --region us-east-2 --target <instance-id> \
  --document-name AWS-StartPortForwardingSession \
  --parameters portNumber=8080,localPortNumber=8080
```

Then open http://localhost:8080. This needs the Session Manager plugin on your computer.

## Roll back

A deploy that does not become healthy puts the previous release back by itself. To go back later, run
the workflow again with the older commit's SHA. The registry keeps the last five releases.

## Things that stop you on purpose

- The data volume and backups bucket have `prevent_destroy`. Teardown means removing it deliberately.
- A new Amazon Linux image does not replace the running server. To rebuild the server on its existing
  data volume: `terraform apply -replace=aws_instance.app`, then deploy again.
- `account_profile = "P"` needs the owner's approval in `DEVIATIONS.md` first.
