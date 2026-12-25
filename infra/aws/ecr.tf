resource "aws_ecr_repository" "service" {
  for_each             = toset(["api", "outreach-engine"])
  name                 = "${local.name}/${each.key}"
  image_tag_mutability = "MUTABLE" # :latest moves on each deploy; each build is also tagged with its commit
  force_delete         = true

  image_scanning_configuration {
    scan_on_push = true
  }
}

# Keep the last 10 images per repository
resource "aws_ecr_lifecycle_policy" "service" {
  for_each   = aws_ecr_repository.service
  repository = each.value.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "keep last 10 images"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 10
      }
      action = { type = "expire" }
    }]
  })
}
