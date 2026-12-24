"""Episode 2 assembly: 2-min main + 1-min Short, pose-sequence animation."""
from __future__ import annotations
import json, os, subprocess, sys, textwrap
from concurrent.futures import ProcessPoolExecutor
from . import longform as lf
from .pose_anim import render_pose_sequence
from .motion import render_animated_clip

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
POSES = os.path.join(ROOT, "assets/ep02/poses")
OPENING = os.path.join(ROOT, "assets/ep02/ep02-opening.webp")
TITLE_S, END_S, PAUSE = 2.0, 3.0, 0.30
lf.PAUSE = PAUSE

def P(name): return [os.path.join(POSES, f"{name}-pose-{i:02d}.webp") for i in (1, 2, 3)]
SETS = [None, "drawer", "mrsrao", "amma", "fiveboxes", "earning", "rain",
        "daughter", "labels", "walk", "learning", "growth", "rent",
        "essay", "payoff"]
SHORT = [
    (None, "Twelve years, Kavitha cooked for everyone. Her lemon rice never earned one rupee."),
    ("mrsrao", "Then a neighbour tasted it and asked, why don't you sell this?"),
    ("fiveboxes", "Next morning, five tiffin boxes stood in a row. Small, she whispered. But mine."),
    ("earning", "By evening, five hundred rupees rested in her palm, like a certificate."),
    ("daughter", "When she nearly quit, her daughter asked, Amma, why is your name not on the box?"),
    ("labels", "So she printed labels: Kavitha's Kitchen. Her work finally carried her name."),
    ("walk", "She takes ten minutes each morning: a walk, deep breaths, sunlight."),
    ("growth", "Five boxes became fifty, and another homemaker joined her with fair pay."),
    ("rent", "On rent day, Kavitha paid from her own earnings."),
    ("essay", "Her daughter's essay says: my mother runs a business from our home."),
    ("payoff", "A skill used only for love can also build a life. Start small. Start today."),
]
# smart-crop centre (fraction of 1280 width) per SHORT scene; None = pan
# across the split opening from tired Kavitha (left) to smiling Kavitha (right)
SHORT_CROP = [None, 0.38, 0.36, 0.44, 0.45, 0.38, 0.30, 0.55, 0.38, 0.48, 0.42]

def _job(job):
    poses, seconds, out = job
    if os.path.exists(out): return out
    if poses is None: render_animated_clip(OPENING, seconds, 1, out, fps=lf.FPS)
    elif isinstance(poses, str) and poses.endswith(".png"):
        render_animated_clip(poses, seconds, 0, out, fps=lf.FPS)
    else: render_pose_sequence(poses, seconds, out, fps=lf.FPS)
    return out

def synth(scenes, work, speed=0.84):
    return lf.synth_narration(scenes, work,
        os.path.expanduser("~/workspace/youtube/voices/kokoro-v1.0.onnx"),
        os.path.expanduser("~/workspace/youtube/voices/voices-v1.0.bin"),
        "af_heart", speed)

def voice_track(narration, lead, tail, path):
    import numpy as np, soundfile as sf
    rate = sf.info(narration[0][0]).samplerate
    parts = [np.zeros(int(lead * rate), dtype=np.float32)]
    for p, _ in narration:
        d, _ = sf.read(p, dtype="float32")
        if d.ndim > 1: d = d.mean(axis=1)
        parts += [d, np.zeros(int(PAUSE * rate), dtype=np.float32)]
    parts.append(np.zeros(int(tail * rate), dtype=np.float32))
    sf.write(path, np.concatenate(parts), rate)
    return rate

