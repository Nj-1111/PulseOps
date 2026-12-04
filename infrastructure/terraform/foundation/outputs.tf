output "account_id" {
  value = data.aws_caller_identity.current.account_id
}

output "ecr_registry" {
  description = "docker login / image prefix"
  value       = "${data.aws_caller_identity.current.account_id}.dkr.ecr.${var.region}.amazonaws.com"
}

output "ecr_repository_urls" {
  value = { for k, r in aws_ecr_repository.app : k => r.repository_url }
}

output "github_actions_role_arn" {
  description = "GitHub repo me Settings > Secrets and variables > Actions > Variables: AWS_ROLE_ARN = ye value"
  value       = aws_iam_role.github_ecr_push.arn
}

output "sqs_queue_url" {
  value = aws_sqs_queue.incidents.url
}

output "sqs_dlq_url" {
  value = aws_sqs_queue.dlq.url
}
