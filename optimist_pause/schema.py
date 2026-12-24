"""Story JSON schema: validation, defaults and small helpers.

The story JSON is the *only* thing an LLM (Muse or local Ollama) has to
produce.  Everything else in this package turns that compact JSON into a
finished video deterministically, which is what keeps token use tiny.
"""
from __future__ import annotations

import copy
import re

KINDS = {"moral", "fitness"}
SETTINGS = {
    "village", "home", "school", "park", "forest", "kitchen", "gym",
    "street", "river", "mountain", "night", "garden", "beach", "market",
}
TIMES = {"dawn", "morning", "noon", "afternoon", "sunset", "night"}
MOODS = {"happy", "calm", "sad", "hopeful", "determined", "funny", "serious", "proud"}
POSES = {"stand", "walk", "run", "sit", "point", "wave", "exercise", "think", "carry"}
EXPRESSIONS = {"happy", "sad", "thinking", "determined", "surprised", "calm", "proud"}
PROPS = {
    "book", "plant", "ball", "dumbbell", "bicycle", "lantern", "basket",
    "bottle", "umbrella", "kite", "cup", "clock", "mat", "apple", "lamp",
}
CAMERAS = {"static", "zoom_in", "zoom_out", "pan_left", "pan_right"}

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return slug or "untitled-story"


def _is_color(value) -> bool:
    return isinstance(value, str) and bool(_HEX.match(value))


