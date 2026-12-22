# Budgets notify; they are not a spending cap. AWS refreshes them up to three times a day, so an
# alert can arrive hours after the spend.
locals {
  budgets = {
    # What would actually be charged to the owner, after credits.
    tripwise-out-of-pocket = {
      limit  = 1, unit = "MONTHLY", after_credits = true
      alerts = [{ type = "ACTUAL", kind = "ABSOLUTE_VALUE", at = 0.01 }]
    }
    # The fast one. The planned setup uses about $0.70 a day; $2 means something unplanned is running.
    tripwise-daily-usage = {
      limit  = 2, unit = "DAILY", after_credits = false
      alerts = [{ type = "ACTUAL", kind = "PERCENTAGE", at = 100 }]
    }
    tripwise-monthly-usage = {
      limit  = var.monthly_budget_usd, unit = "MONTHLY", after_credits = false
      alerts = [{ type = "FORECASTED", kind = "PERCENTAGE", at = 100 }]
    }
    # Resets on 1 January; compare with the Billing console's credit balance at each checkpoint.
    tripwise-credit-use = {
      limit  = var.credit_allocation_usd, unit = "ANNUALLY", after_credits = false
      alerts = [for p in [50, 75, 90] : { type = "ACTUAL", kind = "PERCENTAGE", at = p }]
    }
  }
}

resource "aws_budgets_budget" "this" {
  for_each     = local.budgets
  name         = each.key
  budget_type  = "COST"
  limit_amount = tostring(each.value.limit)
  limit_unit   = "USD"
  time_unit    = each.value.unit

  cost_types {
    include_credit = each.value.after_credits
    include_refund = each.value.after_credits
  }

  dynamic "notification" {
    for_each = each.value.alerts
    content {
      notification_type          = notification.value.type
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value.at
      threshold_type             = notification.value.kind
      subscriber_email_addresses = [var.alert_email]
    }
  }
}

# Paid plan only: stop the instance once more than $1 would really be charged.
data "aws_iam_policy_document" "budgets_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["budgets.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

data "aws_iam_policy_document" "budget_stop" {
  statement {
    actions   = ["ec2:DescribeInstanceStatus", "ssm:StartAutomationExecution"]
    resources = ["*"]
  }
  statement {
    actions   = ["ec2:StopInstances"]
    resources = [aws_instance.app.arn]
  }
}

resource "aws_iam_role" "budget_stop" {
  count              = var.account_profile == "P" ? 1 : 0
  name               = "tripwise-budget-stop"
  assume_role_policy = data.aws_iam_policy_document.budgets_trust.json
}

resource "aws_iam_role_policy" "budget_stop" {
  count  = var.account_profile == "P" ? 1 : 0
  name   = "stop-instance"
  role   = aws_iam_role.budget_stop[0].id
  policy = data.aws_iam_policy_document.budget_stop.json
}

resource "aws_budgets_budget_action" "stop_instance" {
  count              = var.account_profile == "P" ? 1 : 0
  budget_name        = aws_budgets_budget.this["tripwise-out-of-pocket"].name
  action_type        = "RUN_SSM_DOCUMENTS"
  approval_model     = "AUTOMATIC"
  notification_type  = "ACTUAL"
  execution_role_arn = aws_iam_role.budget_stop[0].arn

  action_threshold {
    action_threshold_type  = "ABSOLUTE_VALUE"
    action_threshold_value = 1
  }

  definition {
    ssm_action_definition {
      action_sub_type = "STOP_EC2_INSTANCES"
      instance_ids    = [aws_instance.app.id]
      region          = var.region
    }
  }

  subscriber {
    address           = var.alert_email
    subscription_type = "EMAIL"
  }
}

# Attach to the human administrator by hand (runbook section 1). It blocks the expensive mistakes,
# not a determined attacker holding administrator rights.
data "aws_iam_policy_document" "guardrail" {
  statement {
    sid    = "NoExpensiveServices"
    effect = "Deny"
    actions = [
      "ec2:CreateNatGateway",
      "ec2:PurchaseReservedInstancesOffering",
      "eks:CreateCluster",
      "elasticache:Create*",
      "elasticloadbalancing:CreateLoadBalancer",
      "organizations:CreateOrganization",
      "rds:Create*",
      "savingsplans:CreateSavingsPlan",
    ]
    resources = ["*"]
  }

  statement {
    sid       = "OnlyThePlannedInstanceTypes"
    effect    = "Deny"
    actions   = ["ec2:RunInstances"]
    resources = ["arn:aws:ec2:*:*:instance/*"]
    condition {
      test     = "StringNotEquals"
      variable = "ec2:InstanceType"
      values   = [var.instance_type]
    }
  }

  statement {
    sid       = "OnlyThePlannedRegion"
    effect    = "Deny"
    actions   = ["ec2:RunInstances", "ec2:CreateVolume", "ec2:AllocateAddress", "s3:CreateBucket", "ecr:CreateRepository"]
    resources = ["*"]
    condition {
      test     = "StringNotEquals"
      variable = "aws:RequestedRegion"
      values   = [var.region]
    }
  }
}

resource "aws_iam_policy" "guardrail" {
  name        = "tripwise-guardrail"
  description = "Denies resources this project never plans to pay for"
  policy      = data.aws_iam_policy_document.guardrail.json
}
