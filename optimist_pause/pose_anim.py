"""Pose-sequence animation (pipeline v5).

Full generated pose frames (same characters/style, progressive poses)
interpolated with bidirectional optical-flow warping, so characters
actually walk/gesture/change expression. Replaces v4 puppet limb
cutouts (rejected: detached-looking limbs). Every pose frame is
visually QC'd before use; see docs/channel-style.md.
"""
from __future__ import annotations

import math
import os
import subprocess

W, H, FPS = 1280, 720, 24


def _load(path):
    import cv2
    img = cv2.imread(path)
    if img is None:
        raise FileNotFoundError(path)
    return cv2.resize(img, (W, H), interpolation=cv2.INTER_LANCZOS4)


def _flow(a, b):
    """Dense flow a->b computed at half res, upscaled (fast, smooth)."""
    import cv2
    import numpy as np
    ga = cv2.cvtColor(cv2.resize(a, (W // 2, H // 2)), cv2.COLOR_BGR2GRAY)
    gb = cv2.cvtColor(cv2.resize(b, (W // 2, H // 2)), cv2.COLOR_BGR2GRAY)
    f = cv2.calcOpticalFlowFarneback(ga, gb, None, 0.5, 4, 25, 4, 7, 1.5, 0)
    f = cv2.resize(f, (W, H)) * 2.0
    # cap extreme vectors (background jumps) to avoid smearing artefacts
    mag = np.sqrt((f ** 2).sum(axis=2, keepdims=True))
    return f * np.minimum(1.0, 90.0 / np.maximum(mag, 1e-6))


def _warp(img, flow, t):
    import cv2
    import numpy as np
    xs, ys = np.meshgrid(np.arange(W, dtype=np.float32),
                         np.arange(H, dtype=np.float32))
    return cv2.remap(img, xs - flow[..., 0] * t, ys - flow[..., 1] * t,
                     cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def _ease(p):
    return p * p * (3 - 2 * p)


def render_pose_sequence(pose_paths, seconds, out_path, fps=FPS,
                         hold_frac=0.35):
    """Morph through pose frames over `seconds`, smooth stable camera.

    Each pose holds briefly, then optical-flow morphs to the next.
    Subtle slow push-in + light particles keep the frame alive.
    """
    import cv2
    import numpy as np
    poses = [_load(p) for p in pose_paths]
    flows = [(_flow(poses[i], poses[i + 1]), _flow(poses[i + 1], poses[i]))
             for i in range(len(poses) - 1)]
    frames = max(2, int(round(seconds * fps)))
    seg = frames / len(poses)  # frames per pose (last pose holds to end)
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
         "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
         "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
         "-pix_fmt", "yuv420p", out_path],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    rng = np.random.RandomState(7)
    parts = [(rng.uniform(0, W), rng.uniform(0, H), rng.uniform(1, 3),
              rng.uniform(5, 16), rng.uniform(0, 6.28)) for _ in range(36)]
    try:
        for n in range(frames):
            pos = n / seg
            i = min(int(pos), len(poses) - 2)
            local = pos - i
            if pos >= len(poses) - 1:
                frame = poses[-1].astype(np.float32)
            else:
                # hold, then morph in the remaining part of the segment
                m = 0.0 if local < hold_frac else _ease(
                    (local - hold_frac) / (1 - hold_frac))
                if m <= 0:
                    frame = poses[i].astype(np.float32)
                elif m >= 1:
                    frame = poses[i + 1].astype(np.float32)
                else:
                    fab, fba = flows[i]
                    wa = _warp(poses[i], fab, m).astype(np.float32)
                    wb = _warp(poses[i + 1], fba, 1 - m).astype(np.float32)
                    # sharpened blend weight: minimises double-image ghosting
                    w = m ** 3 / (m ** 3 + (1 - m) ** 3)
                    frame = wa * (1 - w) + wb * w
            # slow stable push-in (subpixel crop from float window)
            p = n / max(1, frames - 1)
            scale = 1.02 + 0.035 * _ease(p)
            cw, ch = W / scale, H / scale
            x0, y0 = (W - cw) / 2, (H - ch) / 2 - 4 * _ease(p)
            xs, ys = np.meshgrid(
                np.linspace(x0, x0 + cw, W, dtype=np.float32),
                np.linspace(y0, y0 + ch, H, dtype=np.float32))
            frame = cv2.remap(frame, xs, ys, cv2.INTER_LINEAR,
                              borderMode=cv2.BORDER_REPLICATE)
            # drifting light particles
            t = n / fps
            overlay = np.zeros_like(frame)
            for (x, y, r, sp, ph) in parts:
                px = int((x + 12 * math.sin(t * 0.5 + ph)) % W)
                py = int((y - sp * t) % H)
                cv2.circle(overlay, (px, py), int(r), (120, 180, 255), -1)
            frame = cv2.addWeighted(frame, 1.0, overlay, 0.10, 0)
            proc.stdin.write(np.clip(frame, 0, 255).astype(np.uint8).tobytes())
    finally:
        proc.stdin.close()
    err = proc.stderr.read().decode()
    if proc.wait() != 0:
        raise RuntimeError(f"pose sequence render failed: {err[-1500:]}")
    return out_path
