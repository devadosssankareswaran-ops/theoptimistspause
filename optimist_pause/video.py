"""Video assembly with ffmpeg: Ken Burns clips, captions, music, metadata."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import textwrap

FFMPEG_HINT = (
    "ffmpeg was not found. Install it, then open a NEW terminal and retry:\n"
    "  Windows:  winget install Gyan.FFmpeg      (or download from https://www.gyan.dev/ffmpeg/builds/)\n"
    "  macOS:    brew install ffmpeg\n"
    "  Ubuntu:   sudo apt install ffmpeg"
)


class RenderError(RuntimeError):
    pass


def require_ffmpeg():
    if not shutil.which("ffmpeg"):
        raise RenderError(FFMPEG_HINT)


def _run(cmd, cwd=None):
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if proc.returncode != 0:
        tail = "\n".join((proc.stderr or proc.stdout or "").splitlines()[-25:])
        raise RenderError(f"ffmpeg failed:\n  {' '.join(str(c) for c in cmd[:6])} ...\n{tail}")
    return proc


# ---------------------------------------------------------------- subtitles
def _srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _ass_time(seconds: float) -> str:
    cs = int(round(seconds * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _wrap_caption(text: str, width: int = 48) -> str:
    return "\n".join(textwrap.wrap(str(text).strip(), width=width))


def make_srt(segments) -> str:
    """segments: [(start, end, text), ...] -> SRT document."""
    blocks = []
    for i, (start, end, text) in enumerate(segments, 1):
        if not str(text).strip():
            continue
        blocks.append(f"{i}\n{_srt_time(start)} --> {_srt_time(end)}\n{_wrap_caption(text)}\n")
    return "\n".join(blocks)


def make_ass(segments, size=(1920, 1080)) -> str:
    w, h = size
    font_size = max(18, int(h * 0.037))
    wrap_width = 30 if h > w else 58  # vertical Shorts need narrower lines
    header = f"""[Script Info]
