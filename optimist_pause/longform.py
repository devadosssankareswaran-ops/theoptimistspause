"""Long-form assembly in the channel's approved 3D-look theme.

Pipeline v2 (see docs/channel-style.md): glossy Pixar-style 3D-look scene
stills + Kokoro offline narration (voice af_heart, "Voice 1 Heart", the
permanent channel voice chosen 2026-12-23) + Ken Burns movement + burned-in
captions + soft ducked music bed + teal/yellow branding cards, thumbnail,
SRT and YouTube metadata. No paid tools, no upload: produces files only.

Usage:
    python -m optimist_pause.longform stories/ep01-five-minutes.json \
        --frames stories/ep01-frames.json --assets assets/ep01 \
        --out outputs/ep01-final \
        --kokoro-model ~/workspace/youtube/voices/kokoro-v1.0.onnx \
        --kokoro-voices ~/workspace/youtube/voices/voices-v1.0.bin
"""
from __future__ import annotations

import argparse
import json
import math
import os
import subprocess
import sys
import textwrap

W, H, FPS = 1280, 720, 24
TEAL = (4, 61, 66)
TEAL_DARK = (3, 43, 47)
YELLOW = (255, 210, 63)
CREAM = (255, 246, 224)
TITLE_SECONDS = 3.0
END_SECONDS = 4.5
PAUSE = 0.45  # silence after each narration beat


def run(cmd):
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            "command failed: %s\n%s" % (" ".join(map(str, cmd[:8])),
                                        (proc.stderr or "")[-2000:]))
    return proc


