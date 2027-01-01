terraform {
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }

  # The bucket is created once by hand; its name is passed at init time and never committed:
  #   terraform init -backend-config="bucket=<bucket>-tfstate"
  backend "s3" {
    key          = "tripwise/prod.tfstate"
    region       = "us-east-2"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = { project = "tripwise", managed-by = "terraform" }
  }
}

# CloudFront's viewer certificate must be in us-east-1. This project may use ACM there because
# it supports a global service (docs/AWS_RESEARCH_REPORT.md, the account's policies).
provider "aws" {
  alias  = "us_east_1"
  region = "us-east-1"

  default_tags {
    tags = { project = "tripwise", managed-by = "terraform" }
  }
}

data "aws_caller_identity" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
  registry   = "${local.account_id}.dkr.ecr.${var.region}.amazonaws.com"
  arch       = startswith(var.instance_type, "t4g.") ? "arm64" : "x86_64"
  parameters = "/tripwise/prod"
}
