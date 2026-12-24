"""Generate a compact story JSON with a local Ollama model (stdlib only).

Ollama does the creative writing on Sankareswaran's own Windows PC, so a
new video costs zero Muse tokens.  The model is asked for JSON only, the
result is schema-validated, and one automatic repair retry is attempted.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from .schema import CAMERAS, EXPRESSIONS, MOODS, POSES, PROPS, SETTINGS, TIMES, validate_story

DEFAULT_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "llama3.1")

SYSTEM_PROMPT = """You write short original animated stories for the YouTube channel
"The Optimist's Pause" (moral stories and fitness-habit stories for all ages).
Reply with ONE valid JSON object only. No markdown, no explanation, no code fences.
Keep narration warm, simple and spoken aloud. Each scene narration is 25-45 words."""


def schema_hint(kind: str, scenes: int) -> str:
    return f"""Return JSON with exactly this shape:
{{
 "title": "short title",
 "kind": "{kind}",
 "language": "en",
 "moral": "one sentence lesson/takeaway",
 "youtube": {{"title": "...", "description": "2-3 sentences", "tags": ["...", "..."]}},
 "characters": [
   {{"id": "hero", "name": "Name", "role": "main character",
     "color": "#2E86AB", "skin": "#F2C49B", "hair": "#2B2118", "outfit": "#E4572E"}}
 ],
 "scenes": [
   {{"id": "scene-01", "narration": "25-45 words spoken aloud",
     "setting": "one of {sorted(SETTINGS)}",
     "time_of_day": "one of {sorted(TIMES)}",
     "mood": "one of {sorted(MOODS)}",
     "characters": [{{"id": "hero", "pose": "one of {sorted(POSES)}",
                      "expression": "one of {sorted(EXPRESSIONS)}"}}],
     "props": ["zero to two of {sorted(PROPS)}"],
     "camera": "one of {sorted(CAMERAS)}"}}
 ]
}}
Rules: exactly {scenes} scenes; 2-3 characters with unique ids; every scene
character id must exist in characters; colours are #RRGGBB; vary settings,
poses and expressions; the last scene shows the happy result of the lesson."""


def extract_json(text: str) -> dict:
    """Pull the first JSON object out of an LLM reply (fences/prose tolerated)."""
    if not text:
        raise ValueError("empty response from model")
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
    start = cleaned.find("{")
    if start < 0:
        raise ValueError("no JSON object found in model response")
    depth, in_string, escape = 0, False, False
    for i in range(start, len(cleaned)):
        ch = cleaned[i]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return json.loads(cleaned[start:i + 1])
    raise ValueError("unbalanced JSON object in model response")


def _generate(host: str, model: str, prompt: str, timeout: int = 600) -> str:
    payload = json.dumps({
        "model": model,
        "system": SYSTEM_PROMPT,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.7},
    }).encode("utf-8")
    request = urllib.request.Request(
        host.rstrip("/") + "/api/generate", data=payload,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"Could not reach Ollama at {host} ({exc}).\n"
            "Start the Ollama app, then run:  ollama pull " + model + "\n"
            "Check it works with:  ollama list") from exc
    return data.get("response", "")


def generate_story(topic: str, kind: str = "moral", scenes: int = 7,
                   host: str = DEFAULT_HOST, model: str = DEFAULT_MODEL,
                   language: str = "en") -> dict:
    kind_label = "fitness-habit" if kind == "fitness" else "moral"
    prompt = (f"Write a {kind_label} story about: {topic}\n"
              f"Language: {language}. Scenes: {scenes}.\n" + schema_hint(kind, scenes))
    raw = _generate(host, model, prompt)
    story = extract_json(raw)
    errors = validate_story(story)
    if errors:  # one repair retry, showing the model its own mistakes
        repair = (prompt + "\n\nYour previous JSON had these problems:\n- " +
                  "\n- ".join(errors) + "\nPrevious JSON:\n" + json.dumps(story) +
                  "\nReturn the corrected JSON object only.")
        story = extract_json(_generate(host, model, repair))
        errors = validate_story(story)
        if errors:
            raise RuntimeError("Ollama story still invalid after repair retry:\n- " +
                               "\n- ".join(errors))
    return story
