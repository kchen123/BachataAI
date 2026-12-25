# PASO: Unit Economics and Operating Costs

**Status:** model built from published list prices and engineering assumptions, dated 7 December 2026. **Every assumption marked ⚑ must be confirmed**, either by benchmark or against the GCP pricing calculator, before pricing is finalised. The investor pitch tab currently shows hard-coded figures (87% gross margin, ~$0.03 GPU cost per video). This model replaces them with derivable numbers.

---

## 1. Price inputs

### Google Cloud (us-central1)
| Item | Rate used | Source / note |
|---|---|---|
| Cloud Run NVIDIA L4 GPU (no zonal redundancy) | $0.0001867 / GPU-second | Cloud Run pricing page ⚑ confirm for region |
| Cloud Run CPU (instance-based) | $0.000018 / vCPU-second | Cloud Run pricing page ⚑ |
| Cloud Run memory (instance-based) | $0.000002 / GiB-second | Cloud Run pricing page ⚑ |
| **Pose instance as deployed** (1× L4, 8 vCPU, 32 GiB) | **$0.000395/s = $1.42/hour = $0.0237/minute** | Derived |
| GCS Standard storage | ~$0.020 / GB-month | ⚑ |
| Internet egress from GCS | ~$0.12 / GB | ⚑ tiered by volume |
| Cloud CDN egress | ~$0.02–0.08 / GB | ⚑ depends on volume and region |
| Cloud SQL Postgres | $30/month (small, no HA) to $120+/month (production with HA) | ⚑ |

### Anthropic (Claude API, published pricing as of 7 December 2026)
| Model | Input / MTok | Output / MTok | Cache read / MTok | 5-minute cache write / MTok |
|---|---|---|---|---|
| Claude Haiku 5.5 (prompts ≤ 100k tokens) | $0.10 | $0.50 | $0.01 | $0.125 |
| Claude Sonnet 5.5 | $2.00 | $10.00 | $0.10 | $2.50 |
| Claude Opus 5.5 | $4.00 | $20.00 | $0.20 | $5.00 |
| Batch API | 50% off input and output | | | |

### Payments
| Item | Rate | Note |
|---|---|---|
| Stripe card processing | 2.9% + $0.30 per charge | ⚑ US standard; differs for EU/UK cards |

---

## 2. Cost per analysed video-minute (pose)

### Throughput assumptions ⚑ (benchmark these first; they are the most sensitive inputs)
- Phone video at 30 fps, sampled every 2nd frame (the current default), means **15 inferences per video-second**.
- **Today** (batch size 1, synchronous decode, Python post-processing): about 20 inferences/s, so **0.75 GPU-seconds per video-second**.
- **Target** (batch 16–32, threaded decode): about 60 inferences/s, so **0.25 GPU-seconds per video-second**.

| Scenario | GPU-min per video-min | Cost per video-min | 3-minute video |
|---|---|---|---|
| Today, warm instance | 0.75 | $0.0178 | **$0.06** |
| Today, **isolated job** (cold start about 90 s + idle tail before scale-down ⚑ assume up to 15 min) | n/a | n/a | **≈ $0.45** |
| Target, batched, warm | 0.25 | $0.0059 | **$0.02** |
| Target, with queue-smoothed utilisation (×1.3 overhead) | n/a | $0.0077 | **$0.025** |

**Key insight.** At low volume, **idle and cold-start time dominate GPU cost, not inference.** One isolated analysis can cost 7–20× its inference time. Mitigations, in order:
1. Queue the work (Cloud Tasks) so jobs arrive back to back while the instance is warm.
2. Benchmark **Cloud Run Jobs with GPU**, which bill only while the job runs, against a service with a short idle timeout.
3. **Never set `min-instances=1` on the GPU service** without enough load to justify it: $1.42 × 730 hours ≈ **$1,040 per month**.
4. Batch inference (3× cheaper per minute).
5. Caching (section 5).

**Capacity:** one L4 at the target rate processes about 4 video-minutes per wall-clock minute. That's about 5,700 video-minutes a day at 100% utilisation, enough for several thousand Dancer-tier subscribers on one or two instances.

