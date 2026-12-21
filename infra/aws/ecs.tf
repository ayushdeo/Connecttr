resource "aws_ecs_cluster" "main" {
  name = local.name
  setting {
    name  = "containerInsights"
    value = "disabled" # enable for per-task metrics (extra CloudWatch cost)
  }
}

resource "aws_ecs_cluster_capacity_providers" "main" {
  cluster_name       = aws_ecs_cluster.main.name
  capacity_providers = ["FARGATE", "FARGATE_SPOT"]
  default_capacity_provider_strategy {
    capacity_provider = "FARGATE"
    weight            = 1
  }
}

resource "aws_cloudwatch_log_group" "service" {
  for_each          = toset(["api", "outreach-engine"])
  name              = "/ecs/${local.name}/${each.key}"
  retention_in_days = var.log_retention_days
}

# ---------------------------------------------------------------------------
# IAM: the execution role pulls images, writes logs and reads the secrets.
# The tasks themselves call nothing in AWS, so their task role has no policies.

data "aws_iam_policy_document" "ecs_tasks_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "execution" {
  name               = "${local.name}-ecs-execution"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_assume.json
}

resource "aws_iam_role_policy_attachment" "execution_managed" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

data "aws_iam_policy_document" "read_secrets" {
  statement {
    actions   = ["ssm:GetParameters"]
    resources = [for p in aws_ssm_parameter.api : p.arn]
  }
  statement {
    # SecureString parameters use the AWS-managed SSM key
    actions   = ["kms:Decrypt"]
    resources = ["*"]
    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["ssm.${var.region}.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "execution_secrets" {
  name   = "read-connecttr-secrets"
  role   = aws_iam_role.execution.id
  policy = data.aws_iam_policy_document.read_secrets.json
}

resource "aws_iam_role" "task" {
  name               = "${local.name}-ecs-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_assume.json
}

# ---------------------------------------------------------------------------

locals {
  app_url = "https://${aws_cloudfront_distribution.app.domain_name}"

  api_environment = merge({
    ENV                = "prod"
    FRONTEND_ORIGIN    = local.app_url
    BACKEND_PUBLIC_URL = "${local.app_url}/api"
    X_FORWARDED_PROTO  = "https" # turns on HSTS in the API
    LLM_PROVIDER       = "gemini"
    MONGO_DB_NAME      = "kodingbolte_db"
    SIGNUP_MODE        = "invite"
    LOG_LEVEL          = "INFO"
  }, var.api_environment)

  secret_refs = { for name, p in aws_ssm_parameter.api : name => p.arn }

  api_container = {
    name         = "api"
    image        = "${aws_ecr_repository.service["api"].repository_url}:${var.image_tag}"
    essential    = true
    portMappings = [{ containerPort = 8000, protocol = "tcp" }]
    environment  = [for k, v in local.api_environment : { name = k, value = v }]
    secrets      = [for k, arn in local.secret_refs : { name = k, valueFrom = arn }]
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.service["api"].name
        awslogs-region        = var.region
        awslogs-stream-prefix = "api"
      }
    }
  }

  engine_container = {
    name      = "outreach-engine"
    image     = "${aws_ecr_repository.service["outreach-engine"].repository_url}:${var.image_tag}"
    essential = true
    environment = [
      { name = "MONGO_DB_NAME", value = local.api_environment["MONGO_DB_NAME"] },
      { name = "OUTREACH_SENDER", value = var.outreach_sender },
      { name = "OUTREACH_DAILY_CAP", value = tostring(var.outreach_daily_cap) },
      # one allowance for Email Hub and sequences, so the API's value decides
      { name = "ORG_DAILY_SENDS", value = lookup(local.api_environment, "ORG_DAILY_SENDS", "200") },
      { name = "POSTMARK_BROADCAST", value = lookup(local.api_environment, "POSTMARK_BROADCAST", "") },
      { name = "INBOUND_DOMAIN", value = lookup(local.api_environment, "INBOUND_DOMAIN", "") },
      # Gmail replies go to the API through CloudFront (the load balancer only accepts CloudFront)
      { name = "API_INTERNAL_URL", value = local.api_environment["BACKEND_PUBLIC_URL"] },
    ]
    secrets = [
      { name = "MONGO_URI", valueFrom = local.secret_refs["MONGO_URI"] },
      { name = "POSTMARK_TOKEN", valueFrom = local.secret_refs["POSTMARK_TOKEN"] },
      { name = "API_SECRET", valueFrom = local.secret_refs["API_SECRET"] },
      { name = "GOOGLE_CLIENT_ID", valueFrom = local.secret_refs["GOOGLE_CLIENT_ID"] },
      { name = "GOOGLE_CLIENT_SECRET", valueFrom = local.secret_refs["GOOGLE_CLIENT_SECRET"] },
      { name = "MAILBOX_TOKEN_KEY", valueFrom = local.secret_refs["MAILBOX_TOKEN_KEY"] },
    ]
    healthCheck = {
      command     = ["CMD-SHELL", "curl -fsS http://127.0.0.1:8081/actuator/health || exit 1"]
      interval    = 30
      timeout     = 5
      retries     = 3
      startPeriod = 60
    }
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.service["outreach-engine"].name
        awslogs-region        = var.region
        awslogs-stream-prefix = "engine"
      }
    }
  }
}

resource "aws_ecs_task_definition" "api" {
  family                   = "${local.name}-api"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.api_cpu
  memory                   = var.api_memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn
  container_definitions    = jsonencode([local.api_container])
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "ARM64" # Graviton: ~20% cheaper than x86 on Fargate
  }
}

resource "aws_ecs_task_definition" "engine" {
  family                   = "${local.name}-outreach-engine"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.engine_cpu
  memory                   = var.engine_memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn
  container_definitions    = jsonencode([local.engine_container])
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "ARM64"
  }
}

resource "aws_ecs_service" "api" {
  name                              = "api"
  cluster                           = aws_ecs_cluster.main.id
  task_definition                   = aws_ecs_task_definition.api.arn
  desired_count                     = var.api_desired_count
  launch_type                       = "FARGATE"
  health_check_grace_period_seconds = 60

  network_configuration {
    subnets          = aws_subnet.public[*].id
    security_groups  = [aws_security_group.api.id]
    assign_public_ip = true
  }
  load_balancer {
    target_group_arn = aws_lb_target_group.api.arn
    container_name   = "api"
    container_port   = 8000
  }
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  depends_on = [aws_lb_listener_rule.from_cloudfront]
}

resource "aws_ecs_service" "engine" {
  name            = "outreach-engine"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.engine.arn
  desired_count   = var.engine_desired_count
  launch_type     = "FARGATE"

  network_configuration {
    subnets          = aws_subnet.public[*].id
    security_groups  = [aws_security_group.engine.id]
    assign_public_ip = true
  }
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
}
