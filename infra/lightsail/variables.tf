variable "region" {
  description = "Lightsail region"
  type        = string
  default     = "us-east-1"
}

variable "name" {
  description = "Instance name"
  type        = string
  default     = "connecttr"
}

variable "bundle_id" {
  description = "Instance size: micro_3_0 = 1 GB ($7), small_3_0 = 2 GB ($12), medium_3_0 = 4 GB ($24)"
  type        = string
  default     = "small_3_0"
}

variable "ssh_public_key" {
  description = "Public half of the key GitHub Actions deploys with (the private half goes in the LIGHTSAIL_SSH_KEY secret)"
  type        = string
}

variable "ssh_cidrs" {
  description = "Who may SSH in. GitHub's runners have no fixed address, so the default is open; key-only login is enforced."
  type        = list(string)
  default     = ["0.0.0.0/0"]
}
