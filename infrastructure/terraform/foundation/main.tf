data "aws_caller_identity" "current" {}

# ---------------------------------------------------------------- ECR: docker images ka AWS ghar
# Abhi tak images `kind load` se cluster me jaati thi. EKS ko registry chahiye; ECR AWS ki registry hai.
resource "aws_ecr_repository" "app" {
  for_each             = toset(var.image_names)
  name                 = each.value
  image_tag_mutability = "IMMUTABLE" # ek baar push hua tag overwrite nahi ho sakta (0.1.0 hamesha wahi image)
  force_delete         = true        # learning stack: destroy pe images ke saath repo bhi hat jaye

  image_scanning_configuration {
    scan_on_push = true # push pe vulnerability scan
  }
}

resource "aws_ecr_lifecycle_policy" "app" {
  for_each   = aws_ecr_repository.app
  repository = each.value.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "Keep only the 15 most recent images (storage cost control)"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 15
      }
      action = { type = "expire" }
    }]
  })
}

# ---------------------------------------------------------------- SQS: ElasticMQ ki jagah asli queue
# Naam wahi jo app ke defaults hain (SQS_QUEUE_NAME / SQS_DLQ_NAME), isliye code badalna nahi padega.
resource "aws_sqs_queue" "dlq" {
  name                      = "pulseops-incidents-dlq"
  message_retention_seconds = 1209600 # 14 din
}

resource "aws_sqs_queue" "incidents" {
  name                       = "pulseops-incidents"
  visibility_timeout_seconds = 60 # local setup jaisa
  receive_wait_time_seconds  = 10 # long polling: khali queue pe bekaar requests nahi

  redrive_policy = jsonencode({ # 3 baar fail -> DLQ (local me bhi maxReceiveCount 3 tha)
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = 3
  })
}

# ---------------------------------------------------------------- GitHub Actions -> AWS (OIDC, koi access key nahi)
# Purana tareeka: AWS access key GitHub secret me rakho (leak hone ka risk, kabhi expire nahi hoti).
# OIDC: GitHub har run ko ek short-lived signed token deta hai; AWS us token ko dekhke temporary role deta hai.
resource "aws_iam_openid_connect_provider" "github" {
  count           = var.create_github_oidc_provider ? 1 : 0
  url             = "https://token.actions.githubusercontent.com"
  client_id_list  = ["sts.amazonaws.com"]
  thumbprint_list = ["6938fd4d98bab03faadb97b34396831e3780aea1"]
}

locals {
  oidc_provider_arn = (
    var.create_github_oidc_provider
    ? aws_iam_openid_connect_provider.github[0].arn
    : "arn:aws:iam::${data.aws_caller_identity.current.account_id}:oidc-provider/token.actions.githubusercontent.com"
  )
}

data "aws_iam_policy_document" "github_trust" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [local.oidc_provider_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition { # sirf IS repo ki main branch ye role le sakti hai (fork ya doosri branch nahi)
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = [
        "repo:${var.github_repo}:ref:refs/heads/main",
        "repo:${var.github_repo_immutable}:ref:refs/heads/main",
      ]
    }
  }
}

resource "aws_iam_role" "github_ecr_push" {
  name               = "pulseops-github-ecr-push"
  assume_role_policy = data.aws_iam_policy_document.github_trust.json
}

data "aws_iam_policy_document" "ecr_push" {
  statement {
    sid       = "EcrLogin"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"] # ye action resource-level restrict nahi hota
  }
  statement {
    sid = "PushToPulseOpsRepos" # least privilege: sirf hamare 3 repos, sirf push-related actions
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:InitiateLayerUpload",
      "ecr:UploadLayerPart",
      "ecr:CompleteLayerUpload",
      "ecr:PutImage",
      "ecr:BatchGetImage",
      "ecr:GetDownloadUrlForLayer",
    ]
    resources = [for r in aws_ecr_repository.app : r.arn]
  }
}

resource "aws_iam_role_policy" "github_ecr_push" {
  name   = "ecr-push"
  role   = aws_iam_role.github_ecr_push.id
  policy = data.aws_iam_policy_document.ecr_push.json
}
