"""Episode 1 v4 full assembly: pose-sequence animation for all 49 beats.

Approved technique (v4 sample): generated pose frames interpolated with
optical-flow morph (pose_anim.py), Heart voice, captions, ducked music,
branding. Opening split beat uses v2 smooth still-motion (motion.py).
"""
from __future__ import annotations
import json, os, subprocess, sys
from concurrent.futures import ProcessPoolExecutor

from . import longform as lf
from .pose_anim import render_pose_sequence
from .motion import render_animated_clip

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POSES = os.path.join(ROOT, "assets/ep01/poses")
ASSETS = os.path.join(ROOT, "assets/ep01")
OPENING = os.path.join(ASSETS, "media-generation-glossy-pixar-style-3d-animated-0-d03a8b66-54d0-46a8-8c5b-b282d872d97e.webp")

def P(name, idxs):
    return [os.path.join(POSES, f"{name}-pose-{i:02d}.webp") for i in idxs]

WALK = [os.path.join(POSES, f"walk-pose-{i:02d}.webp") for i in range(1, 9)]

# beat (1-based) -> pose frame list; None = opening still-motion
BEATS = {
    1: None,
    2: P("grey-phone", [1, 2, 3, 4]),
    3: P("dawn-stand", [1, 2, 3, 4]),
    4: WALK[0:4],
    5: P("grey-rush", [1, 2, 3, 4]),
    6: P("kitchen", [1, 2, 3, 4]),
    7: WALK[4:8],
    8: P("grey-phone", [4, 3, 2, 1]),
    9: P("stretch", [1, 2, 3, 4]),
    10: P("office-grey", [1, 2, 3, 4]),
    11: P("office-warm", [1, 2, 3, 4]),
    12: P("park-raman", [1, 2, 3, 4]),
    13: P("station-grey", [1, 2, 3, 4]),
    14: P("station-warm", [1, 2, 3, 4]),
    15: P("grey-lamp", [1, 2, 3, 4]),
    16: P("grey-phone", [2, 1, 4, 3]),
    17: P("rooftop", [1, 2, 3, 4]),
    18: P("phone-call", [1, 2, 3, 4]),
    19: P("stretch", [4, 3, 2, 1]),
    20: P("grey-shoes", [1, 2, 3, 4]),
    21: P("park-raman", [4, 3, 2, 1]),
    22: P("phone-call", [2, 1, 3, 4]),
    23: P("hospital", [1, 2, 1, 2]),
    24: P("hospital", [3, 4, 3, 4]),
    25: P("sunset-walk", [1, 2, 3, 4]),
    26: P("bench", [1, 2, 3, 4]),
    27: P("bench", [2, 3, 4, 3]),
    28: P("bench", [3, 4, 3, 4]),
    29: P("merge", [1, 2, 3, 4]),
    30: P("rain", [1, 2, 3, 4]),
    31: P("grey-phone", [3, 4, 2, 1]),
    32: P("market", [1, 2, 3, 4]),
    33: P("office-warm", [4, 3, 2, 1]),
    34: P("grey-lamp", [4, 3, 2, 1]),
    35: P("stretch", [2, 1, 4, 3]),
    36: WALK[0:4],
    37: P("grey-shoes", [4, 3, 2, 1]),
    38: P("reading", [1, 2, 3, 4]),
    39: P("tulsi", [1, 2, 3, 4]),
    40: P("jog", [1, 2, 3, 4, 5, 6]),
    41: P("bench", [4, 3, 2, 1]),
    42: P("dawn-stand", [4, 3, 2, 1]),
    43: P("grey-rush", [4, 3, 2, 1]),
    44: P("park-raman", [2, 3, 4, 4]),
    45: P("tulsi", [4, 3, 2, 1]),
    46: P("dawn-stand", [1, 2, 3, 4]),
    47: WALK[4:8],
    48: P("dawn-stand", [3, 4, 4, 4]),
    49: P("amma-wave", [1, 2, 3, 4, 5, 6]),
}

CHAPTERS = [(1, "Two Roads"), (4, "The Five Minutes"), (9, "One Year Later"),
            (13, "The Station Stairs"), (17, "When Life Gets Heavy"),
            (22, "The Hospital Wait"), (26, "Ten Years Later"),
            (30, "Small Habits Compound"), (41, "The Meeting"),
            (46, "Tomorrow Morning")]

def _clip(job):
    beat, seconds, out = job
    if os.path.exists(out):
        return out
    poses = BEATS[beat]
    if poses is None:
        render_animated_clip(OPENING, seconds, beat, out, fps=lf.FPS)
    else:
        render_pose_sequence(poses, seconds, out, fps=lf.FPS)
    return out

def _render_job(job):
    beat, seconds, path, title_png, end_png = job
    if os.path.exists(path):
        return path
    if beat == "title":
        render_animated_clip(title_png, seconds, 0, path, fps=lf.FPS)
    elif beat == "end":
        render_animated_clip(end_png, seconds, 1, path, fps=lf.FPS)
    else:
        _clip((beat, seconds, path))
    return path

