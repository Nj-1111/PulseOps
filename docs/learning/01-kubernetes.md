# Kubernetes basics (jo is project me use hua)

Kubernetes ka kaam: "mujhe ye containers is tarah chahiye" likho (YAML), wo hamesha waisa hi rakhta hai.
Tum DESIRED state likhte ho; Kubernetes ACTUAL state ko usse match karta rehta hai (reconcile loop).

| Cheez | Kya hai | PulseOps me kahan |
|---|---|---|
| Cluster / Node | machines ka group / ek machine | kind = 1 node (Docker container) |
| Namespace | cluster ke andar kamra | `pulseops`, `argocd` |
| Pod | sabse chhoti unit: 1+ containers saath me | har app ka ek pod |
| Deployment | "N pods hamesha chalao", rolling update | api, worker, demo-shop, prometheus, grafana |
| StatefulSet | stable naam + stable disk wale pods | postgres |
| Job | ek baar chalke khatam | migrate (alembic) |
| Service | pods ke aage stable naam + load balancer | `api`, `postgres`, `prometheus`... |
| ConfigMap | non-secret settings | pulseops-config, prometheus-config |
| Secret | passwords (base64, encrypted nahi!) | pulseops-secrets |
| PVC | disk ka claim | postgres data (1Gi) |
| Probe | health check | readiness = traffic do/mat do, liveness = restart karo/mat karo |
| requests/limits | guaranteed resource / maximum | har container me; limit memory paar = OOMKilled |

## Service DNS
Cluster ke andar `postgres`, `api`, `prometheus:9090` seedhe naam se milte hain (CoreDNS).
Isi liye config me localhost ki jagah `demo-shop:8001` likha hai.

## NodePort
Service ko node ke port (30000+) pe kholta hai. kind ki `extraPortMappings` use laptop port se jodti hai:
API 30800 -> localhost:18000. (Cloud pe iski jagah LoadBalancer/Ingress aata hai.)

## Kustomize
`base/` = common YAML. `overlays/dev/` = dev ke badlav (image tags, NodePort, namespace).
Template language nahi; seedha YAML pe patch. `configMapGenerator` config ka hash laga ke naam banata hai
-> config badle to pods khud restart.

## Roz ke commands
    kubectl get pods -n pulseops
    kubectl describe pod <pod> -n pulseops     # Events = "kyun nahi chala" ka jawab
    kubectl logs deploy/api -n pulseops
    kubectl exec -it statefulset/postgres -n pulseops -- psql -U pulseops
    kubectl port-forward svc/api 9000:8000 -n pulseops
    kubectl get events -n pulseops --sort-by=.lastTimestamp
