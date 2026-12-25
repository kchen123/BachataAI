# PASO AI Coach and knowledge base

Status: built locally for founder testing (Dec 2026). It is not deployed, and migration 024 is held back on boot (`APPROVED_MIGRATIONS_THROUGH = 21`).

## What it does

PASO Coach turns a video's measured analysis into coaching that can be checked. Every statement comes from one of these:

- **the analysis bundle**: the movement analysis (`paso.movement.v1`), the song's beat grid from Musicality, the timing report, the skill profile, findings and strengths. Each dancer's role is kept.
- **the PASO knowledge base** (`core/knowledge/data/*.json`, original PASO content): moves, technique, errors, drills, musicality, styles and terms.

When the data can't answer, the coach says so: for example, there's no song analysis, the body part isn't visible, or the quantity isn't measured, such as weight distribution, force or distances in cm. It never makes up a number. All values are labelled as estimates from 2D video.

## Using it

The page is at `/coach`. You can preselect with `/coach?video=<id>` (opens the Report tab) or `/coach?video=<id>&t=<sec>` (opens Ask with that moment).

| Tab | What it shows |
|---|---|
| **Report** | Pick one of your videos, then **Generate report**. For each dancer you get: a summary, what's working, the top 3 corrections, the caveats, and a 7-day practice plan. Each correction has the evidence, why it matters, a tip, a knowledge-base drill and how to re-measure. Reports are cached; **Regenerate** forces a new one. |
| **Ask** | Conversations, optionally tied to a video. Ask about timing, breaks, a skill, a move, what to practise, what a metric means, or "this moment" (fill in *at sec*). Under each answer, the grounding lists the analysis fields used, the knowledge entries cited, a deep link to the moment in Studio, and the model and cost when an LLM answered. |
| **Knowledge** | Search and browse the knowledge base, with related drills and errors. |

The provider pill reads either "Offline coach: grounded rules, no AI model" or the model name.

## Architecture

| Module | Role |
|---|---|
| `core/coach/engine.py` | Pure logic. `build_bundle(result, music, video, timing)` returns compact, JSON-safe facts (no series or event lists). Also `bundle_key(bundle, provider, model)`, `offline_report(bundle)`, `practice_plan(...)` and `moment_facts(result, music, t)`. |
| `core/coach/chat.py` | Pure logic. `detect_intent` and `offline_answer(question, bundle, t_sec, moment)`, which returns `{content, intent, grounding}`. Also the LLM prompt: `system_prompt()` holds the rules plus an index of every KB entry (stable, so it can be cached), and `llm_messages(...)` builds the user turn with the bundle JSON and the KB entries that match. |
| `core/coach/service.py` | Repository access for threads, messages, cached reports and usage totals. |
| `backend/routers/coach.py` | FastAPI routes. |
| `frontend/src/pages/Coach/` | The page. |

## Endpoints (login required; owner only, anyone else gets 404)

| Method | Path | Notes |
|---|---|---|
| GET | `/coach` | Page. Takes `?video=&t=`. |
| GET | `/api/coach/status` | `{provider, available, reason, models}` |
| POST | `/api/coach/report/<video_id>` | Returns the report plus `served_from_cache`. `?refresh=1` skips the cache. Only the video's owner can call it; admins get 404 because coaching data is personal. |
| GET | `/api/coach/threads` | `{threads:[...]}`, newest first. |
| POST | `/api/coach/threads` | Body `{video_id?, title?}`. Returns 201 and the thread. The `video_id` must be your own video. |
| GET | `/api/coach/threads/<id>` | `{thread, messages}` |
| POST | `/api/coach/threads/<id>/messages` | Body `{content, t_sec?}`. Returns 201 and `{question, answer}`. |
| DELETE | `/api/coach/threads/<id>` | Deletes the thread and its messages (user-initiated). |
| GET | `/api/coach/usage` | Your own LLM calls, tokens and cost, split by feature. |

The Knowledge tab uses `/api/knowledge/search` and `/api/knowledge/entry/<key>` (`backend/routers/knowledge.py`).

## Tables (migration `024_create_coach.sql`, idempotent)

| Table | Columns | Relationships |
|---|---|---|
| `bachata.coach_threads` | `id`, `user_id`, `video_id`, `title`, `created_at`, `updated_at` | `user_id` → users, ON DELETE CASCADE. `video_id` → videos, ON DELETE SET NULL. |
| `bachata.coach_messages` | `id`, `thread_id`, `user_id`, `role` (user/assistant), `content`, `provider`, `model`, `tokens_in`, `tokens_out`, `cost_usd`, `grounding` JSONB, timestamps | `thread_id` → coach_threads, CASCADE. |
| `bachata.coach_reports` | `id`, `user_id`, `video_id`, `cache_key`, `provider`, `model`, `report` JSONB, timestamps | `video_id` → videos, CASCADE. |
| `bachata.llm_usage` | `id`, `user_id`, `feature`, `provider`, `model`, `tokens_in`, `tokens_out`, `cached_tokens`, `cost_usd`, `latency_ms`, timestamps | `user_id` → users, SET NULL. Shared by every LLM feature; written through `core.llm.gateway.db_usage_sink`. |

`cache_key` is sha256 of: engine version, provider, model, and the canonical bundle JSON. The key changes when the movement analysis, the song analysis, the KB version, the engine or the model changes.

## LLM (optional, off by default)

The offline coach is always available. If `get_gateway().available` is true:

- **Ask:** answers come from the "standard" tier model. The system prompt holds the rules plus the KB index; the user turn holds the bundle JSON. The message stores the provider, model, tokens and cost, and the gateway writes one `llm_usage` row (feature `coach_chat`). On any error the answer falls back to the offline coach.
- **Report:** the structure stays deterministic. The LLM only adds a short `narrative` (feature `coach_report`). If that fails, `narrative_error` is recorded and the report is still returned.

**To enable Claude (needs founder approval: new paid service and a new dependency):**

1. `pip install anthropic`, then pin it in `requirements.txt`. It isn't added yet.
2. Set `PASO_LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY`. In production the key comes from Secret Manager; never put it in a file.
3. Optional: override the model IDs with `PASO_LLM_MODEL_STANDARD` (and the other `PASO_LLM_MODEL_<TIER>` env vars, see `core/llm/config.py`).

## Cost tracking

Every LLM call logs one line (feature, model, tokens, cost) and writes a row to `llm_usage`. `/api/coach/usage` shows each user their own totals. Costs are estimates calculated from the price table in `core/llm/config.py`. Reports are cached, so an unchanged video never calls the model twice.

## Limitations

- Coaching can only be as good as the analysis. Timing, musicality and taps on 4/8 need the song analysed in Musicality. Turns, footwork and partnering need the body visible.
- Intent detection works by keyword matching. Unusual phrasings fall back to a knowledge-base search.
- The offline coach doesn't keep conversational memory between turns (each answer stands alone). The LLM path gets the last 10 messages.
- Practice plans rotate the drills for the top corrections. They don't adapt to the dancer's level or schedule yet.
- Moment questions use events within ±2 s and the music's count at that time. They don't judge the specific move.
