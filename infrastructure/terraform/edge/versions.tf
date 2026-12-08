terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 5.60, < 7.0"
    }
  }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = "pulseops"
      ManagedBy = "terraform"
      Stack     = "edge"
    }
  }
}

data "terraform_remote_state" "network" {
  backend = "local"
  config  = { path = "${path.module}/../network/terraform.tfstate" }
}

data "terraform_remote_state" "eks" {
  backend = "local"
  config  = { path = "${path.module}/../eks/terraform.tfstate" }
}
