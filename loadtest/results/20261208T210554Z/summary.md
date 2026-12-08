# Load test 20261208T210554Z

- Target: `http://localhost:8000/predict` (NodePort → kube-proxy → API pods), one TCP connection per request
- Image `ghcr.io/akrasavcev/captionguard-api:sha-74883eb8d6c4`, model version `2`, git `74883eb8d6c4`
- HPA: 2-5 pods, CPU target 70%
- Locust 2.48.0; full reports: `*_report.html`, raw stats: `*_stats.csv`, HPA events: `hpa-events.txt`

## Result

| NFR | Requirement | Measured | |
|---|---|---|---|
| NFR-03 | p95 < 150 ms at 50 RPS, errors ≤ 1 % | p95 190 ms, errors 0.00% | FAIL |
| NFR-05 | HPA scales out to ≥ 3 pods | 2 → 5 pods | PASS |

## Runs

| Run | Load | Requests | Errors | RPS (incl. ramp) | p50 / p95 / p99 ms | max ms |
|---|---|---|---|---|---|---|
| nfr03 | 50 RPS × 120 s | 6522 | 0.00% | 49.9 | 94 / **190** / 250 | 299 |
| scale | 150 RPS × 120 s | 19575 | 0.00% | 147.6 | 200 / **410** / 510 | 603 |

## HPA timeline (every 10 s)

| Time (UTC) | Phase | Pods | Desired | CPU (of request) |
|---|---|---|---|---|
| 21:05:54 | nfr03 | 2 | 2 | 0% |
| 21:06:03 | nfr03 | 2 | 2 | 0% |
| 21:06:13 | nfr03 | 2 | 2 | 0% |
| 21:06:23 | nfr03 | 2 | 2 | 18% |
| 21:06:32 | nfr03 | 2 | 2 | 18% |
| 21:06:42 | nfr03 | 2 | 2 | 63% |
| 21:06:53 | nfr03 | 2 | 2 | 74% |
| 21:07:01 | nfr03 | 2 | 2 | 74% |
| 21:07:12 | nfr03 | 2 | 2 | 75% |
| 21:07:22 | nfr03 | 2 | 3 | 81% |
| 21:07:31 | nfr03 | 2 | 3 | 81% |
| 21:07:41 | nfr03 | 3 | 3 | 80% |
| 21:07:51 | nfr03 | 3 | 3 | 71% |
| 21:08:00 | nfr03 | 3 | 3 | 56% |
| 21:08:10 | scale | 3 | 3 | 56% |
| 21:08:21 | scale | 3 | 3 | 51% |
| 21:08:32 | scale | 3 | 3 | 49% |
| 21:08:40 | scale | 3 | 3 | 49% |
| 21:08:51 | scale | 3 | 4 | 80% |
| 21:09:01 | scale | 4 | 5 | 171% |
| 21:09:10 | scale | 4 | 5 | 171% |
| 21:09:20 | scale | 5 | 5 | 156% |
| 21:09:31 | scale | 5 | 5 | 142% |
| 21:09:39 | scale | 5 | 5 | 121% |
| 21:09:50 | scale | 5 | 5 | 121% |
| 21:10:00 | scale | 5 | 5 | 105% |
| 21:10:08 | scale | 5 | 5 | 106% |
| 21:10:19 | scale | 5 | 5 | 106% |
| 21:10:29 | cooldown | 5 | 5 | 104% |
| 21:10:38 | cooldown | 5 | 5 | 115% |
| 21:10:48 | cooldown | 5 | 5 | 115% |
| 21:10:58 | cooldown | 5 | 5 | 37% |
| 21:11:07 | cooldown | 5 | 5 | 3% |
| 21:11:17 | cooldown | 5 | 5 | 3% |
| 21:11:27 | cooldown | 5 | 5 | 0% |
| 21:11:35 | cooldown | 5 | 5 | 0% |
| 21:11:46 | cooldown | 5 | 5 | 0% |
| 21:11:56 | cooldown | 5 | 5 | 0% |
| 21:12:04 | cooldown | 5 | 5 | 0% |
| 21:12:15 | cooldown | 5 | 5 | 0% |
| 21:12:25 | cooldown | 5 | 5 | 0% |
| 21:12:33 | cooldown | 5 | 4 | 0% |
| 21:12:44 | cooldown | 4 | 4 | 0% |
| 21:12:54 | cooldown | 4 | 4 | 0% |
| 21:13:04 | cooldown | 4 | 4 | 0% |
| 21:13:13 | cooldown | 4 | 4 | 0% |
| 21:13:23 | cooldown | 4 | 4 | 0% |
| 21:13:33 | cooldown | 4 | 3 | 0% |
| 21:13:41 | cooldown | 3 | 3 | 0% |
| 21:13:52 | cooldown | 3 | 3 | 0% |
| 21:14:02 | cooldown | 3 | 3 | 0% |
