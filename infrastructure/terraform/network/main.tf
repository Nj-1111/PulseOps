# ------------------------------------------------------------------------------------------------
# What this creates (default: enable_nat = true, az_count = 2)
#
#   VPC 10.0.0.0/16
#   ├─ public subnet  10.0.0.0/24  (AZ a)  ── route 0.0.0.0/0 -> Internet Gateway   <- NAT gateway lives here
#   ├─ public subnet  10.0.1.0/24  (AZ b)  ── same route                            <- load balancer (ALB) lives here
#   ├─ private subnet 10.0.10.0/24 (AZ a)  ── route 0.0.0.0/0 -> NAT gateway        <- EKS worker nodes live here
#   └─ private subnet 10.0.11.0/24 (AZ b)  ── same route
#
# "Public" vs "private" is not a property of the subnet itself. It only means: does its route table
# send internet traffic to an Internet Gateway (public) or to a NAT gateway (private)?
# ------------------------------------------------------------------------------------------------

data "aws_availability_zones" "available" {
  state = "available"
}

locals {
  azs = slice(data.aws_availability_zones.available.names, 0, var.az_count)
}

resource "aws_vpc" "main" {
  cidr_block           = var.vpc_cidr
  enable_dns_support   = true # needed by EKS: nodes resolve the cluster endpoint by DNS
  enable_dns_hostnames = true

  tags = { Name = "${var.name}-vpc" }
}

# The door between the VPC and the internet. Free of charge.
resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id
  tags   = { Name = "${var.name}-igw" }
}

# ----------------------------------------------------------------------------------- public subnets
resource "aws_subnet" "public" {
  count                   = var.az_count
  vpc_id                  = aws_vpc.main.id
  availability_zone       = local.azs[count.index]
  cidr_block              = cidrsubnet(var.vpc_cidr, 8, count.index) # 10.0.0.0/24, 10.0.1.0/24
  map_public_ip_on_launch = true                                     # instances here get a public IP

  tags = {
    Name                                        = "${var.name}-public-${local.azs[count.index]}"
    "kubernetes.io/role/elb"                    = "1"      # "put internet-facing load balancers here"
    "kubernetes.io/cluster/${var.cluster_name}" = "shared" # "this cluster may use this subnet"
  }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }

  tags = { Name = "${var.name}-public-rt" }
}

resource "aws_route_table_association" "public" {
  count          = var.az_count
  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}

# ---------------------------------------------------------------------- NAT gateway (optional)
# NAT = lets machines WITHOUT a public IP start connections to the internet (pull images, call AWS
# APIs) while the internet cannot start connections to them. One NAT in one AZ is enough for a lab.
# Production would run one per AZ so an AZ failure does not cut off the others.
resource "aws_eip" "nat" {
  count  = var.enable_nat ? 1 : 0
  domain = "vpc"
  tags   = { Name = "${var.name}-nat-eip" }
}

resource "aws_nat_gateway" "main" {
  count         = var.enable_nat ? 1 : 0
  allocation_id = aws_eip.nat[0].id
  subnet_id     = aws_subnet.public[0].id # a NAT gateway must sit in a PUBLIC subnet
  tags          = { Name = "${var.name}-nat" }

  depends_on = [aws_internet_gateway.main]
}

# --------------------------------------------------------------------- private subnets (optional)
resource "aws_subnet" "private" {
  count             = var.enable_nat ? var.az_count : 0
  vpc_id            = aws_vpc.main.id
  availability_zone = local.azs[count.index]
  cidr_block        = cidrsubnet(var.vpc_cidr, 8, 10 + count.index) # 10.0.10.0/24, 10.0.11.0/24

  tags = {
    Name                                        = "${var.name}-private-${local.azs[count.index]}"
    "kubernetes.io/role/internal-elb"           = "1" # "put internal load balancers here"
    "kubernetes.io/cluster/${var.cluster_name}" = "shared"
  }
}

resource "aws_route_table" "private" {
  count  = var.enable_nat ? 1 : 0
  vpc_id = aws_vpc.main.id

  route {
    cidr_block     = "0.0.0.0/0"
    nat_gateway_id = aws_nat_gateway.main[0].id
  }

  tags = { Name = "${var.name}-private-rt" }
}

resource "aws_route_table_association" "private" {
  count          = var.enable_nat ? var.az_count : 0
  subnet_id      = aws_subnet.private[count.index].id
  route_table_id = aws_route_table.private[0].id
}
