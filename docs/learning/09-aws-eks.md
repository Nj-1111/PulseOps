# 09 - Amazon EKS: a real Kubernetes cluster on AWS

Code: `infrastructure/terraform/eks/`. Commands: `make eks-init`, `eks-plan`, `eks-apply`, `eks-kubeconfig`, `eks-destroy`.
Needs the network stack (08) applied first: this stack reads its VPC and subnet ids from
`../network/terraform.tfstate` (`terraform_remote_state`).

## kind vs EKS

| | kind (local) | EKS (AWS) |
|---|---|---|
| Control plane (API server, etcd) | a container on your laptop | run and replicated by AWS across AZs |
| Worker nodes | the same container | EC2 instances (a "managed node group") |
| Pod networking | kind's CNI | AWS VPC CNI: every pod gets a real VPC IP |
| Disks | local-path | EBS volumes through the EBS CSI driver |
| Who may use it | whoever has the kubeconfig | IAM identities, via "access entries" |

## What the code creates

1. **Cluster IAM role**: the EKS service assumes it to run the control plane.
2. **Cluster**: public + private API endpoint, creator (you) becomes admin.
3. **Node IAM role**: nodes may join the cluster, do pod networking, and pull images from ECR.
4. **Managed node group**: 2 x t3.large in the private subnets (AL2023).
5. **OIDC provider (IRSA)**: the cluster issues signed tokens for each pod's ServiceAccount; AWS is told to
   trust them. A pod can then assume an IAM role, with no stored keys. Same principle as GitHub Actions -> AWS.
6. **Add-ons**: vpc-cni, kube-proxy, coredns, and aws-ebs-csi-driver (with its own IRSA role). The EBS driver
   is why Postgres' PersistentVolumeClaim will work.

## Two kubectl contexts

After `make eks-kubeconfig`, kubectl knows two clusters. Everything goes to the CURRENT one.
```
kubectl config get-contexts
kubectl config use-context pulseops-eks     # AWS
kubectl config use-context kind-pulseops    # local
```

## Time

Cluster about 10-12 minutes, node group 3-5 more. Total 15-20 minutes. `eks-destroy` takes about 10.
