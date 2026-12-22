# AWS private staging: files for phases D2 and D3

2026-12-22 · branch `codex/aws-infrastructure-code` · follows [the plan](../docs/AWS_DEPLOYMENT_PLAN.md)

**What now works:** the owner can create the private server, deploy a merged commit to it by hand from GitHub,
and have a bad release undone automatically. Backups go to S3 every six hours. **Nothing has been created on
AWS**, and no credential, paid call or cloud call was used.

## Rehearsed locally

On a local Docker host, with the real application images and the real host scripts. The `aws` command was
replaced by a stand-in and ECR by a local registry.

| Situation | Result |
|---|---|
| First deploy, then an upgrade | Healthy in about 13 seconds each; accounts kept |
| A commit that is not on `main` | Refused |
| A release that does not start | Previous release running again about 16 seconds after the deploy began; sign-in works |
| S3 unavailable before a deploy | Deploy stops; nothing changed |
| Image missing from the registry | Running release untouched |
| Deploy while the site is completely down | Works; the databases are backed up first |
| Two operations at once | The second is refused |
| Restore of a good backup | About 13 seconds; the later account is gone, the earlier one signs in |
| Restore of a truncated, wrong-type or wrong-checksum file | Refused before anything stops |
| Restore of a database that starts but cannot sign anyone in | Original database put back |
| Data volume not mounted | Backend refuses to start instead of serving an empty database |
| Configuration value containing `$`, `#`, quotes | Reaches the backend unchanged |

The rehearsal found two real faults, now fixed. The first smoke check reported a damaged accounts database as
restored, because nothing it called read that database. The pre-deploy backup needed a running backend, so a
fix could not be deployed while the site was down.

Terraform validates against the real AWS provider schema, and its guards run against a mocked provider.

## Route to Claude

Off unless Parameter Store configures the Claude provider. Rehearsed with a fake Claude server that had its
own certificate; no real call was made.

| Attempt from the backend | Result |
|---|---|
| The application's own Claude client, signed-in user, real `/plan` request | Reached the fake server; its error came back as a clear planning failure |
| A server with an untrusted certificate | Refused by the client |
| Another site by name or address, or another name through the relay | Blocked |
| The instance's metadata address | Blocked |
| Provider setting removed, then a deploy | Relay gone, no route out |

The relay asks the VPC's own name server for the address; the rehearsal had to use Docker's, so that one line
is unproven until it runs on AWS.

## Not proven

- **Anything that needs AWS:** IAM policies, the first-boot script on Amazon Linux, CloudWatch, budgets, OIDC.
  A mocked provider accepts permissions that the real one may reject.
- The images on Arm, and memory under load on a 2 GiB machine.
- The deploy workflow itself, which cannot run without the AWS role.

## Still missing before the site is useful or public

1. **Claude access:** the route exists (below) but is off, and has never reached the real Claude.
2. **Public readiness (D4):** sign-in screen, rate limits, and authentication on `/plan` and `/places/search`.
3. **The public address (D5):** domain, CloudFront, certificates. Needs the owner's explicit approval.
