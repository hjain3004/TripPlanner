# TripWise on AWS: infrastructure code

Phases D2 and D3 of the [deployment plan](../../docs/AWS_DEPLOYMENT_PLAN.md): one private server, its
data volume, backups, image registry, deploy path, alarms and budgets. **Nothing here has been
applied; no AWS account exists.** The site it creates is private. Making it public (D5) and giving it
Claude access (L1) are separate changes.

Expected cost: about US$12 a month with the server running 8 hours a day, about US$20 running all
the time ([cost document](../../docs/AWS_COST_AND_CAPACITY.md), prices read 2026-10-22; recheck them
first).

## Check it without an account

```
terraform init -backend=false && terraform validate && terraform test
```

## First setup

The [runbook](../../docs/AWS_OPERATIONS_RUNBOOK.md) sections 1 to 3 cover the account, MFA and the
state bucket. Then, in AWS CloudShell as the administrator. CloudShell does not include Terraform, and the AWS
provider does not fit comfortably in its 1 GB home directory, so install Terraform 1.17.3 from
releases.hashicorp.com and run `export TF_DATA_DIR=/tmp/tripwise-terraform` first.

1. Create `terraform.tfvars` (git-ignored; real values never enter this repository):

   ```hcl
   backup_bucket_name  = "<bucket>-backups"
   alert_email         = "<address you read>"
   repository_url      = "https://github.com/<owner>/<repo>.git"
   github_oidc_subject = "repo:<owner>@<owner-id>/<repo>@<repo-id>:environment:production"
   ```

   This repository was created after 2026-07-15, so GitHub uses the subject form with numeric IDs.
   `gh api repos/<owner>/<repo> --jq '.owner.id, .id'` prints both.
2. `terraform init -backend-config="bucket=<bucket>-tfstate"`, then `terraform plan -out=first.tfplan`.
   Read the plan, then `terraform apply first.tfplan`.
3. Confirm the alert subscription from the email AWS sends.
4. Attach the policy in the `guardrail_policy_arn` output to the administrator user (not possible, and not needed,
   in the new AWS experience: AWS manages the owner's permissions).
5. In GitHub, create the environment `production`, allow only `main`, add yourself as a required
   reviewer, and set its variable `AWS_DEPLOY_ROLE_ARN` from the `deploy_role_arn` output.
6. Run the **Deploy to AWS** workflow from `main`.

Until the first deploy succeeds, the readiness and backup alarms report a problem. That is correct.

## Open the private site

```
aws ssm start-session --target <instance-id> \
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
