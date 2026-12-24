# Long-form 3D plan — The Optimist's Pause

Status: plan only, revised 2026-12-23 after reviewing the two saved videos
in Watch Later under The Optimist's Pause YouTube channel (the only two
items there):

1. Explainer: "30 NEW Faceless YouTube Niches Stupidly EASY With AI" —
   One Person Business, 21:48,
   https://www.youtube.com/watch?v=Tn3dBw0eWnE
2. Example: "What If Your GRANDMA Had Been Secretly Training You for
   10 YEARS… and YOU Had No Idea?" — TOI, 19:59, shown as ~25M views,
   https://www.youtube.com/watch?v=Pzto4sN0fkM

## What the saved videos actually show

- The explainer is a sales-led survey of 30 faceless AI niches. Its
  relevant segment (niche 2, ~1:40) points at TOI's long second-person
  "What if…?" animated stories as a format to model, with large revenue
  estimates. Those figures are the presenter's marketing claims, not
  verified earnings.
- The example is **flat 2D cartoon, not 3D**: bright storybook scenes,
  exaggerated expressions, continuous second-person narration, an
  immediate mystery hook, escalating feats/reactions, and an emotional
  reveal at the end. No burned-in captions in checked frames.
- **Borrow the mechanics, not the content:** curiosity-gap title/thumbnail,
  second-person hook in the first seconds, escalating beats every
  60–90 seconds, one emotional payoff. Do NOT copy TOI's characters,
  artwork, titles, thumbnails or scripts, and do not mass-produce
  near-identical AI stories — that is the reused/inauthentic-content
  pattern YouTube can demonetise. Our version: original moral/fitness
  stories, recurring own cast, 3D-based look, human editorial pass,
  AI disclosure where required.

## Current operating mode (corrected by Sankareswaran, 2026-12-23)

- **Now:** no Ollama and no Windows PC. Everything runs **from Muse**:
  Muse only sets the context and writes the compact story/script JSON, then
  Muse runs this Python pipeline on its own computer to generate
  everything — frames, animation, narration timing, captions, MP4,
  thumbnail and metadata. Muse itself never generates/renders the video,
  so token use stays low.
- **Later (after roughly 2–3 weeks):** move generation to Sankareswaran's
  Windows PC with local Ollama, reusing this same pipeline from GitHub.
  References below to Ollama/Windows/Blender-on-PC describe that later
  phase, not the current one.

## Hard rules (from Sankareswaran)

1. **Muse never generates the video.** Muse tokens are only for context
   setting and a compact story outline/JSON.
2. **Python renders everything**: frames, animation, narration timing,
   captions, music mix, MP4, thumbnail, metadata — currently run by Muse
   on its computer, later on the Windows PC.
3. **The pipeline lives in GitHub** (`devadosssankareswaran-ops/theoptimistspause`)
   and is kept in sync: every pipeline change is committed and pushed; rendered
   videos/outputs are never committed (`.gitignore` already covers `outputs/`).

## Target format

- **Length: 10–12 minutes** per long video at first (the TOI example is
  ~20 minutes; grow toward 16–20 only if retention data supports it).
  - Long enough for real watch time toward the 4,000-hour Partner Program
    bar and for mid-roll ads later (mid-rolls need 8+ minutes).
  - Short enough to render overnight on a home PC and to hold a story
    together without padding. Padding to hit a length hurts retention and
    looks mass-produced — the exact thing YouTube's inauthentic-content
    policy targets.
- **One complete story per video**, moral or fitness-habit, with named
  recurring characters (same cast every episode builds channel identity).
- **1280×720 render, uploaded as-is** at first; move to 1920×1080 only if
  render times stay acceptable. 24 fps timeline, but see the frame-saving
  trick below.
- **Cadence: 1 long video per week + 2–3 Shorts** cut from its best scenes
  by the same pipeline (`--preset shorts`). Shorts find viewers; long videos
  collect watch hours.

## 3D approach: Blender (Eevee) driven by Python

Blender is free, runs on Windows, and its Python API (`bpy`) fits this
pipeline: the story JSON describes scenes, and a Blender script builds and
renders them headlessly. No Muse involvement, no per-video cost.

### Asset library (build once, reuse forever)

This is where the time goes once, then every episode is cheap:

- **Characters:** 3–5 low-poly stylised characters (rounded, simple shapes,
  flat colours — matching the current 2D look), simple armature, and a small
  pose/action library: stand, walk cycle, run, sit, point, wave, think,
  carry, exercise moves, head nod/shake, simple mouth open/close for dialogue.
- **Sets:** village street, home interior, school, park, forest, kitchen,
  gym corner, riverbank, market — low-poly, flat materials, one `.blend`
  library file with named collections.
- **Props:** lantern, book, plant, ball, bicycle, dumbbell, basket, bottle,
  kite, clock, mat, apple, umbrella, cup, lamp (same list as the 2D schema).
- **Lighting presets:** dawn, morning, noon, sunset, night (sun angle/colour
  + sky), matching the existing `time_of_day` values.

