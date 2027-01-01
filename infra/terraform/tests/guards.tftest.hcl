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
    defaults = { names = ["us-east-2a", "us-east-2b"] }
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

mock_provider "aws" {
  alias = "us_east_1"
  mock_resource "aws_acm_certificate" {
    defaults = {
      arn = "arn:aws:acm:us-east-1:000000000000:certificate/mock"
      domain_validation_options = [
        { domain_name = "example.app", resource_record_name = "_a.example.app.", resource_record_type = "CNAME", resource_record_value = "_a.acm-validations.aws." },
        { domain_name = "www.example.app", resource_record_name = "_b.www.example.app.", resource_record_type = "CNAME", resource_record_value = "_b.acm-validations.aws." },
      ]
    }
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

run "the_database_stays_small_private_and_kept" {
  command = apply

  assert {
    condition     = aws_db_instance.main.instance_class == "db.t4g.micro" && !aws_db_instance.main.multi_az
    error_message = "One single-zone db.t4g.micro is the plan; anything larger is re-planned with the owner."
  }
  assert {
    condition     = !aws_db_instance.main.publicly_accessible && aws_db_instance.main.storage_encrypted
    error_message = "The database must be private and encrypted."
  }
  assert {
    condition     = aws_db_instance.main.deletion_protection && !aws_db_instance.main.skip_final_snapshot
    error_message = "The database holds every account: deleting it must take deliberate steps."
  }
  assert {
    condition     = aws_vpc_security_group_ingress_rule.database_from_app.referenced_security_group_id == aws_security_group.origin.id && aws_vpc_security_group_ingress_rule.database_from_app.cidr_ipv4 == null
    error_message = "Only the app server's security group may reach the database."
  }
  assert {
    condition     = aws_ssm_parameter.database_url.type == "SecureString"
    error_message = "The connection URL holds the password."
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

run "other_postgres_versions_refused" {
  command = plan
  variables {
    postgres_major_version = "14"
  }
  expect_failures = [var.postgres_major_version]
}

run "no_public_edge_without_a_domain" {
  command = plan

  assert {
    condition     = length(aws_cloudfront_distribution.site) == 0 && length(aws_vpc_security_group_ingress_rule.origin_from_cloudfront) == 0
    error_message = "The server must accept nothing from outside until a domain is set."
  }
}

run "the_public_edge_is_https_only_and_locked_to_cloudfront" {
  command = apply

  variables {
    domain_name       = "example.app"
    origin_secret     = "0000000000000000000000000000000000000000000000000000000000000000"
    acme_email        = "owner@example.com"
    clerk_dns_records = { clerk = "frontend-api.clerk.services" }
    txt_records       = { _dmarc = "v=DMARC1; p=none;" }
  }

  assert {
    condition     = length(aws_route53_record.site_validation) == 2 && aws_route53_record.site_validation["www.example.app"].name == "_b.www.example.app."
    error_message = "Both names on the viewer certificate get their validation record."
  }
  assert {
    condition     = aws_route53_record.clerk["clerk"].name == "clerk.example.app" && aws_route53_record.clerk["clerk"].type == "CNAME"
    error_message = "Clerk's Frontend API lives at clerk.<domain>."
  }
  assert {
    condition     = aws_route53_record.txt["_dmarc"].name == "_dmarc.example.app" && aws_route53_record.txt["_dmarc"].records == toset(["v=DMARC1; p=none;"])
    error_message = "TXT records keep their value as given."
  }
  assert {
    condition     = aws_cloudfront_distribution.site[0].default_cache_behavior[0].viewer_protocol_policy == "redirect-to-https"
    error_message = "Viewers must be sent to HTTPS."
  }
  assert {
    condition     = one(aws_cloudfront_distribution.site[0].origin).custom_origin_config[0].origin_protocol_policy == "https-only"
    error_message = "CloudFront must reach the server over HTTPS."
  }
  assert {
    condition     = aws_cloudfront_distribution.site[0].viewer_certificate[0].minimum_protocol_version == "TLSv1.2_2021"
    error_message = "TLS 1.2 or newer only."
  }
  assert {
    condition     = aws_vpc_security_group_ingress_rule.origin_from_cloudfront[0].from_port == 443 && aws_vpc_security_group_ingress_rule.origin_from_cloudfront[0].cidr_ipv4 == null
    error_message = "The server admits HTTPS from CloudFront's prefix list only."
  }
  assert {
    condition     = aws_ssm_parameter.edge["ORIGIN_SECRET"].type == "SecureString"
    error_message = "The origin secret is a secret."
  }
}

run "public_edge_refused_without_its_secret" {
  command = plan

  variables {
    domain_name = "example.app"
  }

  expect_failures = [aws_cloudfront_distribution.site]
}
