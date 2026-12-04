variable "region" {
  description = "AWS region for everything in this stack."
  type        = string
  default     = "ap-southeast-2" # Mumbai. Badalna ho to: terraform apply -var region=us-east-1
}

variable "github_repo" {
  description = "GitHub repo (owner/name) allowed to push images via OIDC."
  type        = string
  default     = "Nj-1111/PulseOps"
}

variable "image_names" {
  description = "One ECR repository per app image."
  type        = list(string)
  default     = ["pulseops-api", "pulseops-worker", "pulseops-demo"]
}

variable "create_github_oidc_provider" {
  description = "Set false if your AWS account already has the token.actions.githubusercontent.com OIDC provider."
  type        = bool
  default     = true
}
