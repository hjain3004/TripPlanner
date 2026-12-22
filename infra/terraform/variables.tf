variable "region" {
  description = "The only region used. A project in the new AWS experience can create resources in its own region only."
  type        = string
  default     = "us-east-2"
}

variable "account_profile" {
  description = "F: Free account plan, no charges possible. P: Paid plan, which needs the owner's approval recorded in DEVIATIONS.md first (docs/AWS_DEPLOYMENT_PLAN.md section 4)."
  type        = string
  default     = "F"

  validation {
    condition     = contains(["F", "P"], var.account_profile)
    error_message = "Use F or P."
  }
}

variable "instance_type" {
  description = "t4g.small first; t3.small if a dependency fails on Arm; t4g.medium only on profile P."
  type        = string
  default     = "t4g.small"

  validation {
    condition     = contains(["t4g.small", "t3.small", "t4g.medium"], var.instance_type)
    error_message = "Use t4g.small, t3.small or t4g.medium."
  }

  validation {
    condition     = var.instance_type != "t4g.medium" || var.account_profile == "P"
    error_message = "t4g.medium cannot be launched on the Free account plan."
  }
}

variable "backup_bucket_name" {
  description = "Globally unique name for the private backups bucket."
  type        = string
}

variable "alert_email" {
  description = "Receives budget and alarm notifications. AWS emails a confirmation link first."
  type        = string
  sensitive   = true
}

variable "alarm_emails_enabled" {
  description = "Set to false while staging is deliberately stopped, so alarms stay quiet."
  type        = bool
  default     = true
}

variable "monthly_budget_usd" {
  description = "Planned monthly spend before credits (docs/AWS_COST_AND_CAPACITY.md section 2.2)."
  type        = number
  default     = 21
}

variable "credit_allocation_usd" {
  description = "AWS credit this deployment may use up. Alerts at 50, 75 and 90 percent."
  type        = number
  default     = 100
}

variable "repository_url" {
  description = "HTTPS clone URL. The host fetches deployment files from it without credentials, so the repository must be public."
  type        = string

  validation {
    condition     = can(regex("^https://github\\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\\.git$", var.repository_url))
    error_message = "Use https://github.com/<owner>/<repo>.git."
  }
}

variable "github_oidc_subject" {
  description = "Exact subject of the production environment's token. Repositories created after 2026-07-15 use repo:<owner>@<owner-id>/<repo>@<repo-id>:environment:production."
  type        = string

  validation {
    condition     = can(regex("^repo:[^*?]+:environment:production$", var.github_oidc_subject))
    error_message = "Must be one exact subject, without wildcards, ending in :environment:production."
  }
}
