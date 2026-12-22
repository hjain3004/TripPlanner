# Properties that must hold whatever else changes. Runs without an AWS account:
#   terraform init -backend=false && terraform test
mock_provider "aws" {
  mock_data "aws_iam_policy_document" {
    defaults = { json = "{}" }
  }
  mock_data "aws_caller_identity" {
    defaults = { account_id = "000000000000" }
  }
  mock_data "aws_availability_zones" {
    defaults = { names = ["us-east-2a"] }
  }
  mock_resource "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::000000000000:role/mock" }
  }
  mock_resource "aws_iam_policy" {
    defaults = { arn = "arn:aws:iam::000000000000:policy/mock" }
  }
  mock_resource "aws_iam_openid_connect_provider" {
    defaults = { arn = "arn:aws:iam::000000000000:oidc-provider/mock" }
  }
  mock_resource "aws_sns_topic" {
    defaults = { arn = "arn:aws:sns:us-east-2:000000000000:mock" }
  }
}

variables {
  backup_bucket_name  = "example-backups"
  alert_email         = "owner@example.com"
  repository_url      = "https://github.com/example/example.git"
  github_oidc_subject = "repo:example@1/example@2:environment:production"
}

run "free_plan_defaults" {
  command = apply

  assert {
    condition     = aws_budgets_budget.this["tripwise-daily-usage"].time_unit == "DAILY" && !aws_budgets_budget.this["tripwise-daily-usage"].cost_types[0].include_credit
    error_message = "Unplanned use of credit must raise an alert within a day."
  }

  assert {
    condition     = aws_instance.app.metadata_options[0].http_tokens == "required" && aws_instance.app.metadata_options[0].http_put_response_hop_limit == 1
    error_message = "Containers must not be able to obtain the instance's credentials."
  }
  assert {
    condition     = aws_instance.app.credit_specification[0].cpu_credits == "standard"
    error_message = "Unlimited CPU credits are billed."
  }
  assert {
    condition     = aws_ebs_volume.data.encrypted && aws_instance.app.root_block_device[0].encrypted
    error_message = "Both volumes must be encrypted."
  }
  assert {
    condition     = length(aws_budgets_budget_action.stop_instance) == 0
    error_message = "The stop action belongs to the Paid plan only."
  }
  assert {
    condition     = length(aws_cloudwatch_metric_alarm.this) <= 10
    error_message = "More than ten alarms are billed."
  }
}

run "paid_plan_can_stop_the_instance" {
  command = apply
  variables {
    account_profile = "P"
  }
  assert {
    condition     = length(aws_budgets_budget_action.stop_instance) == 1
    error_message = "The Paid plan needs the automatic stop."
  }
}

run "medium_instance_refused_on_free_plan" {
  command = plan
  variables {
    instance_type = "t4g.medium"
  }
  expect_failures = [var.instance_type]
}

run "wildcard_deploy_subject_refused" {
  command = plan
  variables {
    github_oidc_subject = "repo:example/example:*"
  }
  expect_failures = [var.github_oidc_subject]
}
