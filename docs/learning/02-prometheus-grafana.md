# Prometheus + Alertmanager + Grafana

## Prometheus (metrics database + scraper)
- PULL model: Prometheus har 5s me `demo-shop:8001/metrics` padhta hai (text format). App kuch push nahi karta.
- Metric = naam + labels + number. Jaise `http_requests_total{method="GET",path="/orders",status="500"} 37`.
- Types: Counter (sirf badhta: requests), Histogram (buckets: latency), Gauge (upar-neeche: memory).
- `rate(x[1m])` = pichhle 1 min me per-second speed. Counter ko hamesha rate() ke saath dekho.
- `sum by (service) (...)` = labels ke hisaab se jodo. `histogram_quantile(0.95, ...)` = P95.
- Alert rule = ek query + `for: 30s` (itni der lagatar true to hi FIRING; flapping rokta hai).
- Target page (`localhost:19090/targets`) pehla debug stop: UP / DOWN.

Try karo (Prometheus UI -> Graph):
    up
    sum by (status) (rate(http_requests_total[1m]))
    sum(rate(http_requests_total{status=~"5.."}[1m])) / sum(rate(http_requests_total[1m]))

## Alertmanager
Prometheus alert bhejta hai; Alertmanager group/dedupe/route karta hai (group_wait, repeat_interval) aur
receiver ko bhejta hai. Hamara receiver = PulseOps API webhook (Bearer token Secret se mounted file me).
Resolved alert bhi bhejta hai (`send_resolved`).

## Grafana
Sirf dikhata hai; data Prometheus me hai. "Provisioning": datasource aur dashboard JSON ConfigMap se mount
hote hain, Grafana start pe khud load karta hai -> dashboards git me, UI me click karke banaya hua kho nahi jata.
Dashboard JSON me panel ki `expr` = PromQL, jo tum Prometheus me test kar sakte ho.

Tod ke dekho: dashboard ka panel edit karo (UI), Save -> error (allowUiUpdates false). JSON badlo,
push karo, Argo sync, Grafana pod restart ke baad naya panel.

## Kyun sab alag tools?
Prometheus = store + alert evaluate, Alertmanager = notification routing, Grafana = visualization.
Har ek ek kaam acchi tarah karta hai; production me yahi trio standard hai.
