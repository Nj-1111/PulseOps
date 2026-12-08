# 10 - Running PulseOps on EKS with Argo CD

Same repository, same manifests, a different overlay. That is the point of Kustomize overlays:
`platform/k8s/base` is shared, `overlays/dev` is kind, `overlays/aws` is EKS.

## What differs on EKS

| Topic | kind (dev overlay) | EKS (aws overlay) |
|---|---|---|
| Images | built locally, `kind load` | pulled from ECR; nodes have an IAM role with ECR read access (no image pull secret needed) |
| Image tag | `0.2.0` | `sha-<commit>` built by GitHub Actions (tags are immutable) |
| Postgres disk | kind's local-path class | `gp3` StorageClass, EBS volume via the CSI driver (created in the pod's availability zone) |
| Reaching services | NodePort + kind port mappings | ClusterIP; `make aws-forward` (port-forward) now, an ALB with WAF later |
| Queue | ElasticMQ in the cluster | still ElasticMQ for now; real SQS is the next step |

## The deployment order

1. `make aws-image-tag`: finds the tag CI built for your latest app commit and writes it into the overlay.
2. commit + push (Argo CD reads Git, not your laptop).
3. `make argocd-install` and `make rollouts-install` (both use the CURRENT kubectl context, so it must be EKS).
4. `make argocd-app-aws`: one Application object; Argo CD does the rest.
5. `make aws-forward` in a second terminal, then the usual commands work on EKS.

## Why Argo CD runs on each cluster

An Argo CD instance with `destination: https://kubernetes.default.svc` manages the cluster it runs in. EKS gets
its own Argo CD; the kind one is independent. Both watch the same repo, different folders.
