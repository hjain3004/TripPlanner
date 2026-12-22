# One public subnet and an internet gateway: the instance needs outbound HTTPS, and a NAT gateway
# alone would cost more than everything else together.
data "aws_availability_zones" "available" {
  state = "available"

  filter {
    name   = "opt-in-status"
    values = ["opt-in-not-required"]
  }
}

resource "aws_vpc" "main" {
  cidr_block           = "10.20.0.0/24"
  enable_dns_hostnames = true
  tags                 = { Name = "tripwise" }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
}

resource "aws_subnet" "public" {
  vpc_id            = aws_vpc.main.id
  cidr_block        = "10.20.0.0/26"
  availability_zone = data.aws_availability_zones.available.names[0]
  tags              = { Name = "tripwise-public" }

  # A new zone would replace the subnet and strand the data volume in the old one.
  lifecycle {
    ignore_changes = [availability_zone]
  }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }
}

resource "aws_route_table_association" "public" {
  subnet_id      = aws_subnet.public.id
  route_table_id = aws_route_table.public.id
}

# No inbound rule at all: administration goes through Systems Manager, which the instance dials out
# to. The public edge (D5) adds exactly one, for CloudFront, after the owner approves going public.
resource "aws_security_group" "origin" {
  name        = "tripwise-origin"
  description = "TripWise host: no inbound, outbound HTTPS only"
  vpc_id      = aws_vpc.main.id
}

resource "aws_vpc_security_group_egress_rule" "https" {
  security_group_id = aws_security_group.origin.id
  description       = "ECR, Systems Manager, S3, CloudWatch, GitHub, OS packages"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}