---

## 3. Fixed monthly baseline

| Item | Prototype (today) | Launch (prod + staging) | Notes |
|---|---|---|---|
| Cloud SQL | ~$30 | ~$150 (prod HA ~$120 + small staging ~$30) | ⚑ |
| Web app Cloud Run | ~$5–20 | ~$40–80 (prod `min-instances=1` for latency, plus staging) | |
| GPU idle and cold-start overhead | variable | $50–150 | Shrinks with queue smoothing |
| Cloud Tasks, Logging, Error Reporting, Secret Manager | ~$0 | ~$10–30 | |
| Email (transactional), domain, monitoring | n/a | ~$20–50 | |
| **Total** | **~$50–100** | **~$270–460/month** | Before variable costs |

---

## 4. Variable cost per subscriber per month

### Usage profiles (assumptions ⚑, to be replaced by real analytics)
| Profile | Video analysed | Avg views per video | Coach reports | Coach chat turns | Deep reviews |
|---|---|---|---|---|---|
| Free (active) | 3 clips × 1 min | 3 | 3 | 9 | 0 |
| Dancer (typical) | 30 min | 4 | 15 | 20 | 0 |
| Dancer (heavy, uses the full quota) | 60 min | 8 | 30 | 60 | 0 |
| Pro (heavy) | 180 min | 6 | 60 | 120 | 8 |

### Per-unit costs used
| Unit | Cost | Derivation |
|---|---|---|
| Pose, target | $0.0077 / video-min | Section 2 |
| Original video size | ~75 MB / min ⚑ | 1080p phone H.264 |
| 720p playback proxy | ~20 MB / min ⚑ | About 2.5 Mbps |
| Coach report (Sonnet 5.5) | **≈ $0.025** | 8k cached prefix × $0.10/M + 6k bundle × $2/M + 1.2k output × $10/M |
| Coach chat turn (Sonnet 5.5) | ≈ $0.015 | |
| Coach chat turn (Haiku 5.5) | ≈ $0.002 | 15k input × $0.10/M + 0.5k output × $0.50/M |
| Cache write per session | ≈ $0.02 | 8k × $2.50/M |
| Deep review (Opus 5.5, 8 keyframes) | ≈ $0.15 | About 20k input × $4/M + 2.5k output × $20/M |
| Beat tracking (CPU) | ≈ $0.001 / song | |
| Stems (GPU, about 20 s) | ≈ $0.008 / unique song | ~70% cache hit assumed |

### Monthly cost per user (**target architecture**: proxies, CDN, batching, caching, routing 50% of chat to Haiku)

| Cost line | Free | Dancer typical | Dancer heavy | Pro heavy |
|---|---|---|---|---|
| Pose GPU | $0.02 | $0.23 | $0.46 | $1.39 |
| Playback egress (proxy, ~$0.10/GB) | $0.02 | $0.24 | $0.96 | $2.16 |
| Storage (originals + proxy + artefacts, averaged over year 1) | <$0.01 (30-day retention) | $0.15 | $0.30 | $0.90 |
| Audio (beats, sections, stems, after cache) | <$0.01 | $0.04 | $0.08 | $0.20 |
| Coach: reports + chat + cache writes | $0.10 (Haiku only) | $0.75 | $1.75 | $3.50 |
| Coach: deep reviews | n/a | n/a | n/a | $1.20 |
| Stripe fees | n/a | $0.68 | $0.68 | $1.02 |
| **Total variable** | **≈ $0.15** | **≈ $2.09** | **≈ $4.23** | **≈ $10.37** |
| Price (monthly plan, from `PRODUCT_VISION.md`) | $0 | $12.99 | $12.99 | $24.99 |
| **Gross margin** | n/a | **≈ 84%** | **≈ 67%** | **≈ 58%** |

