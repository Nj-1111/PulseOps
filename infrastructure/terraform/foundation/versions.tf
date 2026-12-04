# Terraform = "infrastructure as code": AWS ki cheezein (ECR, SQS, IAM...) code me likho, `terraform apply` se bana do,
# `terraform destroy` se hata do. Code git me hota hai, isliye har cheez reproducible aur reviewable.
terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.60, < 7.0"
    }
  }

  # State = Terraform ki yaad ("maine kya kya banaya"). Abhi local file (terraform.tfstate, git me nahi jaati).
  # Real teams state S3 + locking me rakhti hain; wo hum EKS phase me karenge.
}

provider "aws" {
  region = var.region

  default_tags { # har resource pe ye tags khud lag jaate hain -> billing me "PulseOps" filter kar sakte ho
    tags = {
      Project   = "pulseops"
      ManagedBy = "terraform"
    }
  }
}
