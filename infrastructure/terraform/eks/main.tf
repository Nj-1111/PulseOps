locals {
  vpc_id          = data.terraform_remote_state.network.outputs.vpc_id
  public_subnets  = data.terraform_remote_state.network.outputs.public_subnet_ids
  node_subnets    = data.terraform_remote_state.network.outputs.node_subnet_ids
  all_subnets     = distinct(concat(local.public_subnets, local.node_subnets))
}

# ------------------------------------------------------------------------- cluster (control plane)
# IAM role the EKS SERVICE assumes to manage the control plane on your behalf.
data "aws_iam_policy_document" "eks_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["eks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "cluster" {
  name               = "${var.cluster_name}-cluster"
  assume_role_policy = data.aws_iam_policy_document.eks_assume.json
}

resource "aws_iam_role_policy_attachment" "cluster" {
  role       = aws_iam_role.cluster.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonEKSClusterPolicy"
}

resource "aws_eks_cluster" "main" {
  name     = var.cluster_name
  role_arn = aws_iam_role.cluster.arn
  version  = var.kubernetes_version # null -> newest standard-support version

  vpc_config {
    subnet_ids              = local.all_subnets
    endpoint_public_access  = true # so kubectl on your laptop can reach it
    endpoint_private_access = true # nodes talk to the API over the VPC, not the internet
    public_access_cidrs     = var.api_allowed_cidrs
  }

  # Access entries = the modern way to say "which IAM identities may use this cluster".
  # bootstrap_cluster_creator_admin_permissions makes the identity running Terraform (you) cluster admin.
  access_config {
    authentication_mode                         = "API_AND_CONFIG_MAP"
    bootstrap_cluster_creator_admin_permissions = true
  }

  depends_on = [aws_iam_role_policy_attachment.cluster]
}

# --------------------------------------------------------------------------- worker nodes (EC2)
data "aws_iam_policy_document" "ec2_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "node" {
  name               = "${var.cluster_name}-node"
  assume_role_policy = data.aws_iam_policy_document.ec2_assume.json
}

resource "aws_iam_role_policy_attachment" "node" {
  for_each = toset([
    "arn:aws:iam::aws:policy/AmazonEKSWorkerNodePolicy",           # join the cluster
    "arn:aws:iam::aws:policy/AmazonEKS_CNI_Policy",                # pod networking
    "arn:aws:iam::aws:policy/AmazonEC2ContainerRegistryReadOnly",  # pull images from ECR
  ])
  role       = aws_iam_role.node.name
  policy_arn = each.value
}

resource "aws_eks_node_group" "main" {
  cluster_name    = aws_eks_cluster.main.name
  node_group_name = "main"
  node_role_arn   = aws_iam_role.node.arn
  subnet_ids      = local.node_subnets # private subnets when NAT is on
  instance_types  = var.node_instance_types
  ami_type        = "AL2023_x86_64_STANDARD"

  scaling_config {
    desired_size = var.node_count
    min_size     = var.node_count
    max_size     = var.node_count + 1
  }

  depends_on = [aws_iam_role_policy_attachment.node]
}

# ----------------------------------------------------- pod identity: OIDC provider (IRSA)
# The cluster signs tokens for every pod's ServiceAccount. Registering the cluster as an OIDC
# identity provider lets AWS trust those tokens, so a POD can assume an IAM role. Same idea as
# GitHub Actions -> AWS, but the token issuer is your cluster. This is called IRSA.
data "tls_certificate" "oidc" {
  url = aws_eks_cluster.main.identity[0].oidc[0].issuer
}

resource "aws_iam_openid_connect_provider" "eks" {
  url             = aws_eks_cluster.main.identity[0].oidc[0].issuer
  client_id_list  = ["sts.amazonaws.com"]
  thumbprint_list = [data.tls_certificate.oidc.certificates[0].sha1_fingerprint]
}

locals {
  oidc_host = replace(aws_eks_cluster.main.identity[0].oidc[0].issuer, "https://", "")
}

# ------------------------------------------------------------------------ add-ons (managed by AWS)
resource "aws_eks_addon" "vpc_cni" {
  cluster_name = aws_eks_cluster.main.name
  addon_name   = "vpc-cni" # pod networking: every pod gets a real VPC IP
  depends_on   = [aws_eks_node_group.main]
}

resource "aws_eks_addon" "kube_proxy" {
  cluster_name = aws_eks_cluster.main.name
  addon_name   = "kube-proxy" # Service routing on each node
  depends_on   = [aws_eks_node_group.main]
}

resource "aws_eks_addon" "coredns" {
  cluster_name = aws_eks_cluster.main.name
  addon_name   = "coredns" # cluster DNS (demo-shop-headless.pulseops.svc... resolves through this)
  depends_on   = [aws_eks_node_group.main]
}

# EBS CSI driver: lets a PersistentVolumeClaim (our Postgres disk) create a real EBS volume.
# It needs AWS permissions, so it gets an IAM role through IRSA.
data "aws_iam_policy_document" "ebs_csi_assume" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.eks.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "${local.oidc_host}:sub"
      values   = ["system:serviceaccount:kube-system:ebs-csi-controller-sa"]
    }
    condition {
      test     = "StringEquals"
      variable = "${local.oidc_host}:aud"
      values   = ["sts.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "ebs_csi" {
  name               = "${var.cluster_name}-ebs-csi"
  assume_role_policy = data.aws_iam_policy_document.ebs_csi_assume.json
}

resource "aws_iam_role_policy_attachment" "ebs_csi" {
  role       = aws_iam_role.ebs_csi.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonEBSCSIDriverPolicy"
}

resource "aws_eks_addon" "ebs_csi" {
  cluster_name             = aws_eks_cluster.main.name
  addon_name               = "aws-ebs-csi-driver"
  service_account_role_arn = aws_iam_role.ebs_csi.arn
  depends_on               = [aws_eks_node_group.main, aws_iam_role_policy_attachment.ebs_csi]
}
