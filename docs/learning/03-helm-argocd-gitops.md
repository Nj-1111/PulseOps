# Helm + Argo CD + GitOps

## Helm
- Chart = packaged Kubernetes YAML (templates + defaults). Values = tumhari settings.
- `helm upgrade --install argocd argo/argo-cd -f platform/argocd/values.yaml` = "chart install karo, ya
  already hai to upgrade".  Release = chart ka ek installed instance.
- Dekhne ke liye: `helm list -A`, `helm get values argocd -n argocd`,
  `helm template argocd argo/argo-cd -f platform/argocd/values.yaml | less` (jo YAML banega wo dekho).
- Hamne apna app Helm me nahi, Kustomize me likha (plain YAML pe patch). Dono common hain: third-party
  software ke liye Helm, apne app ke liye Kustomize ya Helm.

## GitOps
Git = single source of truth. Cluster me koi manually kuch nahi lagata; git me change -> Argo CD cluster ko
waisa bana deta hai. Fayde: audit trail (git log), rollback = git revert, drift detect/fix, cluster
dubara banana = ek Application apply.

## Argo CD
- Application = (git repo + path) -> (cluster + namespace).
- Sync = git ka render kiya YAML cluster pe lagana. Status: Synced/OutOfSync, Health: Healthy/Progressing/Degraded.
- `automated.prune`: git se hata = cluster se hata. `selfHeal`: manual change wapas undo.
- Sync waves (annotation `argocd.argoproj.io/sync-wave`): chhota number pehle, har wave ke resources
  Healthy hone ka wait. Hamare: -1 namespace, 0 secrets/postgres/queue/config, 1 migrate Job, 2 apps.
- Hook (`argocd.argoproj.io/hook: Sync`): Job jaisa kaam sync ke dauraan chalana (DB migration).
- Argo har ~3 min git poll karta hai; turant ke liye UI me Refresh.

## Ye local setup kaise alag hai production se
- Secrets git me plain hain (sirf learning). Real: External Secrets / sealed-secrets.
- Images kind me `kind load` se aati hain; real: ECR + CI pipeline jo overlay ka newTag update kare.
- Prometheus data emptyDir; real: PVC ya managed service.
- Isi design ko AWS EKS pe le jaana: kind ki jagah Terraform se EKS, baaki Application same.
