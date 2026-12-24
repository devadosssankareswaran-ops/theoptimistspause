"""2.5D puppet character animation for 3D-look scene stills (pipeline v4).

Sankareswaran requires characters to ACTUALLY move: walk, gesture,
expressions. True 3D/video generation is not available in the current
phase, so characters are segmented from the approved scene frames
(rembg human segmentation), split into articulated parts
(head / torso / arms / legs with manual joint coordinates), and animated
with smooth affine part rotations:

  * walk cycle: legs swing + lift in anti-phase, arms swing opposite,
    body bob + sway + lean, characters approach camera while the
    inpainted background scrolls (parallax)
  * gesture: arm raises and waves/points with an eased envelope
  * expression/head: nod, tilt and turn-shear on the head part
  * overlay mode for seated scenes: animated head/arm parts composited
    over the original frame (serving, nodding, talking gestures)

All motion is analytic sine/eased functions of time, so it is perfectly
smooth and shake-free (unit-tested). Honest limits: this is puppet
animation of a still, not true 3D — no lip-sync, no new poses beyond
part rotation, front-facing walk reads as stepping toward camera.
"""
from __future__ import annotations

import math
import os
import subprocess

W, H, FPS = 1280, 720, 24


def _ease(p):
    p = min(1.0, max(0.0, p))
    return p * p * (3.0 - 2.0 * p)


def envelope(t, t0, t1, t2, t3):
    """Smooth 0->1 (t0..t1), hold, 1->0 (t2..t3)."""
    if t < t0 or t > t3:
        return 0.0
    if t < t1:
        return _ease((t - t0) / max(1e-6, t1 - t0))
    if t > t2:
        return 1.0 - _ease((t - t2) / max(1e-6, t3 - t2))
    return 1.0


def walk_pose(t, phase=0.0, freq=1.55):
    """Walk-cycle joint angles (degrees) + body offsets at time t.

    Legs/arms swing in anti-phase; body bobs twice per cycle.
    Pure function of t -> smooth, periodic, shake-free.
    """
    ph = 2 * math.pi * freq * t + phase
    return {
        "leg_l": 13.5 * math.sin(ph),
        "leg_r": 13.5 * math.sin(ph + math.pi),
        "lift_l": 13.0 * max(0.0, math.cos(ph)),          # foot lift, px
        "lift_r": 13.0 * max(0.0, math.cos(ph + math.pi)),
        "arm_l": 10.0 * math.sin(ph + math.pi),          # opposite arm
        "arm_r": 10.0 * math.sin(ph),
        "bob": -4.5 * abs(math.sin(ph)),                 # up twice/cycle
        "sway": 3.5 * math.sin(ph),
        "lean": 1.6 * math.sin(ph),
        "head": 2.2 * math.sin(ph + 0.6),
    }


# ------------------------------------------------------------------ parts
class Part:
    """One articulated body part: RGBA image + joint (rotation pivot)."""

    def __init__(self, img, origin, joint):
        self.img = img                # PIL RGBA, cropped
        self.origin = origin          # (x, y) of img top-left, char coords
        self.joint = joint            # (x, y) pivot, char coords
        # canvas with joint at centre, so rotation is about the joint
        from PIL import Image
        jx, jy = joint[0] - origin[0], joint[1] - origin[1]
        self.pad = int(max(jx, jy, img.width - jx, img.height - jy)) + 4
        canvas = Image.new("RGBA", (2 * self.pad, 2 * self.pad), (0, 0, 0, 0))
        canvas.alpha_composite(img, (self.pad - int(jx), self.pad - int(jy)))
        self.canvas = canvas

    def paste(self, frame, angle=0.0, dx=0.0, dy=0.0, scale=1.0,
              joint_out=None):
        """Rotate part about its joint and composite onto frame.

        joint_out: where the joint lands in frame coords (defaults to the
        joint itself, i.e. character coords == frame coords)."""
        from PIL import Image
        img = self.canvas
        if scale != 1.0:
            n = max(2, int(round(img.width * scale)))
            img = img.resize((n, n), Image.BICUBIC)
        if angle:
            img = img.rotate(angle, resample=Image.BICUBIC, expand=False)
        jx, jy = joint_out if joint_out else self.joint
        frame.alpha_composite(
            img, (int(round(jx - img.width / 2 + dx)),
                  int(round(jy - img.height / 2 + dy))))


