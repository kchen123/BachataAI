# PASO Pulse

A curated Latin-dance feed (events, songs, artists, performances, news, tips), a personal "Your scene" view and a weekly digest.

## Content policy
- Items are **links plus our own short summaries**. No copied articles, lyrics or rehosted media. URLs must be absolute `http`/`https` (other schemes, such as `javascript:`, `data:` and `file:`, are rejected). Text is stripped of control characters and length-capped; HTML is escaped when the page renders it.
- **No fabricated seed content.** The feed starts empty. An admin can press *Add PASO tips* to create `tip` items from PASO's own knowledge base (`core/knowledge`), labelled `source_name = "PASO knowledge base"` and shown with a "PASO tip" badge.
- Only admins create, edit or delete items. Every `/api/admin/pulse/*` route calls `require_admin()`, and a test enforces this.

## Code
| File | Role |
|---|---|
| `core/pulse/feed.py` | Pure logic: `validate_item`, `valid_url`, `clean_tags`, `filter_items`, `tag_counts`, `scene`, `in_range`, `digest`, `starter_tips` |
| `core/pulse/service.py` | DB access (items, saves), `polish` (optional LLM rewrite), `digest_for` |
| `backend/routers/pulse.py` | Blueprint `pulse_bp` |
| `frontend/src/pages/Pulse/` | Tabs: Feed, Upcoming events, Saved, Your scene, Manage feed (admins only) |

## API
| Method | Path | Notes |
|---|---|---|
| GET | `/pulse` | page |
| GET | `/api/pulse/items?kind=&tag=&q=&upcoming=1&saved=1` | published items only. Each item carries `saved` and `in_practice_range`. Upcoming = events dated today or later, soonest first; otherwise newest first |
| POST/DELETE | `/api/pulse/items/<id>/save` | per-user; saving a draft or a missing item returns 404 |
| GET | `/api/pulse/scene` | from `core.musicality.service.list_for_user` |
| GET | `/api/pulse/digest[?polish=1]` | deterministic; `polish=1` tries the LLM |
| GET/POST | `/api/admin/pulse/items` | admin |
| PATCH/DELETE | `/api/admin/pulse/items/<id>` | admin. Deleting an item also removes its saves |
| POST | `/api/admin/pulse/seed-tips` | admin, idempotent |

## Your scene
Built from the songs the user has analysed on the Musicality page:
- tempo bands: slow < 120, medium 120–135, fast 135–150, very fast ≥ 150 BPM;
- median BPM;
- sections seen per song, and the share of songs with breaks;
- **practice range**: the 10th–90th percentile of the user's tempos (min–max when they have fewer than 5 songs) ± 6 BPM.

Song items whose BPM falls in that range are marked "in your practice range".

## Weekly digest
The digest is deterministic: new items from the last 7 days, events in the next 14 days, up to 5 songs in the practice range, and one tip rotated by ISO week. `?polish=1` sends that text to the LLM gateway (tier `fast`, feature `pulse_digest`, usage recorded through `db_usage_sink`), with instructions to use only the facts given. If the gateway is offline (the default), errors or returns empty text, the deterministic text is returned with `polished: false`.

## Data (migration 027, held back by the migration gate)
- `bachata.pulse_items`:
  - id, kind, title, url, summary, tags (JSONB list), bpm, event_date, location, source_name
  - status: published, draft or archived
  - created_by → users (SET NULL)
  - created_at, updated_at
- `bachata.pulse_saves`:
  - id, user_id → users (CASCADE), item_id → pulse_items (CASCADE)
  - created_at, updated_at
  - unique index on (user_id, item_id)

## Limitations
- No external feeds or scraping: curation is manual.
- No per-region event filter; use search on the location instead.
- The LLM polish is not cached, so each click is a call when a provider is configured.
