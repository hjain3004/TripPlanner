resource "aws_cloudwatch_log_group" "service" {
  for_each          = toset(["backend", "frontend", "proxy", "egress"])
  name              = "/tripwise/${each.key}"
  retention_in_days = 14
}

resource "aws_sns_topic" "alerts" {
  name = "tripwise-alerts"
}

resource "aws_sns_topic_subscription" "email" {
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

locals {
  instance = { InstanceId = aws_instance.app.id }
  disk     = { InstanceId = aws_instance.app.id, fstype = "xfs" }

  # Ten alarms and ten custom metrics are free. These are seven and five.
  alarms = {
    host-check-failed = {
      about     = "The instance or its hardware failed a status check"
      namespace = "AWS/EC2", metric = "StatusCheckFailed", dimensions = local.instance
      statistic = "Maximum", comparison = "GreaterThanThreshold", threshold = 0
      period    = 300, periods = 2, missing = "breaching"
    }
    cpu-credits-low = {
      about     = "The burstable instance is about to be throttled to its baseline"
      namespace = "AWS/EC2", metric = "CPUCreditBalance", dimensions = local.instance
      statistic = "Minimum", comparison = "LessThanThreshold", threshold = 30
      period    = 300, periods = 3, missing = "missing"
    }
    memory-high = {
      about     = "Host memory above 85 percent"
      namespace = "TripWise", metric = "mem_used_percent", dimensions = local.instance
      statistic = "Average", comparison = "GreaterThanThreshold", threshold = 85
      period    = 300, periods = 3, missing = "missing"
    }
    data-disk-high = {
      about      = "Data volume above 80 percent"
      namespace  = "TripWise", metric = "disk_used_percent"
      dimensions = merge(local.disk, { path = "/srv/tripwise/data" })
      statistic  = "Maximum", comparison = "GreaterThanThreshold", threshold = 80
      period     = 300, periods = 3, missing = "breaching"
    }
    root-disk-high = {
      about      = "Root volume above 85 percent"
      namespace  = "TripWise", metric = "disk_used_percent"
      dimensions = merge(local.disk, { path = "/" })
      statistic  = "Maximum", comparison = "GreaterThanThreshold", threshold = 85
      period     = 300, periods = 3, missing = "missing"
    }
    stack-not-ready = {
      about     = "The application is not answering its readiness check"
      namespace = "TripWise", metric = "StackReady", dimensions = {}
      statistic = "Maximum", comparison = "LessThanThreshold", threshold = 1
      period    = 300, periods = 3, missing = "breaching"
    }
    no-recent-backup = {
      about     = "No verified backup reached S3 in the last eight hours"
      namespace = "TripWise", metric = "BackupSucceeded", dimensions = {}
      statistic = "Sum", comparison = "LessThanThreshold", threshold = 1
      period    = 3600, periods = 8, missing = "breaching"
    }
  }
}

resource "aws_cloudwatch_metric_alarm" "this" {
  for_each            = local.alarms
  alarm_name          = "tripwise-${each.key}"
  alarm_description   = "${each.value.about}. See docs/AWS_OPERATIONS_RUNBOOK.md."
  namespace           = each.value.namespace
  metric_name         = each.value.metric
  dimensions          = each.value.dimensions
  statistic           = each.value.statistic
  comparison_operator = each.value.comparison
  threshold           = each.value.threshold
  period              = each.value.period
  evaluation_periods  = each.value.periods
  treat_missing_data  = each.value.missing
  actions_enabled     = var.alarm_emails_enabled
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}