def _part_from(cutout, polygon, joint, feather=5):
    """Extract a feathered polygon region of a cutout as a Part.

    polygon/joint in source-image coordinates."""
    from PIL import Image, ImageDraw, ImageFilter
    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    box = (max(0, min(xs) - 8), max(0, min(ys) - 8),
           min(cutout.width, max(xs) + 8), min(cutout.height, max(ys) + 8))
    crop = cutout.crop(box).copy()
    mask = Image.new("L", crop.size, 0)
    ImageDraw.Draw(mask).polygon(
        [(x - box[0], y - box[1]) for x, y in polygon], fill=255)
    if feather:
        mask = mask.filter(ImageFilter.GaussianBlur(feather))
    import numpy as np
    a = np.array(crop)
    a[:, :, 3] = (a[:, :, 3].astype(np.float32)
                  * np.array(mask).astype(np.float32) / 255.0).astype("uint8")
    return Part(Image.fromarray(a, "RGBA"), (box[0], box[1]), joint)


def segment(image_path, cache_path):
    """Human segmentation (rembg u2net_human_seg), cached to cache_path."""
    from PIL import Image
    if os.path.exists(cache_path):
        return Image.open(cache_path).convert("RGBA")
    from rembg import new_session, remove
    img = Image.open(image_path).convert("RGB")
    out = remove(img, session=new_session("u2net_human_seg"))
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    out.save(cache_path)
    return out


def inpaint_background(image_path, cutout, cache_path):
    """Original frame with segmented characters removed (cv2 inpaint)."""
    from PIL import Image
    if os.path.exists(cache_path):
        return Image.open(cache_path).convert("RGB")
    import cv2
    import numpy as np
    img = cv2.imread(image_path)
    if img is None:  # webp etc: go through PIL
        pil = Image.open(image_path).convert("RGB")
        img = cv2.cvtColor(np.array(pil), cv2.COLOR_RGB2BGR)
    alpha = np.array(cutout)[:, :, 3]
    mask = (alpha > 40).astype("uint8") * 255
    mask = cv2.dilate(mask, np.ones((15, 15), "uint8"))
    filled = cv2.inpaint(img, mask, 12, cv2.INPAINT_TELEA)
    out = Image.fromarray(cv2.cvtColor(filled, cv2.COLOR_BGR2RGB))
    os.makedirs(os.path.dirname(cache_path), exist_ok=True)
    out.save(cache_path)
    return out


# ------------------------------------------------------------------- rigs
# Manual joint/polygon coordinates in source frame coords (2048x1152),
# measured from the approved Episode 1 frames.
WALK_RIGS = {
    "arjun": {
        "head": ([(745, 300), (935, 300), (925, 500), (760, 500)], (840, 485)),
        "torso": ([(735, 465), (950, 465), (945, 800), (745, 800)], (840, 640)),
        "arm_l": ([(695, 490), (765, 480), (760, 720), (750, 845),
                   (695, 845), (685, 640)], (735, 510)),
        "arm_r": ([(930, 480), (985, 495), (990, 700), (975, 845),
                   (928, 845), (928, 660)], (950, 510)),
        "leg_l": ([(745, 740), (850, 740), (845, 1152), (750, 1152)],
                  (795, 770)),
        "leg_r": ([(835, 740), (940, 740), (935, 1152), (840, 1152)],
                  (888, 770)),
        "ground": (840, 1140),
    },
    "raman": {
        "head": ([(1125, 345), (1350, 345), (1340, 535), (1140, 535)],
                 (1238, 515)),
        "torso": ([(1095, 500), (1380, 500), (1395, 985), (1080, 985)],
                  (1238, 720)),
        "arm_l": ([(1065, 520), (1145, 510), (1135, 760), (1125, 875),
                   (1065, 875), (1055, 680)], (1115, 540)),
        "arm_r": ([(1348, 510), (1410, 525), (1415, 760), (1400, 875),
                   (1352, 875), (1348, 680)], (1372, 540)),
        "leg_l": ([(1120, 900), (1245, 900), (1240, 1152), (1130, 1152)],
                  (1185, 925)),
        "leg_r": ([(1235, 900), (1360, 900), (1355, 1152), (1245, 1152)],
                  (1295, 925)),
        "ground": (1238, 1140),
    },
}

