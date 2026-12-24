"""Narration audio: pluggable and never fatal.

Order of preference (provider="auto"):
  1. a pre-recorded file for the scene (story ``audio`` field, or
     ``assets/<scene-id>.wav|mp3|m4a`` next to the story JSON)
  2. pyttsx3  (offline; uses Windows SAPI voices on Windows)
  3. edge-tts (optional, needs internet, nicer voices)
  4. silence  (timed scenes; the render still succeeds)

Missing TTS only ever produces a warning, never a failed render.
"""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys

AUDIO_EXTS = (".wav", ".mp3", ".m4a", ".ogg")


def ffprobe_duration(path) -> float | None:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe or not path or not os.path.exists(path):
        return None
    try:
        out = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", str(path)],
            capture_output=True, text=True, timeout=30, check=True)
        return float(out.stdout.strip())
    except (subprocess.SubprocessError, ValueError):
        return None


def find_prerecorded(scene, story_dir):
    """Return a pre-recorded audio path for this scene, or None."""
    candidates = []
    if scene.get("audio"):
        candidates.append(os.path.join(story_dir, scene["audio"]))
    for ext in AUDIO_EXTS:
        candidates.append(os.path.join(story_dir, "assets", f"{scene.get('id')}{ext}"))
        candidates.append(os.path.join(story_dir, f"{scene.get('id')}{ext}"))
    for path in candidates:
        if os.path.exists(path):
            return path
    return None


def _pyttsx3(text, out_path, voice=None, rate=None):
    import pyttsx3  # optional dependency
    engine = pyttsx3.init()
    if rate:
        engine.setProperty("rate", int(rate))
    if voice:
        for v in engine.getProperty("voices"):
            if voice.lower() in (v.name or "").lower() or voice.lower() in (v.id or "").lower():
                engine.setProperty("voice", v.id)
                break
    engine.save_to_file(text, out_path)
    engine.runAndWait()
    engine.stop()
    if not (os.path.exists(out_path) and os.path.getsize(out_path) > 0):
        raise RuntimeError("pyttsx3 produced no audio file")


def _edge_tts(text, out_path, voice=None, rate=None):
    voice = voice or "en-IN-NeerjaNeural"
    cmd = [sys.executable, "-m", "edge_tts", "--voice", voice,
           "--text", text, "--write-media", out_path]
    if rate:
        cmd += [f"--rate={rate}"]
    subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=180)
    if not (os.path.exists(out_path) and os.path.getsize(out_path) > 0):
        raise RuntimeError("edge-tts produced no audio file")


def synthesize_scene(scene, story_dir, work_dir, provider="auto",
                     voice=None, rate=None):
    """Return (audio_path_or_None, [warnings]).  None means silent scene."""
    warnings: list[str] = []
    provider = (provider or "auto").lower()

    if provider in ("auto", "file"):
        found = find_prerecorded(scene, story_dir)
        if found:
            return found, warnings
        if provider == "file":
            warnings.append(f"{scene.get('id')}: no pre-recorded audio found; using silence")
            return None, warnings
    if provider == "silent":
        return None, warnings

    os.makedirs(work_dir, exist_ok=True)
    text = str(scene.get("narration", "")).strip()

    attempts = []
    if provider in ("auto", "pyttsx3"):
        attempts.append(("pyttsx3", _pyttsx3, ".wav"))
    if provider in ("auto", "edge"):
        attempts.append(("edge-tts", _edge_tts, ".mp3"))

    for name, fn, ext in attempts:
        module = "pyttsx3" if name == "pyttsx3" else "edge_tts"
        if importlib.util.find_spec(module) is None:
            if provider != "auto":
                warnings.append(f"{name} is not installed (pip install -r requirements-tts.txt); "
                                "falling back to silence")
            continue
        out_path = os.path.join(work_dir, f"{scene.get('id')}{ext}")
        try:
            fn(text, out_path, voice=voice, rate=rate)
            return out_path, warnings
        except Exception as exc:  # TTS must never kill a render
            warnings.append(f"{scene.get('id')}: {name} failed ({exc}); trying next option")

    if provider == "auto":
        warnings.append("no TTS available (pyttsx3/edge-tts not installed or failed); "
                        "rendering with silent timed scenes")
    return None, warnings
