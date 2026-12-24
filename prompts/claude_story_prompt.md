# Muse story prompt (copy-paste)

Paste this into Muse, fill in the last line, and save Muse's reply as
`stories/my-story.json`. Muse outputs **only compact JSON** — that is the
whole point: the Python pipeline does all the rendering, so each video
costs very few Muse tokens.

---

Write a short original animated story for my YouTube channel
"The Optimist's Pause" and reply with **ONE valid JSON object only** —
no markdown, no code fences, no explanation before or after.

JSON shape (use exactly these fields):

```json
{
  "title": "short title",
  "kind": "moral",
  "language": "en",
  "moral": "one sentence lesson or takeaway",
  "youtube": {"title": "...", "description": "2-3 sentences", "tags": ["...", "..."]},
  "characters": [
    {"id": "hero", "name": "Name", "role": "main character",
     "color": "#2E86AB", "skin": "#F2C49B", "hair": "#2B2118", "outfit": "#E4572E"}
  ],
  "scenes": [
    {"id": "scene-01", "narration": "25-45 words, warm and spoken aloud",
     "setting": "village", "time_of_day": "morning", "mood": "hopeful",
     "characters": [{"id": "hero", "pose": "walk", "expression": "happy"}],
     "props": ["lantern"], "camera": "zoom_in"}
  ]
}
```

Allowed values:

- kind: `moral` or `fitness`
- setting: village, home, school, park, forest, kitchen, gym, street,
  river, mountain, night, garden, beach, market
- time_of_day: dawn, morning, noon, afternoon, sunset, night
- mood: happy, calm, sad, hopeful, determined, funny, serious, proud
- pose: stand, walk, run, sit, point, wave, exercise, think, carry
- expression: happy, sad, thinking, determined, surprised, calm, proud
- props (0–2 per scene): book, plant, ball, dumbbell, bicycle, lantern,
  basket, bottle, umbrella, kite, cup, clock, mat, apple, lamp
- camera: static, zoom_in, zoom_out, pan_left, pan_right
- colours: `#RRGGBB` hex

Rules: 7 scenes unless I say otherwise; 2–3 characters with unique ids;
every scene character id must exist in `characters`; vary settings, poses
and expressions; the last scene shows the happy result of the lesson;
narration must sound natural read aloud by a narrator.

My story: kind = **moral**, topic = **(write your topic here, e.g.
"a boy who learns to share his lunch")**, scenes = **7**.
