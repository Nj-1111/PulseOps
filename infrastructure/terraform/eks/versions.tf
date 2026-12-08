terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.60, < 7.0"
    }
    tls = {
      source  = "hashicorp/tls"
      version = "~> 4.0"
    }
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = "pulseops"
      ManagedBy = "terraform"
      Stack     = "eks"
    }
  }
}

# Read the OUTPUTS of the network stack (VPC and subnet ids) from its local state file.
# This is how one Terraform stack hands values to another without copy-pasting ids.
data "terraform_remote_state" "network" {
  backend = "local"
  config = {
    path = "${path.module}/../network/terraform.tfstate"
  }
}
