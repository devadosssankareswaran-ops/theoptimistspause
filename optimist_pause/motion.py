"""Smooth animated motion for 3D-look scene stills (pipeline v3).

Replaces ffmpeg zoompan (integer-pixel steps -> visible shake/jumble) with
subpixel float-crop transforms rendered from a supersampled base and
downscaled with Lanczos, so camera movement is perfectly smooth.

Every frame is alive, never a static image:
  * eased slow camera push/pull + drift (monotonic, no jitter)
  * parallax: blurred background layer moves less than the feathered
    foreground layer, which also has a gentle breathing bob
  * animated warm light glow sweeping slowly across the scene
  * drifting dust/light particles with sway and twinkle
  * subtle brightness breathing and a soft living vignette
Clips are joined with crossfades in longform.assemble().
"""
from __future__ import annotations

import math
import random
import subprocess

W, H, FPS = 1280, 720, 24
SS = 1.5  # supersample factor for subpixel-smooth transforms
BW, BH = int(W * SS), int(H * SS)


def _ease(p: float) -> float:
    """Smoothstep easing: gentle start/stop, monotonic, no jitter."""
    p = min(1.0, max(0.0, p))
    return p * p * (3.0 - 2.0 * p)


def camera_state(index: int, p: float):
    """(scale, centre_x_frac, centre_y_frac) for eased camera at progress p.

    Deterministic and monotonic in p for every mode, which is what makes
    the movement shake-free (unit-tested).
    """
    e = _ease(p)
    mode = index % 4
    if mode == 0:      # slow push in, slight drift right
        return 1.04 + 0.05 * e, 0.485 + 0.03 * e, 0.50
    if mode == 1:      # slow pull back, slight drift left
        return 1.09 - 0.05 * e, 0.515 - 0.03 * e, 0.50
    if mode == 2:      # push in, drift up-left (morning rise feel)
        return 1.04 + 0.045 * e, 0.51 - 0.02 * e, 0.515 - 0.03 * e
    # pull back, drift down-right
    return 1.085 - 0.045 * e, 0.49 + 0.02 * e, 0.485 + 0.03 * e