# Kitchen overlay rig: animated parts composited over the original frame.
KITCHEN_RIG = {
    # Amma serving arm (shoulder pivot), stir/gesture rotation
    "amma_arm": ([(600, 420), (790, 370), (860, 600), (910, 800),
                  (830, 830), (700, 680), (590, 580)], (695, 445)),
    "amma_head": ([(615, 160), (1020, 160), (1010, 490), (640, 490)],
                  (815, 470)),
    "arjun_head": ([(1175, 335), (1440, 335), (1430, 660), (1190, 660)],
                   (1305, 645)),
    "raman_head": ([(1620, 350), (1990, 350), (1980, 720), (1640, 720)],
                   (1805, 700)),
}


def build_rig(cutout, rig_spec):
    return {name: _part_from(cutout, poly, joint)
            for name, (poly, joint) in rig_spec.items()
            if name != "ground"}


# ----------------------------------------------------------------- render
def _float_crop(img, scale, cx, cy):
    cw, ch = img.width / scale, img.height / scale
    x0 = min(max(cx * img.width - cw / 2, 0.0), img.width - cw)
    y0 = min(max(cy * img.height - ch / 2, 0.0), img.height - ch)
    from PIL import Image
    return img.resize((W, H), box=(x0, y0, x0 + cw, y0 + ch),
                      resample=Image.LANCZOS)


def _particles(frame, t, seed=7, count=34):
    import random
    from PIL import Image, ImageDraw
    rng = random.Random(seed)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for _ in range(count):
        x0, y0 = rng.uniform(0, W), rng.uniform(0, H)
        r = rng.uniform(1.2, 3.2)
        sp = rng.uniform(8, 22)
        ph = rng.uniform(0, 6.28)
        x = (x0 + sp * t + 14 * math.sin(t * 0.7 + ph)) % W
        y = (y0 - sp * 0.45 * t) % H
        a = int(70 + 60 * math.sin(t * 1.7 + ph))
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 226, 160, a))
    frame.alpha_composite(layer)


def _shadow(frame, cx, cy, wdt, alpha=90):
    from PIL import Image, ImageDraw, ImageFilter
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(layer).ellipse(
        [cx - wdt / 2, cy - 12, cx + wdt / 2, cy + 12],
        fill=(30, 18, 8, alpha))
    frame.alpha_composite(layer.filter(ImageFilter.GaussianBlur(9)))


def render_walk_frame(bg, rigs, t, seconds, gesture=True):
    """Arjun + Raman walking toward camera, gesturing/nodding."""
    from PIL import Image
    p = t / max(0.01, seconds)
    # background: slow push + ground scroll (parallax vs characters)
    frame = _float_crop(bg, 1.03 + 0.07 * _ease(p), 0.5,
                        0.52 - 0.02 * _ease(p)).convert("RGBA")
    s0 = H / bg.height                       # source -> output scale
    approach = 0.90 + 0.15 * _ease(p)         # characters walk closer
    for name, phase, gest in (("arjun", 0.0, "wave"),
                              ("raman", 0.9, "point")):
        rig, spec = rigs[name], WALK_RIGS[name]
        pose = walk_pose(t, phase=phase)
        gx, gy = spec["ground"]
        # joint transform: source coords -> output, scaled about ground
        def tx(jx, jy):
            x = (gx + (jx - gx) * approach) * s0 + pose["sway"]
            y = (gy + (jy - gy) * approach) * s0 + pose["bob"]
            return x, y
        sc = s0 * approach
        _shadow(frame, tx(gx, gy)[0], min(H - 14, tx(gx, gy)[1] + 6),
                210 * approach)
        # gesture envelopes: Raman points/explains mid-clip, Arjun waves
        g_point = envelope(t, seconds * 0.30, seconds * 0.42,
                           seconds * 0.62, seconds * 0.74) \
            if gest == "point" else 0.0
        g_wave = envelope(t, seconds * 0.66, seconds * 0.76,
                          seconds * 0.92, seconds * 1.0) \
            if gest == "wave" else 0.0
        arm_r = pose["arm_r"] + 48 * g_point + 122 * g_wave \
            + 14 * g_wave * math.sin(2 * math.pi * 2.2 * t)
        head = pose["head"] + 3.2 * math.sin(2 * math.pi * 0.55 * t
                                             + phase) \
            + 4.0 * g_point * math.sin(2 * math.pi * 0.9 * t)
        order = [("leg_l", pose["leg_l"], -pose["lift_l"]),
                 ("leg_r", pose["leg_r"], -pose["lift_r"]),
                 ("arm_l", pose["arm_l"], 0.0),
                 ("torso", pose["lean"], 0.0),
                 ("head", head, 0.0),
                 ("arm_r", arm_r, 0.0)]
        for part_name, angle, dy in order:
            part = rig[part_name]
            part.paste(frame, angle=angle, dy=dy, scale=sc,
                       joint_out=tx(*part.joint))
    _particles(frame, t)
    return frame.convert("RGB")


