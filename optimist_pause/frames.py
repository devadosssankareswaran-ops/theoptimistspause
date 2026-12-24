"""Stylised illustrated frames drawn with Pillow only (no image AI).

Every scene is deterministic: the same story JSON always draws the same
picture, seeded by the scene id.  Coordinates are fractions of the canvas
so 1920x1080, 1280x720 and vertical 1080x1920 (Shorts) all work.
"""
from __future__ import annotations

import hashlib
import math
import os
import random
import textwrap

from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------- palettes
# time_of_day -> (sky_top, sky_bottom, hill_far, hill_near, ground, sun)
PALETTES = {
    "dawn":      ("#7E7FB8", "#FFD9A0", "#8FA98F", "#6E9A6E", "#5E8C5A", "#FFDF8E"),
    "morning":   ("#6EC6E8", "#DFF6FF", "#9CCB9C", "#74B06F", "#5FA85C", "#FFE66D"),
    "noon":      ("#4FB3E8", "#CDEFFF", "#8FC98F", "#63A85F", "#4F9A4F", "#FFF3B0"),
    "afternoon": ("#6FB7D9", "#FFE8C2", "#93B98A", "#6FA065", "#5C9153", "#FFD97D"),
    "sunset":    ("#5B4B8A", "#FF9E6B", "#7A6A8F", "#5E7A5E", "#4C6B4C", "#FFB35C"),
    "night":     ("#101736", "#2B3A67", "#26355A", "#1E2E4A", "#182A3E", "#F4F1DE"),
}
INDOOR = {"home", "kitchen", "gym", "school"}


def _rgb(hex_color: str):
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _shade(color, factor):
    return tuple(max(0, min(255, int(c * factor))) for c in color)


_FONT_CANDIDATES = [
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    (r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\arial.ttf"),
    ("/System/Library/Fonts/Supplemental/Arial Bold.ttf",
     "/System/Library/Fonts/Supplemental/Arial.ttf"),
]


def load_font(size: int, bold: bool = True):
    for bold_path, reg_path in _FONT_CANDIDATES:
        path = bold_path if bold else reg_path
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, max(8, int(size)))
            except OSError:
                pass
    return ImageFont.load_default()


def _seed(story, scene) -> int:
    key = f"{story.get('slug', '')}:{scene.get('id', '')}:{scene.get('setting', '')}"
    return int(hashlib.sha256(key.encode()).hexdigest()[:8], 16)


class Canvas:
    def __init__(self, size, palette):
        self.w, self.h = size
        self.img = Image.new("RGB", size, palette[1])
        self.d = ImageDraw.Draw(self.img, "RGBA")
        self.pal = [_rgb(c) for c in palette]
        self.u = min(self.w, self.h) / 1080.0  # unit for line widths etc.

    def x(self, frac): return frac * self.w
    def y(self, frac): return frac * self.h
    def pt(self, fx, fy): return (self.x(fx), self.y(fy))

    def sky(self):
        top, bottom = self.pal[0], self.pal[1]
        steps = 64
        for i in range(steps):
            self.d.rectangle([0, self.h * i / steps, self.w, self.h * (i + 1) / steps + 1],
                             fill=_mix(top, bottom, i / steps))

    def ellipse(self, cx, cy, rx, ry, **kw):
        self.d.ellipse([self.x(cx - rx), self.y(cy - ry), self.x(cx + rx), self.y(cy + ry)], **kw)

    def circle(self, cx, cy, r, **kw):  # r in height-fractions, round on screen
        self.d.ellipse([self.x(cx) - r * self.h, self.y(cy) - r * self.h,
                        self.x(cx) + r * self.h, self.y(cy) + r * self.h], **kw)

    def line(self, points, fill, width=6):
        pts = [self.pt(px, py) for px, py in points]
        self.d.line(pts, fill=fill, width=max(1, int(width * self.u)), joint="curve")

    def rrect(self, box, radius, **kw):
        x0, y0, x1, y1 = (self.x(box[0]), self.y(box[1]), self.x(box[2]), self.y(box[3]))
        self.d.rounded_rectangle([x0, y0, x1, y1], radius=radius * self.h, **kw)


# ---------------------------------------------------------------- scenery
def _cloud(cv: Canvas, cx, cy, scale, alpha=210):
    for dx, dy, r in ((0, 0, .042), (-.038, .010, .030), (.038, .010, .033), (.012, -.018, .032), (-.015, -.014, .028)):
        cv.circle(cx + dx * scale, cy + dy * scale, r * scale, fill=(255, 255, 255, alpha))