def main():
    story = json.load(open(os.path.join(ROOT, "stories/ep01-five-minutes-v2.json")))
    scenes = story["scenes"]
    out = os.path.join(ROOT, "outputs/ep01-v4-final")
    work = os.path.join(out, "_work")
    os.makedirs(work, exist_ok=True)
    missing = [p for v in BEATS.values() if v for p in v if not os.path.exists(p)]
    if missing:
        print("MISSING POSES:", *sorted(set(missing)), sep="\n")
        return 2
    narration = lf.synth_narration(
        scenes, os.path.join(work, "audio"),
        os.path.expanduser("~/workspace/youtube/voices/kokoro-v1.0.onnx"),
        os.path.expanduser("~/workspace/youtube/voices/voices-v1.0.bin"),
        "af_heart", 0.80)
    durations = [d for _, d in narration]
    title_s, end_s = lf.TITLE_SECONDS, lf.END_SECONDS
    print(f"{len(scenes)} beats narration {sum(durations):.1f}s total ~{title_s+end_s+sum(d+lf.PAUSE for d in durations):.1f}s", flush=True)
    title_png = lf.make_card(os.path.join(work, "title.png"), story["title"],
                             ["An original animated story"], "THE OPTIMIST'S PAUSE")
    end_png = lf.make_card(os.path.join(work, "end.png"), "Stories that make you pause",
                           [story.get("moral", ""), "Follow The Optimist's Pause for a new story every week."],
                           "THE OPTIMIST'S PAUSE")
    jobs = []
    # title/end as animated still clips via pose renderer single frame pairs
    jobs.append(("title", title_s + lf.FADE, os.path.join(work, "clip-00.mp4")))
    for i, d in enumerate(durations, 1):
        jobs.append((i, d + lf.PAUSE + lf.FADE, os.path.join(work, f"clip-{i:02d}.mp4")))
    jobs.append(("end", end_s, os.path.join(work, f"clip-{len(scenes)+1:02d}.mp4")))

    jobs = [(b, sec, path, title_png, end_png) for b, sec, path in jobs]

    with ProcessPoolExecutor(max_workers=3) as pool:
        for done, _ in enumerate(pool.map(_render_job, jobs), 1):
            print(f"  clip {done}/{len(jobs)}", flush=True)
    clips = [j[2] for j in jobs]

    import numpy as np, soundfile as sf
    rate = sf.info(narration[0][0]).samplerate
    parts = [np.zeros(int(title_s * rate), dtype=np.float32)]
    for path, _ in narration:
        data, _ = sf.read(path, dtype="float32")
        if data.ndim > 1:
            data = data.mean(axis=1)
        parts += [data, np.zeros(int(lf.PAUSE * rate), dtype=np.float32)]
    parts.append(np.zeros(int(end_s * rate), dtype=np.float32))
    voice = np.concatenate(parts)
    voice_wav = os.path.join(work, "voice.wav"); sf.write(voice_wav, voice, rate)
    music_wav = lf.make_music_bed(os.path.join(work, "music.wav"), len(voice) / rate, rate)
    ass, srt = lf.build_ass(scenes, durations, title_s)
    ass_path = os.path.join(work, "captions.ass")
    open(ass_path, "w").write(ass)
    open(os.path.join(out, "captions.srt"), "w").write(srt)

    seg = [title_s] + [d + lf.PAUSE for d in durations] + [end_s]
    inputs, graph, label, offset = [], [], "0:v", 0.0
    for c in clips:
        inputs += ["-i", c]
    for k in range(1, len(clips)):
        offset += seg[k - 1]
        graph.append(f"[{label}][{k}:v]xfade=transition=fade:duration={lf.FADE}:offset={offset:.3f}[x{k}]")
        label = f"x{k}"
    graph.append(f"[{label}]ass={ass_path}[v]")
    nv = len(clips)
    video_out = os.path.join(out, "video.mp4")
    lf.run(["ffmpeg", "-y", "-v", "error"] + inputs + ["-i", voice_wav, "-i", music_wav,
            "-filter_complex", ";".join(graph) + ";" +
            f"[{nv+1}:a]volume=0.5[music];[music][{nv}:a]sidechaincompress=threshold=0.02:ratio=8:attack=20:release=400[ducked];"
            f"[{nv}:a][ducked]amix=inputs=2:duration=first:dropout_transition=0,loudnorm=I=-16:TP=-1.5:LRA=11[a]",
            "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(lf.FPS),
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
            "-movflags", "+faststart", video_out])
    lf.make_thumbnail(OPENING, os.path.join(out, "thumbnail.png"))
    # chapters
    starts, t = {}, title_s
    for i, d in enumerate(durations, 1):
        starts[i] = t; t += d + lf.PAUSE
    def ts(s):
        return f"{int(s//60):02d}:{int(s%60):02d}"
    chapters = "\n".join(f"{ts(starts[b])} {name}" for b, name in CHAPTERS)
    yt = story.get("youtube", {})
    meta = ["TITLE:", yt.get("title", story["title"]), "", "DESCRIPTION:",
            yt.get("description", ""), "", "CHAPTERS:", chapters, "",
            "TAGS:", ", ".join(yt.get("tags", [])), "",
            "AI DISCLOSURE: This video uses AI-generated imagery and an AI narration voice. Please enable YouTube's altered/AI content disclosure when uploading.", "",
            "Narration voice: Kokoro af_heart (Voice 1 Heart, permanent channel voice)."]
    open(os.path.join(out, "youtube_metadata.txt"), "w").write("\n".join(meta) + "\n")
    print("Done:", video_out)
    return 0

if __name__ == "__main__":
    sys.exit(main())
