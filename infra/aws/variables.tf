variable "region" {
  description = "AWS region. Pick the one closest to your MongoDB Atlas cluster."
  type        = string
  default     = "us-east-1"
}

variable "github_repository" {
  description = "owner/name of the GitHub repository allowed to deploy (OIDC trust)."
  type        = string
  default     = "ayushdeo/Connecttr"
}

variable "github_branches" {
  description = "Branches whose GitHub Actions runs may deploy."
  type        = list(string)
  default     = ["main", "revamp"]
}

variable "image_tag" {
  description = "Image tag both services run. The deploy workflow pushes :latest and forces a new deployment."
  type        = string
  default     = "latest"
}

variable "api_desired_count" {
  description = "Number of API tasks. 0 stops them (no compute cost; the load balancer still costs)."
  type        = number
  default     = 1
}

variable "engine_desired_count" {
  description = "Number of outreach-engine tasks. More than one is safe: messages are claimed atomically."
  type        = number
  default     = 1
}

variable "api_cpu" {
  type    = number
  default = 256
}

variable "api_memory" {
  type    = number
  default = 512
}

variable "engine_cpu" {
  type    = number
  default = 256
}

variable "engine_memory" {
  type    = number
  default = 1024
}

variable "outreach_sender" {
  description = "gmail (send from connected mailboxes, log the rest), log (dry run) or postmark."
  type        = string
  default     = "gmail"
  validation {
    condition     = contains(["gmail", "log", "postmark"], var.outreach_sender)
    error_message = "outreach_sender must be gmail, log or postmark."
  }
}

variable "outreach_daily_cap" {
  description = "Emails per sending mailbox per UTC day."
  type        = number
  default     = 30
}

variable "log_retention_days" {
  type    = number
  default = 14
}

variable "api_secret_names" {
  description = <<-EOT
    Environment variables the API reads from SSM Parameter Store (/connecttr/<NAME>).
    Terraform creates each with a placeholder; set the real values with
    aws ssm put-parameter --overwrite (see docs/13-aws-deployment.md).
  EOT
  type        = list(string)
  default = [
    "MONGO_URI",
    "SECRET_KEY",
    "JWT_KEY",
    "UNSUBSCRIBE_KEY",
    "API_SECRET",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "MAILBOX_TOKEN_KEY",
    "LLM_API_KEY",
    "SERPER_API_KEY",
    "SCRAPEDO_TOKEN",
    "HUNTER_API_KEY",
    "POSTMARK_TOKEN",
    "POSTMARK_WEBHOOK_USER",
    "POSTMARK_WEBHOOK_PASSWORD",
  ]
}

variable "api_environment" {
  description = "Plain (non-secret) environment variables for the API, merged over the defaults in ecs.tf."
  type        = map(string)
  default     = {}
}