def _tree(cv, cx, base, s=1.0, dark=False):
    trunk = (101, 67, 33)
    cv.rrect((cx - .012 * s, base - .16 * s, cx + .012 * s, base), .008, fill=trunk)
    leaf = (46, 110, 52) if not dark else (30, 70, 44)
    for dx, dy, r in ((0, -.24, .075), (-.055, -.18, .055), (.055, -.18, .055)):
        cv.circle(cx + dx * s, base + dy * s, r * s, fill=leaf)
    cv.circle(cx - .02 * s, base - .27 * s, .03 * s, fill=_shade(leaf, 1.25))


def _house(cv, cx, base, s=1.0, wall=(255, 241, 214), roof=(196, 84, 60)):
    cv.rrect((cx - .11 * s, base - .20 * s, cx + .11 * s, base), .01, fill=wall)
    cv.d.polygon([cv.pt(cx - .14 * s, base - .20 * s), cv.pt(cx + .14 * s, base - .20 * s),
                  cv.pt(cx, base - .34 * s)], fill=roof)
    cv.rrect((cx - .03 * s, base - .12 * s, cx + .03 * s, base), .012, fill=(120, 72, 40))
    for dx in (-.07, .07):
        cv.rrect((cx + dx * s - .022 * s, base - .16 * s, cx + dx * s + .022 * s, base - .10 * s),
                 .006, fill=(255, 224, 130), outline=(120, 72, 40), width=max(1, int(3 * cv.u)))


def _lamp(cv, cx, base, lit=False):
    cv.line([(cx, base), (cx, base - .30)], (50, 55, 70), 7)
    if lit:
        cv.circle(cx, base - .33, .055, fill=(255, 214, 110, 90))
    cv.circle(cx, base - .33, .028, fill=(255, 224, 130) if lit else (230, 238, 245))


def _bench(cv, cx, base):
    wood = (140, 90, 50)
    for dy in (-.10, -.075):
        cv.rrect((cx - .09, base + dy, cx + .09, base + dy + .018), .006, fill=wood)
    cv.rrect((cx - .09, base - .045, cx + .09, base - .028), .006, fill=wood)
    for dx in (-.07, .07):
        cv.line([(cx + dx, base - .03), (cx + dx, base)], (60, 60, 60), 6)


def _mountains(cv, rng):
    for cx, hgt, col in ((.12, .42, (120, 130, 165)), (.38, .52, (100, 112, 150)),
                         (.68, .46, (125, 135, 168)), (.92, .55, (105, 118, 155))):
        peak = .78 - hgt
        cv.d.polygon([cv.pt(cx - .30, .78), cv.pt(cx + .30, .78), cv.pt(cx, peak)], fill=col)
        cv.d.polygon([cv.pt(cx - .055, peak + .085), cv.pt(cx + .055, peak + .085),
                      cv.pt(cx, peak)], fill=(250, 252, 255))