### The same Dancer-typical user on **today's architecture** (originals streamed, batch 1, no queue)
| Line | Cost |
|---|---|
| Pose GPU (warm $0.0178/min × 30 × 2 overhead factor) | $1.07 |
| Egress (originals: 4 × 2.25 GB × $0.12) | $1.08 |
| Pose JSON egress (~1.7 MB per minute × 30 × 4) | $0.02 |
| Storage | $0.15 |
| Stripe | $0.68 |
| **Total** (with **no coach or musicality** features) | **≈ $3.00** (77% margin with less product) |

**Takeaways**
1. **Egress, not GPU, becomes the biggest infrastructure line** once batching is in place. Playback proxies and a CDN are worth building early (backlog ST-06).
2. **The LLM coach is affordable at about $0.75 per month for a typical user**, provided the prompt prefix is cached and simple turns go to Haiku.
3. **Heavy Pro users are the margin risk.** Cap deep reviews (for example 8 a month), limit maximum views or use adaptive bitrate, and offer top-up packs instead of unlimited use.
4. **Free users cost about $0.15 a month.** At 5% conversion, that's about $3 of free-tier cost per paying user per month. Keep the Free coach on Haiku, retain Free videos for 30 days, and cap clip length.
5. Annual plans cut Stripe fees from about $0.68 to about $0.26 per month and reduce churn.

---

## 5. Caching and reuse: estimated savings

| Opportunity | Mechanism | Saving estimate ⚑ |
|---|---|---|
| **Audio analysis by song fingerprint** | Beat grid, sections and stems computed once per song, shared across all users (contains no personal data) | 70–90% hit rate once the top ~500 bachata songs are pre-warmed; stems cost falls from $0.008 to <$0.002 per video |
| Pose by video hash and config | Duplicate uploads, shared clips, instructor demo videos, re-runs | 5–15% of GPU spend; also makes re-runs instant |
| No GPU for display-only changes | Rendering, metrics and score changes recompute from cached pose | Avoids the full re-analyses that happen today on any change |
| Compact pose binary plus immutable caching | float16 `.npz` / typed arrays; `Cache-Control: immutable` | 10–20× smaller pose payloads; browser re-views cost $0 |
| Playback proxies plus CDN | 720p H.264 proxy; CDN in front of signed URLs | 60–80% egress reduction |
| Prompt caching | Stable coach prefix (system prompt, rubric, glossary, examples) | Prefix input cost cut by 95% on Sonnet and Opus 5.5 (cache read = 0.05× input) |
| Report caching | Coach report keyed by metrics + prompt version | Re-opens cost $0 |
| Model routing | Haiku for intent, short answers, summaries | ~85% cheaper per routed turn than Sonnet |
| Batch API | Weekly digests, Pulse, backfills, evaluation runs | 50% off |
| Reference-library embeddings | Computed once per segment and encoder version | One-off cost |
| Move-search features | Already cached in memory per process (unbounded). Move to pgvector plus a bounded LRU | Lower latency; no repeated GCS reads |

---

## 6. Sensitivity and break-even

- **Most sensitive inputs:** GPU throughput (2× error moves Dancer margin by about 2 points), playback views and resolution (egress), and coach usage intensity.
- **Break-even on fixed costs** (~$270–460/month at launch): about **25–45 Dancer subscribers** at roughly $10.90 contribution each, before salaries and marketing.
- At **1,000 paying subscribers** (70% Dancer, 30% Pro, typical usage): revenue ≈ $16,600/month; variable costs ≈ $3,500; fixed infrastructure ≈ $600 (scaled). Infrastructure-level gross margin is about **75–80%**.

---

## 7. Instrumentation needed to replace the assumptions

Record these from Phase 1 onwards (see `ARCHITECTURE.md` §5.2 `usage_events`, `jobs.cost_gpu_sec`, `coach_messages.cost_usd`):

1. GPU-seconds per video-minute (p50/p95), and cold-start and idle seconds per day
2. Cache hit rate per artefact type
3. Egress GB per user per month, split into proxy and original
4. Tokens in, out and cached per coach call, and cost per user per month
5. Analysed minutes per tier (quota utilisation), views per video
6. Free-to-paid conversion, churn by tier, annual vs monthly mix

A **cost-per-user dashboard** (Looker Studio over BigQuery billing export plus app usage tables) should be live before public launch.
