# Secrets live in SSM Parameter Store (standard SecureString parameters are free).
# Terraform creates them with a placeholder and then never touches the value, so
# real secrets are set outside Terraform and never end up in state or git:
#
#   aws ssm put-parameter --name /connecttr/MONGO_URI --type SecureString --overwrite --value '...'

resource "aws_ssm_parameter" "api" {
  for_each = toset(var.api_secret_names)
  name     = "/${local.name}/${each.key}"
  type     = "SecureString"
  value    = "CHANGE_ME"

  lifecycle {
    ignore_changes = [value]
  }
}

# CloudFront adds this header on its way to the load balancer; the load balancer
# rejects requests without it, so nobody can skip CloudFront and call it directly.
resource "random_password" "origin_verify" {
  length  = 40
  special = false
}
