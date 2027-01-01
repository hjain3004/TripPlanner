# The public edge (D5, owner's go-ahead 2027-01-01, domain cardinerary.app): a Route 53 zone,
# an ACM certificate in us-east-1, CloudFront in front of everything, and the origin locked to
# CloudFront twice over: the security group admits only CloudFront's addresses, and nginx refuses a
# request without the secret header. Nothing here exists while domain_name is empty.
#
# .app is on the browsers' HTTPS-only list, so there is no plain-HTTP path: viewers are redirected
# to HTTPS and CloudFront reaches the server over HTTPS with its own Let's Encrypt certificate
# (deploy/aws/origin-cert.sh).

locals {
  edge        = var.domain_name != "" ? 1 : 0
  site_names  = var.domain_name == "" ? [] : [var.domain_name, "www.${var.domain_name}"]
  origin_name = "origin.${var.domain_name}"
  # The names the origin certificate covers. CloudFront forwards the viewer's Host, so the origin
  # must present the site's own name as well as origin.<domain>.
  origin_cert_names = var.domain_name == "" ? [] : concat(local.site_names, [local.origin_name])
}

resource "aws_route53_zone" "main" {
  count   = local.edge
  name    = var.domain_name
  comment = "TripWise public site"
}

# --- Viewer certificate (us-east-1) --------------------------------------------------------------

resource "aws_acm_certificate" "site" {
  count                     = local.edge
  provider                  = aws.us_east_1
  domain_name               = var.domain_name
  subject_alternative_names = ["www.${var.domain_name}"]
  validation_method         = "DNS"

  lifecycle {
    create_before_destroy = true
  }
}

# Keyed by the names we asked for, which are known when planning; ACM's answers fill in the values.
locals {
  site_validation = local.edge == 1 ? {
    for o in aws_acm_certificate.site[0].domain_validation_options : o.domain_name => o
  } : {}
}

resource "aws_route53_record" "site_validation" {
  for_each        = toset(local.site_names)
  zone_id         = aws_route53_zone.main[0].zone_id
  name            = local.site_validation[each.key].resource_record_name
  type            = local.site_validation[each.key].resource_record_type
  records         = [local.site_validation[each.key].resource_record_value]
  ttl             = 300
  allow_overwrite = true
}

resource "aws_acm_certificate_validation" "site" {
  count                   = local.edge
  provider                = aws.us_east_1
  certificate_arn         = aws_acm_certificate.site[0].arn
  validation_record_fqdns = [for r in aws_route53_record.site_validation : r.fqdn]
}

# --- Origin: a fixed address, CloudFront's addresses only, a certificate the host renews ---------

resource "aws_eip" "origin" {
  count    = local.edge
  domain   = "vpc"
  instance = aws_instance.app.id
  tags     = { Name = "tripwise-origin" }
}

resource "aws_route53_record" "origin" {
  count   = local.edge
  zone_id = aws_route53_zone.main[0].zone_id
  name    = local.origin_name
  type    = "A"
  ttl     = 300
  records = [aws_eip.origin[0].public_ip]
}

data "aws_ec2_managed_prefix_list" "cloudfront" {
  count = local.edge
  name  = "com.amazonaws.global.cloudfront.origin-facing"
}