def _outdoor(cv, story, scene, rng):
    time = scene.get("time_of_day", "morning")
    setting = scene.get("setting", "village")
    cv.sky()
    if time == "night" or setting == "night":
        for _ in range(110):
            sx, sy = rng.random(), rng.random() * .5
            r = rng.choice([1.5, 2, 2.5, 3]) * cv.u
            cv.d.ellipse([cv.x(sx) - r, cv.y(sy) - r, cv.x(sx) + r, cv.y(sy) + r],
                         fill=(255, 255, 240, 220))
        cv.circle(.83, .16, .05, fill=cv.pal[5])
        cv.circle(.845, .145, .042, fill=cv.pal[0])  # crescent bite
    else:
        sun_y = {"dawn": .34, "morning": .20, "noon": .13, "afternoon": .22, "sunset": .40}[time]
        cv.circle(.84, sun_y, .085, fill=cv.pal[5] + (70,))
        cv.circle(.84, sun_y, .055, fill=cv.pal[5])
        for _ in range(4):
            _cloud(cv, rng.uniform(.08, .92), rng.uniform(.07, .30), rng.uniform(.7, 1.3),
                   alpha=200 if time == "sunset" else 235)
    if setting == "mountain":
        _mountains(cv, rng)
    # layered hills + ground
    cv.ellipse(.18, .92, .55, .30, fill=cv.pal[2])
    cv.ellipse(.85, .95, .55, .32, fill=cv.pal[2])
    cv.d.rectangle([0, cv.y(.78), cv.w, cv.h], fill=cv.pal[4])
    cv.ellipse(.5, 1.06, .75, .30, fill=cv.pal[3])
    # path
    cv.d.polygon([cv.pt(.42, 1.0), cv.pt(.58, 1.0), cv.pt(.525, .79), cv.pt(.475, .79)],
                 fill=(232, 213, 175))
    night = time == "night" or setting == "night"
    if setting in ("village", "market"):
        _house(cv, .16, .80, 1.0)
        _house(cv, .86, .79, .8, wall=(255, 228, 196), roof=(160, 70, 90))
        _tree(cv, .33, .80, .9, night); _tree(cv, .68, .79, .75, night)
        _lamp(cv, .60, .84, lit=night or time == "sunset")
    elif setting in ("park", "garden"):
        for cx, s in ((.10, 1.15), (.28, .85), (.74, .95), (.92, 1.2)):
            _tree(cv, cx, .81, s, night)
        _bench(cv, .16, .88)
        for _ in range(26):  # flowers
            fx, fy = rng.uniform(.03, .97), rng.uniform(.84, .98)
            col = rng.choice([(239, 71, 111), (255, 209, 102), (255, 255, 255), (155, 93, 229)])
            cv.circle(fx, fy, .008, fill=col)
    elif setting == "forest":
        for cx, s in ((.06, 1.5), (.18, 1.1), (.30, 1.35), (.72, 1.3), (.85, 1.05), (.96, 1.5)):
            _tree(cv, cx, .82, s, night)
    elif setting == "river":
        _tree(cv, .10, .80, 1.1, night); _tree(cv, .90, .80, 1.0, night)
        cv.d.polygon([cv.pt(0, .86), cv.pt(1, .86), cv.pt(1, 1), cv.pt(0, 1)], fill=(84, 164, 214))
        for _ in range(14):
            ry = rng.uniform(.88, .97); rx = rng.uniform(.02, .9)
            cv.line([(rx, ry), (rx + .07, ry)], (210, 240, 255), 4)
    elif setting == "beach":
        cv.d.rectangle([0, cv.y(.62), cv.w, cv.y(.82)], fill=(84, 164, 214))
        cv.d.rectangle([0, cv.y(.82), cv.w, cv.h], fill=(246, 224, 170))
        _tree(cv, .90, .84, 1.0, night)
    elif setting == "street":
        for cx, col in ((.10, (244, 203, 164)), (.88, (196, 214, 244))):
            cv.rrect((cx - .10, .42, cx + .10, .80), .008, fill=col)
            for r in range(3):
                for c in range(2):
                    cv.rrect((cx - .07 + c * .08, .48 + r * .10, cx - .03 + c * .08, .54 + r * .10),
                             .004, fill=(255, 226, 140) if night else (190, 225, 245))
        _lamp(cv, .26, .84, lit=night); _lamp(cv, .74, .84, lit=night)
        cv.d.rectangle([0, cv.y(.90), cv.w, cv.h], fill=(90, 95, 110))
    elif setting == "mountain":
        _tree(cv, .12, .82, .9, night); _tree(cv, .90, .82, .8, night)
    else:  # night / anything else
        _house(cv, .15, .80, .95); _tree(cv, .88, .81, 1.1, night)
        _lamp(cv, .66, .85, lit=True)


