# The shared PostgreSQL database (owner, 2027-01-01: 100 users and 50 plans at once on Postgres).
# One db.t4g.micro in private subnets, reachable only from the app server's security group. The
# backend reaches it through the egress relay (deploy/compose.database.yaml) and checks the server
# certificate with verify-full. Daily pg_dump copies go to S3 (deploy/aws/backup-s3.sh).

# RDS needs a subnet group in two zones even for a single-zone database. These subnets have no
# route to the internet gateway.
resource "aws_subnet" "database" {
  for_each          = { a = 0, b = 1 }
  vpc_id            = aws_vpc.main.id
  cidr_block        = cidrsubnet(aws_vpc.main.cidr_block, 3, 2 + each.value) # 10.20.0.64/27, .96/27
  availability_zone = data.aws_availability_zones.available.names[each.value]
  tags              = { Name = "tripwise-database-${each.key}" }

  lifecycle {
    ignore_changes = [availability_zone]
  }
}

resource "aws_db_subnet_group" "main" {
  name       = "tripwise"
  subnet_ids = [for s in aws_subnet.database : s.id]
}

resource "aws_security_group" "database" {
  name        = "tripwise-database"
  description = "TripWise PostgreSQL: the app server only"
  vpc_id      = aws_vpc.main.id
}

# The database's only way in: PostgreSQL from the app server's security group, not from an address.
resource "aws_vpc_security_group_ingress_rule" "database_from_app" {
  security_group_id            = aws_security_group.database.id
  description                  = "PostgreSQL from the app server"
  referenced_security_group_id = aws_security_group.origin.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

resource "aws_vpc_security_group_egress_rule" "app_to_database" {
  security_group_id            = aws_security_group.origin.id
  description                  = "PostgreSQL to the database only"
  referenced_security_group_id = aws_security_group.database.id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
}

resource "aws_db_parameter_group" "main" {
  name   = "tripwise-postgres${var.postgres_major_version}"
  family = "postgres${var.postgres_major_version}"

  parameter {
    name  = "rds.force_ssl"
    value = "1"
  }

  # A statement that runs longer than a minute is a bug, not a plan.
  parameter {
    name  = "statement_timeout"
    value = "60000"
  }

  parameter {
    name  = "log_min_duration_statement"
    value = "2000"
  }
}

# A random password that never enters the Terraform state: RDS and Parameter Store each receive it
# once as a write-only value. To change it, raise database_password_version and apply.
ephemeral "aws_secretsmanager_random_password" "database" {
  password_length     = 40
  exclude_punctuation = true # it sits inside a connection URL
}

resource "aws_db_instance" "main" {
  identifier     = "tripwise"
  engine         = "postgres"
  engine_version = var.postgres_major_version # RDS picks the newest orderable minor version
  instance_class = "db.t4g.micro"

  allocated_storage = 20
  storage_type      = "gp3"
  storage_encrypted = true

  db_name                = "tripwise"
  username               = "tripwise"
  password_wo            = ephemeral.aws_secretsmanager_random_password.database.random_password
  password_wo_version    = var.database_password_version
  db_subnet_group_name   = aws_db_subnet_group.main.name
  vpc_security_group_ids = [aws_security_group.database.id]
  parameter_group_name   = aws_db_parameter_group.main.name
  ca_cert_identifier     = "rds-ca-rsa2048-g1"

  publicly_accessible        = false
  multi_az                   = false
  auto_minor_version_upgrade = true
  maintenance_window         = "sun:09:00-sun:10:00" # 01:00 to 02:00 in California
  backup_window              = "08:00-08:30"
  # The Free plan allows one day of automatic backups; the daily pg_dump copies in S3 keep 60.
  backup_retention_period = var.database_backup_retention_days
  copy_tags_to_snapshot   = true

  deletion_protection       = true
  skip_final_snapshot       = false
  final_snapshot_identifier = "tripwise-final"

  performance_insights_enabled = false
  monitoring_interval          = 0

  tags = { Name = "tripwise", "tripwise:role" = "database" }

  lifecycle {
    prevent_destroy = true
  }
}

# The backend's connection URL, read by deploy/aws/render-env.sh like every other setting. The
# host's sslrootcert path is mounted by deploy/compose.database.yaml.
resource "aws_ssm_parameter" "database_url" {
  name             = "${local.parameters}/env/TRIPWISE_DATABASE_URL"
  type             = "SecureString"
  value_wo_version = var.database_password_version
  value_wo = join("", [
    "postgresql://tripwise:",
    ephemeral.aws_secretsmanager_random_password.database.random_password,
    "@${aws_db_instance.main.address}:${aws_db_instance.main.port}/tripwise",
    "?sslmode=verify-full&sslrootcert=/run/tripwise/rds-ca.pem",
  ])
}