def _cover(img, w, h):
    scale = max(w / img.width, h / img.height)
    img = img.resize((int(img.width * scale) + 1, int(img.height * scale) + 1))
    x = (img.width - w) // 2
    y = (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def _float_crop_resize(img, scale, cx, cy, out_w=W, out_h=H):
    """Crop a float-positioned window (subpixel) and downscale smoothly."""
    cw, ch = img.width / scale, img.height / scale
    x0 = min(max(cx * img.width - cw / 2, 0.0), img.width - cw)
    y0 = min(max(cy * img.height - ch / 2, 0.0), img.height - ch)
    return img.resize((out_w, out_h), box=(x0, y0, x0 + cw, y0 + ch),
                      resample=_lanczos())


def _lanczos():
    from PIL import Image
    return Image.LANCZOS


class SceneAnimator:
    """Precomputed layers for one scene image; render_frame(t, p) -> PIL."""

    def __init__(self, image_path, index):
        from PIL import Image, ImageDraw, ImageEnhance, ImageFilter
        self.index = index
        base = _cover(Image.open(image_path).convert("RGB"), BW, BH)
        # background: blurred, slightly darkened (parallax far layer)
        bg = base.filter(ImageFilter.GaussianBlur(16))
        self.bg = ImageEnhance.Brightness(bg).enhance(0.84)
        # foreground: sharp centre with feathered edges (parallax near layer)
        mask = Image.new("L", (BW, BH), 0)
        d = ImageDraw.Draw(mask)
        mx, my = int(BW * 0.045), int(BH * 0.04)
        d.rounded_rectangle([mx, my, BW - mx, BH - my], radius=140, fill=255)
        mask = mask.filter(ImageFilter.GaussianBlur(55))
        self.fg = base.convert("RGBA")
        self.fg.putalpha(mask)
        # warm radial glow sprite
        glow = Image.new("L", (720, 720), 0)
        gd = ImageDraw.Draw(glow)
        for r in range(360, 0, -12):
            gd.ellipse([360 - r, 360 - r, 360 + r, 360 + r],
                       fill=int(90 * (1 - r / 360) ** 2))
        glow = glow.filter(ImageFilter.GaussianBlur(40))
        self.glow = Image.merge("RGBA", (
            glow, glow.point(lambda v: int(v * 0.72)),
            glow.point(lambda v: int(v * 0.38)), glow))
        # vignette
        vig = Image.new("L", (W, H), 0)
        vd = ImageDraw.Draw(vig)
        vd.ellipse([-W * 0.25, -H * 0.35, W * 1.25, H * 1.35], fill=255)
        vig = vig.filter(ImageFilter.GaussianBlur(120))
        self.vignette = vig.point(lambda v: int((255 - v) * 0.42))
        # dust / light particles (deterministic per scene)
        rng = random.Random(1000 + index)
        self.particles = [
            (rng.uniform(0, W), rng.uniform(0, H), rng.uniform(1.2, 3.4),
             rng.uniform(6, 20), rng.uniform(0, 6.28), rng.uniform(0.5, 1.4))
            for _ in range(46)]

    def render_frame(self, t, p):
        from PIL import Image, ImageChops, ImageDraw, ImageEnhance
        scale, cx, cy = camera_state(self.index, p)
        # background moves ~40% as much as foreground (parallax)
        bg_scale = 1.03 + (scale - 1.04) * 0.4
        bg_cx = 0.5 + (cx - 0.5) * 0.4
        bg_cy = 0.5 + (cy - 0.5) * 0.4
        frame = _float_crop_resize(self.bg, bg_scale, bg_cx, bg_cy)
        # foreground: full camera move + gentle breathing bob
        bob = math.sin(t * 2 * math.pi / 4.6 + self.index) * 0.0045
        breathe = 1.0 + 0.006 * math.sin(t * 2 * math.pi / 5.2)
        fg = _float_crop_resize(self.fg, scale * breathe, cx, cy + bob)
        frame = frame.convert("RGBA")
        frame.alpha_composite(fg)
        # animated warm light sweep
        gx = int(W * (0.18 + 0.64 * _ease(p))) - 360
        gy = int(H * 0.30 + 40 * math.sin(t * 0.35 + self.index)) - 360
        glow = self.glow.copy()
        glow.putalpha(glow.split()[3].point(
            lambda v: int(v * (0.75 + 0.25 * math.sin(t * 0.8)))))
        frame.alpha_composite(glow, (gx, gy))
        # drifting dust particles
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)
        for (x0, y0, r, speed, phase, sway) in self.particles:
            x = (x0 + sway * 14 * math.sin(t * 0.5 + phase)) % W
            y = (y0 - speed * t) % H
            a = int(46 + 40 * (0.5 + 0.5 * math.sin(t * 1.3 + phase * 3)))
            od.ellipse([x - r, y - r, x + r, y + r], fill=(255, 226, 170, a))
        frame.alpha_composite(overlay)
        frame = frame.convert("RGB")
        # brightness breathing + living vignette
        frame = ImageEnhance.Brightness(frame).enhance(
            1.0 + 0.016 * math.sin(t * 2 * math.pi / 7.0 + self.index))
        black = Image.new("RGB", (W, H), (0, 0, 0))
        frame = Image.composite(black, frame, self.vignette)
        return frame


def render_animated_clip(image, seconds, index, out_path, fps=FPS):
    """Render one smoothly animated clip (no zoompan, no shake)."""
    animator = SceneAnimator(image, index)
    frames = max(2, int(round(seconds * fps)))
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
         "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
         "-pix_fmt", "yuv420p", out_path],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for n in range(frames):
            t = n / fps
            p = n / max(1, frames - 1)
            proc.stdin.write(animator.render_frame(t, p).tobytes())
    finally:
        proc.stdin.close()
    err = proc.stderr.read().decode()
    if proc.wait() != 0:
        raise RuntimeError(f"animated clip render failed: {err[-1500:]}")
    return out_path