def srt_time(sec):
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def ass_time(sec):
    cs = int(round(sec * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def caption_chunks(text, max_words=7):
    """Split narration into short caption cards on sentence/word bounds."""
    words = text.split()
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= max_words or (w.endswith((".", "?", "!")) and len(cur) >= 3):
            chunks.append(" ".join(cur))
            cur = []
    if cur:
        if chunks and len(cur) <= 2:
            chunks[-1] += " " + " ".join(cur)
        else:
            chunks.append(" ".join(cur))
    return chunks


# ---------------------------------------------------------------- narration
_KOKORO = None


def _synth_one(job):
    global _KOKORO
    i, text, path, model, voices, voice, speed = job
    if _KOKORO is None:
        from kokoro_onnx import Kokoro
        _KOKORO = Kokoro(os.path.expanduser(model), os.path.expanduser(voices))
    import soundfile as sf
    samples, rate = _KOKORO.create(text, voice=voice, speed=speed, lang="en-us")
    sf.write(path, samples, rate)
    return i


def synth_narration(scenes, audio_dir, model, voices, voice, speed,
                    workers=3):
    """Kokoro TTS per scene, cached, parallel. Returns [(wav, seconds)]."""
    import soundfile as sf
    os.makedirs(audio_dir, exist_ok=True)
    paths = [os.path.join(audio_dir, f"scene-{i:02d}.wav")
             for i in range(1, len(scenes) + 1)]
    jobs = [(i, s["narration"], p, model, voices, voice, speed)
            for i, (s, p) in enumerate(zip(scenes, paths), 1)
            if not os.path.exists(p)]
    if jobs:
        print(f"  synthesising {len(jobs)} narration beats "
              f"({len(scenes) - len(jobs)} cached)")
        if workers > 1 and len(jobs) > 1:
            from multiprocessing import Pool
            with Pool(min(workers, len(jobs))) as pool:
                for done, _ in enumerate(pool.imap_unordered(_synth_one, jobs), 1):
                    print(f"  narration {done}/{len(jobs)}", flush=True)
        else:
            for job in jobs:
                _synth_one(job)
    out = []
    for path in paths:
        info = sf.info(path)
        out.append((path, info.frames / info.samplerate))
    return out


# --------------------------------------------------------------------- music
def make_music_bed(path, seconds, rate=24000):
    """Soft generated piano-ish pad loop (Am-F-C-G), no external assets."""
    import numpy as np
    import soundfile as sf
    chords = [[220.0, 261.63, 329.63], [174.61, 220.0, 261.63],
              [196.0, 246.94, 293.66], [164.81, 220.0, 261.63]]
    bar = 4.0
    total = int(seconds * rate)
    audio = np.zeros(total, dtype=np.float64)
    for start in range(0, total, int(bar * rate)):
        chord = chords[(start // int(bar * rate)) % len(chords)]
        n = min(int(bar * rate), total - start)
        t = np.arange(n) / rate
        env = np.minimum(1.0, t / 0.8) * np.exp(-t / 3.2)
        seg = np.zeros(n)
        for f in chord:
            seg += np.sin(2 * math.pi * f * t)
            seg += 0.35 * np.sin(2 * math.pi * f * 2 * t)
            seg += 0.12 * np.sin(2 * math.pi * f * 3 * t)
        # gentle arpeggio sparkle
        for k, f in enumerate(chord):
            off = int(k * 0.5 * rate)
            if off < n:
                tt = np.arange(n - off) / rate
                seg[off:] += 0.5 * np.sin(2 * math.pi * f * 2 * tt) * np.exp(-tt / 0.9)
        audio[start:start + n] += seg * env
    audio *= 0.16 / max(1e-9, np.max(np.abs(audio)))
    # fade in/out
    fade = int(2.0 * rate)
    audio[:fade] *= np.linspace(0, 1, fade)
    audio[-fade:] *= np.linspace(1, 0, fade)
    sf.write(path, audio.astype(np.float32), rate)
    return path


# --------------------------------------------------------------------- cards
def _font(size, bold=True):
    from PIL import ImageFont
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    for base in ("/usr/share/fonts/truetype/dejavu/", ""):
        try:
            return ImageFont.truetype(base + name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _centered(draw, text, y, font, fill, stroke=0):
    box = draw.textbbox((0, 0), text, font=font, stroke_width=stroke)
    draw.text(((W - (box[2] - box[0])) / 2 - box[0], y), text, font=font,
              fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))


def make_card(path, headline, lines, footer):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (W, H), TEAL)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 18], fill=YELLOW)
    d.rectangle([0, H - 18, W, H], fill=YELLOW)
    y = 120
    for line in textwrap.wrap(headline, 34):
        _centered(d, line, y, _font(54), YELLOW, stroke=2)
        y += 68
    y += 26
    for line in lines:
        for wrapped in textwrap.wrap(line, 52):
            _centered(d, wrapped, y, _font(32, bold=False), CREAM)
            y += 44
        y += 10
    _centered(d, footer, H - 110, _font(30), CREAM)
    img.save(path)
    return path


def make_thumbnail(frame_path, out_path, headline="5 MINUTES?"):
    from PIL import Image, ImageDraw
    src = Image.open(frame_path).convert("RGB")
    band = 162
    # fit the frame below the headline band so faces are never covered
    scale = max(W / src.width, (H - band) / src.height)
    src = src.resize((int(src.width * scale) + 1, int(src.height * scale) + 1))
    x = (src.width - W) // 2
    src = src.crop((x, 0, x + W, H - band))
    img = Image.new("RGB", (W, H), TEAL_DARK)
    img.paste(src, (0, band))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 150], fill=TEAL_DARK)
    d.rectangle([0, 150, W, 162], fill=YELLOW)
    _centered(d, headline, 18, _font(104), YELLOW, stroke=4)
    img.save(out_path)
    return out_path


# --------------------------------------------------------------------- clips
def ken_burns_filter(index, seconds):
    """Varied slow zoom/pan per beat so reused frames still feel alive."""
    frames = max(2, int(round(seconds * FPS)))
    mode = index % 4
    if mode == 0:      # slow zoom in, centre
        z = f"min(1+0.10*on/{frames},1.10)"
        x, y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    elif mode == 1:    # slow zoom out
        z = f"max(1.10-0.10*on/{frames},1.0)"
        x, y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    elif mode == 2:    # zoom in, drift left->right
        z = f"min(1+0.08*on/{frames},1.08)"
        x, y = f"(iw-iw/zoom)*on/{frames}", "ih/2-(ih/zoom/2)"
    else:              # zoom in, drift right->left
        z = f"min(1+0.08*on/{frames},1.08)"
        x, y = f"(iw-iw/zoom)*(1-on/{frames})", "ih/2-(ih/zoom/2)"
    return (f"scale=1600:900:force_original_aspect_ratio=increase,"
            f"crop=1600:900,zoompan=z='{z}':x='{x}':y='{y}':"
            f"d={frames}:s={W}x{H}:fps={FPS},format=yuv420p")


