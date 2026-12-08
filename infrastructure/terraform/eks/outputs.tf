output "cluster_name" {
  value = aws_eks_cluster.main.name
}

output "kubernetes_version" {
  value = aws_eks_cluster.main.version
}

output "cluster_endpoint" {
  value = aws_eks_cluster.main.endpoint
}

output "update_kubeconfig_command" {
  description = "Run this to point kubectl at the cluster."
  value       = "aws eks update-kubeconfig --region ${var.region} --name ${aws_eks_cluster.main.name} --alias ${aws_eks_cluster.main.name}"
}

output "oidc_provider_arn" {
  description = "Used by later IAM roles for pods (SQS, load balancer controller)."
  value       = aws_iam_openid_connect_provider.eks.arn
}

output "oidc_host" {
  value = local.oidc_host
}

output "node_role_arn" {
  value = aws_iam_role.node.arn
}
