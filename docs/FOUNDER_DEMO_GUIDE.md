# PASO founder demo guide (local build, December 2026)

This guide is for trying PASO as dancers: film yourselves, import the clips and songs, and work through every feature. Everything runs **on this computer**. Nothing goes to Google Cloud, the production database or a paid AI service.

## 1. Start PASO

1. Double-click **`paso_local.bat`** in the project folder, or run it in a terminal.
   - The first start does a one-time setup and needs internet for a few minutes: local packages, the browser used for testing, and the pose model (~9 MB).
2. Your browser opens **http://127.0.0.1:5057/studio**. If it doesn't, open that address yourself.
3. Keep the black window open while you use PASO. Close it, or press Ctrl+C, to stop.

The orange badge at the bottom left, *"PASO local founder build · data stays on this computer"*, confirms you're in the local build.

**Your data is saved and survives restarts.** It lives in `.offline_lab/local/` inside the project folder:
- `data/`: the database file
- `media/`: your videos and pose files

This folder is excluded from git, so it is never committed or uploaded. To start completely fresh, close PASO and delete `.offline_lab/local/data` and `.offline_lab/local/media`. The synthetic demo is recreated on the next start.

**Optional check before the session:** run `paso_local.bat --smoke-test`. It opens a throwaway copy of PASO, clicks through every page in a hidden browser, prints PASS/FAIL per check, and deletes the throwaway copy. Your saved data is not touched. It takes about 5 minutes.

## 2. Real vs synthetic: what you're looking at

| | What it is | How to recognise it |
|---|---|---|
| **SYNTHETIC DEMO** | Computer-generated stick-figure couple, computer-generated pose data and a computer-generated 130 BPM rhythm. Used to show every feature working before you've added your own clips. **Its numbers describe nothing real.** | It sits in the folder **"SYNTHETIC DEMO (not real dancing)"**. Its titles start with "SYNTHETIC DEMO", and the video itself says "SYNTHETIC DEMO – not real dancing". |
| **Your videos** | Real analysis of your own dancing, using pose estimation run on this computer (MediaPipe). | Whatever you upload. They appear in the Studio root, or in folders you create. |

Every score in PASO is labelled **ESTIMATE**. The numbers come from 2D video with stated formulas, and they have not been calibrated against instructor ratings yet. Use them to compare yourself with yourself.

## 3. Filming tips (they matter more than anything else)

- **Framing:** phone in landscape, camera still (tripod or propped up), **both dancers' whole bodies in frame including feet**, at roughly hip height, 3–5 m away.
- **Light:** good light, plain background if possible, nobody else walking through the frame.
- **Length:** 30–90 seconds per clip. Longer clips take longer to analyse.
- **Sound:** play the song out loud while filming, so PASO can find the beat from the video's own soundtrack.
- **Format:** MP4 or MOV.
  - If a video won't play in the browser (some iPhone HEVC videos on some Windows PCs), set iPhone *Settings → Camera → Formats → Most Compatible*, or use Microsoft Edge, which usually has HEVC support.
- **Moving videos onto this computer:** AirDrop, cable, or a shared folder all work. They only need to be somewhere on this computer.

## 4. Feature walkthrough

Each step lists what to do (▶) and what you should see (✓).

### 4.1 Studio: your video library and pro player
1. ▶ Click **+ Video**, then choose one or more clips from your computer.
   ✓ An upload bar reaches "Done ✓" and the page reloads with your clip.
2. ▶ Click the clip, then **Re-run** (or **Analyze**), and pick the number of dancers.
   ✓ The card shows "Running NN% — time left". Analysis runs on this computer's CPU, roughly at video speed or faster depending on the computer.
   ✓ When it's done, a ★ marks the card.
3. ▶ Open the clip. Under the title you'll find the **Studio Pro bar**:
   - **Frame step ◀| |▶** and the frame counter. Keys: `,` `.` or `←` `→`; Shift moves by 1 s.
   - **Speed** from 0.1× to 1.5×. Keys: `-` `=`.
   - **A / B / Loop:** set a section and loop it. Keys: `[` `]` `L`.
   - **Mirror** (`M`): flips the video to learn from the mirror image.
   - **Counts** (`C`): shows the 1–8 count and the song section over the video, once the song is analysed. If it isn't analysed yet, the bar offers **Analyse song**.
   - **Click** (`K`): metronome on the song's beat.
   - **+ Note** (`N`): adds a marker. Markers appear on the timeline; click one to jump to it, double-click to edit it.
   - **Tag move** (`T`): saves the A–B section (or the current moment) as a move in **My Repertoire**.
   - **Ask Coach:** opens the Coach about this exact moment.
   - **Compare:** opens the side-by-side comparison.
   - **?** shows all keyboard shortcuts.
