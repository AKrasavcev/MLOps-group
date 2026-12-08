# Load test 20261208T174016Z

- Target: `http://localhost:8000/predict` (NodePort → kube-proxy → API pods), one TCP connection per request
- Image `captionguard/api:sha-56aafb4dbf62`, model version `2`, git `56aafb4dbf62`
- HPA: 2-5 pods, CPU target 70%
- Locust 2.48.0; full reports: `*_report.html`, raw stats: `*_stats.csv`, HPA events: `hpa-events.txt`

## Result

| NFR | Requirement | Measured | |
|---|---|---|---|
| NFR-03 | p95 < 150 ms at 50 RPS, errors ≤ 1 % | p95 110 ms, errors 0.00% | PASS |
| NFR-05 | HPA scales out to ≥ 3 pods | 2 → 5 pods | PASS |

## Runs

| Run | Load | Requests | Errors | RPS (incl. ramp) | p50 / p95 / p99 ms | max ms |
|---|---|---|---|---|---|---|
| nfr03 | 50 RPS × 120 s | 6522 | 0.00% | 48.5 | 50 / **110** / 150 | 243 |
| scale | 150 RPS × 120 s | 19573 | 0.00% | 144.2 | 130 / **310** / 390 | 461 |

## HPA timeline (every 10 s)

| Time (UTC) | Phase | Pods | Desired | CPU (of request) |
|---|---|---|---|---|
| 17:40:16 | nfr03 | 2 | 2 | 0% |
| 17:40:26 | nfr03 | 2 | 2 | 0% |
| 17:40:36 | nfr03 | 2 | 2 | 1% |
| 17:40:46 | nfr03 | 2 | 2 | 24% |
| 17:40:56 | nfr03 | 2 | 2 | 24% |
| 17:41:06 | nfr03 | 2 | 2 | 41% |
| 17:41:16 | nfr03 | 2 | 2 | 49% |
| 17:41:26 | nfr03 | 2 | 2 | 49% |
| 17:41:35 | nfr03 | 2 | 2 | 51% |
| 17:41:46 | nfr03 | 2 | 2 | 42% |
| 17:41:56 | nfr03 | 2 | 2 | 42% |
| 17:42:05 | nfr03 | 2 | 2 | 46% |
| 17:42:16 | nfr03 | 2 | 2 | 51% |
| 17:42:26 | nfr03 | 2 | 2 | 47% |
| 17:42:35 | scale | 2 | 2 | 47% |
| 17:42:45 | scale | 2 | 2 | 50% |
| 17:42:55 | scale | 2 | 2 | 43% |
| 17:43:05 | scale | 2 | 2 | 43% |
| 17:43:15 | scale | 2 | 3 | 101% |
| 17:43:25 | scale | 3 | 4 | 151% |
| 17:43:35 | scale | 3 | 4 | 151% |
| 17:43:45 | scale | 4 | 4 | 132% |
| 17:43:55 | scale | 4 | 4 | 100% |
| 17:44:04 | scale | 4 | 4 | 100% |
| 17:44:15 | scale | 4 | 5 | 89% |
| 17:44:25 | scale | 5 | 5 | 81% |
| 17:44:34 | scale | 5 | 5 | 81% |
| 17:44:45 | scale | 5 | 5 | 86% |
| 17:44:55 | cooldown | 5 | 5 | 82% |
| 17:45:05 | cooldown | 5 | 5 | 44% |
| 17:45:14 | cooldown | 5 | 5 | 44% |
| 17:45:25 | cooldown | 5 | 5 | 0% |
| 17:45:35 | cooldown | 5 | 5 | 0% |
| 17:45:44 | cooldown | 5 | 5 | 0% |
| 17:45:54 | cooldown | 5 | 5 | 0% |
| 17:46:05 | cooldown | 5 | 5 | 0% |
| 17:46:14 | cooldown | 5 | 5 | 0% |
| 17:46:24 | cooldown | 5 | 5 | 0% |
| 17:46:35 | cooldown | 5 | 5 | 0% |
| 17:46:44 | cooldown | 5 | 5 | 0% |
| 17:46:54 | cooldown | 5 | 4 | 0% |
| 17:47:05 | cooldown | 4 | 4 | 0% |
| 17:47:14 | cooldown | 4 | 4 | 0% |
| 17:47:24 | cooldown | 4 | 4 | 0% |
| 17:47:34 | cooldown | 4 | 4 | 0% |
| 17:47:44 | cooldown | 4 | 4 | 0% |
| 17:47:54 | cooldown | 4 | 3 | 0% |
| 17:48:04 | cooldown | 3 | 3 | 0% |
| 17:48:13 | cooldown | 3 | 3 | 0% |
| 17:48:24 | cooldown | 3 | 3 | 0% |
| 17:48:34 | cooldown | 3 | 3 | 0% |
