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
  description = "Planned monthly spend before credits: $33.46 with the RDS database (plan version 2, pull request 112)."
  type        = number
  default     = 34
}

variable "credit_allocation_usd" {
  description = "AWS credit this deployment may use up (about $200 on the Free plan). Alerts at 50, 75 and 90 percent."
  type        = number
  default     = 200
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

variable "postgres_major_version" {
  description = "PostgreSQL major version. 16 was orderable for db.t4g.micro in us-east-2 on 2027-01-01; 14 enters paid Extended Support on 2027-03-01."
  type        = string
  default     = "16"

  validation {
    condition     = contains(["16", "17"], var.postgres_major_version)
    error_message = "Use 16 or 17."
  }
}

variable "database_password_version" {
  description = "Raise by one to give the database a new random password. The new one reaches the server at the next deploy."
  type        = number
  default     = 1
}

variable "database_backup_retention_days" {
  description = "RDS automatic backups. The Free plan allows 1; raise it on the Paid plan. Daily dumps in S3 are kept 60 days either way."
  type        = number
  default     = 1

  validation {
    condition     = var.database_backup_retention_days >= 1 && var.database_backup_retention_days <= 35
    error_message = "Use 1 to 35 days."
  }
}

variable "domain_name" {
  description = "The site's domain, such as cardinerary.app. Empty builds no public edge: no DNS zone, certificate, CloudFront or inbound rule."
  type        = string
  default     = ""

  validation {
    condition     = var.domain_name == "" || can(regex("^[a-z0-9-]+(\\.[a-z0-9-]+)+$", var.domain_name))
    error_message = "Use a lower-case domain such as cardinerary.app, or leave it empty."
  }
}

variable "origin_secret" {
  description = "The header CloudFront adds and nginx requires. Generate it with: openssl rand -hex 32. Rotate per the runbook."
  type        = string
  default     = ""
  sensitive   = true

  validation {
    condition     = var.origin_secret == "" || can(regex("^[0-9a-f]{64}$", var.origin_secret))
    error_message = "Use 64 hex characters (openssl rand -hex 32)."
  }
}

variable "acme_email" {
  description = "Let's Encrypt account email for the origin certificate. Expiry warnings go there."
  type        = string
  default     = ""
  sensitive   = true
}

variable "clerk_dns_records" {
  description = "Clerk's production DNS records from its dashboard (Domains): name under the domain => CNAME target, such as { clerk = \"frontend-api.clerk.services\" }."
  type        = map(string)
  default     = {}

  validation {
    condition     = alltrue([for k, v in var.clerk_dns_records : can(regex("^[a-z0-9._-]+$", k)) && can(regex("^[a-z0-9.-]+$", v))])
    error_message = "Names and targets are lower-case host names."
  }
}

variable "txt_records" {
  description = "TXT records to keep in the zone, name under the domain => value, such as Clerk's { _dmarc = \"v=DMARC1; p=none;\" }."
  type        = map(string)
  default     = {}

  validation {
    condition     = alltrue([for k, v in var.txt_records : can(regex("^[a-z0-9._-]+$", k)) && length(v) > 0 && length(v) <= 255 && !strcontains(v, "\"")])
    error_message = "Names are lower-case labels; values are one string of at most 255 characters without double quotes."
  }
}
