# Separate Terraform stack for the network (VPC). Its own folder = its own state file, so you can
# destroy the expensive EKS stack later without touching the VPC, and the other way round.
terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.60, < 7.0"
    }
  }
  # State stays in a local file (terraform.tfstate, not committed), same as the foundation stack.
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = "pulseops"
      ManagedBy = "terraform"
      Stack     = "network"
    }
  }
}