def _indoor(cv, story, scene, rng):
    setting = scene.get("setting", "home")
    wall = {"home": (255, 238, 214), "kitchen": (255, 244, 220),
            "gym": (224, 236, 248), "school": (232, 244, 228)}[setting]
    cv.d.rectangle([0, 0, cv.w, cv.y(.80)], fill=wall)
    cv.d.rectangle([0, cv.y(.80), cv.w, cv.h], fill=(196, 150, 105))
    for i in range(6):  # floor boards
        cv.line([(0, .84 + i * .03), (1, .84 + i * .03)], (176, 132, 90), 3)
    # window with the time of day outside
    night = scene.get("time_of_day") == "night"
    cv.rrect((.06, .10, .30, .46), .015, fill=(24, 32, 70) if night else (168, 220, 248),
             outline=(140, 95, 55), width=max(2, int(8 * cv.u)))
    cv.line([(.18, .10), (.18, .46)], (140, 95, 55), 6)
    cv.line([(.06, .28), (.30, .28)], (140, 95, 55), 6)
    if night:
        cv.circle(.24, .18, .028, fill=(244, 241, 222))
    else:
        cv.circle(.24, .18, .032, fill=(255, 230, 109))
    if setting == "school":
        cv.rrect((.58, .10, .95, .48), .012, fill=(43, 84, 62),
                 outline=(140, 95, 55), width=max(2, int(8 * cv.u)))
        font = load_font(int(min(cv.w, cv.h) * .045))
        cv.d.text(cv.pt(.62, .17), "A B C", font=font, fill=(255, 255, 255))
        cv.d.text(cv.pt(.62, .27), "1 + 1 = 2", font=font, fill=(220, 245, 225))
        _bench(cv, .82, .90)
    elif setting == "kitchen":
        cv.rrect((.62, .55, .96, .80), .01, fill=(168, 116, 72))       # counter
        cv.rrect((.60, .52, .98, .56), .008, fill=(120, 80, 48))
        cv.circle(.72, .47, .035, fill=(90, 90, 100))                    # pot
        cv.rrect((.685, .42, .755, .475), .01, fill=(70, 70, 82))
        cv.rrect((.86, .18, .94, .52), .012, fill=(225, 232, 238),       # fridge
                 outline=(170, 180, 190), width=max(1, int(3 * cv.u)))
    elif setting == "gym":
        font = load_font(int(min(cv.w, cv.h) * .05))
        cv.d.text(cv.pt(.42 if cv.h > cv.w else .60, .13), "STAY STRONG!", font=font, fill=(46, 110, 170))
        for i, cx in enumerate((.68, .80, .92)):                         # dumbbell rack
            _prop_dumbbell(cv, cx, .74, 1.0 + i * .25)
        cv.rrect((.60, .78, .98, .80), .005, fill=(70, 80, 95))
        cv.rrect((.08, .86, .42, .90), .02, fill=(239, 108, 140))        # exercise mat
    else:  # home
        cv.rrect((.62, .62, .96, .80), .03, fill=(232, 120, 110))        # sofa
        cv.rrect((.62, .50, .96, .66), .03, fill=(240, 140, 130))
        _lamp(cv, .52, .80, lit=night)
        cv.rrect((.38, .14, .56, .34), .01, fill=(255, 255, 255),
                 outline=(180, 140, 90), width=max(2, int(6 * cv.u)))
        cv.circle(.47, .22, .035, fill=(255, 209, 102))
        cv.d.polygon([cv.pt(.40, .33), cv.pt(.47, .24), cv.pt(.54, .33)], fill=(116, 176, 111))


# ------------------------------------------------------------------- props
def _prop_dumbbell(cv, cx, base, s=1.0):
    cv.line([(cx - .035 * s, base - .03 * s), (cx + .035 * s, base - .03 * s)], (60, 65, 80), 8)
    for dx in (-.045, .045):
        cv.rrect((cx + dx * s - .014 * s, base - .075 * s, cx + dx * s + .014 * s, base + .015 * s),
                 .008, fill=(45, 50, 70))


