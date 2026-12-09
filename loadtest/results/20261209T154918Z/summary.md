# Load test 20261209T154918Z

- Target: `http://localhost:8000/predict` (NodePort → kube-proxy → API pods), one TCP connection per request
- Image `ghcr.io/akrasavcev/captionguard-api:sha-7755b51d08f2`, model version `4`, git `7755b51d08f2`
- HPA: 2-5 pods, CPU target 70%
- Locust 2.48.0; full reports: `*_report.html`, raw stats: `*_stats.csv`, HPA events: `hpa-events.txt`

## Result

| NFR | Requirement | Measured | |
|---|---|---|---|
| NFR-03 | p95 < 150 ms at 50 RPS, errors ≤ 1 % | p95 130 ms, errors 0.00% | PASS |
| NFR-05 | HPA scales out to ≥ 3 pods | 2 → 5 pods | PASS |

## Runs

| Run | Load | Requests | Errors | RPS (incl. ramp) | p50 / p95 / p99 ms | max ms |
|---|---|---|---|---|---|---|
| nfr03 | 50 RPS × 120 s | 6522 | 0.00% | 48.6 | 68 / **130** / 170 | 203 |
| scale | 150 RPS × 120 s | 19572 | 0.00% | 145.7 | 160 / **440** / 530 | 693 |

## HPA timeline (every 10 s)

| Time (UTC) | Phase | Pods | Desired | CPU (of request) |
|---|---|---|---|---|
| 15:49:18 | nfr03 | 2 | 2 | 1% |
| 15:49:28 | nfr03 | 2 | 2 | 1% |
| 15:49:37 | nfr03 | 2 | 2 | 1% |
| 15:49:47 | nfr03 | 2 | 2 | 29% |
| 15:49:57 | nfr03 | 2 | 2 | 62% |
| 15:50:06 | nfr03 | 2 | 2 | 62% |
| 15:50:16 | nfr03 | 2 | 2 | 63% |
| 15:50:26 | nfr03 | 2 | 2 | 57% |
| 15:50:34 | nfr03 | 2 | 2 | 57% |
| 15:50:44 | nfr03 | 2 | 2 | 57% |
| 15:50:55 | nfr03 | 2 | 2 | 62% |
| 15:51:03 | nfr03 | 2 | 2 | 62% |
| 15:51:13 | nfr03 | 2 | 2 | 57% |
| 15:51:23 | nfr03 | 2 | 2 | 66% |
| 15:51:32 | scale | 2 | 2 | 66% |
| 15:51:42 | scale | 2 | 2 | 61% |
| 15:51:52 | scale | 2 | 2 | 52% |
| 15:52:02 | scale | 2 | 2 | 52% |
| 15:52:11 | scale | 2 | 4 | 123% |
| 15:52:21 | scale | 4 | 4 | 212% |
| 15:52:31 | scale | 4 | 4 | 212% |
| 15:52:40 | scale | 4 | 5 | 169% |
| 15:52:50 | scale | 5 | 5 | 116% |
| 15:53:00 | scale | 5 | 5 | 116% |
| 15:53:09 | scale | 5 | 5 | 91% |
| 15:53:19 | scale | 5 | 5 | 95% |
| 15:53:29 | scale | 5 | 5 | 95% |
| 15:53:38 | scale | 5 | 5 | 90% |
| 15:53:48 | cooldown | 5 | 5 | 86% |
| 15:53:58 | cooldown | 5 | 5 | 86% |
| 15:54:07 | cooldown | 5 | 5 | 80% |
| 15:54:17 | cooldown | 5 | 5 | 5% |
| 15:54:27 | cooldown | 5 | 5 | 1% |
| 15:54:36 | cooldown | 5 | 5 | 1% |
| 15:54:46 | cooldown | 5 | 5 | 1% |
| 15:54:56 | cooldown | 5 | 5 | 1% |
| 15:55:07 | cooldown | 5 | 5 | 1% |
| 15:55:15 | cooldown | 5 | 5 | 1% |
| 15:55:26 | cooldown | 5 | 5 | 1% |
| 15:55:36 | cooldown | 5 | 5 | 1% |
| 15:55:44 | cooldown | 5 | 5 | 1% |
| 15:55:55 | cooldown | 5 | 4 | 1% |
| 15:56:05 | cooldown | 5 | 4 | 1% |
| 15:56:14 | cooldown | 4 | 4 | 1% |
| 15:56:24 | cooldown | 4 | 4 | 1% |
| 15:56:34 | cooldown | 4 | 4 | 1% |
| 15:56:42 | cooldown | 4 | 4 | 1% |
| 15:56:53 | cooldown | 4 | 3 | 1% |
| 15:57:03 | cooldown | 4 | 3 | 1% |
| 15:57:11 | cooldown | 3 | 3 | 1% |
| 15:57:22 | cooldown | 3 | 3 | 1% |
| 15:57:32 | cooldown | 3 | 3 | 1% |
