# Connecttr on AWS (docs/13-aws-deployment.md).
#
#   CloudFront (one HTTPS origin for the whole app)
#     /*      -> S3 bucket with the React build
#     /api/*  -> Application Load Balancer -> ECS Fargate "api" (FastAPI)
#   ECS Fargate "outreach-engine" (Spring Boot worker, no inbound traffic)
#   MongoDB Atlas (outside AWS), secrets in SSM Parameter Store, logs in CloudWatch.
#
# No NAT gateway: tasks run in public subnets with public IPs, and security
# groups allow no inbound traffic except load balancer -> api.

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
  # Optional remote state: copy backend.tf.example to backend.tf and fill it in.
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      Project   = "connecttr"
      ManagedBy = "terraform"
    }
  }
}

data "aws_availability_zones" "available" {
  state = "available"
}

data "aws_caller_identity" "current" {}

locals {
  name = "connecttr"
  azs  = slice(data.aws_availability_zones.available.names, 0, 2)
}
