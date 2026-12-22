#!/usr/bin/env bash
# First-time AWS setup, run by the owner on their own computer:
#
#   infra/terraform/setup.sh plan     prepares, and shows what would be created. Creates only the
#                                     private bucket that holds Terraform's records.
#   infra/terraform/setup.sh apply    creates exactly what the last plan showed.
#
# Needs a browser login (aws login --profile tripwise) and Terraform. Works with macOS's bash 3.2.
set -euo pipefail
cd "$(dirname "$0")"

PROFILE="${AWS_PROFILE:-tripwise}"
REGION=us-east-2
PLAN=first.tfplan
die() { echo "Stopped: $*" >&2; exit 1; }

case "${1:-}" in plan | apply) ;; *) die "use: setup.sh plan, then setup.sh apply" ;; esac
command -v aws >/dev/null || die "the AWS command line is not installed."
command -v terraform >/dev/null || die "Terraform is not installed. On a Mac: brew install hashicorp/tap/terraform"

# Terraform gets the short-lived login through the environment. It is never shown or saved.
CREDS="$(aws configure export-credentials --profile "$PROFILE" --format env)" ||
  die "not logged in. Run: aws login --region $REGION --profile $PROFILE"
eval "$CREDS"
unset CREDS AWS_PROFILE
export AWS_REGION="$REGION" AWS_DEFAULT_REGION="$REGION" AWS_PAGER=""

# The owner approved the Free plan only, because it cannot charge.
TYPE="$(aws freetier get-account-plan-state --region us-east-1 --query accountPlanType --output text)" ||
  die "could not read the account plan."
[ "$TYPE" = FREE ] || die "this account is on the $TYPE plan, which can charge. Only FREE is approved."

if [ "$1" = apply ]; then
  [ -f "$PLAN" ] || die "run setup.sh plan first and read what it shows."
  terraform apply "$PLAN"
  rm -f "$PLAN"
  exit
fi

ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
STATE="tripwise-$ACCOUNT-tfstate"

if ! aws s3api head-bucket --bucket "$STATE" 2>/dev/null; then
  echo "Creating the private bucket for Terraform's records."
  aws s3api create-bucket --bucket "$STATE" \
    --create-bucket-configuration "LocationConstraint=$REGION" >/dev/null
fi
aws s3api put-public-access-block --bucket "$STATE" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-versioning --bucket "$STATE" --versioning-configuration Status=Enabled
aws s3api put-bucket-policy --bucket "$STATE" --policy "{\"Version\":\"2012-10-17\",\"Statement\":[{
  \"Sid\":\"TlsOnly\",\"Effect\":\"Deny\",\"Principal\":\"*\",\"Action\":\"s3:*\",
  \"Resource\":[\"arn:aws:s3:::$STATE\",\"arn:aws:s3:::$STATE/*\"],
  \"Condition\":{\"Bool\":{\"aws:SecureTransport\":\"false\"}}}]}"

if [ ! -f terraform.tfvars ]; then
  printf 'Email address for budget and alarm messages: '
  read -r EMAIL
  case "$EMAIL" in *[\"\\\ ]* | '') die "that does not look like an email address." ;; *@*.*) ;; *) die "that does not look like an email address." ;; esac
  # Git ignores this file. GitHub's identity for this repository includes its numeric IDs.
  cat >terraform.tfvars <<VARS
backup_bucket_name  = "tripwise-$ACCOUNT-backups"
alert_email         = "$EMAIL"
repository_url      = "https://github.com/hjain3004/TripPlanner.git"
github_oidc_subject = "repo:hjain3004@221880875/TripPlanner@1311402666:environment:production"
VARS
fi

terraform init -input=false -backend-config="bucket=$STATE"
terraform plan -input=false -out="$PLAN"
echo
echo "Nothing above has been created yet. To create it: infra/terraform/setup.sh apply"