def _draw_prop(cv, prop, cx, base):
    if prop == "dumbbell":
        _prop_dumbbell(cv, cx, base, 1.2)
    elif prop == "ball":
        cv.circle(cx, base - .05, .05, fill=(239, 71, 111))
        cv.line([(cx - .045, base - .075), (cx + .045, base - .025)], (255, 255, 255), 5)
    elif prop == "plant":
        cv.d.polygon([cv.pt(cx - .035, base - .07), cv.pt(cx + .035, base - .07),
                      cv.pt(cx + .025, base), cv.pt(cx - .025, base)], fill=(196, 100, 60))
        for dx, dy in ((0, -.16), (-.04, -.12), (.04, -.12)):
            cv.circle(cx + dx, base + dy, .035, fill=(70, 160, 80))
    elif prop == "book":
        cv.rrect((cx - .045, base - .10, cx + .045, base - .01), .008, fill=(46, 134, 171))
        cv.rrect((cx - .038, base - .093, cx + .038, base - .017), .006, fill=(255, 252, 240))
        cv.line([(cx, base - .093), (cx, base - .017)], (200, 200, 200), 3)
    elif prop == "lantern":
        cv.circle(cx, base - .065, .055, fill=(255, 205, 90, 80))
        cv.rrect((cx - .021, base - .11, cx + .021, base - .02), .010, fill=(255, 190, 70),
                 outline=(150, 95, 30), width=max(1, int(4 * cv.u)))
        cv.line([(cx, base - .11), (cx, base - .15)], (120, 80, 40), 5)
    elif prop == "basket":
        cv.d.polygon([cv.pt(cx - .055, base - .09), cv.pt(cx + .055, base - .09),
                      cv.pt(cx + .04, base), cv.pt(cx - .04, base)], fill=(190, 140, 80))
        for dx in (-.03, 0, .03):
            cv.circle(cx + dx, base - .10, .024, fill=(230, 80, 70))
    elif prop == "bottle":
        cv.rrect((cx - .022, base - .13, cx + .022, base), .012, fill=(90, 180, 230))
        cv.rrect((cx - .012, base - .16, cx + .012, base - .13), .005, fill=(46, 110, 170))
    elif prop == "bicycle":
        for dx in (-.07, .07):
            cv.d.ellipse([cv.x(cx + dx) - .045 * cv.h, cv.y(base - .045) - .045 * cv.h,
                          cv.x(cx + dx) + .045 * cv.h, cv.y(base - .045) + .045 * cv.h],
                         outline=(50, 55, 70), width=max(2, int(5 * cv.u)))
        cv.line([(cx - .07, base - .045), (cx - .01, base - .13), (cx + .07, base - .045),
                 (cx + .01, base - .045), (cx - .07, base - .045)], (220, 80, 80), 6)
        cv.line([(cx - .01, base - .13), (cx - .03, base - .16)], (50, 55, 70), 6)
        cv.line([(cx + .055, base - .10), (cx + .07, base - .16)], (50, 55, 70), 6)
    elif prop == "umbrella":
        cv.d.pieslice([cv.x(cx - .11), cv.y(base - .34), cv.x(cx + .11), cv.y(base - .10)],
                      180, 360, fill=(239, 108, 140))
        cv.line([(cx, base - .22), (cx, base)], (90, 70, 60), 6)
    elif prop == "kite":
        cv.d.polygon([cv.pt(cx, base - .42), cv.pt(cx + .06, base - .32),
                      cv.pt(cx, base - .20), cv.pt(cx - .06, base - .32)], fill=(255, 170, 60))
        cv.line([(cx, base - .20), (cx - .04, base - .05), (cx, base)], (255, 255, 255), 3)
    elif prop == "cup":
        cv.rrect((cx - .035, base - .08, cx + .035, base), .01, fill=(255, 255, 255),
                 outline=(180, 180, 190), width=max(1, int(3 * cv.u)))
        cv.line([(cx - .01, base - .12), (cx + .01, base - .16)], (200, 200, 210), 4)
    elif prop == "clock":
        cv.circle(cx, base - .30, .06, fill=(255, 255, 255), outline=(90, 90, 100),
                  width=max(2, int(6 * cv.u)))
        cv.line([(cx, base - .30), (cx, base - .345)], (60, 60, 70), 5)
        cv.line([(cx, base - .30), (cx + .03, base - .28)], (60, 60, 70), 5)
    elif prop == "mat":
        cv.rrect((cx - .13, base - .025, cx + .13, base), .02, fill=(90, 170, 220))
    elif prop == "apple":
        cv.circle(cx, base - .04, .04, fill=(220, 50, 60))
        cv.line([(cx, base - .075), (cx + .015, base - .11)], (101, 67, 33), 5)
        cv.circle(cx + .03, base - .10, .018, fill=(70, 160, 80))
    elif prop == "lamp":
        _lamp(cv, cx, base, lit=True)


# -------------------------------------------------------------- characters
def _face(cv, cx, cy, r, expression, skin):
    eye_dx, eye_y = r * .38, cy - r * .08
    ink = (40, 32, 28)
    for sgn in (-1, 1):
        ex = cx + sgn * eye_dx / cv.w * cv.h  # keep eyes round-ish in x
        ex = cx + sgn * (r * .38) * (cv.h / cv.w)
        if expression == "surprised":
            cv.circle(ex, eye_y, r * .13, fill=(255, 255, 255))
            cv.circle(ex, eye_y, r * .06, fill=ink)
        elif expression in ("happy", "proud"):
            cv.d.arc([cv.x(ex) - r * .14 * cv.h, cv.y(eye_y) - r * .12 * cv.h,
                      cv.x(ex) + r * .14 * cv.h, cv.y(eye_y) + r * .12 * cv.h],
                     200, 340, fill=ink, width=max(2, int(4 * cv.u)))
        else:
            cv.circle(ex, eye_y, r * .065, fill=ink)
        # brows
        brow_y = eye_y - r * .30
        tilt = {"sad": .10, "determined": -.08, "thinking": .04}.get(expression, 0)
        cv.line([(ex - r * .16 * cv.h / cv.w, brow_y + (tilt if sgn < 0 else -tilt) * r),
                 (ex + r * .16 * cv.h / cv.w, brow_y - (tilt if sgn < 0 else -tilt) * r)], ink, 4)
    # cheeks
    for sgn in (-1, 1):
        cv.circle(cx + sgn * r * .58 * cv.h / cv.w, cy + r * .28, r * .16,
                  fill=(244, 140, 130, 110))
    mouth_y = cy + r * .34
    mw = r * .34 * cv.h / cv.w
    if expression in ("happy", "proud"):
        cv.d.arc([cv.x(cx - mw), cv.y(mouth_y - r * .18), cv.x(cx + mw), cv.y(mouth_y + r * .22)],
                 15, 165, fill=ink, width=max(2, int(5 * cv.u)))
    elif expression == "sad":
        cv.d.arc([cv.x(cx - mw), cv.y(mouth_y), cv.x(cx + mw), cv.y(mouth_y + r * .38)],
                 200, 340, fill=ink, width=max(2, int(5 * cv.u)))
    elif expression == "surprised":
        cv.circle(cx, mouth_y + r * .08, r * .13, fill=(120, 60, 55))
    elif expression == "thinking":
        cv.line([(cx - mw * .6, mouth_y + r * .08), (cx + mw * .6, mouth_y)], ink, 5)
    else:  # calm / determined: gentle smile
        cv.d.arc([cv.x(cx - mw * .8), cv.y(mouth_y - r * .12),
                  cv.x(cx + mw * .8), cv.y(mouth_y + r * .18)],
                 20, 160, fill=ink, width=max(2, int(4 * cv.u)))