# The server's only inbound rule. The prefix list weighs heavily against the security group's
# rule quota, so it stays the only one.
resource "aws_vpc_security_group_ingress_rule" "origin_from_cloudfront" {
  count             = local.edge
  security_group_id = aws_security_group.origin.id
  description       = "HTTPS from CloudFront only; nginx also requires the secret header"
  prefix_list_id    = data.aws_ec2_managed_prefix_list.cloudfront[0].id
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

# What the host reads to set up its edge (deploy/aws/common.sh, origin-cert.sh).
resource "aws_ssm_parameter" "edge" {
  for_each = local.edge == 1 ? {
    DOMAIN         = { value = var.domain_name, secure = false }
    HOSTED_ZONE_ID = { value = aws_route53_zone.main[0].zone_id, secure = false }
    ORIGIN_SECRET  = { value = var.origin_secret, secure = true }
    ACME_EMAIL     = { value = var.acme_email, secure = true }
  } : {}
  name  = "${local.parameters}/edge/${each.key}"
  type  = each.value.secure ? "SecureString" : "String"
  value = each.value.value
}

# The host may write only the ACME challenge records for the names its certificate covers.
data "aws_iam_policy_document" "acme" {
  count = local.edge

  statement {
    sid       = "AcmeChallengeRecordsOnly"
    actions   = ["route53:ChangeResourceRecordSets"]
    resources = [aws_route53_zone.main[0].arn]
    condition {
      test     = "ForAllValues:StringEquals"
      variable = "route53:ChangeResourceRecordSetsNormalizedRecordNames"
      values   = [for n in local.origin_cert_names : "_acme-challenge.${n}"]
    }
    condition {
      test     = "ForAllValues:StringEquals"
      variable = "route53:ChangeResourceRecordSetsRecordTypes"
      values   = ["TXT"]
    }
  }

  statement {
    sid       = "ReadTheZoneAndWaitForChanges"
    actions   = ["route53:ListResourceRecordSets", "route53:GetChange"]
    resources = [aws_route53_zone.main[0].arn, "arn:aws:route53:::change/*"]
  }
}

resource "aws_iam_role_policy" "acme" {
  count  = local.edge
  name   = "tripwise-acme"
  role   = aws_iam_role.host.id
  policy = data.aws_iam_policy_document.acme[0].json
}

# --- CloudFront -----------------------------------------------------------------------------------

# AWS-managed policies, by their fixed ids.
locals {
  cache_disabled            = "4135ea2d-6df8-44a3-9df3-4b5a84be39ad" # Managed-CachingDisabled
  cache_optimized           = "658327ea-f89d-4fab-a63d-7e88639e58f6" # Managed-CachingOptimized
  origin_request_all_viewer = "216adef6-5c7f-47e4-b989-5492eafa07d3" # Managed-AllViewer
}

resource "aws_cloudfront_response_headers_policy" "hsts" {
  count = local.edge
  name  = "tripwise-hsts"

  security_headers_config {
    strict_transport_security {
      access_control_max_age_sec = 63072000 # two years
      include_subdomains         = true
      preload                    = true
      override                   = true
    }
  }
}

resource "aws_cloudfront_distribution" "site" {
  count           = local.edge
  enabled         = true
  is_ipv6_enabled = true
  http_version    = "http2and3"
  price_class     = "PriceClass_All" # India and the UAE are in every class but the cheapest
  aliases         = local.site_names
  comment         = "TripWise"

  origin {
    origin_id   = "server"
    domain_name = local.origin_name

    custom_origin_config {
      http_port                = 80
      https_port               = 443
      origin_protocol_policy   = "https-only"
      origin_ssl_protocols     = ["TLSv1.2"]
      origin_read_timeout      = 60
      origin_keepalive_timeout = 5
    }

    custom_header {
      name  = "X-Tripwise-Origin-Verify"
      value = var.origin_secret
    }
  }

  # Every page and API answer can be about one person: nothing is cached, everything is forwarded.
  default_cache_behavior {
    target_origin_id           = "server"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods             = ["GET", "HEAD"]
    cache_policy_id            = local.cache_disabled
    origin_request_policy_id   = local.origin_request_all_viewer
    response_headers_policy_id = aws_cloudfront_response_headers_policy.hsts[0].id
    compress                   = true
  }

  # Next.js's content-hashed files never change.
  ordered_cache_behavior {
    path_pattern               = "/_next/static/*"
    target_origin_id           = "server"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    cache_policy_id            = local.cache_optimized
    response_headers_policy_id = aws_cloudfront_response_headers_policy.hsts[0].id
    compress                   = true
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    acm_certificate_arn      = aws_acm_certificate_validation.site[0].certificate_arn
    ssl_support_method       = "sni-only"
    minimum_protocol_version = "TLSv1.2_2021"
  }

  lifecycle {
    precondition {
      condition     = var.origin_secret != "" && var.acme_email != ""
      error_message = "The public edge needs origin_secret (openssl rand -hex 32) and acme_email."
    }
  }
}

resource "aws_route53_record" "site" {
  for_each = toset(local.edge == 1 ? flatten([for n in local.site_names : ["${n}|A", "${n}|AAAA"]]) : [])
  zone_id  = aws_route53_zone.main[0].zone_id
  name     = split("|", each.key)[0]
  type     = split("|", each.key)[1]

  alias {
    name                   = aws_cloudfront_distribution.site[0].domain_name
    zone_id                = aws_cloudfront_distribution.site[0].hosted_zone_id
    evaluate_target_health = false
  }
}

# Clerk's production records: its Frontend API (clerk.<domain>), account pages and mail signing.
resource "aws_route53_record" "clerk" {
  for_each = local.edge == 1 ? var.clerk_dns_records : {}
  zone_id  = aws_route53_zone.main[0].zone_id
  name     = "${each.key}.${var.domain_name}"
  type     = "CNAME"
  ttl      = 300
  records  = [each.value]
}

# TXT records from other services, such as the DMARC policy Clerk asks for.
resource "aws_route53_record" "txt" {
  for_each = local.edge == 1 ? var.txt_records : {}
  zone_id  = aws_route53_zone.main[0].zone_id
  name     = "${each.key}.${var.domain_name}"
  type     = "TXT"
  ttl      = 300
  records  = [each.value]
}
