# Workflow: how tokens are saved

The old way — asking Muse to plan every frame, caption and command —
burns a lot of tokens per video. This pipeline splits the work three ways:

| Job | Who does it | Cost |
|---|---|---|
| Invent the story | Muse (one compact JSON) **or** local Ollama **or** you by hand | A few hundred tokens, or zero |
| Draw every frame | Python + Pillow, deterministic | Free, offline |
| Narration voice | pyttsx3 (offline Windows voices), edge-tts, your own recording, or silence | Free |
| Captions, music mix, MP4, thumbnail, metadata | Python + ffmpeg | Free, offline |

## Three ways to get a story

1. **Local Ollama (zero Muse tokens)** — on your Windows PC:
   `python -m optimist_pause new --topic "a girl who plants a tree" --kind moral`
   Ollama writes the JSON locally; the pipeline validates it and asks the
   model to repair it once if needed.
2. **Muse (few tokens)** — paste `prompts/claude_story_prompt.md` into
   Muse, save the JSON reply as `stories/my-story.json`, render locally.
   Muse never sees frames or video; it only writes ~1 page of JSON.
3. **By hand (zero tokens)** —
   `python -m optimist_pause new --provider manual --out stories/my-story.json`
   then edit the template in Notepad.

## Then render (always local, always free)

```
python -m optimist_pause validate stories/my-story.json
python -m optimist_pause render stories/my-story.json
```

Output lands in `outputs/<slug>/`: `video.mp4`, `thumbnail.png`,
`captions.srt` / `captions.ass`, `youtube_metadata.txt`, the story JSON,
and the individual frames. Upload `video.mp4` + `thumbnail.png`, paste the
title/description/tags from `youtube_metadata.txt`, and optionally upload
`captions.srt` as subtitles.

## Tips

- **Shorts:** add `--preset shorts` for vertical 1080×1920.
- **Quick preview:** add `--fast` for a small, silent 640×360 test render.
- **Your own voice:** record one file per scene as
  `stories/assets/scene-01.wav`, `scene-02.wav`, … next to the story JSON;
  the renderer picks them up automatically and times scenes to your voice.
- **Background music:** `--music music.mp3` mixes it quietly under the
  narration with fades. Use music you have the rights to (e.g. YouTube
  Audio Library downloads).
- Same JSON always renders the same pictures, so re-renders are safe and
  you can tweak one scene's narration without changing the rest.