def main():
    story = json.load(open(os.path.join(ROOT, "stories/ep02-kavitha.json")))
    scenes = story["scenes"]
    out = os.path.join(ROOT, "outputs/ep02-final"); work = os.path.join(out, "_work")
    os.makedirs(work, exist_ok=True)
    missing = [p for s in SETS if s for p in P(s) if not os.path.exists(p)]
    if missing: print("MISSING", *missing, sep="\n"); return 2
    narration = synth(scenes, os.path.join(work, "audio"))
    durations = [d for _, d in narration]
    total = TITLE_S + END_S + sum(d + PAUSE for d in durations)
    print(f"main narration {sum(durations):.1f}s total ~{total:.1f}s", flush=True)
    title_png = lf.make_card(os.path.join(work, "title.png"), story["title"],
                             ["An original animated story"], "THE OPTIMIST'S PAUSE")
    end_png = lf.make_card(os.path.join(work, "end.png"), "Stories that make you pause",
                           [story["moral"], "Follow The Optimist's Pause for a new story every week."],
                           "THE OPTIMIST'S PAUSE")
    jobs = [(title_png, TITLE_S + lf.FADE, os.path.join(work, "clip-00.mp4"))]
    for i, (s, d) in enumerate(zip(SETS, durations), 1):
        jobs.append(((None if s is None else P(s)), d + PAUSE + lf.FADE,
                     os.path.join(work, f"clip-{i:02d}.mp4")))
    jobs.append((end_png, END_S, os.path.join(work, "clip-16.mp4")))
    with ProcessPoolExecutor(max_workers=3) as pool:
        for n, _ in enumerate(pool.map(_job, jobs), 1): print(f" clip {n}/{len(jobs)}", flush=True)
    clips = [j[2] for j in jobs]
    rate = voice_track(narration, TITLE_S, END_S, os.path.join(work, "voice.wav"))
    total_s = TITLE_S + sum(d + PAUSE for d in durations) + END_S
    lf.make_music_bed(os.path.join(work, "music.wav"), total_s, rate)
    ass, srt = lf.build_ass(scenes, durations, TITLE_S)
    ass_path = os.path.join(work, "captions.ass"); open(ass_path, "w").write(ass)
    open(os.path.join(out, "captions.srt"), "w").write(srt)
    seg = [TITLE_S] + [d + PAUSE for d in durations] + [END_S]
    inputs, graph, label, offset = [], [], "0:v", 0.0
    for c in clips: inputs += ["-i", c]
    for k in range(1, len(clips)):
        offset += seg[k - 1]
        graph.append(f"[{label}][{k}:v]xfade=transition=fade:duration={lf.FADE}:offset={offset:.3f}[x{k}]")
        label = f"x{k}"
    graph.append(f"[{label}]ass={ass_path}[v]")
    nv = len(clips)
    lf.run(["ffmpeg", "-y", "-v", "error"] + inputs +
           ["-i", os.path.join(work, "voice.wav"), "-i", os.path.join(work, "music.wav"),
            "-filter_complex", ";".join(graph) + ";" +
            f"[{nv+1}:a]volume=0.5[music];[music][{nv}:a]sidechaincompress=threshold=0.02:ratio=8:attack=20:release=400[ducked];"
            f"[{nv}:a][ducked]amix=inputs=2:duration=first:dropout_transition=0,loudnorm=I=-16:TP=-1.5:LRA=11[a]",
            "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(lf.FPS),
            "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart",
            os.path.join(out, "video.mp4")])
    lf.make_thumbnail(OPENING, os.path.join(out, "thumbnail.png"), headline="HER LEMON RICE?")
    meta = f"""TITLE:
{story['title']} | The Optimist's Pause

DESCRIPTION:
For twelve years, Kavitha's lemon rice fed her family and earned nothing. Then one neighbour asked a question that changed everything. An original animated story about a homemaker, a tiffin box, and the courage to put her name on her work.

Small habits, repeated daily, quietly decide who we become. Follow The Optimist's Pause for stories that make you pause.

TAGS:
homemaker business, women empowerment, lemon rice, tiffin business, small business story, animated moral story, the optimist's pause, women wellness

AI DISCLOSURE: This video uses AI-generated imagery and an AI narration voice. Please enable YouTube's altered/AI content disclosure when uploading.

Narration voice: Kokoro af_heart (Voice 1 Heart, permanent channel voice).
"""
    open(os.path.join(out, "youtube_metadata.txt"), "w").write(meta)
    build_short(out, work)
    print("Done", out); return 0

