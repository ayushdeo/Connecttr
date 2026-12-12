output "app_url" {
  description = "The app. The API is at <app_url>/api."
  value       = local.app_url
}

output "google_oauth_redirect_uri" {
  description = "Add this to the Google OAuth client's authorized redirect URIs."
  value       = "${local.app_url}/api/auth/callback/google"
}

# Values for the GitHub repository's Actions variables (Settings > Secrets and variables > Actions > Variables)
output "github_actions_variables" {
  value = {
    AWS_REGION                 = var.region
    AWS_DEPLOY_ROLE_ARN        = aws_iam_role.github_deploy.arn
    ECR_API_REPOSITORY         = aws_ecr_repository.service["api"].repository_url
    ECR_ENGINE_REPOSITORY      = aws_ecr_repository.service["outreach-engine"].repository_url
    ECS_CLUSTER                = aws_ecs_cluster.main.name
    FRONTEND_BUCKET            = aws_s3_bucket.frontend.bucket
    CLOUDFRONT_DISTRIBUTION_ID = aws_cloudfront_distribution.app.id
  }
}

output "secret_parameters" {
  description = "Set each with: aws ssm put-parameter --name <name> --type SecureString --overwrite --value '...'"
  value       = sort([for p in aws_ssm_parameter.api : p.name])
}