FADE = 0.35  # crossfade seconds between beats (clips render FADE longer)


def render_clip(image, seconds, index, out_path):
    """Smooth animated clip (motion.py): subpixel camera, parallax,
    light sweep and particles. Replaces jittery zoompan Ken Burns."""
    from .motion import render_animated_clip
    render_animated_clip(image, seconds, index, out_path, fps=FPS)


def build_ass(scenes, durations, offset):
    """Burned-in captions: white bold, black outline, lower third."""
    head = (
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, "
        "BackColour, Bold, Outline, Shadow, Alignment, MarginL, MarginR, "
        "MarginV, Encoding\n"
        "Style: Caption,DejaVu Sans,40,&H00FFFFFF,&H00000000,&H64000000,"
        "-1,3,1,2,90,90,54,1\n\n[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, "
        "MarginV, Effect, Text\n")
    events, srt, t = [], [], offset
    n = 0
    for scene, dur in zip(scenes, durations):
        chunks = caption_chunks(scene["narration"])
        weights = [max(1, len(c.split())) for c in chunks]
        total_w = sum(weights)
        ct = t
        for chunk, wgt in zip(chunks, weights):
            cd = dur * wgt / total_w
            n += 1
            text = chunk.replace("\n", " ")
            events.append(f"Dialogue: 0,{ass_time(ct)},{ass_time(ct + cd)},"
                          f"Caption,,0,0,0,,{text}")
            srt.append(f"{n}\n{srt_time(ct)} --> {srt_time(ct + cd)}\n{text}\n")
            ct += cd
        t += dur + PAUSE
    return head + "\n".join(events) + "\n", "\n".join(srt)