4. ▶ Tick **Pose** to see the skeleton overlay. Open the metrics panel and its **Movement** tab.
   ✓ Steps, cadence, weight shift, turns, intensity and partner sync for each dancer.

### 4.2 Compare: two takes side by side
1. ▶ In the player, click **Compare**, or go to Studio → Compare. Choose take A and take B.
   ✓ Both play in sync.
2. ▶ Try **Overlay** (ghost mode), the **offset nudge** buttons, **Align on beat 1** (both songs must be analysed), **Mirror** and **Sound from B**.
3. ▶ Click **Compare movement**.
   ✓ A table of the biggest differences between the two takes (joint angles and timing) after time alignment.

### 4.3 Musicality: the song's beat, counts and your timing
1. ▶ **Songs** tab, then either:
   - pick one of your videos and click **Analyse video's song**, or
   - choose a music file (MP3, M4A or WAV) and click **Analyse file**.
   ✓ Tempo (BPM), beats, 8-counts, breaks and sections (derecho, majao, mambo). All are estimates.
2. ▶ Open the song and press **Play**.
   ✓ The big counter shows 1–8 live.
   - If the "1" is wrong, press **This beat is 1** at the right moment. Every feature uses the corrected count.
3. ▶ For a video's song, click **Check my timing**.
   ✓ Per dancer: share of steps on the beat, average early or late in ms, consistency, taps on 4/8, breaks marked, and a musicality estimate.
4. ▶ **Rhythm trainer:** choose a BPM, a bachata rhythm or click, and surprise breaks. Dance and freeze on the breaks.
5. ▶ **Learn:** short explanations of bachata musicality (8-count, tap, derecho, majao, mambo, breaks).

### 4.4 Coach: what to fix next
1. ▶ **Report** tab: pick a video, then **Generate report**.
   ✓ Per dancer: a summary, what's working, the **top 3 corrections**, each with the measured evidence, why it matters, a drill and how to re-measure. Below that is a **7-day practice plan**.
2. ▶ Click **Ask about this** under a correction, or open the **Ask** tab and type questions:
   - "Am I on the beat?"
   - "Which breaks did I miss?"
   - "How is my posture?"
   - "How do I do a cross-body lead?"
   - "What should I practise this week?"
   ✓ Every answer lists the analysis values and knowledge entries it used.
   ✓ It refuses things PASO can't measure from video, such as weight percentages, force or your height.
3. ▶ **Knowledge** tab: search 88 original PASO entries (moves, technique, common errors, drills, musicality, styles).

The Coach here is the **offline coach**: grounded rules, no AI model, no cost. Switching on a Claude model is a separate decision that needs approval.

### 4.5 My Repertoire: the moves you know
1. ▶ **Library:** moves tagged from Studio show up here. Add more from **Browse moves** or as custom moves. Set a status (learning, comfortable, mastered), add notes, and review with **again / hard / good / easy**.
   ✓ The next review date follows spaced repetition.
2. ▶ **Practice today:** moves due for review, moves you haven't danced for a while, and your streak.
3. ▶ **Tag videos:** pick a video, mark start and end, choose the move, and **Save tag**.
   ✓ **Suggested moves** are guesses from detected turns, pauses and runs of steps. Confirm or dismiss each one.
4. ▶ With a section marked, click **Find variations**.
   ✓ Similar moments in your other videos, each with a "% similar" estimate and a link straight to that moment in Studio.

