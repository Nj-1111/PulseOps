output "region" {
  value = var.region
}

output "cluster_name" {
  value = local.cluster_name
}

output "vpc_id" {
  value = data.terraform_remote_state.network.outputs.vpc_id
}

output "lbc_role_arn" {
  description = "IAM role for the AWS Load Balancer Controller's service account."
  value       = aws_iam_role.lbc.arn
}

output "waf_acl_arn" {
  description = "Goes into the Ingress annotation alb.ingress.kubernetes.io/wafv2-acl-arn."
  value       = aws_wafv2_web_acl.main.arn
}

output "waf_mode" {
  value = var.waf_mode
}
