# PASO: Product Vision

**Working title:** PASO, the Latin Dance Intelligence Platform
**Initial focus:** bachata (sensual, dominican, moderna), with salsa (on1/on2) and other Latin partner dances later.
**Business model:** subscription, with an instructor/studio tier as the main growth channel.

---

## 1. Vision

> Every Latin dancer gets a coach that watches them dance, hears the music, and tells them precisely what to practise next.

Dancers improve through feedback, but feedback is scarce. Group classes give generic corrections, private lessons are expensive, and video playback without analysis shows *what* happened but not *why* or *what to change*. PASO turns a phone video into concrete, music-aware feedback, then closes the loop with practice plans, progress tracking and a personal move vocabulary.

## 2. Why we can win

Generic fitness and pose apps can't easily replicate four things:

1. **Partner awareness.** Two dancers, lead and follow roles, connection and frame. The existing first-frame role labelling is the seed of this.
2. **Music awareness.** Bachata has a 4-count structure with a tap or hip accent, and 8-count phrasing driven by the güira, bongo and bass. Timing to *this* music is the core skill, and no general tool measures it.
3. **Dance vocabulary.** A shared taxonomy of bachata moves (basics, turns, body waves, hip rolls, dips, shadow positions) that links analysis, education and a personal repertoire.
4. **Data compounding.** Every analysed video improves move recognition and scoring baselines, provided users consent (see `SECURITY_AND_PRIVACY.md` §3.6).

## 3. Who we serve

| Persona | Need | What they pay for |
|---|---|---|
| **Social dancer** (largest segment, beginner to intermediate) | "Am I on time? Does my basic look right? What should I fix?" | Simple timing and posture feedback; progress over time |
| **Follower** | Styling, body movement, spotting, reacting to leads | Isolation and body-movement analysis; styling vocabulary |
| **Leader** | Clear leads, musical choices, move variety | Repertoire, musicality, connection feedback |
| **Competitor / Jack & Jill** | Polish, consistency, musical interpretation under pressure | Arena: competition preparation, comparisons, judging-style scoring |
| **Instructor / studio** (growth channel) | Give students homework feedback at scale; differentiate the school | Instructor tier: manage students, assign drills, review submissions, branded curricula |

**North-star metric:** *weekly practising dancers*, meaning users who upload or review at least one practice video in a week. It tracks both value delivered and retention.

## 4. Product modules

Each module is defined by the dancer outcome it delivers. Detailed scope and priority are in `FEATURE_BACKLOG.md`.

| Module | Dancer outcome | Builds on | Launch scope (first useful version) |
|---|---|---|---|
| **PASO Studio** | "Show me what my body is actually doing." | Exists (pose, overlay, metrics) | Secure library, reliable analysis, playback proxies, shareable clips, comparison against a reference |
| **PASO Musicality** | "Am I dancing *to* the music?" | New audio pipeline | Beat and downbeat detection, step-to-beat timing score, count overlay ("1 2 3 tap"), song-section markers |
| **PASO Coach** | "Tell me what to fix, in words I understand." | Studio and Musicality metrics, LLM | Text coach grounded in your metrics; 3 prioritised corrections and drills per video; follow-up questions |
| **PASO Repertoire** | "Remember and grow my moves." | DTW move search | Tag moves in your videos, personal move library, find variations, spaced-repetition practice prompts |
| **PASO Academy** | "Learn in a structured order." | Repertoire taxonomy, Coach | Curricula (Bachata Foundations 1–3) with drills scored by Studio and Musicality |
| **PASO Arena** | "Be ready for competition." | Studio, Musicality, Coach | Jack & Jill simulator (random songs), consistency scoring across runs, judge-style rubric |
| **PASO Pulse** | "What's happening in the scene?" | Content pipeline | Curated news, releases, trending songs (with BPM and structure from Musicality) |
| **PASO Discover** | "Where should I dance or learn?" | Directory | Festivals, instructors, competitions; partner listings for instructors |
| **PASO Connect** | "Find people to dance and practise with." | Identity, trust and safety | Practice-partner matching, groups, events. **Last**: highest moderation and safety burden |

### Module dependency graph

```
                 ┌──────────────┐
                 │   Platform   │  identity · billing · entitlements · media · jobs · AI gateway
                 └──────┬───────┘
          ┌─────────────┼───────────────┐
      ┌───▼───┐    ┌────▼─────┐    ┌────▼────┐
      │Studio │    │Musicality│    │Discover │
      └───┬───┘    └────┬─────┘    └────┬────┘
          └──────┬──────┘               │
            ┌────▼────┐            ┌────▼────┐
            │  Coach  │            │  Pulse  │
            └────┬────┘            └─────────┘
       ┌─────────┼──────────┐
  ┌────▼─────┐ ┌─▼──────┐ ┌─▼─────┐
  │Repertoire│ │Academy │ │ Arena │
  └──────────┘ └────────┘ └───────┘
                                         Connect (needs community trust and safety; last)
```

## 5. Subscription model (proposed)

There are currently two conflicting price sets: the database tiers ($19.99) and the pitch tab ($14.99). This proposal replaces both and should be confirmed with pricing research. Allowances are expressed in **analysed video minutes**, the main variable cost driver (see `UNIT_ECONOMICS.md`).

| Tier | Price (proposal) | Allowance | Includes |
|---|---|---|---|
| **Free** | $0 | 3 analyses/month, clips ≤ 60 s | Studio overlay, basic timing score, 3 coach messages per video |
| **Dancer** | $12.99/mo or $99/yr | 60 min/month | Full Studio and Musicality, Coach (standard), Repertoire, progress history |
| **Pro** | $24.99/mo or $199/yr | 180 min/month | Everything in Dancer, plus Arena, deep coach reports, side-by-side comparison, priority queue, clean exports |
| **Instructor** | $49–99/mo | Pooled minutes plus student seats | Student roster, assignments, review queue, branded curricula, revenue share on Academy content |

Rules:
- Free tier shows the "aha" moment (your timing to the beat), not just a skeleton.
- Annual plans are pushed hard; they are the strongest lever against churn.
- Top-up minute packs for heavy months, so users don't need to upgrade tiers.

## 6. Retention design

| Loop | Mechanism |
|---|---|
| Practice loop | Upload → feedback → 3 drills → re-upload → *visible improvement* in score history |
| Music loop | Weekly "song of the week" from Pulse, with its count structure; practise to it |
| Vocabulary loop | Repertoire prompts: "you haven't danced your *cross-body turn with hammerlock* in 3 weeks" |
| Social loop (later) | Share a clip with an instructor or partner; instructor assignments |
| Goal loop | Arena: "competition in 6 weeks" plan with milestones |

## 7. Product principles

1. **Feedback over footage.** Every analysis ends with something to practise, not just a chart.
2. **Music is first-class.** Anything measured in time should also be expressed in counts.
3. **Honest AI.** Show confidence levels; don't invent corrections when the pose data is poor (occlusion, bad angle). Tell the user how to film better.
4. **Technique, never bodies.** No comments on body shape, weight or attractiveness.
5. **Private by default.** Nothing is shared without explicit action. Partners in frame are protected.
6. **Instructors are allies.** PASO amplifies teachers rather than replacing them.

## 8. Non-goals (next 12 months)

- Real-time live-camera feedback during social dancing.
- A general-purpose social network. Connect stays narrow: practice partners and events.
- Choreography generation.
- Native mobile apps before the web product shows retention. Use a responsive web app first; a mobile capture app comes next.
- Styles beyond bachata until Musicality and Coach are proven. Salsa is the first expansion.
