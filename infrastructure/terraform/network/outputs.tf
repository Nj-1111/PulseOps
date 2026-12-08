output "vpc_id" {
  value = aws_vpc.main.id
}

output "region" {
  value = var.region
}

output "azs" {
  value = local.azs
}

output "public_subnet_ids" {
  description = "Load balancers (ALB) go here."
  value       = aws_subnet.public[*].id
}

output "private_subnet_ids" {
  description = "Empty when enable_nat = false."
  value       = aws_subnet.private[*].id
}

output "node_subnet_ids" {
  description = "Where the EKS worker nodes will run: private subnets with NAT, public subnets without."
  value       = var.enable_nat ? aws_subnet.private[*].id : aws_subnet.public[*].id
}

output "nat_enabled" {
  value = var.enable_nat
}

output "cluster_name" {
  value = var.cluster_name
}