def assemble(story_path, frames_path, assets, out, model, voices,
             voice="af_heart", speed=0.80, scene_limit=None,
             out_file=None, title_seconds=None, end_seconds=None):
    with open(story_path, encoding="utf-8") as fh:
        story = json.load(fh)
    with open(frames_path, encoding="utf-8") as fh:
        frame_map = json.load(fh)["frames"]
    scenes = story["scenes"][:scene_limit] if scene_limit else story["scenes"]
    title_s = TITLE_SECONDS if title_seconds is None else title_seconds
    end_s = END_SECONDS if end_seconds is None else end_seconds
    os.makedirs(out, exist_ok=True)
    work = os.path.join(out, "_work")
    os.makedirs(work, exist_ok=True)

    narration = synth_narration(scenes, os.path.join(work, "audio"),
                                model, voices, voice, speed)
    durations = [d for _, d in narration]
    total = (title_s + end_s
             + sum(d + PAUSE for d in durations))
    print(f"{len(scenes)} scenes, narration {sum(durations):.1f}s, "
          f"total ~{total:.1f}s")

    # title / end cards
    title_png = make_card(
        os.path.join(work, "title.png"), story["title"],
        ["An original animated story"], "THE OPTIMIST'S PAUSE")
    end_png = make_card(
        os.path.join(work, "end.png"), "Stories that make you pause",
        [story.get("moral", ""),
         "Follow The Optimist's Pause for a new story every week."],
        "THE OPTIMIST'S PAUSE")

    clip_jobs = [(title_png, title_s + FADE, 0,
                  os.path.join(work, "clip-00.mp4"))]
    for i, scene in enumerate(scenes, 1):
        image = os.path.join(assets, frame_map[str(i)])
        if not os.path.exists(image):
            raise FileNotFoundError(f"missing frame for scene {i}: {image}")
        clip_jobs.append((image, durations[i - 1] + PAUSE + FADE, i,
                          os.path.join(work, f"clip-{i:02d}.mp4")))
    clip_jobs.append((end_png, end_s, 1,
                      os.path.join(work, f"clip-{len(scenes) + 1:02d}.mp4")))
    clips = [job[3] for job in clip_jobs]
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=3) as pool:
        for done, _ in enumerate(
                pool.map(lambda j: render_clip(*j), clip_jobs), 1):
            print(f"  clip {done}/{len(clip_jobs)}", flush=True)

    # narration track: title silence + scene wavs padded with pause + end
    import numpy as np
    import soundfile as sf
    rate = sf.info(narration[0][0]).samplerate
    parts = [np.zeros(int(title_s * rate), dtype=np.float32)]
    for path, dur in narration:
        data, _ = sf.read(path, dtype="float32")
        if data.ndim > 1:
            data = data.mean(axis=1)
        parts.append(data)
        parts.append(np.zeros(int(PAUSE * rate), dtype=np.float32))
    parts.append(np.zeros(int(end_s * rate), dtype=np.float32))
    voice_track = np.concatenate(parts)
    voice_wav = os.path.join(work, "voice.wav")
    sf.write(voice_wav, voice_track, rate)
    music_wav = make_music_bed(os.path.join(work, "music.wav"),
                               len(voice_track) / rate, rate)

    ass, srt = build_ass(scenes, durations, title_s)
    ass_path = os.path.join(work, "captions.ass")
    with open(ass_path, "w", encoding="utf-8") as fh:
        fh.write(ass)
    with open(os.path.join(out, "captions.srt"), "w", encoding="utf-8") as fh:
        fh.write(srt)

    video_out = out_file or os.path.join(out, "video.mp4")
    # smooth crossfades: each clip was rendered FADE longer; xfade offsets
    # sit on the narration timeline so captions/audio stay in sync.
    seg_lengths = [title_s] + [d + PAUSE for d in durations] + [end_s]
    inputs, graph, label, offset = [], [], "0:v", 0.0
    for clip in clips:
        inputs += ["-i", clip]
    for k in range(1, len(clips)):
        offset += seg_lengths[k - 1]
        graph.append(f"[{label}][{k}:v]xfade=transition=fade:"
                     f"duration={FADE}:offset={offset:.3f}[x{k}]")
        label = f"x{k}"
    graph.append(f"[{label}]ass={ass_path}[v]")
    nv = len(clips)
    run(["ffmpeg", "-y", "-v", "error"] + inputs +
        ["-i", voice_wav, "-i", music_wav,
         "-filter_complex",
         ";".join(graph) + ";"
         f"[{nv + 1}:a]volume=0.5[music];"
         f"[music][{nv}:a]sidechaincompress=threshold=0.02:ratio=8:"
         "attack=20:release=400[ducked];"
         f"[{nv}:a][ducked]amix=inputs=2:duration=first:dropout_transition=0,"
         "loudnorm=I=-16:TP=-1.5:LRA=11[a]",
         "-map", "[v]", "-map", "[a]",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
         "-pix_fmt", "yuv420p", "-r", str(FPS),
         "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
         "-movflags", "+faststart", video_out])

    make_thumbnail(os.path.join(assets, frame_map["1"]),
                   os.path.join(out, "thumbnail.png"))

    yt = story.get("youtube", {})
    meta = [
        "TITLE:", yt.get("title", story["title"]), "",
        "DESCRIPTION:", yt.get("description", ""), "",
        "TAGS:", ", ".join(yt.get("tags", [])), "",
        "AI DISCLOSURE: This video uses AI-generated imagery and an "
        "AI narration voice. Please enable YouTube's altered/AI content "
        "disclosure when uploading.", "",
        f"Narration voice: Kokoro {voice} (Voice 1 Heart, permanent "
        "channel voice).",
    ]
    with open(os.path.join(out, "youtube_metadata.txt"), "w",
              encoding="utf-8") as fh:
        fh.write("\n".join(meta) + "\n")
    print("Done:", video_out)
    return video_out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("story")
    ap.add_argument("--frames", required=True, help="scene->image mapping JSON")
    ap.add_argument("--assets", required=True, help="directory of frame images")
    ap.add_argument("--out", required=True)
    ap.add_argument("--kokoro-model", required=True)
    ap.add_argument("--kokoro-voices", required=True)
    ap.add_argument("--voice", default="af_heart")
    ap.add_argument("--speed", type=float, default=0.80)
    ap.add_argument("--scene-limit", type=int, default=None,
                    help="render only the first N scenes (sample)")
    ap.add_argument("--out-file", default=None,
                    help="write video to this exact path (sample)")
    args = ap.parse_args(argv)
    assemble(args.story, args.frames, args.assets, args.out,
             args.kokoro_model, args.kokoro_voices, args.voice, args.speed,
             scene_limit=args.scene_limit, out_file=args.out_file,
             title_seconds=2.0 if args.scene_limit else None,
             end_seconds=2.0 if args.scene_limit else None)
    return 0


if __name__ == "__main__":
    sys.exit(main())