def render_kitchen_frame(base, rig, t, seconds):
    """Seated scene: Amma serves/gestures, heads nod/tilt (overlay)."""
    from PIL import Image
    p = t / max(0.01, seconds)
    frame = _float_crop(base, 1.03 + 0.045 * _ease(p), 0.5, 0.5) \
        .convert("RGBA")
    s0 = H / base.height
    sc = s0 * (1.03 + 0.045 * _ease(p))
    # joint transform matching the float crop (centre anchored)
    def tx(jx, jy):
        return ((jx * s0 - W / 2) * (sc / s0) + W / 2,
                (jy * s0 - H / 2) * (sc / s0) + H / 2)
    stir = 8.0 * math.sin(2 * math.pi * 0.8 * t)
    amma_arm = rig["amma_arm"]
    amma_arm.paste(frame, angle=stir,
                   dx=10 * math.sin(2 * math.pi * 0.8 * t + 1.2),
                   dy=4 * math.cos(2 * math.pi * 0.8 * t),
                   scale=sc, joint_out=tx(*amma_arm.joint))
    for name, amp, freq, ph in (("amma_head", 2.6, 0.5, 0.0),
                                ("arjun_head", 3.4, 0.62, 1.4),
                                ("raman_head", 2.2, 0.45, 2.6)):
        part = rig[name]
        nod = amp * math.sin(2 * math.pi * freq * t + ph)
        part.paste(frame, angle=nod, dy=2.5 * abs(math.sin(
            2 * math.pi * freq * t + ph)), scale=sc,
            joint_out=tx(*part.joint))
    _particles(frame, t, seed=11, count=22)
    return frame.convert("RGB")