def _character(cv, char, entry, cx, ground, scale=1.0):
    """Draw one rounded cartoon character standing on *ground* (y fraction)."""
    pose = entry.get("pose", "stand")
    expr = entry.get("expression", "happy")
    skin, hair = _rgb(char.get("skin", "#F2C49B")), _rgb(char.get("hair", "#2B2118"))
    outfit, accent = _rgb(char.get("outfit", "#E4572E")), _rgb(char.get("color", "#2E86AB"))
    H = .46 * scale                      # character height, fraction of canvas height
    if pose == "sit":
        H *= .78
    hip_y = ground - H * .42
    shoulder_y = ground - H * .78
    head_r = H * .16
    head_cy = ground - H + head_r
    lean = {"run": .035, "walk": .015, "exercise": 0}.get(pose, 0)
    sx = cx + lean                       # shoulder x (lean forward)
    w2x = cv.h / cv.w                    # convert height-fractions to x-fractions

    cv.ellipse(cx, ground + .012, .075 * scale * w2x, .018, fill=(0, 0, 0, 55))  # shadow

    # legs
    leg = _shade(outfit, .72)
    shoe = (60, 50, 55)
    if pose == "sit":
        for sgn in (-1, 1):
            knee = (cx + sgn * .045 * scale * w2x, ground - H * .16)
            cv.line([(cx + sgn * .02 * scale * w2x, hip_y), knee], leg, 26 * scale)
            cv.line([knee, (knee[0], ground - .01)], skin, 20 * scale)
            cv.circle(knee[0], ground - .008, .016 * scale, fill=shoe)
    elif pose in ("walk", "run"):
        swing = .075 if pose == "run" else .045
        for sgn, phase in ((-1, 1), (1, -1)):
            foot = (cx + phase * swing * scale * w2x, ground - (0.05 if phase > 0 and pose == "run" else 0))
            knee = (cx + phase * swing * .5 * scale * w2x, (hip_y + ground) / 2)
            cv.line([(cx + sgn * .018 * scale * w2x, hip_y), knee, foot], leg, 26 * scale)
            cv.circle(foot[0], foot[1] - .006, .016 * scale, fill=shoe)
    elif pose == "exercise":
        for sgn in (-1, 1):  # wide stance / squat
            foot = (cx + sgn * .085 * scale * w2x, ground)
            knee = (cx + sgn * .07 * scale * w2x, ground - H * .20)
            cv.line([(cx + sgn * .02 * scale * w2x, hip_y), knee, foot], leg, 26 * scale)
            cv.circle(foot[0], ground - .006, .016 * scale, fill=shoe)
    else:
        for sgn in (-1, 1):
            foot = (cx + sgn * .038 * scale * w2x, ground)
            cv.line([(cx + sgn * .02 * scale * w2x, hip_y), foot], leg, 26 * scale)
            cv.circle(foot[0], ground - .006, .016 * scale, fill=shoe)

    # torso
    torso_w = .052 * scale * w2x
    cv.rrect((sx - torso_w, shoulder_y, sx + torso_w, hip_y + H * .06), .035 * scale, fill=outfit)
    cv.rrect((sx - torso_w, hip_y - H * .02, sx + torso_w, hip_y + H * .06), .02 * scale,
             fill=_shade(outfit, .8))
    cv.circle(sx, shoulder_y + H * .14, .018 * scale, fill=accent)  # badge / button

    # arms (shoulder -> elbow -> hand), by pose
    arm = outfit
    def draw_arm(sgn, elbow, hand):
        shoulder = (sx + sgn * torso_w * .92, shoulder_y + H * .05)
        cv.line([shoulder, elbow], arm, 23 * scale)
        cv.line([elbow, hand], skin, 18 * scale)
        cv.circle(hand[0], hand[1], .020 * scale, fill=skin)

    L, R = -1, 1
    if pose == "wave":
        draw_arm(L, (sx - .085 * scale * w2x, shoulder_y + H * .22),
                 (sx - .07 * scale * w2x, hip_y))
        draw_arm(R, (sx + .095 * scale * w2x, shoulder_y - H * .10),
                 (sx + .085 * scale * w2x, shoulder_y - H * .30))
    elif pose == "point":
        draw_arm(L, (sx - .085 * scale * w2x, shoulder_y + H * .22),
                 (sx - .07 * scale * w2x, hip_y))
        draw_arm(R, (sx + .10 * scale * w2x, shoulder_y + H * .08),
                 (sx + .17 * scale * w2x, shoulder_y + H * .02))
    elif pose == "exercise":
        for sgn in (L, R):
            draw_arm(sgn, (sx + sgn * .11 * scale * w2x, shoulder_y - H * .08),
                     (sx + sgn * .10 * scale * w2x, shoulder_y - H * .30))
    elif pose == "think":
        draw_arm(L, (sx - .085 * scale * w2x, shoulder_y + H * .22),
                 (sx - .02 * scale * w2x, hip_y - H * .04))
        draw_arm(R, (sx + .09 * scale * w2x, shoulder_y + H * .24),
                 (sx + .035 * scale * w2x, head_cy + head_r * .75))
    elif pose == "carry":
        for sgn in (L, R):
            draw_arm(sgn, (sx + sgn * .09 * scale * w2x, shoulder_y + H * .24),
                     (sx + sgn * .035 * scale * w2x, hip_y - H * .02))
    elif pose in ("walk", "run"):
        swing = .09 if pose == "run" else .055
        draw_arm(L, (sx - swing * scale * w2x, shoulder_y + H * .20),
                 (sx - swing * .6 * scale * w2x, hip_y - H * .02))
        draw_arm(R, (sx + swing * scale * w2x, shoulder_y + H * .20),
                 (sx + swing * .6 * scale * w2x, hip_y - H * .02))
    elif pose == "sit":
        for sgn in (L, R):
            draw_arm(sgn, (sx + sgn * .085 * scale * w2x, shoulder_y + H * .24),
                     (sx + sgn * .06 * scale * w2x, ground - H * .18))
    else:  # stand
        for sgn in (L, R):
            draw_arm(sgn, (sx + sgn * .085 * scale * w2x, shoulder_y + H * .22),
                     (sx + sgn * .075 * scale * w2x, hip_y + H * .02))

    # head + hair
    cv.circle(sx, head_cy, head_r, fill=skin)
    cv.d.pieslice([cv.x(sx) - head_r * cv.h, cv.y(head_cy) - head_r * cv.h,
                   cv.x(sx) + head_r * cv.h, cv.y(head_cy) + head_r * cv.h * 0.30],
                  180, 360, fill=hair)
    cv.circle(sx, head_cy - head_r * .92, head_r * .30, fill=hair)  # tuft / bun
    _face(cv, sx, head_cy + head_r * .08, head_r, expr, skin)


