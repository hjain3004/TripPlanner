data "aws_ssm_parameter" "al2023" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-${local.arch}"
}

resource "aws_ebs_encryption_by_default" "this" {
  enabled = true
}

resource "aws_ebs_volume" "data" {
  availability_zone = aws_subnet.public.availability_zone
  size              = 10
  type              = "gp3"
  encrypted         = true
  tags              = { Name = "tripwise-data", "tripwise:backup" = "daily" }

  # Accounts and the Claude spend ledger live here. Teardown must remove this line on purpose.
  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_instance" "app" {
  ami                         = data.aws_ssm_parameter.al2023.insecure_value
  instance_type               = var.instance_type
  subnet_id                   = aws_subnet.public.id
  vpc_security_group_ids      = [aws_security_group.origin.id]
  associate_public_ip_address = true # free while stopped, unlike an Elastic IP; D5 adds one
  iam_instance_profile        = aws_iam_instance_profile.host.name

  user_data = templatefile("${path.module}/files/bootstrap.sh.tftpl", {
    data_volume_id = aws_ebs_volume.data.id
    region         = var.region
    registry       = local.registry
    backup_bucket  = aws_s3_bucket.backups.bucket
    parameter_path = local.parameters
    repository_url = var.repository_url
    agent_config   = file("${path.module}/files/cloudwatch-agent.json")
  })

  credit_specification {
    cpu_credits = "standard" # "unlimited" bills surplus credits
  }

  metadata_options {
    http_tokens                 = "required"
    http_put_response_hop_limit = 1 # containers cannot obtain the instance's credentials
  }

  root_block_device {
    volume_type = "gp3"
    volume_size = 20
    encrypted   = true
  }

  tags = { Name = "tripwise-app", "tripwise:role" = "app" }

  # A newer AMI or bootstrap script must not replace a running server as a side effect. To rebuild
  # it deliberately: terraform apply -replace=aws_instance.app
  lifecycle {
    ignore_changes = [ami, user_data]
  }

  depends_on = [aws_ebs_encryption_by_default.this, aws_iam_role_policy.host]
}

resource "aws_volume_attachment" "data" {
  device_name                    = "/dev/sdf"
  volume_id                      = aws_ebs_volume.data.id
  instance_id                    = aws_instance.app.id
  stop_instance_before_detaching = true
}

data "aws_iam_policy_document" "ec2_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "host" {
  name               = "tripwise-host"
  assume_role_policy = data.aws_iam_policy_document.ec2_trust.json
}

resource "aws_iam_instance_profile" "host" {
  name = "tripwise-host"
  role = aws_iam_role.host.name
}

data "aws_iam_policy_document" "host" {
  statement {
    sid       = "AddBackupsOnly"
    actions   = ["s3:PutObject"]
    resources = ["${aws_s3_bucket.backups.arn}/backups/*"]
  }

  statement {
    sid       = "ReadPlaceCatalogs"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.backups.arn}/catalogs/*"]
  }

  statement {
    sid       = "ReadOwnConfiguration"
    actions   = ["ssm:GetParametersByPath"]
    resources = ["arn:aws:ssm:${var.region}:${local.account_id}:parameter${local.parameters}/*"]
  }

  statement {
    sid       = "EcrLogin"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    sid       = "PullImages"
    actions   = ["ecr:BatchCheckLayerAvailability", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
    resources = [for r in aws_ecr_repository.app : r.arn]
  }

  statement {
    sid       = "WriteLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = [for g in aws_cloudwatch_log_group.service : "${g.arn}:*"]
  }

  statement {
    sid       = "PublishMetrics"
    actions   = ["cloudwatch:PutMetricData"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "cloudwatch:namespace"
      values   = ["TripWise"]
    }
  }
}

resource "aws_iam_role_policy" "host" {
  name   = "tripwise-host"
  role   = aws_iam_role.host.id
  policy = data.aws_iam_policy_document.host.json
}

# Session Manager and Run Command.
resource "aws_iam_role_policy_attachment" "ssm" {
  role       = aws_iam_role.host.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}