### 4.6 Arena: Jack & Jill practice and competition prep
1. ▶ **Jack & Jill practice:** create a session, then **Draw next round**.
   ✓ A song (from your analysed songs, or PASO's own rhythm at a random tempo), a role, a spotlight challenge and a time limit.
2. ▶ Click the round, then **Start**.
   ✓ A 5-second countdown, then the music with a live count and a clock. Dance and film it.
3. ▶ Upload the clip in Studio, analyse it, come back, choose it under **Video of this round**, set your self-assessment sliders, and click **Save and score**.
   ✓ A judge-style practice score with Timing, Musicality, Technique, Connection and Variety. Each criterion shows its formula and whether it was measured or self-assessed. This is a practice estimate, not official judging.
4. ▶ **Competition prep:** enter the event name, date, level and role.
   ✓ A week-by-week plan to the date, built from your weakest measured skills, with drills and mock rounds.

### 4.7 Pulse: your scene
1. ▶ **Manage feed** (founders): add events, songs, artists and tips with a link and your own summary. **Add PASO tips** adds evergreen PASO notes.
   ✓ Only http/https links are accepted.
   - Pulse starts empty on purpose: PASO doesn't invent events or news.
2. ▶ **Feed**, **Upcoming events**, **Saved**: filter, search and save items.
3. ▶ **Your scene:** the tempo range of the songs you've analysed and your practice range. Songs in the feed show when they're in your range.
4. ▶ The **weekly digest** sits at the top of the feed.

### 4.8 My Progress: are we improving?
1. ▶ Choose who you are under **I dance as**, then click **Sync my videos**.
   ✓ Your 10 skill indicators per analysed video, with the formula shown on hover.
2. ▶ **Trend:** after two or more analysed videos on different dates, you'll see the direction per skill (improving, steady, declining).
3. ▶ **Practice log:** log minutes and a focus. You get a 12-week heatmap, a streak and weekly totals.
4. ▶ **Goals:** set a target per skill with a deadline. Progress comes from your latest measurement.

### 4.9 Academy: structured learning
1. ▶ Open **Bachata Foundations** (5 modules, 14 lessons) or **Musicality Intensive**, then **Enrol**.
2. ▶ Open a lesson. You'll see the objectives, explanation, key points and knowledge links.
   - **Start trainer** practises the drill at its BPM.
3. ▶ Film the drill, analyse the video in Studio and its song in Musicality. Then choose the video under the drill and click **Submit video**.
   ✓ Each criterion shows the measured value against its target, labelled as an estimate. The attempt is "passed", "not passed" or "incomplete" (incomplete means the song or pose analysis is missing).
   - Self-check criteria are marked "self-reported".
4. ▶ **Complete lesson** unlocks the next one.

## 5. Suggested 45-minute founder session
1. (5 min) Start PASO. Open the SYNTHETIC DEMO in Studio and try the Pro bar on it.
2. (10 min) Film 2 clips of the same basic pattern, about 60 s each, with music playing. Upload both and analyse both.
3. (10 min) Musicality: analyse both songs, fix the "1" if needed, run **Check my timing**.
4. (10 min) Coach report on one clip. Ask 3 questions. Tag 2 moves into Repertoire. Compare the two takes.
5. (10 min) Draw an Arena round, dance it, score it. Sync Progress. Try an Academy drill.

Write down for each feature: did it work, was it useful, was anything confusing, was any number obviously wrong.

## 6. Known limitations (local build)

**Pose analysis:**
- Pose runs on this computer's CPU with **MediaPipe**, which is designed for single people. With two dancers in close hold it can swap or merge the people. Production uses the GPU service (YOLO), which isn't used locally.
- Turns, partnering and close embrace are the weakest areas.
- The person-detection preview before analysis isn't available locally.

**Accuracy:**
- No accuracy figures exist yet. All thresholds and weights are hand-set starting values; no real clips have been benchmarked.
- The beat and count come from audio analysis. The "1" can be off by a beat; correct it with **This beat is 1**.
- Songs analysed from a music file aren't linked to a video. For timing reports, analyse the song from the video itself.

**Account and AI:**
- One local founder account, automatically signed in. Login, multiple users and roles aren't exercised in the local build.
- The Coach and the Pulse digest use the offline engine. No Claude model is used.

**Playback:**
- Some phone formats may not play in Chrome; see the filming tips. Audio decoding happens in the browser.

**Data:**
- Data lives only on this computer, in `.offline_lab/local/`. Back it up yourself if you want to keep it. It is not synced to production.

## 7. Troubleshooting

| Problem | Fix |
|---|---|
| Browser shows "can't connect" | The black PASO window must be open. Run `paso_local.bat` again. |
| "Port already in use" | Another PASO is running. Close it, or run `paso_local.bat --port 5060`. |
| Upload says "Invalid format" | Use MP4, MOV, WebM, AVI or MKV. |
| Analysis says "pose model missing" | Run `paso_local.bat` once with internet. |
| Analysis error after restarting PASO | Analyses interrupted by closing PASO are marked as errors. Click **Re-run**. |
| Video doesn't play | Probably the codec; see the filming tips. |
| "Could not decode the audio track" | The video has no sound, or an unusual audio format. Analyse the song as a music file instead. |
| Timing says "needs the song analysed" | Musicality → pick the video → **Analyse video's song**. |
| Progress trend is empty | You need two analysed videos on different dates. |