# ------------------------------------------------------------------- cards
def _wrapped(cv, text, cx, cy, max_chars, font, fill, line_gap=1.25, stroke=0):
    lines = []
    for para in str(text).split("\n"):
        lines.extend(textwrap.wrap(para, width=max_chars) or [""])
    line_h = font.size * line_gap if hasattr(font, "size") else 20
    total = line_h * len(lines)
    y = cv.y(cy) - total / 2
    for line in lines:
        cv.d.text((cv.x(cx), y), line, font=font, fill=fill, anchor="ma",
                  stroke_width=stroke, stroke_fill=(30, 30, 50))
        y += line_h
    return (y + total / 2) / cv.h


def draw_scene(story, scene, size=(1920, 1080)):
    palette = PALETTES.get(scene.get("time_of_day", "morning"), PALETTES["morning"])
    if scene.get("setting") == "night":
        palette = PALETTES["night"]
    cv = Canvas(size, palette)
    rng = random.Random(_seed(story, scene))
    if scene.get("setting") in INDOOR:
        _indoor(cv, story, scene, rng)
        ground = .90
    else:
        _outdoor(cv, story, scene, rng)
        ground = .92
    chars = {c["id"]: c for c in story.get("characters", [])}
    entries = scene.get("characters", [])
    n = max(1, len(entries))
    vertical = size[1] > size[0]
    for i, entry in enumerate(entries):
        char = chars.get(entry.get("id"))
        if not char:
            continue
        default_x = .5 if n == 1 else .5 + (i - (n - 1) / 2) * (.30 if not vertical else .34)
        cx = entry.get("x", default_x)
        scale = (1.05 if n == 1 else .95) * (0.72 if vertical else 1.0)
        _character(cv, char, entry, cx, ground, scale)
    prop_xs = [.14, .86, .24, .76]
    for i, prop in enumerate(scene.get("props", [])[:4]):
        base = .94 if scene.get("setting") not in INDOOR else .92
        if vertical:  # shrink props so they don't dominate a 9:16 frame
            overlay = Canvas(size, PALETTES["morning"])
            overlay.img = Image.new("RGBA", size, (0, 0, 0, 0))
            overlay.d = ImageDraw.Draw(overlay.img, "RGBA")
            _draw_prop(overlay, prop, prop_xs[i], base)
            small = overlay.img.resize((int(size[0] * .68), int(size[1] * .68)))
            cv.img.paste(small, (int(size[0] * .16), int(size[1] * .32)), small)
        else:
            _draw_prop(cv, prop, prop_xs[i], base)
    return cv.img


