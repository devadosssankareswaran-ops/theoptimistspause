# The Optimist's Pause — Video Pipeline

Make animated moral stories and fitness-habit stories for
[The Optimist's Pause](https://youtube.com/@theoptimistspause) with almost
no Muse tokens: **Muse or local Ollama writes one compact story JSON,
Python does everything else** — illustrated frames, narration, captions,
thumbnail, and the final MP4.

> **Current mode (from 2026-12-23):** no Ollama and no Windows PC yet.
> Muse sets the context, writes the compact story JSON, and runs this
> Python pipeline on its own computer to generate everything. The
> Windows + local Ollama setup below is the later phase, planned after
> roughly 2–3 weeks, reusing this same repository.

## How it works

```
topic ──► Ollama (local, free) ─┐
      └─► Muse (compact JSON) ─┼─► story.json ─► Python + Pillow + ffmpeg ─► video.mp4
      └─► you, by hand ─────────┘                                        thumbnail.png
                                                                          captions + metadata
```

## One-time setup (Windows)

1. **Install Python 3.11+** from <https://www.python.org/downloads/>.
   On the first installer screen, tick **"Add python.exe to PATH"**.
2. **Install ffmpeg** — open PowerShell and run:
   `winget install Gyan.FFmpeg`
   Then close and reopen the terminal. Check with `ffmpeg -version`.
3. **(Optional, for free local stories) Install Ollama** from
   <https://ollama.com/download>, then pull a model:
   `ollama pull llama3.1`
4. **Get this code and set it up:**
   ```
   git clone https://github.com/devadosssankareswaran-ops/theoptimistspause.git
   cd theoptimistspause
   setup.bat
   ```
   `setup.bat` creates a virtual environment and installs Pillow
   (plus optional offline text-to-speech).

## Your first video (sample)

```
run_sample.bat
```

This renders the bundled sample story. When it finishes, look in
`outputs\sample-moral\` for `video.mp4` and `thumbnail.png`.

## Make a new video with Ollama (free, no Muse tokens)

```
make_video.bat
```

It asks for a topic and kind (moral/fitness), generates the story with
your local Ollama, and renders the video. Or do it by hand:

```
.venv\Scripts\python -m optimist_pause new --topic "a boy who shares his lunch" --kind moral --out stories\lunch.json
.venv\Scripts\python -m optimist_pause render stories\lunch.json
```

## Make a video with Muse (few tokens)

1. Open `prompts\claude_story_prompt.md`, copy it into Muse, fill in the
   topic line.
2. Save Muse's JSON reply as `stories\my-story.json`.
3. Render it:
   ```
   .venv\Scripts\python -m optimist_pause validate stories\my-story.json
   .venv\Scripts\python -m optimist_pause render stories\my-story.json
   ```

## Useful options

| Command | What it does |
|---|---|
| `render story.json --preset shorts` | Vertical 1080×1920 for YouTube Shorts |
| `render story.json --preset 720p` | 1280×720 instead of 1920×1080 |
| `render story.json --fast` | Quick small silent test render |
| `render story.json --music music.mp3` | Quiet background music with fades |
| `render story.json --tts pyttsx3` | Offline Windows voice narration |
| `render story.json --tts edge --voice en-IN-PrabhatNeural` | Nicer online voice (needs internet) |
| `render story.json --tts silent` | No voice, timed scenes + captions |
| `new --provider manual --out stories\x.json` | Blank story template to edit by hand |
| `sample --kind fitness` | Render the fitness sample story |

**Your own voice:** record one file per scene named
`stories\assets\scene-01.wav`, `scene-02.wav`, … and the renderer uses
them automatically.

**Defaults:** copy `config.example.json` to `config.json` to set your
Ollama model, voice, music and preset once.

## Long-form videos (channel 3D-look theme)

The approved long-form format (see `docs/channel-style.md`): glossy
Pixar-style 3D-look scene stills, Kokoro offline narration in voice
`af_heart` ("Voice 1 Heart", the permanent channel voice), smooth
animated motion (subpixel camera, parallax, light sweep, particles,
crossfades — see `optimist_pause/motion.py`; no shaky zoompan),
burned-in captions, soft ducked music, teal/yellow branding.
Narration is third-person story telling; see
`docs/youtube-monetization-notes.md` for policy/retention checklist.
Sample render: add `--scene-limit 4 --out-file outputs/ep01-v2-sample.mp4`.

```
python -m optimist_pause.longform stories/ep01-five-minutes-v2.json \
    --frames stories/ep01-frames.json --assets assets/ep01 \
    --out outputs/ep01-final \
    --kokoro-model <path>/kokoro-v1.0.onnx \
    --kokoro-voices <path>/voices-v1.0.bin
```

The frames file maps each scene beat to a still in the assets folder
(consecutive beats may reuse a frame). Output: `video.mp4` (1280×720),
`thumbnail.png`, `captions.srt`, `youtube_metadata.txt` (with the AI
disclosure note). No paid tools; nothing is uploaded automatically.

## Upload checklist

1. Open `outputs\<story-slug>\youtube_metadata.txt`.
2. Upload `video.mp4` to YouTube Studio; paste title, description, tags.
3. Set `thumbnail.png` as the custom thumbnail.
4. (Optional) Upload `captions.srt` under Subtitles.
5. Post the pinned comment suggestion and pin it.
6. Mark the audience setting honestly (stories for all ages vs made for kids).

## Project layout

```
optimist_pause/   the Python package (schema, frames, tts, video, longform, ollama, cli)
assets/           generated scene stills per episode (assets/ep01, ...)
examples/         two complete sample stories
prompts/          copy-paste Muse prompt + Ollama system prompt
docs/             story-schema.md, workflow.md
tests/            unit tests (no network): python -m unittest discover -s tests
stories/          your story JSON files (created as you go)
outputs/          rendered videos (not committed to git)
```

## Troubleshooting

- **`ffmpeg was not found`** — install it (step 2 above), then open a
  **new** terminal so Windows picks up the PATH change.
- **`Could not reach Ollama`** — start the Ollama app; check `ollama list`
  shows your model; the default address is `http://localhost:11434`
  (override with `--host` or the `OLLAMA_HOST` environment variable).
- **No narration voice** — run `setup.bat` again (it installs pyttsx3), or
  render with `--tts silent`; captions still carry the story.
- **Story validation errors** — the messages name the exact field; see
  `docs/story-schema.md`.

## Licence

MIT — see `LICENSE`. Stories and videos you create are yours.
