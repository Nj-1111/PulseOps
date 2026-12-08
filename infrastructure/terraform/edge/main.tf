locals {
  cluster_name = data.terraform_remote_state.eks.outputs.cluster_name
  oidc_arn     = data.terraform_remote_state.eks.outputs.oidc_provider_arn
  oidc_host    = data.terraform_remote_state.eks.outputs.oidc_host
  block_mode   = var.waf_mode == "block"
}

# ======================================================================================
# 1. AWS Load Balancer Controller: IAM role for its pod (IRSA)
# ======================================================================================
# The controller is a pod in the cluster. When it sees an Ingress it calls AWS APIs to create an
# Application Load Balancer, target groups, security group rules, and to attach the WAF web ACL.
# It needs an IAM role for that. The policy file is the official one from the controller's repository
# (pinned copy in lbc_iam_policy.json).
data "aws_iam_policy_document" "lbc_assume" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [local.oidc_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "${local.oidc_host}:sub"
      values   = ["system:serviceaccount:kube-system:aws-load-balancer-controller"]
    }
    condition {
      test     = "StringEquals"
      variable = "${local.oidc_host}:aud"
      values   = ["sts.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "lbc" {
  name               = "${local.cluster_name}-lbc"
  assume_role_policy = data.aws_iam_policy_document.lbc_assume.json
}

resource "aws_iam_policy" "lbc" {
  name   = "${local.cluster_name}-lbc"
  policy = file("${path.module}/lbc_iam_policy.json")
}

resource "aws_iam_role_policy_attachment" "lbc" {
  role       = aws_iam_role.lbc.name
  policy_arn = aws_iam_policy.lbc.arn
}

# ======================================================================================
# 2. WAF web ACL (REGIONAL: attaches to an Application Load Balancer)
# ======================================================================================
# Rules run in PRIORITY order (lowest number first). The first rule that BLOCKS ends evaluation.
#   1  block-public-writes-to-incidents  policy: nobody on the internet may POST to /incidents*
#   2  rate-limit-actions                per-IP limit on /actions/*  (approve / reject)
#   3  rate-limit-all                    per-IP limit on everything
#  10  AWSManagedRulesCommonRuleSet      AWS's generic web-attack rules (bad inputs, oversized bodies, ...)
#  20  AWSManagedRulesAmazonIpReputationList  IPs AWS knows are abusive
# A rate-based rule counts requests per source IP over a trailing 5-minute window and, once an IP is over
# the limit, blocks that IP until its rate drops back under. The counting is approximate and can lag by
# up to about a minute: it is a flood guard, not an exact meter.
resource "aws_wafv2_web_acl" "main" {
  name        = "${var.name}-web-acl"
  description = "PulseOps API edge protection"
  scope       = "REGIONAL"

  default_action {
    allow {}
  }

  visibility_config {
    cloudwatch_metrics_enabled = true
    metric_name                = "${var.name}-web-acl"
    sampled_requests_enabled   = true
  }

  # --- 1. policy rule: always blocks, regardless of waf_mode ---------------------------------
  rule {
    name     = "block-public-writes-to-incidents"
    priority = 1

    action {
      block {}
    }

    statement {
      and_statement {
        statement {
          byte_match_statement {
            search_string         = "POST"
            positional_constraint = "EXACTLY"
            field_to_match {
              method {}
            }
            text_transformation {
              priority = 0
              type     = "NONE"
            }
          }
        }
        statement {
          byte_match_statement {
            search_string         = "/incidents"
            positional_constraint = "STARTS_WITH"
            field_to_match {
              uri_path {}
            }
            text_transformation {
              priority = 0
              type     = "NONE"
            }
          }
        }
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "block-public-writes-to-incidents"
      sampled_requests_enabled   = true
    }
  }

  # --- 2. strict limit on approve / reject --------------------------------------------------
  rule {
    name     = "rate-limit-actions"
    priority = 2

    action {
      dynamic "block" {
        for_each = local.block_mode ? [1] : []
        content {}
      }
      dynamic "count" {
        for_each = local.block_mode ? [] : [1]
        content {}
      }
    }

    statement {
      rate_based_statement {
        limit                 = var.actions_rate_limit
        aggregate_key_type    = "IP"
        evaluation_window_sec = 300

        scope_down_statement {
          byte_match_statement {
            search_string         = "/actions/"
            positional_constraint = "STARTS_WITH"
            field_to_match {
              uri_path {}
            }
            text_transformation {
              priority = 0
              type     = "NONE"
            }
          }
        }
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "rate-limit-actions"
      sampled_requests_enabled   = true
    }
  }

  # --- 3. general limit ---------------------------------------------------------------------
  rule {
    name     = "rate-limit-all"
    priority = 3

    action {
      dynamic "block" {
        for_each = local.block_mode ? [1] : []
        content {}
      }
      dynamic "count" {
        for_each = local.block_mode ? [] : [1]
        content {}
      }
    }

    statement {
      rate_based_statement {
        limit                 = var.general_rate_limit
        aggregate_key_type    = "IP"
        evaluation_window_sec = 300
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "rate-limit-all"
      sampled_requests_enabled   = true
    }
  }

  # --- 10. AWS managed: common web attacks --------------------------------------------------
  rule {
    name     = "aws-common-rule-set"
    priority = 10

    override_action {
      dynamic "none" {
        for_each = local.block_mode ? [1] : []
        content {}
      }
      dynamic "count" {
        for_each = local.block_mode ? [] : [1]
        content {}
      }
    }

    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesCommonRuleSet"
        vendor_name = "AWS"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "aws-common-rule-set"
      sampled_requests_enabled   = true
    }
  }

  # --- 20. AWS managed: known-bad IPs -------------------------------------------------------
  rule {
    name     = "aws-ip-reputation"
    priority = 20

    override_action {
      dynamic "none" {
        for_each = local.block_mode ? [1] : []
        content {}
      }
      dynamic "count" {
        for_each = local.block_mode ? [] : [1]
        content {}
      }
    }

    statement {
      managed_rule_group_statement {
        name        = "AWSManagedRulesAmazonIpReputationList"
        vendor_name = "AWS"
      }
    }

    visibility_config {
      cloudwatch_metrics_enabled = true
      metric_name                = "aws-ip-reputation"
      sampled_requests_enabled   = true
    }
  }
}
