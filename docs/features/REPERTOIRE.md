# My Repertoire

A personal move library for each dancer. It covers:

- the moves they know or are learning;
- spaced-repetition practice;
- the moments in their videos where they dance each move;
- suggested moments from the movement analysis;
- "find variations" across their own videos.

Status: built locally. It needs migration 025, which is not yet applied to production (see "Database").

## Code

| Part | File |
|---|---|
| Spaced repetition (pure) | `core/repertoire/srs.py` |
| Move resolution, validation, KB enrichment, deep links (pure) | `core/repertoire/library.py` |
| Suggestions from movement analysis (pure) | `core/repertoire/suggest.py` |
| Stats (pure) | `core/repertoire/stats.py` |
| Persistence (generic Repository only) | `core/repertoire/service.py` |
| API and page | `backend/routers/repertoire.py` (`repertoire_bp`), `frontend/src/pages/Repertoire/` |
| Tests | `tests/test_repertoire.py` |

## Database (migration `025_create_repertoire.sql`)

```
users 1─* repertoire_moves 1─* move_instances *─1 videos
                           1─* repertoire_reviews
```

**`repertoire_moves`** holds one row per (user, move).

- Uniqueness is enforced in code and by a unique index on `(user_id, move_key)`.
- `move_key` is either a knowledge-base key (`move.right_turn_follow`) or `custom:<slug>`.
- The row also stores:
  - `status`: learning, comfortable or mastered;
  - `notes`;
  - the SRS state: `interval_days`, `ease`, `next_review_at`, `practice_count` and `last_practiced_at`.

**`move_instances`** records a move tagged at `start_sec`–`end_sec` of one of the user's videos.

- `source` is `manual`, or `suggested` for a confirmed suggestion.
- `confidence` is the suggestion's heuristic score.

**`repertoire_reviews`** is the rating history. It is used for the practice streak.

All foreign keys use `ON DELETE CASCADE`. When a move is deleted through the API, its instances and reviews are also removed explicitly.

The migration only adds tables, so it is backward compatible. Migrations above 21 are held back on boot until approved (`APPROVED_MIGRATIONS_THROUGH` in `core/app.py`).

## API (login required; all data is owner-only, and other users get 404)

| Method | Path | Body / notes |
|---|---|---|
| GET | `/repertoire` | Page with tabs Library, Practice today, Browse moves and Tag videos. Supports `?tab=tag&video=<id>`. |
| GET | `/api/repertoire/moves` | Filters: `?status=&family=&style=`. Each move is enriched with KB summary, points and drills, and includes its instances. |
| POST | `/api/repertoire/moves` | `{move_key}` for a knowledge-base move, or `{name, style?}` for a custom move. Optional `status` and `notes`. Returns 201, or 409 with the existing move if it is already in the library. |
| PATCH | `/api/repertoire/moves/<id>` | `{status?, notes?, name?}` |
| DELETE | `/api/repertoire/moves/<id>` | Removes the move with its tags and reviews. |
| POST | `/api/repertoire/moves/<id>/review` | `{rating}`: 0–5, or `again`, `hard`, `good` or `easy`. |
| GET | `/api/repertoire/due` | Returns `{due, neglected, streak_days}`. |
| GET/POST | `/api/repertoire/moves/<id>/instances` | POST takes `{video_id, start_sec, end_sec?, note?}`. |
| POST | `/api/repertoire/instances` | `{video_id, move_key \| repertoire_move_id, start_sec, end_sec?, source?, confidence?, note?}`. Adds a knowledge-base or custom move to the library if it isn't there yet. |
| DELETE | `/api/repertoire/instances/<id>` | |
| GET | `/api/repertoire/videos/<video_id>/tags` | |
| GET | `/api/repertoire/videos/<video_id>/suggestions` | Computed on request and not stored. |
| GET | `/api/repertoire/stats` | Counts by family, status and style; KB coverage by level; tagged moments; reviews; streak. |

Rules for video writes:

- Only the owner can write tags to a video.
- Admins get 404, just like any non-owner, because a repertoire is personal data.
- Each instance has a `studio_url` deep link: `/studio?open=<vid>&a=<start>&b=<end>`.

## Spaced repetition

SM-2 style:

- A rating below 3 resets the interval to 1 day.
- `hard` multiplies the interval by 1.2.
- `good` gives 1 day, then 3 days, then interval × ease.
- `easy` gives 4 days on the second review, and adds ×1.3 after that.
- Ease is adjusted as in SM-2, with a floor of 1.3.
- Intervals are capped at 180 days.
- New moves are due immediately.

The "haven't danced X in N weeks" prompt appears after 21 days without practice or a new tag. It also appears 14 days after a move was added if it has never been practised.

## Suggestions (clearly labelled as guesses)

Suggestions come from `movement_for_video` events:

| Detected | Suggested move | Confidence |
|---|---|---|
| Turn of 540° or more | double turn | |
| Lead's turn | lead turn | |
| Follow's turn | right or left turn, by the detected direction | |
| Pause of 1.5 s or longer | hip roll | 0.3 (it may just be a pause) |
| Run of 8 or more regular steps or taps (CV < 0.3) | side basic | |

Suggestions that overlap an existing tag of the same move are hidden.

Confidence values are heuristics, not measured accuracy. No real-clip benchmark exists yet.

## Find variations

The page calls the existing endpoints:

1. `POST /api/videos/<id>/compute-features`. Errors are ignored here; the features may already exist.
2. `POST /api/videos/<id>/find-similar {start_sec, end_sec, person_id: 0, top_k: 8}`.

find-similar is owner-scoped. "No features" errors are explained in plain language. Results are pose-shape similarity, not move recognition.

## Studio integration

The Studio "Tag move" action should POST:

```
POST /api/repertoire/instances
{"video_id": <id>, "move_key": "move.right_turn_follow", "start_sec": <a>, "end_sec": <b or null>}
```

`move_key` can be swapped for `repertoire_move_id`. The move list can come from `GET /api/repertoire/moves` plus `GET /api/knowledge/moves`.

## Limitations

- Suggestions only cover turns, pauses and basics. Wraps, dips and footwork are not detected.
- Turn direction is inferred from head position and can be wrong.
- Times use UTC dates for streaks and due dates.