def validate_story(data) -> list[str]:
    """Return a list of human-readable problems (empty list == valid)."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["story must be a JSON object"]

    for field in ("title", "kind", "moral", "characters", "scenes"):
        if field not in data or data[field] in ("", None, []):
            errors.append(f"missing or empty required field: {field}")

    if data.get("kind") not in KINDS:
        errors.append(f"kind must be one of {sorted(KINDS)}, got {data.get('kind')!r}")

    chars = data.get("characters") or []
    char_ids: set[str] = set()
    if not isinstance(chars, list):
        errors.append("characters must be a list")
        chars = []
    for i, c in enumerate(chars):
        where = f"characters[{i}]"
        if not isinstance(c, dict):
            errors.append(f"{where} must be an object")
            continue
        for f in ("id", "name"):
            if not c.get(f):
                errors.append(f"{where}.{f} is required")
        if c.get("id") in char_ids:
            errors.append(f"duplicate character id: {c.get('id')!r}")
        char_ids.add(c.get("id"))
        for f in ("color", "skin", "hair", "outfit"):
            if f in c and not _is_color(c[f]):
                errors.append(f"{where}.{f} must be a #RRGGBB colour, got {c[f]!r}")

    scenes = data.get("scenes") or []
    if not isinstance(scenes, list):
        errors.append("scenes must be a list")
        scenes = []
    if isinstance(scenes, list) and not (3 <= len(scenes) <= 90):
        errors.append(f"scenes should contain 3-90 scenes, got {len(scenes)}")
    for i, s in enumerate(scenes):
        where = f"scenes[{i}]"
        if not isinstance(s, dict):
            errors.append(f"{where} must be an object")
            continue
        if not str(s.get("narration", "")).strip():
            errors.append(f"{where}.narration is required")
        if s.get("setting", "village") not in SETTINGS:
            errors.append(f"{where}.setting must be one of {sorted(SETTINGS)}, got {s.get('setting')!r}")
        if s.get("time_of_day", "morning") not in TIMES:
            errors.append(f"{where}.time_of_day must be one of {sorted(TIMES)}, got {s.get('time_of_day')!r}")
        if s.get("mood", "calm") not in MOODS:
            errors.append(f"{where}.mood must be one of {sorted(MOODS)}, got {s.get('mood')!r}")
        if s.get("camera", "zoom_in") not in CAMERAS:
            errors.append(f"{where}.camera must be one of {sorted(CAMERAS)}, got {s.get('camera')!r}")
        for p in s.get("props", []) or []:
            if p not in PROPS:
                errors.append(f"{where}.props contains unknown prop {p!r}; allowed: {sorted(PROPS)}")
        for j, entry in enumerate(s.get("characters", []) or []):
            if isinstance(entry, str):
                entry = {"id": entry}
            if not isinstance(entry, dict) or not entry.get("id"):
                errors.append(f"{where}.characters[{j}] must be an id string or object with id")
                continue
            if char_ids and entry["id"] not in char_ids:
                errors.append(f"{where}.characters[{j}].id {entry['id']!r} is not a defined character")
            if entry.get("pose", "stand") not in POSES:
                errors.append(f"{where}.characters[{j}].pose must be one of {sorted(POSES)}")
            if entry.get("expression", "happy") not in EXPRESSIONS:
                errors.append(f"{where}.characters[{j}].expression must be one of {sorted(EXPRESSIONS)}")
            x = entry.get("x")
            if x is not None and not (isinstance(x, (int, float)) and 0.05 <= x <= 0.95):
                errors.append(f"{where}.characters[{j}].x must be between 0.05 and 0.95")
        d = s.get("duration_hint")
        if d is not None and not (isinstance(d, (int, float)) and 2 <= d <= 60):
            errors.append(f"{where}.duration_hint must be seconds between 2 and 60")

    yt = data.get("youtube") or {}
    if yt and not isinstance(yt, dict):
        errors.append("youtube must be an object")
    elif isinstance(yt, dict) and "tags" in yt and not isinstance(yt["tags"], list):
        errors.append("youtube.tags must be a list of strings")
    return errors


_DEFAULT_COLORS = [
    ("#2E86AB", "#F2C49B", "#2B2118", "#E4572E"),
    ("#7FB069", "#C68642", "#141414", "#F2C14E"),
    ("#9B5DE5", "#FFDBAC", "#5C3317", "#00BBF9"),
    ("#EF476F", "#8D5524", "#000000", "#06D6A0"),
]


def normalize_story(data: dict) -> dict:
    """Deep-copy *data* and fill every optional field with a sane default."""
    story = copy.deepcopy(data)
    story.setdefault("language", "en")
    story["slug"] = slugify(story.get("slug") or story.get("title", "untitled-story"))
    yt = story.setdefault("youtube", {})
    yt.setdefault("title", story.get("title", "Untitled"))
    yt.setdefault("description", story.get("moral", ""))
    yt.setdefault("tags", ["moral story", "animated story", "the optimist's pause"])

    for i, c in enumerate(story.get("characters", [])):
        color, skin, hair, outfit = _DEFAULT_COLORS[i % len(_DEFAULT_COLORS)]
        c.setdefault("role", "friend")
        c.setdefault("color", color)
        c.setdefault("skin", skin)
        c.setdefault("hair", hair)
        c.setdefault("outfit", outfit)

    for i, s in enumerate(story.get("scenes", [])):
        s.setdefault("id", f"scene-{i + 1:02d}")
        s.setdefault("caption", s.get("narration", ""))
        s.setdefault("setting", "village")
        s.setdefault("time_of_day", "morning")
        s.setdefault("mood", "calm")
        s.setdefault("camera", "zoom_in")
        s.setdefault("props", [])
        entries = []
        for entry in s.get("characters", []) or []:
            if isinstance(entry, str):
                entry = {"id": entry}
            entry.setdefault("pose", "stand")
            entry.setdefault("expression", "happy")
            entries.append(entry)
        if not entries and story.get("characters"):
            entries = [{"id": story["characters"][0]["id"], "pose": "stand",
                        "expression": "happy"}]
        s["characters"] = entries
    return story


def estimate_duration(scene: dict) -> float:
    """Seconds for a scene with no audio: hint, else narration word count."""
    if scene.get("duration_hint"):
        return float(scene["duration_hint"])
    words = len(str(scene.get("narration", "")).split())
    return max(3.5, min(30.0, words / 2.35 + 0.8))  # ~141 wpm + a breath


def manual_template(kind: str = "moral", topic: str = "") -> dict:
    title = topic.strip().title() if topic.strip() else "My New Story"
    return normalize_story({
        "title": title,
        "kind": kind if kind in KINDS else "moral",
        "language": "en",
        "moral": "Write the one-line lesson or takeaway here.",
        "youtube": {
            "title": f"{title} | The Optimist's Pause",
            "description": "Write the YouTube description here.",
            "tags": ["moral story", "animated story", "the optimist's pause"],
        },
        "characters": [
            {"id": "hero", "name": "Hero", "role": "main character",
             "color": "#2E86AB", "skin": "#F2C49B", "hair": "#2B2118", "outfit": "#E4572E"},
            {"id": "friend", "name": "Friend", "role": "friend",
             "color": "#7FB069", "skin": "#C68642", "hair": "#141414", "outfit": "#F2C14E"},
        ],
        "scenes": [
            {"id": "scene-01", "narration": "Replace this with the opening narration.",
             "setting": "village", "time_of_day": "morning", "mood": "hopeful",
             "characters": [{"id": "hero", "pose": "walk", "expression": "happy"}],
             "props": [], "camera": "zoom_in"},
            {"id": "scene-02", "narration": "Replace this with the middle of the story, where the problem appears.",
             "setting": "park", "time_of_day": "afternoon", "mood": "serious",
             "characters": [{"id": "hero", "pose": "think", "expression": "thinking"},
                            {"id": "friend", "pose": "point", "expression": "calm"}],
             "props": ["plant"], "camera": "pan_right"},
            {"id": "scene-03", "narration": "Replace this with the happy ending and the lesson learned.",
             "setting": "village", "time_of_day": "sunset", "mood": "happy",
             "characters": [{"id": "hero", "pose": "wave", "expression": "proud"},
                            {"id": "friend", "pose": "stand", "expression": "happy"}],
             "props": ["lantern"], "camera": "zoom_out"},
        ],
    })
