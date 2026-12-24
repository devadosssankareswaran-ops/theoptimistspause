# Story JSON schema

The story JSON is the **only** creative input. Muse, local Ollama, or you
by hand produce this one compact file; Python renders everything else.

Check any file with:

```
python -m optimist_pause validate stories/my-story.json
```

## Fields

| Field | Required | Notes |
|---|---|---|
| `title` | yes | Story title (title card + thumbnail) |
| `slug` | no | Folder/file name; auto-made from the title |
| `kind` | yes | `moral` or `fitness` |
| `language` | no | Default `en` |
| `moral` | yes | One-sentence lesson/takeaway (end card) |
| `youtube.title` | no | Defaults to `title` |
| `youtube.description` | no | Chapters are appended automatically |
| `youtube.tags` | no | List of strings |
| `characters[]` | yes | 1–4 recommended |
| `scenes[]` | yes | 3–90 (7 ≈ 100 seconds; 40–50 ≈ 10–12 min long-form) |

### characters[]

| Field | Notes |
|---|---|
| `id` | Short unique id used in scenes, e.g. `mira` |
| `name`, `role` | Display name and who they are |
| `color`, `skin`, `hair`, `outfit` | `#RRGGBB` hex colours (sensible defaults if omitted) |

### scenes[]

| Field | Notes |
|---|---|
| `id` | e.g. `scene-01` (auto-filled if omitted) |
| `narration` | **Required.** 25–45 words, spoken aloud by TTS / shown as caption |
| `caption` | Optional shorter on-screen text; defaults to narration |
| `setting` | village, home, school, park, forest, kitchen, gym, street, river, mountain, night, garden, beach, market |
| `time_of_day` | dawn, morning, noon, afternoon, sunset, night |
| `mood` | happy, calm, sad, hopeful, determined, funny, serious, proud |
| `characters[]` | `{"id", "pose", "expression", "x"?}` — or just `"mira"`. `x` is 0.05–0.95 across the screen |
| `pose` | stand, walk, run, sit, point, wave, exercise, think, carry |
| `expression` | happy, sad, thinking, determined, surprised, calm, proud |
| `props[]` | 0–4 of: book, plant, ball, dumbbell, bicycle, lantern, basket, bottle, umbrella, kite, cup, clock, mat, apple, lamp |
| `camera` | static, zoom_in, zoom_out, pan_left, pan_right (slow Ken Burns move) |
| `duration_hint` | Optional seconds (2–60); otherwise timed from narration/audio |
| `audio` | Optional path to a pre-recorded narration file for this scene, relative to the story JSON. Or drop `assets/scene-01.wav` next to the story file. |

## Minimal example

See `examples/the-little-lantern.json` (moral) and
`examples/five-minute-morning.json` (fitness). Generate a blank template
with:

```
python -m optimist_pause new --provider manual --topic "My Story" --out stories/my-story.json
```