def render_clip(frame_fn, seconds, out_path, fps=FPS):
    """Pipe PIL frames to ffmpeg H.264 (silent; audio added in assembly)."""
    n = max(2, int(round(seconds * fps)))
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo",
         "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps),
         "-i", "-", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-crf", "18", "-preset", "medium", out_path],
        stdin=subprocess.PIPE)
    for i in range(n):
        t = i / fps
        proc.stdin.write(frame_fn(t, seconds).tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed for {out_path}")
    return out_path


def build_sample(out_file="outputs/ep01-v3-animated-sample.mp4",
                 work="outputs/ep01-v3-work",
                 story_path="stories/ep01-five-minutes-v2.json",
                 assets="assets/ep01",
                 model="~/workspace/youtube/voices/kokoro-v1.0.onnx",
                 voices="~/workspace/youtube/voices/voices-v1.0.bin"):
    """~45s character-animation sample: beats 1 (opening), 4 (walk),
    6 (kitchen) with Heart third-person narration, captions, music."""
    import json
    from concurrent.futures import ThreadPoolExecutor

    import numpy as np
    import soundfile as sf
    from PIL import Image

    from . import longform as lf
    from .motion import SceneAnimator

    story = json.load(open(story_path, encoding="utf-8"))
    beats = [story["scenes"][i] for i in (0, 3, 5)]  # beats 1, 4, 6
    os.makedirs(work, exist_ok=True)
    narration = lf.synth_narration(beats, os.path.join(work, "audio"),
                                   model, voices, "af_heart", 0.80)
    durations = [d for _, d in narration]
    title_s = end_s = 2.0
    fade = lf.FADE
    seg = [title_s] + [d + lf.PAUSE for d in durations] + [end_s]
    print("beats", [round(d, 1) for d in durations],
          "total ~%.1fs" % sum(seg))

    split = os.path.join(
        assets,
        "media-generation-glossy-pixar-style-3d-animated-0-"
        "d03a8b66-54d0-46a8-8c5b-b282d872d97e.webp")
    walk_img = os.path.join(assets, "scene-02-raman-walk.webp")
    kitchen_img = os.path.join(assets, "scene-04-amma-kitchen.webp")
    walk_cut = segment(walk_img, os.path.join(work, "walk-cutout.png"))
    walk_bg = inpaint_background(walk_img, walk_cut,
                                 os.path.join(work, "walk-bg.png"))
    rigs = {n: build_rig(walk_cut, WALK_RIGS[n]) for n in ("arjun", "raman")}
    kitchen_cut = segment(kitchen_img,
                          os.path.join(work, "kitchen-cutout.png"))
    kitchen_rig = build_rig(kitchen_cut, KITCHEN_RIG)
    kitchen_base = Image.open(kitchen_img).convert("RGB")
    animator = SceneAnimator(split, 0)
    title_png = lf.make_card(os.path.join(work, "title.png"),
                             story["title"], ["An original animated story"],
                             "THE OPTIMIST'S PAUSE")
    end_png = lf.make_card(os.path.join(work, "end.png"),
                           "Stories that make you pause",
                           [story.get("moral", "")],
                           "THE OPTIMIST'S PAUSE")

    def card_fn(path):
        img = Image.open(path).convert("RGB")
        return lambda t, s: img

    jobs = [
        (card_fn(title_png), seg[0] + fade, "clip-00.mp4"),
        (lambda t, s: animator.render_frame(t, t / s),
         seg[1] + fade, "clip-01.mp4"),
        (lambda t, s: render_walk_frame(walk_bg, rigs, t, s),
         seg[2] + fade, "clip-02.mp4"),
        (lambda t, s: render_kitchen_frame(kitchen_base, kitchen_rig, t, s),
         seg[3] + fade, "clip-03.mp4"),
        (card_fn(end_png), seg[4], "clip-04.mp4"),
    ]
    clips = [os.path.join(work, name) for _, _, name in jobs]
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda j: render_clip(j[0], j[1],
                                            os.path.join(work, j[2])), jobs))

    rate = sf.info(narration[0][0]).samplerate
    parts = [np.zeros(int(title_s * rate), dtype=np.float32)]
    for path, _ in narration:
        data, _ = sf.read(path, dtype="float32")
        parts.append(data.mean(axis=1) if data.ndim > 1 else data)
        parts.append(np.zeros(int(lf.PAUSE * rate), dtype=np.float32))
    parts.append(np.zeros(int(end_s * rate), dtype=np.float32))
    voice = np.concatenate(parts)
    voice_wav = os.path.join(work, "voice.wav")
    sf.write(voice_wav, voice, rate)
    music_wav = lf.make_music_bed(os.path.join(work, "music.wav"),
                                  len(voice) / rate, rate)
    ass, _srt = lf.build_ass(beats, durations, title_s)
    ass_path = os.path.join(work, "captions.ass")
    open(ass_path, "w", encoding="utf-8").write(ass)

    inputs, graph, label, offset = [], [], "0:v", 0.0
    for clip in clips:
        inputs += ["-i", clip]
    for k in range(1, len(clips)):
        offset += seg[k - 1]
        graph.append(f"[{label}][{k}:v]xfade=transition=fade:"
                     f"duration={fade}:offset={offset:.3f}[x{k}]")
        label = f"x{k}"
    graph.append(f"[{label}]ass={ass_path}[v]")
    nv = len(clips)
    lf.run(["ffmpeg", "-y", "-v", "error"] + inputs +
           ["-i", voice_wav, "-i", music_wav, "-filter_complex",
            ";".join(graph) + ";"
            f"[{nv + 1}:a]volume=0.5[music];"
            f"[music][{nv}:a]sidechaincompress=threshold=0.02:ratio=8:"
            "attack=20:release=400[ducked];"
            f"[{nv}:a][ducked]amix=inputs=2:duration=first:"
            "dropout_transition=0,loudnorm=I=-16:TP=-1.5:LRA=11[a]",
            "-map", "[v]", "-map", "[a]", "-c:v", "libx264",
            "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
            "-r", str(FPS), "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
            "-movflags", "+faststart", out_file])
    print("Done:", out_file)
    return out_file


if __name__ == "__main__":
    build_sample()