Assets are versioned in the repo as `.blend` files **only if small**; if they
grow large, keep them in a local `assets/` folder and commit only the scripts
that generate/place them, noting the asset version in the README. Decide at
Phase 2 based on file size (GitHub warns above 50 MB per file).

### Frame-saving render strategy (the key to home-PC rendering)

A naive 10-minute 24 fps render is 14,400 frames. Instead:

- Render at **12 fps** and let ffmpeg duplicate to 24 fps (animation still
  reads fine for this style; dialogue mouth movement is simple).
- **Held poses with camera movement:** most dialogue beats are a held pose
  (head/arm micro-movement only) while the camera slowly pushes in or pans.
  Render one frame, animate the camera in ffmpeg — or render the shot at
  12 fps only while something actually moves.
- **Background plates:** render each set/lighting combination once as a
  plate; reuse across episodes.
- **Eevee, not Cycles.** Eevee is game-style rendering, seconds per frame or
  less for low-poly scenes on a modest GPU; Cycles would take minutes per
  frame and is not needed for flat colours.
- **Preview before final:** render 3 stills per shot first (start/middle/end)
  to check framing, then the full shot. Fixing a shot costs minutes, not a
  re-render of the episode.
- Render **shot by shot** to image sequences, then assemble with the existing
  ffmpeg stage. A crashed/changed shot re-renders alone.

Honest expectations: a 10-minute episode at 720p/12 fps with held poses is
roughly 3,000–6,000 actually-rendered frames. At ~0.5–2 s/frame in Eevee on a
typical home GPU that is **~1–3 hours**, i.e. an overnight or while-out job.
On integrated graphics only, expect several hours more — then stay at 720p,
lean harder on held poses, or use the fallback below. First Phase-2 test
measures the real number on Sankareswaran's PC before committing.

### Lighter alternatives (trade-offs)

| Option | Pros | Cons |
|---|---|---|
| **Blender Eevee + bpy (recommended)** | True 3D, scriptable in Python, free, assets reusable, headless batch render | Asset/rig setup effort once; render hours per episode |
| Godot 4 (Movie Maker mode) | Real-time engine, renders much faster than Blender, free | New tool/language (GDScript) to learn; asset import pipeline extra work |
| Current 2D Pillow pipeline + parallax layers | Already built and tested; renders in minutes | Not 3D; looks simpler |
| AI video generators (Runway etc.) | Pretty motion | Costs money/credits per video, inconsistent characters, token/credit burn — **rejected by the hard rules** |

## Story JSON v2 (long-form extension)

Keep the current schema; add an optional long-form layer so old stories still
render:

```json
{
  "format_version": 2,
  "title": "...", "kind": "moral", "target_minutes": 10,
  "moral": "...",
  "characters": [ { "id": "mira", "name": "Mira", "model": "mira_v1",
                    "voice": "piper_en_female_1", "color": "#..." } ],
  "chapters": [
    { "id": "ch1", "title": "The Empty Basket", "goal": "hook + problem",
      "scenes": [
        { "id": "ch1-s01", "set": "village", "time_of_day": "morning",
          "camera": {"shot": "wide", "move": "push_in"},
          "action": "Mira walks in carrying an empty basket, stops, looks around.",
          "dialogue": [
            {"speaker": "mira", "text": "...", "emotion": "hopeful"},
            {"speaker": "narrator", "text": "...", "emotion": "calm"}
          ],
          "props": ["basket"], "music": "gentle", "transition": "cut" }
      ] }
  ],
  "youtube": { "title": "...", "description": "...", "tags": ["..."] }
}
```

Rules the validator should enforce:

- 4–6 chapters, 6–10 scenes per chapter, 40–60 scenes total.
- Spoken words ≈ 130–140/minute: a 10-minute video needs ~1,300 words of
  dialogue/narration. Validator estimates duration from word count and warns
  if off target by >15%.
- Every chapter ends on a small question/turn (retention), the last chapter
  resolves it and states the moral in action, not just narration.
- `action` is a short staging instruction for the renderer (who moves where),
  not prose. Poses/expressions reuse the existing enums, extended with
  `action` verbs the Blender library supports (walk_to, sit_down, pick_up…).

### Writing it with minimal tokens

Two-stage generation, mirroring how the saved-video method is described
(AI writes the script; software makes the video) but kept local/cheap:

1. **Outline (Muse, optional, ~500–1,000 tokens):** title, moral, chapter
   goals, character beats. Or Ollama does this too — zero Muse tokens.
2. **Expansion (local Ollama, zero Muse tokens):** the pipeline prompts
   Ollama chapter by chapter (fits small local context windows) to fill in
   scenes/dialogue JSON, validates each chapter, retries/repairs once, and
   stitches the file. Model: `llama3.1` class or better on the PC.