def draw_title_card(story, size=(1920, 1080)):
    scene = dict(story["scenes"][0]) if story.get("scenes") else {}
    img = draw_scene(story, {**scene, "characters": []}, size)
    cv = Canvas(size, PALETTES["morning"])
    cv.img, cv.d = img, ImageDraw.Draw(img, "RGBA")
    cv.d.rectangle([0, 0, cv.w, cv.h], fill=(20, 24, 54, 105))
    kind_label = "A FITNESS-HABIT STORY" if story.get("kind") == "fitness" else "A MORAL STORY"
    _wrapped(cv, kind_label, .5, .30, 40, load_font(int(cv.h * .038)), (255, 220, 140))
    _wrapped(cv, story.get("title", "Untitled"), .5, .50, 22,
             load_font(int(cv.h * .105)), (255, 255, 255), stroke=max(1, int(3 * cv.u)))
    _wrapped(cv, "The Optimist's Pause", .5, .74, 40,
             load_font(int(cv.h * .045), bold=False), (230, 240, 255))
    return cv.img


def draw_end_card(story, size=(1920, 1080)):
    scene = dict(story["scenes"][-1]) if story.get("scenes") else {}
    img = draw_scene(story, {**scene, "characters": []}, size)
    cv = Canvas(size, PALETTES["morning"])
    cv.img, cv.d = img, ImageDraw.Draw(img, "RGBA")
    cv.d.rectangle([0, 0, cv.w, cv.h], fill=(20, 24, 54, 120))
    label = "TODAY'S TAKEAWAY" if story.get("kind") == "fitness" else "THE MORAL OF THE STORY"
    _wrapped(cv, label, .5, .28, 40, load_font(int(cv.h * .038)), (255, 220, 140))
    _wrapped(cv, story.get("moral", ""), .5, .50, 34,
             load_font(int(cv.h * .062)), (255, 255, 255), stroke=max(1, int(2 * cv.u)))
    _wrapped(cv, "Thank you for watching  •  The Optimist's Pause", .5, .78, 48,
             load_font(int(cv.h * .04), bold=False), (230, 240, 255))
    return cv.img


def draw_thumbnail(story, size=(1280, 720)):
    scenes = story.get("scenes", [])
    scene = scenes[len(scenes) // 2] if scenes else {}
    img = draw_scene(story, scene, size)
    cv = Canvas(size, PALETTES["morning"])
    cv.img, cv.d = img, ImageDraw.Draw(img, "RGBA")
    cv.d.rectangle([0, cv.y(.58), cv.w, cv.h], fill=(16, 20, 48, 150))
    _wrapped(cv, story.get("title", "Untitled"), .5, .79, 26,
             load_font(int(cv.h * .105)), (255, 235, 160),
             stroke=max(2, int(4 * cv.u)))
    return cv.img