Title: The Optimist's Pause captions
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,{font_size},&H00FFFFFF,&H0000FFFF,&H00141428,&H96000000,-1,0,0,0,100,100,0,0,1,{max(2, font_size // 14)},1,2,{int(w * 0.06)},{int(w * 0.06)},{int(h * 0.045)},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]
    for start, end, text in segments:
        if not str(text).strip():
            continue
        clean = _wrap_caption(text, wrap_width).replace("\n", r"\N").replace("{", "(").replace("}", ")")
        lines.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Default,,0,0,0,,{clean}")
    return "\n".join(lines) + "\n"


def chapter_time(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


# ------------------------------------------------------------------- ffmpeg
def _camera_filter(camera, frames, size, fps):
    w, h = size
    # Upscale first so zoompan moves smoothly instead of jittering.
    base = f"scale={int(w * 1.5)}:{int(h * 1.5)}:force_original_aspect_ratio=increase," \
           f"crop={int(w * 1.5)}:{int(h * 1.5)}"
    centre_x = "iw/2-(iw/zoom/2)"
    centre_y = "ih/2-(ih/zoom/2)"
    if camera == "static":
        z, x, y = "1.02", centre_x, centre_y
    elif camera == "zoom_out":
        z = f"max(1.14-0.14*on/{max(frames - 1, 1)},1.0)"
        x, y = centre_x, centre_y
    elif camera == "pan_left":
        z, x, y = "1.12", f"(iw-iw/zoom)*(1-on/{max(frames - 1, 1)})", centre_y
    elif camera == "pan_right":
        z, x, y = "1.12", f"(iw-iw/zoom)*on/{max(frames - 1, 1)}", centre_y
    else:  # zoom_in (default)
        z = f"min(1.0+0.14*on/{max(frames - 1, 1)},1.14)"
        x, y = centre_x, centre_y
    return (f"{base},zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={w}x{h}:fps={fps},"
            f"format=yuv420p")


def render_clip(image_path, audio_path, duration, out_path, size, fps=30,
                camera="zoom_in", preset="medium"):
    frames = max(1, int(round(duration * fps)))
    cmd = ["ffmpeg", "-y", "-loop", "1", "-i", str(image_path)]
    if audio_path:
        cmd += ["-i", str(audio_path)]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
    cmd += [
        "-filter_complex",
        f"[0:v]{_camera_filter(camera, frames, size, fps)}[v];"
        f"[1:a]aresample=48000,apad,atrim=0:{duration:.3f},asetpts=N/SR/TB[a]",
        "-map", "[v]", "-map", "[a]",
        "-t", f"{duration:.3f}", "-r", str(fps),
        "-c:v", "libx264", "-preset", preset, "-crf", "20",
        "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
        str(out_path),
    ]
    _run(cmd)


def assemble(clip_paths, out_dir, total_duration, music_path=None,
             burn_captions=True, has_voice=False, preset="medium",
             music_volume=0.12):
    """Concat clips, burn captions.ass (if present), mix music, loudness-safe."""
    list_path = os.path.join(out_dir, "concat.txt")
    with open(list_path, "w", encoding="utf-8") as fh:
        for clip in clip_paths:
            rel = os.path.relpath(os.path.abspath(clip), os.path.abspath(out_dir))
            fh.write("file '{}'\n".format(rel.replace(os.sep, "/")))
    joined = os.path.join(out_dir, "_joined.mp4")
    _run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt",
          "-c", "copy", "_joined.mp4"], cwd=out_dir)

    final = os.path.join(out_dir, "video.mp4")
    cmd = ["ffmpeg", "-y", "-i", "_joined.mp4"]
    if music_path:
        cmd += ["-stream_loop", "-1", "-i", os.path.abspath(music_path)]

    filters = []
    if burn_captions and os.path.exists(os.path.join(out_dir, "captions.ass")):
        filters.append("[0:v]subtitles=captions.ass[v]")
        vmap = "[v]"
    else:
        vmap = "0:v"

    fade_out = max(0.0, total_duration - 2.0)
    if music_path:
        filters.append(
            f"[1:a]aresample=48000,volume={music_volume},"
            f"afade=t=in:st=0:d=1.5,afade=t=out:st={fade_out:.2f}:d=2,"
            f"atrim=0:{total_duration:.3f}[music]")
        filters.append("[0:a][music]amix=inputs=2:duration=first:normalize=0[mixed]")
        audio_src = "[mixed]"
    else:
        audio_src = "[0:a]"
    if has_voice or music_path:
        # Single-pass loudnorm keeps levels YouTube-safe without clipping.
        filters.append(f"{audio_src}loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[aout]")
        amap = "[aout]"
    else:
        amap = "0:a"

    if filters:
        cmd += ["-filter_complex", ";".join(filters)]
    cmd += ["-map", vmap, "-map", amap,
            "-c:v", "libx264", "-preset", preset, "-crf", "19",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart", "-t", f"{total_duration:.3f}", "video.mp4"]
    _run(cmd, cwd=out_dir)
    for tmp in (joined, list_path):
        try:
            os.remove(tmp)
        except OSError:
            pass
    return final


# ----------------------------------------------------------------- metadata
def write_metadata(story, segments, out_dir):
    """segments: [(label, start, caption)] for title + scenes + end card."""
    yt = story.get("youtube", {})
    # Long-form stories label a few scenes with "chapter"; emit only those
    # (plus the end card) instead of a chapter every scene. YouTube needs
    # the first chapter at 00:00, so the opening chapter takes that slot.
    labelled = [(label, start) for label, start, _ in segments
                if label != "Title" and not label.startswith("Scene ")]
    if len(labelled) >= 3:
        chapter_list = [(labelled[0][0], 0.0)] + labelled[1:]
    else:
        chapter_list = [(label, start) for label, start, _ in segments]
    chapters = "\n".join(f"{chapter_time(start)} {label}" for label, start in chapter_list)
    description = (yt.get("description", "").strip() + "\n\nChapters:\n" + chapters +
                   "\n\nOriginal animated stories from The Optimist's Pause — "
                   "small choices, kind hearts, healthy habits.\n"
                   "#TheOptimistsPause").strip()
    pinned = (f"What did you learn from \"{story.get('title')}\"? "
              "Share your thoughts in the comments — we read every one. "
              "New stories every week on The Optimist's Pause.")
    meta = {
        "title": yt.get("title", story.get("title", "")),
        "description": description,
        "tags": yt.get("tags", []),
        "pinned_comment": pinned,
        "chapters": [{"time": chapter_time(s), "label": label} for label, s in chapter_list],
        "kind": story.get("kind"),
        "language": story.get("language", "en"),
        "moral": story.get("moral", ""),
    }
    with open(os.path.join(out_dir, "youtube_metadata.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh, indent=2, ensure_ascii=False)
    with open(os.path.join(out_dir, "youtube_metadata.txt"), "w", encoding="utf-8") as fh:
        fh.write("TITLE\n" + meta["title"] + "\n\nDESCRIPTION\n" + description +
                 "\n\nTAGS (comma separated)\n" + ", ".join(meta["tags"]) +
                 "\n\nPINNED COMMENT\n" + pinned + "\n")
    return meta
