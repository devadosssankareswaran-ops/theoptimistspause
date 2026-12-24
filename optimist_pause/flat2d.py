"""Anime cartoon 2D cut-out rig (v3) + vertical Short renderer (no AI stills).

Recurring character "Meera" (Indian woman ~38, braid, teal saree) plus
family variants, drawn programmatically with Pillow: head/torso/arms/legs
parts, expressions (sad/neutral/smile/tear/surprised), poses (serve, stand,
sit, walk cycle, hold plate, eat, pull chair...), flat kitchen/dining
backgrounds with parallax layers and a smooth camera push-in.

Reusable scene JSON -> 1080x1920 render with Kokoro narration, burned
captions and ducked music:

    python -m optimist_pause.flat2d stories/test-a1-meera.json outputs/test-a1

Scene JSON shape:
{
  "title": "...", "hook_text": ["LINE 1", "LINE 2"],
  "end_question": "...", "end_seconds": 2.6,
  "scenes": [{
     "id": "s1", "narration": "...", "background": "kitchen"|"dining",
     "camera": {"zoom_from": 1.0, "zoom_to": 1.06, "pan": 12},
     "actors": [{"char": "meera", "pose": "serve", "expression": "sad",
                 "x": 540, "ground": 1420, "height": 980, "facing": 1,
                 "layer": 1, "move": {"from_x": 300, "to_x": 620},
                 "chair": true, "prop": "plate"}],
     "table": true
  }]
}
Coordinates are in the 1080x1920 design space; x = character centre,
ground = y of the feet (or chair base when sitting).
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import textwrap

from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
FPS = 24
SS = 2  # supersample factor for character sprites (smooth edges)

FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_REG = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

# ---------------------------------------------------------------- characters
CHARACTERS = {
    "meera": dict(kind="woman", skin=(176, 116, 72), hair=(38, 26, 22),
                  saree=(13, 122, 120), saree_dark=(9, 92, 92),
                  blouse=(146, 44, 62), gold=(242, 193, 78),
                  braid=True, bindi=True, height=980),
    "daughter": dict(kind="girl", skin=(186, 128, 84), hair=(38, 26, 22),
                     dress=(238, 108, 92), dress_dark=(205, 80, 66),
                     ponytail=True, bindi=False, height=760),
    "husband": dict(kind="man", skin=(158, 102, 64), hair=(30, 24, 22),
                    shirt=(240, 178, 74), shirt_dark=(214, 150, 52),
                    pants=(52, 64, 96), height=1020),
    "son": dict(kind="boy", skin=(186, 128, 84), hair=(38, 26, 22),
                shirt=(84, 160, 110), shirt_dark=(62, 132, 88),
                pants=(70, 80, 120), height=700),
    "mil": dict(kind="woman", skin=(168, 110, 70), hair=(196, 196, 196),
                saree=(150, 84, 150), saree_dark=(120, 64, 122),
                blouse=(120, 64, 122), gold=(242, 193, 78),
                bun=True, bindi=True, height=920),
}
EXPRESSIONS = ("sad", "neutral", "smile", "tear", "surprised")
POSES = ("stand", "serve", "hold_plate", "eat", "sit", "sit_eat", "walk",
         "walk_plate", "pull", "point", "hands_together", "wave")


def _font(size, bold=True):
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, int(size))


def _lerp(a, b, t):
    return a + (b - a) * t


def _ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3 - 2 * t)


def _shade(c, amt):
    """Lighten (amt>0) or darken (amt<0) an RGB colour."""
    if amt >= 0:
        return tuple(min(255, int(v + (255 - v) * amt)) for v in c)
    return tuple(max(0, int(v * (1 + amt))) for v in c)


def _grad_fill(img, bbox, top, bottom, shape="polygon", points=None):
    """Fill a polygon/ellipse with a soft vertical gradient."""
    x0, y0, x1, y1 = [int(v) for v in bbox]
    w, h = max(2, x1 - x0), max(2, y1 - y0)
    grad = Image.new("RGBA", (w, h))
    gd = ImageDraw.Draw(grad)
    for yy in range(h):
        k = yy / max(1, h - 1)
        gd.line([(0, yy), (w, yy)], fill=tuple(
            int(top[i] + (bottom[i] - top[i]) * k) for i in range(3)) + (255,))
    mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mask)
    if shape == "ellipse":
        md.ellipse([0, 0, w - 1, h - 1], fill=255)
    else:
        md.polygon([(x - x0, y - y0) for x, y in points], fill=255)
    img.paste(grad, (x0, y0), mask)


def _poly_grad(img, points, top, bottom):
    xs = [q[0] for q in points]; ys = [q[1] for q in points]
    _grad_fill(img, (min(xs), min(ys), max(xs), max(ys)), top, bottom,
               "polygon", points)


def _ellipse_grad(img, bbox, top, bottom):
    _grad_fill(img, bbox, top, bottom, "ellipse")


def _soft_ellipse(img, bbox, colour, alpha=90, blur=18):
    """Translucent blurred ellipse (shadow / blush / glow)."""
    x0, y0, x1, y1 = [int(v) for v in bbox]
    pad = blur * 2
    ov = Image.new("RGBA", (max(2, x1 - x0 + pad * 2),
                            max(2, y1 - y0 + pad * 2)), (0, 0, 0, 0))
    ImageDraw.Draw(ov).ellipse([pad, pad, ov.width - pad, ov.height - pad],
                               fill=colour + (alpha,))
    img.alpha_composite(ov.filter(ImageFilter.GaussianBlur(blur)),
                        (x0 - pad, y0 - pad))


def _curve(d, pts, fill, width):
    """Smooth polyline through points (Catmull-Rom-ish sampling)."""
    if len(pts) < 3:
        d.line(pts, fill=fill, width=width, joint="curve")
        return
    ext = [pts[0]] + list(pts) + [pts[-1]]
    out = []
    for i in range(len(ext) - 3):
        p0, p1, p2, p3 = ext[i:i + 4]
        for j in range(10):
            u = j / 10
            out.append(tuple(
                0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * u +
                       (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * u * u +
                       (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * u ** 3)
                for k in (0, 1)))
    out.append(pts[-1])
    d.line(out, fill=fill, width=width, joint="curve")


def _limb(d, p0, p1, p2, w0, w1, c0, c1, hand_r, skin):
    """Two-segment limb with round joints; sleeve colour then skin."""
    d.line([p0, p1], fill=_shade(c0, -0.22), width=int(w0 * 1.14), joint="curve")
    d.line([p0, p1], fill=c0, width=int(w0), joint="curve")
    d.line([(p0[0], p0[1] - w0 * 0.20), (p1[0], p1[1] - w0 * 0.20)],
           fill=_shade(c0, 0.30), width=max(2, int(w0 * 0.30)), joint="curve")
    d.ellipse([p0[0] - w0 / 2, p0[1] - w0 / 2, p0[0] + w0 / 2, p0[1] + w0 / 2], fill=c0)
    d.ellipse([p1[0] - w0 / 2, p1[1] - w0 / 2, p1[0] + w0 / 2, p1[1] + w0 / 2], fill=c0)
    d.line([p1, p2], fill=_shade(c1, -0.20), width=int(w1 * 1.14), joint="curve")
    d.line([p1, p2], fill=c1, width=int(w1), joint="curve")
    d.line([(p1[0], p1[1] - w1 * 0.20), (p2[0], p2[1] - w1 * 0.20)],
           fill=_shade(c1, 0.28), width=max(2, int(w1 * 0.30)), joint="curve")
    d.ellipse([p1[0] - w1 / 2, p1[1] - w1 / 2, p1[0] + w1 / 2, p1[1] + w1 / 2], fill=c1)
    d.ellipse([p2[0] - hand_r, p2[1] - hand_r, p2[0] + hand_r, p2[1] + hand_r],
              fill=skin, outline=_shade(skin, -0.25), width=max(2, int(hand_r * 0.12)))
    d.ellipse([p2[0] - hand_r * 0.45, p2[1] - hand_r * 0.62,
               p2[0] + hand_r * 0.18, p2[1] - hand_r * 0.08],
              fill=_shade(skin, 0.22))


def _elbow(shoulder, hand, bend=0.55, out=1.0):
    mx, my = (shoulder[0] + hand[0]) / 2, (shoulder[1] + hand[1]) / 2
    dx, dy = hand[0] - shoulder[0], hand[1] - shoulder[1]
    dist = max(1.0, math.hypot(dx, dy))
    # perpendicular, biased downward/outward so elbows never invert
    px, py = -dy / dist, dx / dist
    if py < 0:
        px, py = -px, -py
    k = dist * 0.22 * bend
    return (mx + px * k * out, my + py * k + dist * 0.06)


def _face(d, cx, cy, r, expr, facing, t, spec, img=None):
    """Soft detailed face centred (cx,cy), head radius r."""
    skin_dark = _shade(spec["skin"], -0.30)
    look = facing * r * 0.10
    eye_y = cy + r * 0.04
    eye_dx = r * 0.35
    blink = (t % 3.7) > 3.58
    female = spec["kind"] in ("woman", "girl")
    # soft cheek shading + blush (under features)
    if img is not None:
        for sgn in (-1, 1):
            _soft_ellipse(img, [cx + look + sgn * r * 0.56 - r * 0.22,
                                cy + r * 0.24, cx + look + sgn * r * 0.56 + r * 0.22,
                                cy + r * 0.56], (238, 138, 108), alpha=105,
                          blur=max(4, int(r * 0.10)))
        _soft_ellipse(img, [cx - r * 0.62, cy - r * 0.72, cx + r * 0.30,
                            cy + r * 0.18], (255, 226, 190), alpha=70,
                      blur=max(5, int(r * 0.16)))
        d = ImageDraw.Draw(img)
    for s in (-1, 1):
        ex = cx + look + s * eye_dx
        ey = eye_y + (r * 0.07 if expr in ("sad", "tear") else 0)
        ew, eh = r * 0.205, r * (0.285 if expr=='surprised' else 0.255)  # v3 huge anime eyes
        if expr == "smile" and not blink:
            _curve(d, [(ex - ew, ey + eh * 0.25), (ex - ew * 0.4, ey - eh * 0.75),
                       (ex + ew * 0.45, ey - eh * 0.75), (ex + ew, ey + eh * 0.25)],
                   (46, 30, 22), max(3, int(r * 0.075)))
        elif blink:
            _curve(d, [(ex - ew * 0.85, ey), (ex, ey + eh * 0.28),
                       (ex + ew * 0.85, ey)], (46, 30, 22),
                   max(3, int(r * 0.06)))
        else:
            # almond white, iris, pupil, highlights
            d.ellipse([ex - ew, ey - eh, ex + ew, ey + eh], fill=(255, 252, 246))
            d.ellipse([ex - ew, ey - eh, ex + ew, ey + eh],
                      outline=_shade(spec["skin"], -0.38), width=max(2, int(r * 0.028)))
            ix = ex + facing * r * 0.035
            d.ellipse([ix - r * 0.125, ey - r * 0.175, ix + r * 0.125, ey + r * 0.175],
                      fill=(92, 54, 30))
            d.ellipse([ix - r * 0.070, ey - r * 0.115, ix + r * 0.070, ey + r * 0.115],
                      fill=(28, 18, 14))
            d.ellipse([ix - r * 0.052, ey - r * 0.105, ix + r * 0.012, ey - r * 0.035],
                      fill=(255, 255, 255))
            d.ellipse([ix + r * 0.028, ey + r * 0.035, ix + r * 0.068, ey + r * 0.075],
                      fill=(255, 240, 220))
            # upper lash line + lashes
            _curve(d, [(ex - ew * 1.02, ey - eh * 0.18), (ex - ew * 0.35, ey - eh * 1.02),
                       (ex + ew * 0.45, ey - eh * 1.0), (ex + ew * 1.05, ey - eh * 0.28)],
                   (38, 24, 18), max(3, int(r * (0.085 if female else 0.06))))
            if female:
                for k, fx in enumerate((-0.72, -0.25, 0.28, 0.78)):
                    lx = ex + fx * ew
                    ly = ey - eh * (0.92 - abs(fx) * 0.28)
                    d.line([(lx, ly), (lx + fx * r * 0.055, ly - r * 0.085)],
                           fill=(38, 24, 18), width=max(2, int(r * 0.038)))
            _curve(d, [(ex - ew * 0.72, ey + eh * 0.78), (ex, ey + eh * 1.02),
                       (ex + ew * 0.72, ey + eh * 0.72)],
                   _shade(spec["skin"], -0.34), max(2, int(r * 0.030)))
        # soft tapered brow
        bx = cx + look + s * eye_dx
        by = cy - r * 0.34
        if expr in ("sad", "tear"):
            pts = [(bx - s * r * 0.20, by + r * 0.13), (bx - s * r * 0.04, by + r * 0.02),
                   (bx + s * r * 0.20, by - r * 0.05)]
        elif expr == "surprised":
            pts = [(bx - s * r * 0.20, by - r * 0.12), (bx, by - r * 0.19),
                   (bx + s * r * 0.20, by - r * 0.12)]
        else:
            pts = [(bx - s * r * 0.20, by + r * 0.03), (bx, by - r * 0.055),
                   (bx + s * r * 0.20, by - r * 0.02)]
        _curve(d, pts, (58, 38, 28), max(3, int(r * 0.065)))
        _curve(d, [(x, y - r * 0.018) for x, y in pts], (96, 64, 46),
               max(2, int(r * 0.028)))
    # nose: soft bridge + nostril shadow
    _curve(d, [(cx + look + r * 0.015, cy + r * 0.16),
               (cx + look - r * 0.035, cy + r * 0.34),
               (cx + look + r * 0.055, cy + r * 0.40)], skin_dark,
           max(2, int(r * 0.038)))
    d.ellipse([cx + look - r * 0.075, cy + r * 0.365, cx + look - r * 0.025,
               cy + r * 0.405], fill=skin_dark)
    # lips
    mx, my = cx + look, cy + r * 0.60
    lip = (176, 82, 76) if female else (140, 76, 62)
    if expr == "smile":
        d.pieslice([mx - r * 0.30, my - r * 0.30, mx + r * 0.30, my + r * 0.26],
                   12, 168, fill=(122, 54, 48))
        d.pieslice([mx - r * 0.24, my - r * 0.22, mx + r * 0.24, my + r * 0.16],
                   20, 160, fill=(255, 250, 242))
        _curve(d, [(mx - r * 0.30, my - r * 0.03), (mx, my + r * 0.10),
                   (mx + r * 0.30, my - r * 0.03)], lip, max(3, int(r * 0.07)))
    elif expr in ("sad", "tear"):
        _curve(d, [(mx - r * 0.23, my + r * 0.14), (mx, my - r * 0.02),
                   (mx + r * 0.23, my + r * 0.14)], lip, max(3, int(r * 0.065)))
        d.ellipse([mx - r * 0.13, my + r * 0.10, mx + r * 0.13, my + r * 0.20],
                  fill=_shade(lip, 0.18))
    elif expr == "surprised":
        d.ellipse([mx - r * 0.115, my - r * 0.10, mx + r * 0.115, my + r * 0.22],
                  fill=(122, 54, 48))
        d.ellipse([mx - r * 0.07, my + r * 0.08, mx + r * 0.07, my + r * 0.19],
                  fill=(196, 104, 96))
    else:
        _curve(d, [(mx - r * 0.20, my), (mx - r * 0.06, my - r * 0.035),
                   (mx + r * 0.06, my - r * 0.035), (mx + r * 0.20, my)],
               lip, max(3, int(r * 0.065)))
        d.ellipse([mx - r * 0.14, my + r * 0.015, mx + r * 0.14, my + r * 0.095],
                  fill=_shade(lip, 0.22))
    if spec.get("bindi"):
        d.ellipse([cx + look - r * 0.06, cy - r * 0.50,
                   cx + look + r * 0.06, cy - r * 0.38], fill=(190, 36, 48))
        d.ellipse([cx + look - r * 0.025, cy - r * 0.475,
                   cx + look + r * 0.01, cy - r * 0.43], fill=(255, 170, 160))
    if expr == "tear":
        ph = (t % 2.4) / 2.4
        tx = cx + look - eye_dx
        ty = eye_y + r * 0.24 + ph * r * 0.80
        tr = r * (0.075 + 0.05 * ph)
        d.polygon([(tx, ty - tr * 1.7), (tx - tr, ty + tr * 0.5),
                   (tx + tr, ty + tr * 0.5)], fill=(150, 205, 238))
        d.ellipse([tx - tr, ty - tr * 0.6, tx + tr, ty + tr * 1.25],
                  fill=(150, 205, 238))
        d.ellipse([tx - tr * 0.42, ty - tr * 0.25, tx - tr * 0.05, ty + tr * 0.35],
                  fill=(235, 250, 255))



def _hand_targets(pose, facing, t, mouth):
    """Return (front_hand, back_hand) in unit-height coords, origin at feet,
    y up-negative. facing=+1 faces right."""
    f = facing
    sway = math.sin(t * 1.6) * 0.006
    if pose == "stand":
        return (f * 0.21, -0.44 + sway), (-f * 0.21, -0.44 - sway)
    if pose == "serve":
        bob = math.sin(t * 3.2) * 0.018
        return (f * 0.40, -0.60 + bob), (f * 0.15, -0.54)
    if pose == "hold_plate":
        return (f * 0.27, -0.52 + sway), (f * 0.03, -0.52 - sway)
    if pose == "eat":
        cyc = (t % 2.2) / 2.2
        k = _ease(cyc * 2) if cyc < 0.5 else _ease(2 - cyc * 2)
        plate = (f * 0.30, -0.54)
        hand = (_lerp(plate[0], mouth[0], k), _lerp(plate[1], mouth[1], k))
        return hand, (f * 0.165, -0.565)
    if pose == "sit":
        return (f * 0.20, -0.37 + sway), (-f * 0.04, -0.37 - sway)
    if pose == "sit_eat":
        cyc = (t % 2.4) / 2.4
        k = _ease(cyc * 2) if cyc < 0.5 else _ease(2 - cyc * 2)
        plate = (f * 0.34, -0.40)
        hand = (_lerp(plate[0], mouth[0], k), _lerp(plate[1], mouth[1], k))
        return hand, (f * 0.14, -0.40)
    if pose == "walk":
        s = math.sin(t * 5.2)
        return (f * (0.10 + 0.13 * s), -0.46), (-f * (0.10 + 0.13 * s), -0.46)
    if pose == "walk_plate":
        return (f * 0.28, -0.53 + sway), (f * 0.05, -0.53 - sway)
    if pose == "pull":
        tug = math.sin(t * 2.6) * 0.015
        return (f * (0.36 + tug), -0.50), (f * (0.33 + tug), -0.42)
    if pose == "point":
        return (f * 0.42, -0.66), (-f * 0.18, -0.46)
    if pose == "hands_together":
        return (f * 0.07, -0.56 + sway), (-f * 0.07, -0.56 - sway)
    if pose == "wave":
        w = math.sin(t * 6.0) * 0.05
        return (f * (0.30 + w), -0.92), (-f * 0.20, -0.45)
    return (f * 0.21, -0.44), (-f * 0.21, -0.44)


_SPRITE_CACHE = {}


def draw_character(char="meera", pose="stand", expression="neutral", t=0.0,
                   height=980, facing=1):
    """Render one character sprite (RGBA). Anchor: bottom-centre = feet.
    Cached with time quantized to 1/12s (pose updates at 12fps, camera and
    captions still move at full frame rate)."""
    key = (char, pose, expression, round(t * 12), int(height), facing)
    if key in _SPRITE_CACHE:
        return _SPRITE_CACHE[key]
    img = _draw_character(char, pose, expression, round(t * 12) / 12,
                          height, facing)
    if len(_SPRITE_CACHE) > 600:
        _SPRITE_CACHE.clear()
    _SPRITE_CACHE[key] = img
    return img


def _draw_character(char, pose, expression, t, height, facing):
    spec = CHARACTERS[char]
    h = float(height)
    sw, sh = int(h * 1.18), int(h * 1.14)
    img = Image.new("RGBA", (sw * SS, sh * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    ox, oy = sw / 2 * SS, sh * SS - 4 * SS  # feet origin

    def P(x, y):  # unit-height coords (y negative up) -> pixels
        return (ox + x * h * SS, oy + y * h * SS)

    def U(v):
        return v * h * SS

    sitting = pose in ("sit", "sit_eat")
    walking = pose in ("walk", "walk_plate")
    bob = abs(math.sin(t * 5.2)) * 0.026 if walking else math.sin(t * 1.6) * 0.006
    hip_y = -0.335 if sitting else -0.485 - bob
    lean = {"serve": 0.045, "pull": -0.05, "eat": 0.03, "point": 0.03}.get(pose, 0.0) * facing
    shoulder_y = hip_y - 0.265
    head_r = 0.142  # v3 anime chibi ~1:3.5
    head_c = (lean * 1.6, shoulder_y - 0.150)
    mouth = (head_c[0] + facing * 0.075, head_c[1] + head_r * 0.62)
    front_hand, back_hand = _hand_targets(pose, facing, t, mouth)
    front_hand = (front_hand[0] + lean, front_hand[1] - (bob if not sitting else 0))
    back_hand = (back_hand[0] + lean, back_hand[1] - (bob if not sitting else 0))
    sh_f = (lean + facing * 0.125, shoulder_y)
    sh_b = (lean - facing * 0.125, shoulder_y + 0.008)
    skin = spec["skin"]
    sleeve = spec.get("blouse") or spec.get("shirt_dark") or spec.get("dress_dark")
    kind = spec["kind"]

    # soft contact shadow (grounds the character, less flat)
    _soft_ellipse(img, [P(lean - 0.30, -0.045)[0], P(lean, -0.045)[1],
                        P(lean + 0.30, 0.012)[0], P(lean, 0.012)[1]],
                  (74, 44, 30), alpha=95, blur=max(6, int(U(0.022))))
    d = ImageDraw.Draw(img)
    # ---- back arm
    _limb(d, P(*sh_b), P(*_elbow(sh_b, back_hand)), P(*back_hand),
          U(0.062), U(0.046), sleeve, skin, U(0.034), skin)
    # ---- legs / lower body
    if kind in ("woman", "girl"):
        skirt = spec.get("saree") or spec.get("dress")
        skirt_dark = spec.get("saree_dark") or spec.get("dress_dark")
        if sitting:
            knee = (facing * 0.24, hip_y + 0.01)
            drape = [P(lean - 0.145, hip_y - 0.03), P(lean + facing * 0.09, hip_y - 0.05),
                     P(knee[0] + facing * 0.055, knee[1] + 0.015),
                     P(knee[0] + facing * 0.035, -0.14),
                     P(knee[0] - facing * 0.01, -0.055), P(lean - 0.155, -0.052),
                     P(lean - 0.185, -0.16), P(lean - 0.185, hip_y + 0.05)]
            _poly_grad(img, drape, _shade(skirt, 0.20), _shade(skirt, -0.20))
            d = ImageDraw.Draw(img)
            for i in range(4):  # soft drape folds
                fx = lean - 0.11 + i * 0.075
                _curve(d, [P(fx, hip_y + 0.02), P(fx + facing * 0.035, -0.16),
                           P(fx + facing * 0.02, -0.075)],
                       _shade(skirt, -0.24), max(2, int(U(0.009))))
                _curve(d, [P(fx + 0.018, hip_y + 0.02), P(fx + facing * 0.05, -0.16),
                           P(fx + facing * 0.035, -0.075)],
                       _shade(skirt, 0.26), max(2, int(U(0.007))))
            d.line([P(knee[0] - facing * 0.01, -0.07), P(lean - 0.165, -0.07)],
                   fill=spec.get("gold", skirt_dark), width=int(U(0.028)))
            for i in range(6):  # border pattern dots
                bx, by = P(lean - 0.145 + i * 0.055, -0.070)
                d.ellipse([bx - U(0.008), by - U(0.008), bx + U(0.008), by + U(0.008)],
                          fill=_shade(spec.get("gold", skirt_dark), -0.35))
            for s in (0.02, -0.10):
                fx = knee[0] + s * facing
                d.ellipse([P(fx - 0.045, -0.028), P(fx + 0.075, 0.0)], fill=skin)
        else:
            sway = math.sin(t * 5.2) * 0.02 if walking else math.sin(t * 1.6) * 0.006
            hem_l = (lean - 0.205 + sway, -0.055)
            hem_r = (lean + 0.205 + sway, -0.055)
            skirt_pts = [P(lean - 0.138, hip_y - 0.025), P(lean + 0.138, hip_y - 0.025),
                         P(lean + 0.168 + sway * 0.5, (hip_y - 0.055) / 2 - 0.02),
                         P(hem_r[0] - 0.018, -0.062), P(lean + sway, -0.048),
                         P(hem_l[0] + 0.018, -0.062),
                         P(lean - 0.168 + sway * 0.5, (hip_y - 0.055) / 2 - 0.02)]
            _poly_grad(img, skirt_pts, _shade(skirt, 0.22), _shade(skirt, -0.22))
            d = ImageDraw.Draw(img)
            # soft folds: dark curve + adjacent highlight
            for i in range(-3, 4):
                x0 = lean + i * 0.038
                _curve(d, [P(x0, hip_y + 0.015),
                           P(x0 + sway * 0.7 + i * 0.010, -0.27),
                           P(x0 + sway + i * 0.014, -0.082)],
                       _shade(skirt, -0.26), max(2, int(U(0.009))))
                _curve(d, [P(x0 + 0.016, hip_y + 0.015),
                           P(x0 + 0.016 + sway * 0.7 + i * 0.010, -0.27),
                           P(x0 + 0.016 + sway + i * 0.014, -0.082)],
                       _shade(skirt, 0.30), max(2, int(U(0.007))))
            # patterned gold border (band + diamonds + dots)
            border = spec.get("gold", skirt_dark)
            _poly_grad(img, [P(hem_l[0] + 0.012, -0.098), P(hem_r[0] - 0.012, -0.098),
                             P(hem_r[0] - 0.018, -0.058), P(hem_l[0] + 0.018, -0.058)],
                       _shade(border, 0.28), _shade(border, -0.18))
            d = ImageDraw.Draw(img)
            for i in range(9):
                bx, by = P(lean - 0.176 + sway + i * 0.044, -0.078)
                rr = U(0.010)
                d.polygon([(bx, by - rr), (bx + rr, by), (bx, by + rr), (bx - rr, by)],
                          fill=_shade(border, -0.42))
            d.line([P(hem_l[0] + 0.012, -0.098), P(hem_r[0] - 0.012, -0.098)],
                   fill=_shade(border, -0.30), width=max(2, int(U(0.006))))
            # feet (alternating steps when walking)
            if walking:
                s = math.sin(t * 5.2)
                feet = [(lean + facing * 0.16 * s, -0.028 * max(0.0, math.cos(t * 5.2))),
                        (lean - facing * 0.16 * s, -0.028 * max(0.0, -math.cos(t * 5.2)))]
            else:
                feet = [(lean - 0.085, 0.0), (lean + 0.085, 0.0)]
            for fx, fy in feet:
                d.ellipse([P(fx - 0.040, fy - 0.030), P(fx + 0.085, fy)], fill=skin)
    else:  # man / boy: pants legs
        pants = spec["pants"]
        if sitting:
            for s in (0.03, -0.09):
                hip = (lean + s * facing, hip_y)
                knee = (lean + facing * (0.25 + s), hip_y + 0.01)
                foot = (knee[0], -0.01)
                _limb(d, P(*hip), P(*knee), P(*foot), U(0.085), U(0.062),
                      pants, pants, U(0.001), pants)
                d.ellipse([P(foot[0] - 0.04, -0.032), P(foot[0] + 0.09, 0.0)],
                          fill=(70, 48, 36))
        else:
            s = math.sin(t * 5.2) if walking else 0.0
            for side, ph in ((1, s), (-1, -s)):
                hip = (lean + side * 0.075, hip_y)
                foot = (lean + side * 0.085 + facing * 0.115 * ph,
                        -0.03 * max(0.0, ph * facing) if walking else 0.0)
                knee = ((hip[0] + foot[0]) / 2 + facing * 0.03, (hip_y + foot[1]) / 2)
                _limb(d, P(*hip), P(*knee), P(*foot), U(0.088), U(0.064),
                      pants, pants, U(0.001), pants)
                d.ellipse([P(foot[0] - 0.04, foot[1] - 0.032),
                           P(foot[0] + 0.09, foot[1])], fill=(70, 48, 36))
    # ---- torso
    torso_top = shoulder_y - 0.015
    if kind == "woman":
        _poly_grad(img, [P(lean - 0.146, torso_top), P(lean + 0.146, torso_top),
                         P(lean + 0.150, (torso_top + hip_y) / 2),
                         P(lean + 0.118, hip_y + 0.012), P(lean - 0.118, hip_y + 0.012),
                         P(lean - 0.150, (torso_top + hip_y) / 2)],
                   _shade(spec["blouse"], 0.24), _shade(spec["blouse"], -0.20))
        d = ImageDraw.Draw(img)
        # saree drape diagonal with gold border
        drape = [P(lean - facing * 0.150, torso_top + 0.01),
                 P(lean + facing * 0.055, torso_top - 0.005),
                 P(lean + facing * 0.145, hip_y + 0.01),
                 P(lean - facing * 0.02, hip_y + 0.01)]
        _poly_grad(img, drape, _shade(spec["saree"], 0.26), _shade(spec["saree"], -0.18))
        d = ImageDraw.Draw(img)
        for k in (0.30, 0.55, 0.80):  # drape fold shading
            fx = _lerp(drape[0][0], drape[1][0], k)
            gx = _lerp(drape[3][0], drape[2][0], k)
            _curve(d, [(fx, drape[0][1] + U(0.02)),
                       ((fx + gx) / 2 + facing * U(0.018), (drape[0][1] + drape[2][1]) / 2),
                       (gx, drape[2][1] - U(0.015))],
                   _shade(spec["saree"], -0.24), max(2, int(U(0.008))))
        d.line([drape[1], drape[2]], fill=spec["gold"], width=int(U(0.022)))
        for i in range(7):  # gold border pattern along drape edge
            bx = _lerp(drape[1][0], drape[2][0], (i + 0.5) / 7)
            by = _lerp(drape[1][1], drape[2][1], (i + 0.5) / 7)
            rr = U(0.008)
            d.polygon([(bx, by - rr), (bx + rr, by), (bx, by + rr), (bx - rr, by)],
                      fill=_shade(spec["gold"], -0.42))
        d.line([P(lean - 0.145, hip_y - 0.005), P(lean + 0.145, hip_y - 0.005)],
               fill=spec["gold"], width=int(U(0.016)))
    elif kind == "girl":
        _poly_grad(img, [P(lean - 0.132, torso_top), P(lean + 0.132, torso_top),
                         P(lean + 0.142, hip_y + 0.01), P(lean - 0.142, hip_y + 0.01)],
                   _shade(spec["dress"], 0.26), _shade(spec["dress"], -0.18))
        d = ImageDraw.Draw(img)
        for i, dy in enumerate((0.055, 0.115, 0.175)):  # buttons
            bx, by = P(lean, torso_top + dy)
            d.ellipse([bx - U(0.011), by - U(0.011), bx + U(0.011), by + U(0.011)],
                      fill=(255, 238, 205), outline=_shade(spec["dress"], -0.35),
                      width=max(1, int(U(0.004))))
        d.line([P(lean - 0.14, hip_y - 0.01), P(lean + 0.14, hip_y - 0.01)],
               fill=(255, 224, 150), width=int(U(0.018)))
    else:
        _poly_grad(img, [P(lean - 0.150, torso_top), P(lean + 0.150, torso_top),
                         P(lean + 0.154, (torso_top + hip_y) / 2),
                         P(lean + 0.126, hip_y + 0.015), P(lean - 0.126, hip_y + 0.015),
                         P(lean - 0.154, (torso_top + hip_y) / 2)],
                   _shade(spec["shirt"], 0.24), _shade(spec["shirt"], -0.18))
        d = ImageDraw.Draw(img)
        # collar, placket, buttons, pocket
        d.polygon([P(lean - 0.052, torso_top), P(lean, torso_top + 0.055),
                   P(lean + 0.052, torso_top)], fill=_shade(spec["shirt"], -0.16))
        d.line([P(lean, torso_top + 0.05), P(lean, hip_y)],
               fill=spec["shirt_dark"], width=max(2, int(U(0.010))))
        for dy in (0.095, 0.155, 0.215):
            bx, by = P(lean, torso_top + dy)
            d.ellipse([bx - U(0.009), by - U(0.009), bx + U(0.009), by + U(0.009)],
                      fill=_shade(spec["shirt_dark"], -0.25))
        _pa = P(lean + facing * 0.045, torso_top + 0.085)
        _pb = P(lean + facing * 0.115, torso_top + 0.165)
        d.rounded_rectangle([(min(_pa[0], _pb[0]), min(_pa[1], _pb[1])),
                             (max(_pa[0], _pb[0]), max(_pa[1], _pb[1]))],
                            int(U(0.012)), outline=spec["shirt_dark"],
                            width=max(2, int(U(0.007))))
    for shp in (sh_f, sh_b):  # rounded shaded shoulder caps
        cxp, cyp = P(*shp)
        _ellipse_grad(img, [cxp - U(0.046), cyp - U(0.046),
                            cxp + U(0.046), cyp + U(0.046)],
                      _shade(sleeve, 0.30), _shade(sleeve, -0.20))
    d = ImageDraw.Draw(img)
    # neck
    _poly_grad(img, [P(head_c[0] - 0.032, shoulder_y - 0.078),
                     P(head_c[0] + 0.032, shoulder_y - 0.078),
                     P(head_c[0] + 0.038, shoulder_y + 0.012),
                     P(head_c[0] - 0.038, shoulder_y + 0.012)],
               _shade(skin, -0.18), _shade(skin, 0.10))
    d = ImageDraw.Draw(img)
    if kind == "woman":  # beaded gold necklace + pendant
        for i in range(13):
            ang = math.radians(25 + i * (130 / 12))
            bx = head_c[0] + math.cos(ang) * 0.056
            by = shoulder_y - 0.028 + math.sin(ang) * 0.058
            px, py = P(bx, by)
            rr = U(0.0085)
            d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=spec["gold"],
                      outline=_shade(spec["gold"], -0.35), width=max(1, int(U(0.003))))
        px, py = P(head_c[0], shoulder_y + 0.045)
        d.polygon([(px, py - U(0.016)), (px + U(0.014), py), (px, py + U(0.022)),
                   (px - U(0.014), py)], fill=spec["gold"],
                  outline=_shade(spec["gold"], -0.40))
    # ---- braid / ponytail behind head, over back shoulder
    hair = spec["hair"]
    if spec.get("braid") or spec.get("ponytail"):
        sway = math.sin(t * (5.2 if walking else 1.6)) * 0.012
        bx = head_c[0] - facing * head_r * 0.82
        by = head_c[1] + head_r * 0.25
        n = 9
        for i in range(n):
            k = i / max(1, n - 1)
            cx = bx - facing * 0.018 * math.sin(k * math.pi) + sway * k
            cy = by + k * (0.30 if spec.get("braid") else 0.24)
            r = 0.036 * (1 - 0.38 * k)
            off = (0.012 if i % 2 == 0 else -0.012) * facing
            _ellipse_grad(img, [P(cx + off - r, cy - r * 0.92)[0],
                                P(cx + off - r, cy - r * 0.92)[1],
                                P(cx + off + r, cy + r * 0.92)[0],
                                P(cx + off + r, cy + r * 0.92)[1]],
                          _shade(hair, 0.30), _shade(hair, -0.12))
            d = ImageDraw.Draw(img)
            # strand lines across each braid segment
            for j, fk in enumerate((-0.45, 0.0, 0.45)):
                _curve(d, [P(cx + off - r * 0.72, cy + fk * r),
                           P(cx + off, cy + fk * r + r * 0.34),
                           P(cx + off + r * 0.72, cy + fk * r)],
                       _shade(hair, 0.42) if j == 1 else _shade(hair, 0.18),
                       max(2, int(U(0.006))))
        tie_y = by + (0.30 if spec.get("braid") else 0.24)
        d.rounded_rectangle([P(bx + sway - 0.020, tie_y + 0.008),
                             P(bx + sway + 0.020, tie_y + 0.038)],
                            int(U(0.010)), fill=(200, 60, 60))
        for i in range(5):  # loose tail strands
            _curve(d, [P(bx + sway + (i - 2) * 0.008, tie_y + 0.035),
                       P(bx + sway + (i - 2) * 0.013, tie_y + 0.075)],
                   _shade(hair, 0.30), max(2, int(U(0.005))))
    if spec.get("bun"):
        bx, by = head_c[0] - facing * head_r * 0.55, head_c[1] - head_r * 0.78
        _ellipse_grad(img, [P(bx - 0.048, by - 0.048)[0], P(bx - 0.048, by - 0.048)[1],
                            P(bx + 0.048, by + 0.048)[0], P(bx + 0.048, by + 0.048)[1]],
                      _shade(hair, 0.28), hair)
        d = ImageDraw.Draw(img)
    # ---- head
    hx, hy = P(*head_c)
    r = U(head_r)
    _ellipse_grad(img, [hx - r, hy - r * 1.08, hx + r, hy + r * 1.08],
                  _shade(skin, 0.30), _shade(skin, -0.05))
    d = ImageDraw.Draw(img)
    # gentle warm rim light on the lit side of the face
    d.arc([hx - r * 0.98, hy - r * 1.06, hx + r * 0.98, hy + r * 1.06],
          -62 if facing > 0 else 148, 52 if facing > 0 else 262,
          fill=(255, 214, 150), width=max(3, int(r * 0.055)))
    # hair cap with gradient + strand detail
    _ellipse_grad(img, [hx - r * 1.05, hy - r * 1.24, hx + r * 1.05, hy + r * 0.34],
                  _shade(hair, 0.30), _shade(hair, -0.08))
    d = ImageDraw.Draw(img)
    # re-cover lower face (gradient ellipse overlaps forehead only via arc mask below)
    _ellipse_grad(img, [hx - r * 0.99, hy - r * 0.62, hx + r * 0.99, hy + r * 1.08],
                  _shade(skin, 0.30), _shade(skin, -0.05))
    d = ImageDraw.Draw(img)
    d.pieslice([hx - r * 1.05, hy - r * 1.24, hx + r * 1.05, hy + r * 0.10],
               178, 362, fill=hair)
    d.pieslice([hx - r * 1.05, hy - r * 1.12, hx + r * 0.28, hy + r * 0.30],
               148, 278, fill=hair)
    if kind in ("man", "boy"):
        d.pieslice([hx - r * 1.03, hy - r * 1.22, hx + r * 1.03, hy + r * 0.32],
                   183, 357, fill=hair)
    for i in range(7):  # hair strand highlights sweeping from parting
        fx = -0.78 + i * 0.26
        _curve(d, [(hx + fx * r * 0.35, hy - r * 1.13),
                   (hx + fx * r * 0.82, hy - r * 0.94),
                   (hx + fx * r * 0.98, hy - r * 0.58)],
               _shade(hair, 0.38) if i in (2, 4) else _shade(hair, 0.20),
               max(2, int(r * 0.028)))
    d.arc([hx - r * 1.02, hy - r * 1.20, hx + r * 1.02, hy + r * 0.36],
          196, 318, fill=(255, 220, 165), width=max(2, int(r * 0.045)))  # rim
    # ear + dangling earring
    ex = hx - facing * r * 0.92
    _ellipse_grad(img, [ex - r * 0.17, hy - r * 0.06, ex + r * 0.17, hy + r * 0.30],
                  _shade(skin, 0.16), _shade(skin, -0.16))
    d = ImageDraw.Draw(img)
    d.arc([ex - r * 0.09, hy + r * 0.02, ex + r * 0.09, hy + r * 0.24],
          300, 140, fill=_shade(skin, -0.32), width=max(2, int(r * 0.035)))
    if kind in ("woman", "girl"):
        gold = spec.get("gold", (242, 193, 78))
        d.ellipse([ex - r * 0.065, hy + r * 0.27, ex + r * 0.065, hy + r * 0.40],
                  fill=gold, outline=_shade(gold, -0.38), width=max(1, int(r * 0.025)))
        if kind == "woman":  # jhumka drop
            d.line([(ex, hy + r * 0.40), (ex, hy + r * 0.50)], fill=gold,
                   width=max(2, int(r * 0.035)))
            d.polygon([(ex - r * 0.11, hy + r * 0.64), (ex + r * 0.11, hy + r * 0.64),
                       (ex + r * 0.055, hy + r * 0.48), (ex - r * 0.055, hy + r * 0.48)],
                      fill=gold, outline=_shade(gold, -0.38))
            for dx in (-0.08, 0.0, 0.08):
                d.ellipse([ex + dx * r - r * 0.032, hy + r * 0.64,
                           ex + dx * r + r * 0.032, hy + r * 0.705], fill=gold)
    _face(d, hx, hy, r, expression, facing, t, spec, img=img)
    d = ImageDraw.Draw(img)
    # ---- front arm (over torso)
    _limb(d, P(*sh_f), P(*_elbow(sh_f, front_hand)), P(*front_hand),
          U(0.062), U(0.046), sleeve, skin, U(0.034), skin)
    if kind == "woman":  # stacked gold bangles (skip hand at mouth)
        for hand in ((back_hand,) if pose in ("eat", "sit_eat")
                     else (front_hand, back_hand)):
            bx, by = P(*hand)
            for i, (rr, col) in enumerate(((0.027, spec["gold"]),
                                           (0.023, (196, 62, 72)),
                                           (0.019, spec["gold"]))):
                d.ellipse([bx - U(rr), by - U(rr) - i * U(0.004),
                           bx + U(rr), by + U(rr) - i * U(0.004)],
                          outline=col, width=max(2, int(U(0.008))))
    # ---- hand props
    if pose in ("hold_plate", "walk_plate", "eat"):
        px = (front_hand[0] + back_hand[0]) / 2 if pose != "eat" else facing * 0.165
        py = -0.545 if pose != "eat" else -0.56
        _plate(d, P(px + lean, py), U(0.115), steam=(pose != "eat"), t=t)
    if pose == "serve":
        bx, by = P(back_hand[0], back_hand[1] - 0.015)
        d.pieslice([bx - U(0.085), by - U(0.05), bx + U(0.085), by + U(0.075)],
                   0, 180, fill=(120, 128, 140))
        d.ellipse([bx - U(0.085), by - U(0.018), bx + U(0.085), by + U(0.018)],
                  fill=(245, 220, 150))
        lx, ly = P(*front_hand)
        d.line([(lx, ly), (lx + facing * U(0.10), ly + U(0.045))],
               fill=(90, 96, 108), width=max(2, int(U(0.012))))
        d.ellipse([lx + facing * U(0.10) - U(0.032), ly + U(0.02),
                   lx + facing * U(0.10) + U(0.032), ly + U(0.07)],
                  fill=(120, 128, 140))
    img = _anime_finish(img)
    img = img.resize((sw, sh), Image.LANCZOS)
    return img


def _anime_finish(img):
    """v3: cel-shading bands + clean dark silhouette outline."""
    # quantize colours into cel bands (keep alpha)
    rgb = img.convert("RGB")
    lut = []
    levels = 9
    for i in range(256):
        q = min(1.0, (round(i / 255 * (levels - 1)) + 0.35) / (levels - 1))
        lut.append(int(q * 255))
    rgb = rgb.point(lut * 3)
    out = rgb.convert("RGBA")
    out.putalpha(img.getchannel("A"))
    # dark outline: dilated alpha behind sprite
    alpha = img.getchannel("A")
    dil = alpha.filter(ImageFilter.MaxFilter(9))
    outline = Image.new("RGBA", img.size, (42, 26, 24, 255))
    outline.putalpha(dil)
    outline.alpha_composite(out)
    return outline


def _squash(pose, expr, t_local, duration):
    """Cartoon squash-and-stretch factors (sx, sy) anchored at feet."""
    # scene-entry anticipation pop with overshoot/settle
    k = min(1.0, t_local / 0.45)
    pop = 1.0 + 0.10 * math.sin(k * math.pi) * (1 - k)
    if pose in ("walk", "walk_plate"):
        s = math.sin(t_local * 5.2)
        return (1.0 - 0.045 * s) * pop, (1.0 + 0.060 * abs(s)) * pop
    if pose == "serve":
        s = math.sin(t_local * 3.2)
        return (1.0 + 0.035 * s) * pop, (1.0 - 0.045 * s) * pop
    if pose in ("sit", "sit_eat"):
        settle = math.exp(-t_local * 3.0) * math.sin(t_local * 9.0)
        return (1.0 + 0.07 * settle) * pop, (1.0 - 0.08 * settle) * pop
    if pose == "pull":
        s = math.sin(t_local * 2.6)
        return (1.0 + 0.05 * s) * pop, (1.0 - 0.04 * s) * pop
    if expr == "surprised":
        s = math.sin(min(1.0, t_local / 0.5) * math.pi)
        return (1.0 - 0.05 * s) * pop, (1.0 + 0.09 * s) * pop
    breathe = math.sin(t_local * 1.6)
    return (1.0 + 0.018 * breathe) * pop, (1.0 - 0.022 * breathe) * pop


def _effects(d, x, ground, height, pose, expr, t):
    """Sparing anime effects: sparkles, hearts, speed/shock lines."""
    head_y = ground - height * 0.88
    if expr in ("smile",) and pose in ("sit", "sit_eat", "serve", "stand"):
        for i in range(5):
            ang = t * 1.8 + i * 1.26
            ex = x + math.cos(ang) * height * 0.30
            ey = head_y + math.sin(ang * 1.3) * height * 0.13
            r = 10 + 7 * abs(math.sin(t * 3 + i))
            d.polygon([(ex, ey - r), (ex + r * 0.28, ey - r * 0.28),
                       (ex + r, ey), (ex + r * 0.28, ey + r * 0.28),
                       (ex, ey + r), (ex - r * 0.28, ey + r * 0.28),
                       (ex - r, ey), (ex - r * 0.28, ey - r * 0.28)],
                      fill=(255, 209, 84, 235))
    if expr == "tear":
        for i in range(3):
            ex = x - height * 0.22 + i * height * 0.05
            ey = head_y + ((t * 90 + i * 55) % 150)
            r = 7
            d.polygon([(ex, ey - r * 1.6), (ex + r, ey), (ex, ey + r * 1.6),
                       (ex - r, ey)], fill=(170, 220, 250, 230))
    if expr == "surprised":
        for i in range(9):
            ang = -2.6 + i * 0.32
            x1 = x + math.cos(ang) * height * 0.26
            y1 = head_y + math.sin(ang) * height * 0.20
            x2 = x + math.cos(ang) * height * 0.36
            y2 = head_y + math.sin(ang) * height * 0.28
            d.line([(x1, y1), (x2, y2)], fill=(255, 240, 200, 220), width=6)
    if pose in ("walk", "walk_plate", "pull"):
        for i in range(4):
            yy = ground - height * (0.35 + 0.16 * i)
            off = ((t * 260 + i * 90) % 180)
            d.line([(x - height * 0.42 + off * 0.3, yy),
                    (x - height * 0.42 + off * 0.3 + 90, yy)],
                   fill=(255, 255, 255, 110), width=5)


def _plate(d, centre, r, steam=False, t=0.0):
    cx, cy = centre
    d.ellipse([cx - r * 1.02, cy - r * 0.20, cx + r * 1.02, cy + r * 0.42],
              fill=(90, 60, 40, 70))
    d.ellipse([cx - r, cy - r * 0.30, cx + r, cy + r * 0.30], fill=(238, 240, 244))
    d.arc([cx - r * 0.92, cy - r * 0.27, cx + r * 0.92, cy + r * 0.27],
          200, 330, fill=(255, 255, 255), width=max(2, int(r * 0.06)))
    d.ellipse([cx - r * 0.78, cy - r * 0.22, cx + r * 0.78, cy + r * 0.22],
              fill=(246, 214, 120))  # lemon rice
    for i, dx in enumerate((-0.4, -0.1, 0.25, 0.5)):
        d.ellipse([cx + dx * r - r * 0.07, cy - r * 0.10,
                   cx + dx * r + r * 0.07, cy + r * 0.02], fill=(232, 168, 60))
    if steam:
        for i, dx in enumerate((-0.35, 0.0, 0.35)):
            pts = []
            for k in range(13):
                yy = cy - r * 0.35 - k * r * 0.11
                xx = cx + dx * r + math.sin(t * 2.4 + k * 0.7 + i) * r * 0.10
                pts.append((xx, yy))
            d.line(pts, fill=(255, 255, 255), width=max(2, int(r * 0.07)))


# ---------------------------------------------------------------- backgrounds
def _bg_base(wall, floor, horizon=0.72):
    img = Image.new("RGB", (W * 2, H * 2), wall)
    _grad_fill(img, (0, 0, W * 2, H * 2), _shade(wall, 0.16), _shade(wall, -0.10),
               "polygon", [(0, 0), (W * 2, 0), (W * 2, H * 2), (0, H * 2)])
    d = ImageDraw.Draw(img, "RGBA")
    hy = int(H * 2 * horizon)
    _grad_fill(img, (0, hy, W * 2, H * 2), _shade(floor, 0.14), _shade(floor, -0.24),
               "polygon", [(0, hy), (W * 2, hy), (W * 2, H * 2), (0, H * 2)])
    d = ImageDraw.Draw(img, "RGBA")
    # warm light pool on floor
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(ov).ellipse([W * 0.25, hy + 120, W * 1.75, H * 2 - 160],
                               fill=(255, 205, 140, 42))
    img.paste(Image.alpha_composite(img.convert("RGBA"),
                                    ov.filter(ImageFilter.GaussianBlur(90))).convert("RGB"), (0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    for i in range(9):  # floor boards
        y = hy + int((H * 2 - hy) * (i / 8) ** 1.6)
        d.line([0, y, W * 2, y], fill=tuple(max(0, c - 26) for c in floor), width=4)
    d.rectangle([0, hy - 14, W * 2, hy], fill=tuple(max(0, c - 34) for c in wall))
    return img, d


def _window(d, x, y, w, h, warm=True):
    d.rounded_rectangle([x, y, x + w, y + h], 26, fill=(255, 240, 202))
    d.rectangle([x, y + h * 0.42, x + w, y + h], fill=(250, 214, 158))
    hill1 = [(x + w * fx / 20, y + h * (0.78 - 0.20 * math.sin(fx / 20 * math.pi)))
             for fx in range(21)] + [(x + w, y + h), (x, y + h)]
    d.polygon(hill1, fill=(150, 196, 142))  # soft hills, clipped to window
    hill2 = [(x + w * fx / 20, y + h * (0.88 - 0.14 * math.sin((fx / 20 + 0.25) * math.pi)))
             for fx in range(21)] + [(x + w, y + h), (x, y + h)]
    d.polygon(hill2, fill=(122, 178, 122))
    for i in range(9):  # foliage dots
        fx = x + w * (0.08 + 0.11 * i)
        fy = y + h * (0.72 + 0.07 * ((i * 37) % 3))
        d.ellipse([fx - 34, fy - 26, fx + 34, fy + 26], fill=(96, 158, 96))
    d.ellipse([x + w * 0.58, y + h * 0.06, x + w * 0.92, y + h * 0.40],
              fill=(255, 214, 120, 120))  # sun glow
    d.ellipse([x + w * 0.64, y + h * 0.12, x + w * 0.86, y + h * 0.34],
              fill=(255, 196, 84))
    # light rays spilling into the room
    for i, fx in enumerate((0.15, 0.48, 0.80)):
        d.polygon([(x + w * fx, y + h * 0.25), (x + w * (fx + 0.16), y + h * 0.25),
                   (x + w * (fx + 0.72), y + h * 1.55), (x + w * (fx + 0.34), y + h * 1.55)],
                  fill=(255, 222, 160, 20))
    d.rounded_rectangle([x, y, x + w, y + h], 26, outline=(122, 84, 54), width=16)
    d.line([x + w / 2, y, x + w / 2, y + h], fill=(122, 84, 54), width=12)
    d.line([x, y + h / 2, x + w, y + h / 2], fill=(122, 84, 54), width=12)
    for s in (0, 1):  # curtains
        cx = x + s * w
        d.polygon([(cx, y - 10), (cx + (78 if s == 0 else -78), y - 10),
                   (cx + (50 if s == 0 else -50), y + h * 0.74),
                   (cx, y + h * 0.74)], fill=(13, 122, 120))
        for k in (0.35, 0.65):
            d.line([(cx + (78 if s == 0 else -78) * k, y),
                    (cx + (50 if s == 0 else -50) * k, y + h * 0.72)],
                   fill=(9, 92, 92), width=9)


def background(name):
    """Pre-rendered 2x background; parallax applied at composite time.
    Coordinates below are in 2x pixels (design x2)."""
    if name == "kitchen":
        img, d = _bg_base((250, 232, 205), (196, 138, 96))
        d.rectangle([0, 1760, W * 2, 2765], fill=(178, 216, 208))  # tile band
        for x in range(0, W * 2, 180):
            d.line([x, 1760, x, 2765], fill=(150, 196, 188), width=5)
        for y in range(1760, 2765, 250):
            d.line([0, y, W * 2, y], fill=(150, 196, 188), width=5)
        _window(d, 110, 300, 760, 1040)
        # shelves + jars (right wall)
        for sy in (420, 820):
            d.rectangle([1120, sy + 230, 2070, sy + 262], fill=(140, 96, 60))
            for i, c in enumerate([(232, 168, 60), (13, 122, 120), (238, 108, 92),
                                   (120, 160, 90), (240, 200, 120)]):
                jx = 1170 + i * 180
                d.rounded_rectangle([jx + 8, sy + 14, jx + 133, sy + 242], 22,
                                    fill=(90, 60, 40, 70))  # shelf shadow
                d.rounded_rectangle([jx, sy, jx + 125, sy + 230], 22, fill=c)
                d.rounded_rectangle([jx + 14, sy + 18, jx + 42, sy + 205], 14,
                                    fill=(255, 255, 255, 72))  # glass highlight
                d.rounded_rectangle([jx + 24, sy + 92, jx + 101, sy + 158], 10,
                                    fill=(255, 246, 226, 225))  # label
                d.rectangle([jx + 10, sy - 34, jx + 115, sy], fill=(110, 76, 48))
                d.rectangle([jx + 10, sy - 34, jx + 115, sy - 24], fill=(150, 104, 66))
        # hanging ladles
        for i in range(4):
            lx = 1250 + i * 220
            d.line([lx, 1250, lx, 1460], fill=(90, 96, 108), width=12)
            d.ellipse([lx - 52, 1460, lx + 52, 1570], fill=(150, 158, 170))
        # counter + cabinets + stove pots (full width, sits on horizon)
        d.rectangle([0, 2280, W * 2, 2360], fill=(110, 76, 48))
        d.rectangle([0, 2360, W * 2, 2765], fill=(150, 104, 66))
        d.rectangle([0, 2280, W * 2, 2306], fill=(170, 122, 78))
        for i in range(5):
            d.rounded_rectangle([70 + i * 430, 2430, 430 + i * 430, 2700],
                                18, outline=(120, 82, 50), width=9)
            d.ellipse([232 + i * 430, 2548, 268 + i * 430, 2584], fill=(242, 193, 78))
        d.rectangle([1420, 2190, 2080, 2280], fill=(60, 62, 70))
        for px, pr in ((1580, 150), (1920, 120)):
            d.rounded_rectangle([px - pr, 2190 - pr * 1.1, px + pr, 2190],
                                34, fill=(150, 158, 170))
            d.ellipse([px - pr, 2190 - pr * 1.28, px + pr, 2190 - pr * 0.92],
                      fill=(120, 128, 140))
        # plant on window sill
        d.polygon([(760, 1340), (880, 1340), (855, 1460), (785, 1460)],
                  fill=(196, 96, 64))
        for a in range(9):
            ang = -math.pi / 2 + (a - 4) * 0.36
            ex_, ey_ = 820 + math.cos(ang) * 195, 1340 + math.sin(ang) * 195
            d.line([(820, 1340), (ex_, ey_)], fill=(70, 140, 80), width=15)
            d.ellipse([ex_ - 42, ey_ - 24, ex_ + 42, ey_ + 24],
                      fill=(86, 164, 92) if a % 2 else (64, 138, 76))
    else:  # dining
        img, d = _bg_base((252, 226, 196), (188, 130, 92))
        _window(d, 1230, 300, 800, 1080)
        # picture frame (left)
        d.rounded_rectangle([130, 380, 640, 860], 22, fill=(255, 246, 226),
                            outline=(122, 84, 54), width=22)
        d.ellipse([285, 480, 485, 680], fill=(242, 193, 78))
        d.polygon([(170, 820), (385, 620), (600, 820)], fill=(13, 122, 120))
        # pendant lamp (centre-left, clear of window)
        d.line([860, 0, 860, 380], fill=(90, 70, 50), width=12)
        d.polygon([(660, 600), (1060, 600), (950, 380), (770, 380)],
                  fill=(13, 122, 120))
        d.ellipse([620, 470, 1100, 900], fill=(255, 216, 140, 62))  # lamp glow
        d.ellipse([775, 565, 945, 685], fill=(255, 220, 140))
        # wall plates under picture
        for i, c in enumerate([(238, 108, 92), (242, 193, 78), (84, 160, 110)]):
            cx, cy = 240 + i * 230, 1080
            d.ellipse([cx - 88, cy - 88, cx + 88, cy + 88], fill=c)
            d.ellipse([cx - 54, cy - 54, cx + 54, cy + 54], fill=(255, 246, 226))
        # sideboard (left, on horizon)
        d.rectangle([90, 2380, 820, 2450], fill=(110, 76, 48))
        d.rectangle([120, 2450, 790, 2765], fill=(150, 104, 66))
        d.rounded_rectangle([330, 2160, 500, 2380], 24, fill=(13, 122, 120))
        for a in range(7):
            ang = -math.pi / 2 + (a - 3) * 0.42
            ex_, ey_ = 415 + math.cos(ang) * 225, 2160 + math.sin(ang) * 225
            d.line([(415, 2160), (ex_, ey_)], fill=(70, 140, 80), width=15)
            d.ellipse([ex_ - 44, ey_ - 25, ex_ + 44, ey_ + 25],
                      fill=(86, 164, 92) if a % 2 else (64, 138, 76))
    # warm grade: top light, soft vignette
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.ellipse([-W * 0.4, -H * 0.9, W * 2.4, H * 0.9], fill=(255, 214, 150, 54))
    od.rectangle([0, H * 1.72, W * 2, H * 2], fill=(92, 52, 34, 20))
    img = Image.alpha_composite(img.convert("RGBA"),
                                ov.filter(ImageFilter.GaussianBlur(120))).convert("RGB")
    # v3 painterly warm glow: bokeh + amber wash
    glow = Image.new("RGBA", img.size, (255, 176, 92, 26))
    img = Image.alpha_composite(img.convert("RGBA"), glow).convert("RGB")
    d = ImageDraw.Draw(img, "RGBA")
    for i in range(26):
        bx = (i * 397) % (W * 2); by = (i * 613) % int(H * 1.5)
        br = 26 + (i * 29) % 70
        d.ellipse([bx - br, by - br, bx + br, by + br],
                  fill=(255, 220, 160, 26))
    img = img.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))
    return img.resize((W, H), Image.LANCZOS)


_BG_CACHE = {}


def _chair(d, cx, ground, scale=1.0, colour=(146, 96, 58)):
    d.ellipse([cx - 150 * scale, ground - 26 * scale, cx + 150 * scale,
               ground + 14 * scale], fill=(74, 44, 30, 70))
    w, seat_y = 210 * scale, ground - 330 * scale
    d.rounded_rectangle([cx - w / 2, seat_y - 430 * scale, cx + w / 2, seat_y],
                        int(26 * scale), outline=colour, width=int(30 * scale))
    d.line([cx - w / 2, seat_y - 250 * scale, cx + w / 2, seat_y - 250 * scale],
           fill=colour, width=int(22 * scale))
    d.rounded_rectangle([cx - w / 2 - 16 * scale, seat_y, cx + w / 2 + 16 * scale,
                         seat_y + 44 * scale], int(16 * scale), fill=colour)
    for s in (-1, 1):
        d.line([cx + s * w * 0.42, seat_y + 40 * scale,
                cx + s * w * 0.46, ground], fill=colour, width=int(26 * scale))


def _table(d, cx, top_y, w=880, t=0.0, plates=3):
    d.ellipse([cx - w * 0.52, top_y + 392, cx + w * 0.52, top_y + 462],
              fill=(74, 44, 30, 34))  # table shadow
    d.rounded_rectangle([cx - w / 2, top_y, cx + w / 2, top_y + 46], 20,
                        fill=(158, 106, 64))
    d.rectangle([cx - w / 2 + 18, top_y + 6, cx + w / 2 - 18, top_y + 18],
                fill=(196, 142, 92))  # top highlight
    for i in range(7):  # wood grain
        gy = top_y + 14 + i * 5
        d.line([cx - w / 2 + 40, gy, cx + w / 2 - 40, gy],
               fill=(138, 90, 54, 90), width=2)
    d.rectangle([cx - w / 2 + 30, top_y + 46, cx + w / 2 - 30, top_y + 300],
                fill=(170, 116, 72))
    d.rectangle([cx - w / 2 + 30, top_y + 46, cx - w / 2 + 92, top_y + 300],
                fill=(188, 132, 84, 120))
    for s in (-1, 1):
        d.line([cx + s * w * 0.44, top_y + 46, cx + s * w * 0.47, top_y + 430],
               fill=(120, 80, 48), width=34)
    # serving bowls centre
    for i, dx in enumerate((-40,)):
        bx, by = cx + dx, top_y - 6
        d.pieslice([bx - 105, by - 62, bx + 105, by + 88], 0, 180,
                   fill=(13, 122, 120) if i == 0 else (238, 108, 92))
        d.ellipse([bx - 105, by - 24, bx + 105, by + 24], fill=(246, 214, 120))
    for i in range(plates):
        px = cx - w * 0.34 + i * w * 0.34
        _plate(d, (px, top_y + 16), 92, steam=True, t=t + i)


# ------------------------------------------------------------------- captions
def caption_chunks(text, max_words=6):
    words = text.replace("—", " — ").split()
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= max_words or w.endswith((".", "?", "!")):
            chunks.append(" ".join(cur))
            cur = []
    if cur:
        chunks.append(" ".join(cur))
    return [c for c in chunks if c.strip(" —")]


def _draw_caption(img, text):
    if not text:
        return
    d = ImageDraw.Draw(img, "RGBA")
    font = _font(56)
    lines = textwrap.wrap(text, width=26)[:2]
    lh = 68
    box_h = lh * len(lines) + 44
    y0 = H - 300 - box_h
    d.rounded_rectangle([56, y0, W - 56, y0 + box_h], 34, fill=(7, 52, 56, 225))
    for i, line in enumerate(lines):
        box = d.textbbox((0, 0), line, font=font)
        d.text(((W - (box[2] - box[0])) / 2 - box[0], y0 + 22 + i * lh),
               line, font=font, fill=(255, 250, 238))


def _draw_hook(img, lines, alpha=1.0):
    if not lines or alpha <= 0:
        return
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    size = 74
    while size > 40 and max(
            ImageDraw.Draw(overlay).textbbox((0, 0), ln, font=_font(size))[2]
            for ln in lines) > W - 190:
        size -= 6
    font = _font(size)
    lh = int(size * 1.19)
    box_h = lh * len(lines) + 52
    d.rounded_rectangle([44, 96, W - 44, 96 + box_h], 36, fill=(7, 52, 56, 238))
    for i, line in enumerate(lines):
        box = d.textbbox((0, 0), line, font=font)
        d.text(((W - (box[2] - box[0])) / 2 - box[0], 122 + i * lh),
               line, font=font, fill=(255, 209, 84))
    if alpha < 1.0:
        overlay.putalpha(overlay.getchannel("A").point(lambda a: int(a * alpha)))
    img.paste(Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB"),
              (0, 0))


# --------------------------------------------------------------------- scenes
def render_scene_frame(scene, t_local, duration, caption=None, hook=None,
                       hook_alpha=1.0):
    bg_name = scene.get("background", "dining")
    if bg_name not in _BG_CACHE:
        _BG_CACHE[bg_name] = background(bg_name)
    cam = scene.get("camera", {})
    prog = _ease(t_local / max(0.01, duration))
    zoom = _lerp(cam.get("zoom_from", 1.0), cam.get("zoom_to", 1.05), prog)
    pan = cam.get("pan", 0) * prog
    # parallax: background drifts less than foreground
    img = Image.new("RGB", (W, H), (250, 232, 205))
    bg = _BG_CACHE[bg_name]
    img.paste(bg, (int(-pan * 0.35), 0))
    if pan:
        edge = bg.crop((W - 4, 0, W, H)).resize((abs(int(pan)) + 8, H))
        img.paste(edge, (W - abs(int(pan)) - 8 if pan > 0 else 0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    actors = sorted(scene.get("actors", []), key=lambda a: a.get("layer", 1))
    table_done = False
    for a in actors:
        if scene.get("table") and not table_done and a.get("layer", 1) >= 2:
            _table(d, scene.get("table_x", W / 2) - pan, scene.get("table_y", 1180),
                   w=scene.get("table_w", 900), t=t_local,
                   plates=scene.get("table_plates", 3))
            table_done = True
        x = a.get("x", W / 2)
        if a.get("move"):
            mv = a["move"]
            delay = mv.get("delay", 0.0)
            span = max(0.01, duration - delay - mv.get("tail", 0.4))
            k = _ease((t_local - delay) / span)
            x = _lerp(mv["from_x"], mv["to_x"], k)
        x -= pan * (0.7 + 0.3 * a.get("layer", 1))
        ground = a.get("ground", 1500)
        height = a.get("height", CHARACTERS[a["char"]]["height"]) * 1.08  # v2 larger
        if a.get("chair"):
            _chair(d, x + a.get('chair_dx', 0), ground, scale=height / 980)
        sprite = draw_character(a["char"], a.get("pose", "stand"),
                                a.get("expression", "neutral"), t_local,
                                height=height, facing=a.get("facing", 1))
        sx, sy = _squash(a.get("pose", "stand"), a.get("expression", "neutral"),
                         t_local, duration)
        if abs(sx - 1) > 0.005 or abs(sy - 1) > 0.005:
            sprite = sprite.resize((max(2, int(sprite.width * sx)),
                                    max(2, int(sprite.height * sy))),
                                   Image.LANCZOS)
        img.paste(sprite, (int(x - sprite.width / 2), int(ground - sprite.height + 4)),
                  sprite)
        d = ImageDraw.Draw(img, "RGBA")
        _effects(d, x, ground, height, a.get("pose", "stand"),
                 a.get("expression", "neutral"), t_local)
        d = ImageDraw.Draw(img, "RGBA")
    if scene.get("table") and not table_done:
        _table(d, scene.get("table_x", W / 2) - pan, scene.get("table_y", 1180),
               w=scene.get("table_w", 900), t=t_local,
               plates=scene.get("table_plates", 3))
    if zoom != 1.0:
        cw, ch = int(W / zoom), int(H / zoom)
        x0, y0 = (W - cw) // 2, int((H - ch) * 0.42)
        img = img.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.LANCZOS)
    if hook:
        _draw_hook(img, hook, hook_alpha)
    _draw_caption(img, caption)
    return img


def character_sheet(path):
    """Meera expressions x poses grid for approval."""
    cols = [("stand", "neutral"), ("serve", "neutral"), ("hold_plate", "sad"),
            ("eat", "tear"), ("sit", "smile"), ("walk", "smile"),
            ("walk_plate", "neutral"), ("pull", "surprised")]
    rows = ["meera", "daughter", "husband"]
    cell_w, cell_h, label_h = 360, 560, 64
    sheet = Image.new("RGB", (cell_w * len(cols), (cell_h + label_h) * len(rows) + 90),
                      (250, 240, 224))
    d = ImageDraw.Draw(sheet)
    d.text((36, 22), "MEERA + FAMILY — anime cartoon rig v3 (expressions / poses)",
           font=_font(44), fill=(7, 52, 56))
    for ri, char in enumerate(rows):
        for ci, (pose, expr) in enumerate(cols):
            if char != "meera" and pose in ("serve", "pull"):
                pose, expr = "stand", "smile"
            x0 = ci * cell_w
            y0 = 90 + ri * (cell_h + label_h)
            d.rounded_rectangle([x0 + 10, y0, x0 + cell_w - 10, y0 + cell_h],
                                24, fill=(255, 250, 240), outline=(13, 122, 120), width=3)
            spr = draw_character(char, pose, expr, t=0.9, height=500,
                                 facing=1 if ci % 2 == 0 else -1)
            sheet.paste(spr, (x0 + (cell_w - spr.width) // 2,
                              y0 + cell_h - spr.height - 6), spr)
            label = f"{pose} · {expr}"
            box = d.textbbox((0, 0), label, font=_font(27))
            d.text((x0 + (cell_w - (box[2] - box[0])) / 2, y0 + cell_h + 12),
                   label, font=_font(27), fill=(60, 44, 32))
    sheet.save(path)
    return path


# ---------------------------------------------------------------------- build
def build(story_path, out_dir):
    from . import longform as lf
    story = json.load(open(story_path, encoding="utf-8"))
    scenes = story["scenes"]
    os.makedirs(out_dir, exist_ok=True)
    work = os.path.join(out_dir, "_work")
    os.makedirs(work, exist_ok=True)
    narration = lf.synth_narration(
        scenes, os.path.join(work, "audio"),
        os.path.expanduser("~/workspace/youtube/voices/kokoro-v1.0.onnx"),
        os.path.expanduser("~/workspace/youtube/voices/voices-v1.0.bin"),
        "af_heart", story.get("voice_speed", 0.92))
    pause = 0.28
    end_s = story.get("end_seconds", 2.6)
    durations = [d + pause for _, d in narration]
    total = sum(durations) + end_s
    print(f"narration {sum(d for _, d in narration):.1f}s total ~{total:.1f}s",
          flush=True)
    # voice track
    import numpy as np
    import soundfile as sf
    rate = sf.info(narration[0][0]).samplerate
    parts = []
    for p, _ in narration:
        data, _ = sf.read(p, dtype="float32")
        if data.ndim > 1:
            data = data.mean(axis=1)
        parts += [data, np.zeros(int(pause * rate), dtype=np.float32)]
    parts.append(np.zeros(int(end_s * rate), dtype=np.float32))
    voice_path = os.path.join(work, "voice.wav")
    sf.write(voice_path, np.concatenate(parts), rate)
    music_path = os.path.join(work, "music.wav")
    lf.make_music_bed(music_path, total + 1, rate)
    # caption timing per scene
    starts, acc = [], 0.0
    for dur in durations:
        starts.append(acc)
        acc += dur
    chunks = [caption_chunks(s["narration"]) for s in scenes]

    def caption_at(t):
        for i, (st, dur) in enumerate(zip(starts, durations)):
            if st <= t < st + dur:
                ch = chunks[i]
                if not ch:
                    return None
                weights = [max(1, len(c.split())) for c in ch]
                pos = (t - st) / max(0.01, dur - pause)
                acc_w = 0
                for c, wgt in zip(ch, weights):
                    acc_w += wgt / sum(weights)
                    if pos <= acc_w:
                        return c
                return ch[-1]
        return None

    end_scene = {"background": "dining",
                 "camera": {"zoom_from": 1.02, "zoom_to": 1.08},
                 "table": True, "table_y": 1210, "table_plates": 3,
                 "actors": [
                     {"char": "husband", "pose": "sit_eat", "expression": "smile",
                      "x": 300, "ground": 1470, "height": 900, "facing": 1,
                      "layer": 1, "chair": True},
                     {"char": "meera", "pose": "sit", "expression": "smile",
                      "x": 560, "ground": 1490, "height": 940, "facing": 1,
                      "layer": 1, "chair": True},
                     {"char": "daughter", "pose": "sit_eat", "expression": "smile",
                      "x": 810, "ground": 1460, "height": 720, "facing": -1,
                      "layer": 1, "chair": True}]}
    out_path = os.path.join(out_dir, "short.mp4")
    n_frames = int(total * FPS)
    fade = 0.18
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-i", voice_path, "-i", music_path,
         "-filter_complex",
         "[2:a]volume=0.45[music];[music][1:a]sidechaincompress="
         "threshold=0.02:ratio=8:attack=20:release=400[ducked];"
         "[1:a][ducked]amix=inputs=2:duration=first:dropout_transition=0,"
         "loudnorm=I=-16:TP=-1.5:LRA=11[a]",
         "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "19", "-pix_fmt", "yuv420p", "-r", str(FPS),
         "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
         "-movflags", "+faststart", "-shortest", out_path],
        stdin=subprocess.PIPE)
    qc_frames = []
    for fi in range(n_frames):
        t = fi / FPS
        if t < acc:
            i = max(j for j, st in enumerate(starts) if st <= t)
            local = t - starts[i]
            hook = story.get("hook_text") if i == 0 else None
            hook_alpha = 1.0 if local < 2.6 else max(0.0, 1 - (local - 2.6) / 0.5)
            frame = render_scene_frame(scenes[i], local, durations[i],
                                       caption=caption_at(t), hook=hook,
                                       hook_alpha=hook_alpha)
            # crossfade into next scene
            remain = starts[i] + durations[i] - t
            if remain < fade and i + 1 < len(scenes):
                nxt = render_scene_frame(scenes[i + 1], 0.0, durations[i + 1],
                                         caption=caption_at(t))
                frame = Image.blend(frame, nxt, 1 - remain / fade)
        else:
            local = t - acc
            frame = render_scene_frame(end_scene, local, end_s)
            _draw_hook(frame, [story.get("end_question", "")],
                       alpha=min(1.0, local / 0.4))
            d = ImageDraw.Draw(frame, "RGBA")
            d.rounded_rectangle([190, H - 356, W - 190, H - 262], 44,
                                fill=(7, 52, 56, 235))
            sub = "Follow The Optimist's Pause"
            box = d.textbbox((0, 0), sub, font=_font(44))
            d.text(((W - (box[2] - box[0])) / 2, H - 338), sub,
                   font=_font(44), fill=(255, 209, 84))
        proc.stdin.write(frame.tobytes())
        if fi % FPS == 0:
            qc_frames.append(frame.resize((270, 480), Image.LANCZOS))
        if fi % (FPS * 10) == 0:
            print(f"  frame {fi}/{n_frames}", flush=True)
    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed rc={proc.returncode}")
    # QC contact sheet 1fps
    cols = 8
    rows = math.ceil(len(qc_frames) / cols)
    sheet = Image.new("RGB", (cols * 270, rows * 480), (20, 20, 20))
    for i, fr in enumerate(qc_frames):
        sheet.paste(fr, ((i % cols) * 270, (i // cols) * 480))
    sheet.save(os.path.join(out_dir, "qc-contact.png"))
    character_sheet(os.path.join(out_dir, "character-sheet.png"))
    print("Done", out_path, f"{total:.1f}s")
    return out_path


def main(argv=None):
    argv = argv or sys.argv[1:]
    if len(argv) != 2:
        print(__doc__)
        return 2
    build(argv[0], argv[1])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
