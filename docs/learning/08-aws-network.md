# 08 - AWS network: VPC, subnets, NAT (first step towards EKS)

EKS runs inside a VPC (your own private network inside AWS). This stack builds that network.
Code: `infrastructure/terraform/network/`. Commands: `make net-init`, `net-plan`, `net-apply`, `net-destroy`.

## The picture

```
VPC 10.0.0.0/16
 ├─ public  10.0.0.0/24 (AZ a)  route 0.0.0.0/0 -> Internet Gateway   <- NAT gateway sits here
 ├─ public  10.0.1.0/24 (AZ b)  route 0.0.0.0/0 -> Internet Gateway   <- load balancer (ALB)
 ├─ private 10.0.10.0/24 (AZ a) route 0.0.0.0/0 -> NAT gateway        <- EKS worker nodes
 └─ private 10.0.11.0/24 (AZ b) route 0.0.0.0/0 -> NAT gateway
```

## Terms

| Term | Meaning |
|---|---|
| VPC | your private network; `10.0.0.0/16` is its IP range (65,536 addresses) |
| Subnet | a slice of the VPC inside ONE availability zone (AZ = one data centre) |
| Internet Gateway | the VPC's door to the internet |
| Public subnet | its route table sends internet traffic to the Internet Gateway |
| Private subnet | its route table sends internet traffic to a NAT gateway instead |
| NAT gateway | lets machines with no public IP reach the internet (pull images) while the internet cannot reach them; it must sit in a PUBLIC subnet |
| Route table | the rules "traffic for X goes to Y" |

Why 2 AZs: EKS requires subnets in at least two, and an ALB needs two public subnets.

Subnet tags `kubernetes.io/role/elb` and `kubernetes.io/role/internal-elb` tell the AWS Load Balancer
Controller where to place load balancers. `kubernetes.io/cluster/<name>` says the cluster may use them.

## enable_nat

* `true` (default): nodes will be in private subnets, outbound traffic through one NAT gateway.
  One NAT is a lab shortcut; production runs one per AZ.
* `false`: no NAT, no private subnets. Nodes use the public subnets. Simpler, less realistic.
  Use: `make net-apply NET_ARGS="-var enable_nat=false"`.

## Verify

```
terraform -chdir=infrastructure/terraform/network output
aws ec2 describe-nat-gateways --region ap-southeast-2 --query 'NatGateways[].[NatGatewayId,State]' --output table
```
