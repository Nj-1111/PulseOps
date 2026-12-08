variable "region" {
  description = "AWS region. Must be an allowed region of your account (ap-southeast-2 for you)."
  type        = string
  default     = "ap-southeast-2"
}

variable "name" {
  description = "Prefix for resource names."
  type        = string
  default     = "pulseops"
}

variable "cluster_name" {
  description = "Name the EKS cluster will get. Subnets are tagged with it so EKS and the load balancer controller find them."
  type        = string
  default     = "pulseops-eks"
}

variable "vpc_cidr" {
  description = "IP range of the whole VPC (65,536 addresses)."
  type        = string
  default     = "10.0.0.0/16"
}

variable "az_count" {
  description = "How many availability zones (data centres) to spread over. EKS and ALB both need at least 2."
  type        = number
  default     = 2

  validation {
    condition     = var.az_count >= 2 && var.az_count <= 3
    error_message = "az_count must be 2 or 3."
  }
}

variable "enable_nat" {
  description = "true: worker nodes live in private subnets and reach the internet through one NAT gateway. false: no NAT and no private subnets; nodes use the public subnets."
  type        = bool
  default     = true
}