def build_short(out, work):
    """Vertical Short v2: crop-fill (characters large), compact bands.

    Layout 1080x1920 = hook 170 + video zone 1600 (smart crop of the
    1280x720 pose clips, no blurred fill) + CTA 150. Big captions overlay
    the lower video zone. Full-screen vertical end card.
    """
    scenes = [{"narration": t} for _, t in SHORT]
    narration = synth(scenes, os.path.join(work, "short2-audio"))
    durations = [d for _, d in narration]
    print(f"short narration {sum(durations):.1f}s", flush=True)
    jobs = []
    for i, ((s, _), d) in enumerate(zip(SHORT, durations), 1):
        jobs.append(((None if s is None else P(s)), d + PAUSE + lf.FADE,
                     os.path.join(work, f"short2-clip-{i:02d}.mp4")))
    with ProcessPoolExecutor(max_workers=3) as pool:
        list(pool.map(_job, jobs))
    clips = [j[2] for j in jobs]
    rate = voice_track(narration, 0, 2.0, os.path.join(work, "short2-voice.wav"))
    total_s = sum(d + PAUSE for d in durations) + 2.0
    lf.make_music_bed(os.path.join(work, "short2-music.wav"), total_s, rate)
    # big captions overlaying lower video zone, above the CTA band
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, "
            "BackColour, Bold, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            "Style: Caption,DejaVu Sans,64,&H00FFFFFF,&H00000000,&H64000000,-1,5,1,2,50,50,215,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")
    events, t = [], 0.0
    for sc, dur in zip(scenes, durations):
        chunks = lf.caption_chunks(sc["narration"])
        weights = [max(1, len(c.split())) for c in chunks]; tw = sum(weights); ct = t
        for chunk, wgt in zip(chunks, weights):
            cd = dur * wgt / tw
            events.append(f"Dialogue: 0,{lf.ass_time(ct)},{lf.ass_time(ct+cd)},Caption,,0,0,0,,{chunk}")
            ct += cd
        t += dur + PAUSE
    ass_path = os.path.join(work, "short2-captions.ass")
    open(ass_path, "w").write(head + "\n".join(events) + "\n")
    from PIL import Image, ImageDraw
    def band(path, lines, h, sizes, color):
        img = Image.new("RGB", (1080, h), lf.TEAL); d = ImageDraw.Draw(img)
        total_h = sum(s + 10 for s in sizes)
        y = (h - total_h) // 2
        for line, size in zip(lines, sizes):
            f = lf._font(size); box = d.textbbox((0, 0), line, font=f, stroke_width=2)
            d.text(((1080 - (box[2]-box[0]))/2 - box[0], y), line, font=f, fill=color,
                   stroke_width=2, stroke_fill=(0,0,0)); y += size + 10
        img.save(path); return path
    hook = band(os.path.join(work, "hook2.png"),
                ["HER LEMON RICE", "PAID THE RENT"], 170, [62, 62], lf.YELLOW)
    cta = band(os.path.join(work, "cta2.png"),
               ["THE OPTIMIST'S PAUSE", "Full story \u2014 link in comments"],
               150, [42, 38], lf.CREAM)
    # full-screen vertical end card
    end_png = os.path.join(work, "short2-end.png")
    img = Image.new("RGB", (1080, 1920), lf.TEAL); d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 1080, 22], fill=lf.YELLOW)
    d.rectangle([0, 1898, 1080, 1920], fill=lf.YELLOW)
    def centred(text, y, size, color, bold=True):
        f = lf._font(size, bold=bold)
        box = d.textbbox((0, 0), text, font=f, stroke_width=2)
        d.text(((1080 - (box[2]-box[0]))/2 - box[0], y), text, font=f,
               fill=color, stroke_width=2, stroke_fill=(0,0,0))
    centred("Watch the full story", 640, 76, lf.YELLOW)
    centred("What If Her Lemon Rice", 790, 54, lf.CREAM)
    centred("Paid the House Rent?", 860, 54, lf.CREAM)
    centred("Link in comments", 1010, 44, lf.CREAM, bold=False)
    centred("THE OPTIMIST'S PAUSE", 1680, 40, lf.CREAM)
    img.save(end_png)
    # per-scene smart crop: 486x720 of 1280x720 -> 1080x1600 zone
    seg = [d + PAUSE for d in durations]
    inputs, graph = [], []
    for c in clips: inputs += ["-i", c]
    for i, (centre, d) in enumerate(zip(SHORT_CROP, seg)):
        if centre is None:  # pan left half -> right half of split opening
            x = f"'677*min(t/{d:.3f},1)'"
        else:
            x = str(max(0, min(794, int(centre * 1280 - 243))))
        graph.append(f"[{i}:v]crop=486:720:{x}:0,scale=1080:1600,setsar=1,fps=24,settb=AVTB[s{i}]")
    label, offset = "s0", 0.0
    for k in range(1, len(clips)):
        offset += seg[k - 1]
        graph.append(f"[{label}][s{k}]xfade=transition=fade:duration={lf.FADE}:offset={offset:.3f}[x{k}]")
        label = f"x{k}"
    nv = len(clips)
    graph += [
        f"[{nv}:v]scale=1080:170[hook]",
        f"[{nv+1}:v]scale=1080:150[cta]",
        f"[hook][{label}][cta]vstack=inputs=3,fps=24,settb=AVTB[stacked]",
        f"[{nv+2}:v]scale=1080:1920,setsar=1,fps=24,settb=AVTB[endcard]",
        f"[stacked][endcard]xfade=transition=fade:duration={lf.FADE}:offset={sum(seg):.3f}[joined]",
        f"[joined]ass={ass_path}[v]"]
    lf.run(["ffmpeg", "-y", "-v", "error"] + inputs +
           ["-loop", "1", "-t", f"{total_s:.2f}", "-i", hook,
            "-loop", "1", "-t", f"{total_s:.2f}", "-i", cta,
            "-loop", "1", "-t", "2.5", "-r", "24", "-i", end_png,
            "-i", os.path.join(work, "short2-voice.wav"),
            "-i", os.path.join(work, "short2-music.wav"),
            "-filter_complex", ";".join(graph) + ";" +
            f"[{nv+4}:a]volume=0.5[music];[music][{nv+3}:a]sidechaincompress=threshold=0.02:ratio=8:attack=20:release=400[ducked];"
            f"[{nv+3}:a][ducked]amix=inputs=2:duration=first:dropout_transition=0,loudnorm=I=-15:TP=-1.5:LRA=11[a]",
            "-map", "[v]", "-map", "[a]", "-t", f"{total_s:.2f}",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-r", "24", "-c:a", "aac", "-b:a", "160k",
            "-ar", "48000", "-movflags", "+faststart",
            os.path.join(out, "short.mp4")])
    meta = """TITLE:
Her Lemon Rice Paid the Rent #Shorts

DESCRIPTION:
Twelve years of cooking, never one rupee earned \u2014 until one neighbour asked a question. Watch the full story on The Optimist's Pause (link in comments).

#Shorts #WomenEmpowerment #Homemaker #SmallBusiness #AnimatedStory #TheOptimistsPause

TAGS:
shorts, homemaker business, women empowerment, lemon rice, tiffin business, animated moral story, the optimist's pause

AI DISCLOSURE: This video uses AI-generated imagery and an AI narration voice. Enable YouTube's altered/AI content disclosure when uploading.
Audience: not made for kids. Language: English. Category: Education.
"""
    open(os.path.join(out, "short-metadata.txt"), "w").write(meta)

if __name__ == "__main__":
    sys.exit(main())
