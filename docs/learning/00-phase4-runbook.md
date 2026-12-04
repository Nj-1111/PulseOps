# Phase 4 - Step by step (Kubernetes + Prometheus + Grafana + Helm + Argo CD)

Rule: har step ke baad "Kya hua?" padho aur "Ab tod ke dekho" try karo. Seekhna wahi se hota hai.

## 0. Tools install check
    docker version && kind version && kubectl version --client && helm version

kubectl / helm nahi hai to install karo (snap ya official binary):
    sudo snap install kubectl --classic
    sudo snap install helm --classic

## 1. RAM khali karo
Phase 1-3 ka docker compose band karo (cluster ke andar apna Postgres/Prometheus aayega):
    make down
    # local api / worker / demo / web terminals bhi Ctrl+C se band karo

## 2. Cluster banao
    make kind-up
    kubectl get nodes          # 1 node, STATUS Ready
Kya hua? Ek Docker container ke andar poora Kubernetes chal raha hai. `kubectl` uska remote control hai.

## 3. Images build + load
    make images
Kya hua? 3 images (api, worker, demo) bane aur kind node ke andar copy hue.

## 4. App ko pehle HAATH se deploy karo (Argo ke bina)
    make k8s-apply
    kubectl get pods -n pulseops -w        # Ctrl+C se bahar
Sab pods Running/Completed hone me 2-4 min lagte hain (images pull hoti hain).
`migrate` pod "Completed" dikhega = tables ban gaye.

Check karo:
    curl localhost:18000/health/ready      # API
    http://localhost:13000                 # Grafana (admin / admin) -> Dashboards -> PulseOps overview
    http://localhost:19090/targets         # Prometheus: demo-shop UP hona chahiye
    http://localhost:19093                 # Alertmanager

## 5. Pura incident flow cluster ke andar
    make k8s-traffic &                     # cluster ke demo-shop pe 4 min traffic (localhost:18001)
    make k8s-fault-on
Ab 1-2 min me: Grafana me error ratio upar -> Prometheus alert FIRING -> Alertmanager -> API ->
queue -> worker. Dekhne ke liye:
    curl -s localhost:18000/incidents | python3 -m json.tool | head -40
    kubectl logs deploy/worker -n pulseops -f
Fir:
    make k8s-fault-off

## 6. Haath wala deploy hatao, Argo CD lao
    kubectl delete namespace pulseops      # sab saaf (ek command!)
    make argocd-install                    # Helm se Argo CD
    kubectl get pods -n argocd -w
Argo CD UI:
    make argocd-password                   # password copy karo
    make argocd-ui                         # naye terminal me chalta rehne do
    http://localhost:8080   user: admin

## 7. GitOps: git hi truth hai
Pehle `platform/`, `scripts/`, `docs/learning/` GitHub pe push karo:
    git add -A && git commit -m "phase 4: kubernetes + argocd" && git push
Fir:
    make argocd-app
Argo UI me `pulseops` app dikhega: Syncing -> Healthy. Waves: namespace, secrets+postgres+queue,
migrate job, phir apps.

## 8. Tod ke dekho (yahi asli learning hai)
1. Pod maaro:  `kubectl delete pod -l app=api -n pulseops`  -> Deployment naya bana deta hai.
2. Self-heal:  `kubectl scale deploy/api -n pulseops --replicas=3` -> Argo kuch sec me wapas 1 kar dega
   (selfHeal). Argo UI me OutOfSync -> Synced dekho.
3. GitOps deploy: `platform/k8s/overlays/dev/kustomization.yaml` me replicas nahi, kuch chhota badlo
   (jaise `base/config/prometheus/alerts.yml` ka threshold 0.05 -> 0.2), commit+push, 3 min me Argo
   apply karega (ya UI me Refresh dabao). Prometheus pods config hash badalne se restart honge.
4. Galat image: overlay me newTag: 9.9.9 push karo -> pod `ErrImageNeverPull/ImagePullBackOff`.
   `kubectl describe pod ...` ke Events padho, fir wapas 0.1.0 karo (git revert).
5. DB band: `kubectl scale statefulset/postgres -n pulseops --replicas=0` (Argo wapas laayega, dekho).
   API ka /health/ready fail hoga par pod restart nahi hoga. Kyun? (liveness vs readiness)

## Cleanup
    make kind-down        # cluster + sab kuch delete

## Agar atak jao
    kubectl get pods -n pulseops
    kubectl describe pod <name> -n pulseops     # neeche Events dekho
    kubectl logs <pod> -n pulseops --previous
Output yahan paste karo, saath me dekhenge.