3. Human pass: Sankareswaran reads the JSON/dialogue (it's plain text) and
   fixes anything odd before rendering. This human editorial step also
   matters for monetisation originality (below).

## Narration (offline first)

- **Piper TTS (recommended):** free, offline, natural-ish voices, runs on
  CPU, multiple voices for dialogue. One voice per character + narrator.
- **Own voice (best for originality):** record narration/dialogue per scene
  on a phone; pipeline already supports per-scene audio files and times
  scenes to them. Even recording only the narrator and using Piper for
  characters helps.
- pyttsx3 (Windows voices) as fallback; edge-tts only if online dependency
  is acceptable. Never a paid voice API per video.
- Captions: generated from the dialogue JSON (exact text, timed per line) —
  burned-in ASS + uploadable SRT, as the current pipeline does.

## Retention structure (per long video)

1. **0:00–0:30 hook:** the problem/question on screen immediately, title
   promise restated visually. No long intro/logo.
2. **Chapters every ~2 minutes** with on-screen chapter titles; description
   chapters auto-generated by the pipeline.
3. **Pattern interrupt every 60–90 s:** new set, camera angle change, a
   question to the viewer, a small surprise — written into the JSON as
   chapter/scene goals, not left to chance.
4. **Open loop:** one question raised early, answered only near the end.
5. **End:** moral shown in action, then end screen pointing to the next
   episode/playlist; pinned comment asks a simple question.

## Monetisation: honest expectations

- Ad revenue needs YouTube Partner Program: **1,000 subscribers + 4,000
  public watch hours in 12 months** (or 10M Shorts views in 90 days).
  Announced change: for **new applicants from 1 Feb 2027** the bar doubles
  to 8,000 watch hours / 20M Shorts views — another reason to build watch
  hours with long videos now.
- AI-assisted channels **can** monetise, but YouTube rejects/suspends
  **inauthentic content**: mass-produced, generic-template videos. A pipeline
  that stamps out near-identical stories is exactly the risk. Safeguards:
  original stories with distinct plots, recurring characters with continuity,
  human editorial pass, own-voice narration where possible, varied sets/
  pacing, no copying the example video's script, characters or footage.
- **Reused content:** never re-upload others' clips/stories; everything here
  is original script + own-rendered animation.
- **AI disclosure:** clearly animated/unrealistic content generally does not
  need the altered/synthetic label; still answer YouTube's upload questions
  honestly. If a realistic AI voice/person ever appears, disclose.
- **Audience setting:** if a video is directed at children, mark "made for
  kids" honestly — it limits ads/comments. The channel says "for all ages";
  keep stories genuinely family/general-audience in tone and metadata.
- Revenue claims in "AI long video" tutorials are usually best-case or
  selling a course/tool. Realistic path: months of weekly uploads to reach
  YPP, then modest ad income that grows with watch time. Treat any
  "earn ₹X per video fast" claim as marketing, not a plan.

## Cost / token budget per long video

| Item | Muse tokens | Money |
|---|---|---|
| Outline (optional Muse) | ~500–1,000 | 0 |
| Full script JSON (Ollama local) | 0 | 0 (electricity) |
| Blender render + ffmpeg assembly | 0 | 0 (electricity, overnight) |
| TTS (Piper / own voice) | 0 | 0 |
| Thumbnail + metadata (pipeline) | 0 | 0 |
| **Total** | **0–1,000** | **~0** |

## Phased roadmap

### Phase 1 — now: ship with the 2D pipeline
- Push current pipeline to GitHub and keep it in sync (parent agent handling
  the push/access fix).
- Publish 2–3 short moral/fitness videos + Shorts to restart channel rhythm
  while 3D assets are built.
- Windows check: Python, ffmpeg, Ollama + model, `setup.bat`, `run_sample.bat`.

### Phase 2 — 3D prototype (one scene)
- Install Blender on the Windows PC (blender.org), confirm headless render:
  `blender -b --python scripts\blender\prototype_scene.py -- --out outputs\proto`
- Build 1 character + 1 set (village) + walk/stand/point poses; render a
  15-second test shot at 720p Eevee; **measure seconds/frame on this PC**.
- Decide from that measurement: full Blender path, more held poses, or
  Godot/2D fallback. Commit prototype scripts (and small assets) to the repo.

### Phase 3 — first long video
- Extend schema/validator to format v2 (chapters/dialogue), Ollama
  chapter-expansion prompts, Piper TTS integration, Blender scene builder
  reading story JSON, shot-by-shot render + existing ffmpeg assembly.
- Produce one 8-minute episode end-to-end; review retention-style (watch it
  fully, note dead spots), fix pipeline issues, then start weekly cadence.
- Every pipeline change: commit + push same day. Story JSONs committed under
  `stories/`; outputs/render frames stay gitignored.

## Open questions for Sankareswaran

1. Share the two saved-video links (or which app/account they are saved in)
   so the exact method/example can be checked against this plan.
2. Windows PC specs: GPU model and RAM (decides 720p vs 1080p and render
   time), and whether Blender/Ollama are already installed.
3. Voice: own narration, Piper voices, or mix?
4. Language of long videos: English only, or Tamil/English mix later?
