"""Command line interface:  python -m optimist_pause <command>

Commands: new | validate | render | sample
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import frames, ollama, tts, video
from .schema import estimate_duration, manual_template, normalize_story, slugify, validate_story

TITLE_SECONDS = 2.8
END_SECONDS = 4.5
PRESETS = {"landscape": (1920, 1080), "720p": (1280, 720),
           "shorts": (1080, 1920), "small": (640, 360)}


def _load_story(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    errors = validate_story(data)
    if errors:
        raise SystemExit("Story is not valid:\n- " + "\n- ".join(errors))
    return normalize_story(data)


def _load_config(path):
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    if os.path.exists("config.json"):
        with open("config.json", encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def cmd_new(args) -> int:
    config = _load_config(args.config)
    scenes = args.scenes or max(4, min(14, round((args.minutes or 3) * 2.3)))
    if args.provider == "manual":
        story = manual_template(args.kind, args.topic or "")
    else:
        if not args.topic:
            raise SystemExit("--topic is required (e.g. --topic \"a boy who shares his lunch\")")
        print(f"Asking Ollama ({args.model or config.get('ollama_model', ollama.DEFAULT_MODEL)}) "
              f"for a {args.kind} story with {scenes} scenes ...")
        story = normalize_story(ollama.generate_story(
            topic=args.topic, kind=args.kind, scenes=scenes,
            host=args.host or config.get("ollama_host", ollama.DEFAULT_HOST),
            model=args.model or config.get("ollama_model", ollama.DEFAULT_MODEL),
            language=args.language))
    out = args.out or os.path.join("stories", slugify(story["title"]) + ".json")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(story, fh, indent=2, ensure_ascii=False)
    print(f"Story written to {out}")
    print(f"Next:  python -m optimist_pause render {out}")
    return 0


def cmd_validate(args) -> int:
    with open(args.story, encoding="utf-8") as fh:
        data = json.load(fh)
    errors = validate_story(data)
    if errors:
        print(f"{args.story} is NOT valid:")
        for error in errors:
            print(" -", error)
        return 1
    story = normalize_story(data)
    total = sum(estimate_duration(s) for s in story["scenes"]) + TITLE_SECONDS + END_SECONDS
    print(f"OK: \"{story['title']}\" ({story['kind']}, {len(story['scenes'])} scenes, "
          f"about {total:.0f} seconds of video)")
    return 0


def render_story(story, story_path, out_dir, size=(1920, 1080), fps=30,
                 tts_provider="auto", voice=None, rate=None, music=None,
                 burn_captions=True, preset="medium"):
    video.require_ffmpeg()
    story_dir = os.path.dirname(os.path.abspath(story_path)) if story_path else os.getcwd()
    frames_dir = os.path.join(out_dir, "frames")
    audio_dir = os.path.join(out_dir, "audio")
    clips_dir = os.path.join(out_dir, "clips")
    for d in (out_dir, frames_dir, audio_dir, clips_dir):
        os.makedirs(d, exist_ok=True)

    # 1. frames ------------------------------------------------------------
    segments = []  # dicts: label, image, audio, duration, caption, camera
    title_img = os.path.join(frames_dir, "00-title.png")
    frames.draw_title_card(story, size).save(title_img)
    segments.append({"label": "Title", "image": title_img, "audio": None,
                     "duration": TITLE_SECONDS, "caption": story["title"],
                     "camera": "zoom_in"})
    has_voice = False
    for i, scene in enumerate(story["scenes"], 1):
        image = os.path.join(frames_dir, f"{i:02d}-{scene['id']}.png")
        frames.draw_scene(story, scene, size).save(image)
        audio, warnings = tts.synthesize_scene(scene, story_dir, audio_dir,
                                               provider=tts_provider,
                                               voice=voice, rate=rate)
        for warning in warnings:
            print("  warning:", warning)
        duration = estimate_duration(scene)
        if audio:
            audio_len = tts.ffprobe_duration(audio)
            if audio_len:
                duration = max(duration if scene.get("duration_hint") else 0,
                               audio_len + 0.6)
                has_voice = True
        segments.append({"label": scene.get("chapter") or f"Scene {i}", "image": image, "audio": audio,
                         "duration": duration, "caption": scene.get("caption", ""),
                         "camera": scene.get("camera", "zoom_in")})
    end_img = os.path.join(frames_dir, "99-end.png")
    frames.draw_end_card(story, size).save(end_img)
    segments.append({"label": "The lesson" if story["kind"] == "moral" else "Takeaway",
                     "image": end_img, "audio": None, "duration": END_SECONDS,
                     "caption": story.get("moral", ""), "camera": "zoom_out"})
    frames.draw_thumbnail(story, (1280, 720)).save(os.path.join(out_dir, "thumbnail.png"))

    # 2. subtitles + metadata ---------------------------------------------
    timed, cursor = [], 0.0
    for seg in segments:
        timed.append((cursor, cursor + seg["duration"], seg["caption"]))
        seg["start"] = cursor
        cursor += seg["duration"]
    total = cursor
    with open(os.path.join(out_dir, "captions.srt"), "w", encoding="utf-8") as fh:
        fh.write(video.make_srt(timed))
    with open(os.path.join(out_dir, "captions.ass"), "w", encoding="utf-8") as fh:
        fh.write(video.make_ass(timed, size))
    video.write_metadata(story, [(s["label"], s["start"], s["caption"]) for s in segments],
                         out_dir)
    with open(os.path.join(out_dir, "story.json"), "w", encoding="utf-8") as fh:
        json.dump(story, fh, indent=2, ensure_ascii=False)

    # 3. clips + assembly ---------------------------------------------------
    clip_paths = []
    for i, seg in enumerate(segments):
        clip = os.path.join(clips_dir, f"clip-{i:02d}.mp4")
        print(f"  clip {i + 1}/{len(segments)}: {seg['label']} ({seg['duration']:.1f}s)")
        video.render_clip(seg["image"], seg["audio"], seg["duration"], clip,
                          size, fps=fps, camera=seg["camera"], preset=preset)
        clip_paths.append(clip)
    final = video.assemble(clip_paths, out_dir, total, music_path=music,
                           burn_captions=burn_captions, has_voice=has_voice,
                           preset=preset)
    return final, total


def _size_from_args(args, config):
    if args.width and args.height:
        return (args.width, args.height)
    if args.fast:
        return PRESETS["small"]
    preset = args.preset or config.get("preset", "landscape")
    if preset not in PRESETS:
        raise SystemExit(f"--preset must be one of {sorted(PRESETS)}")
    return PRESETS[preset]


def cmd_render(args) -> int:
    config = _load_config(args.config)
    story = _load_story(args.story)
    out_dir = args.out or os.path.join("outputs", story["slug"])
    size = _size_from_args(args, config)
    print(f"Rendering \"{story['title']}\" at {size[0]}x{size[1]} -> {out_dir}")
    try:
        final, total = render_story(
            story, args.story, out_dir, size=size, fps=args.fps,
            tts_provider=args.tts or config.get("tts_provider", "auto"),
            voice=args.voice or config.get("tts_voice"),
            rate=args.rate or config.get("tts_rate"),
            music=args.music or config.get("music"),
            burn_captions=not args.no_burn_captions,
            preset="veryfast" if args.fast else "medium")
    except video.RenderError as exc:
        raise SystemExit(str(exc))
    print(f"Done: {final}  ({total:.1f} seconds)")
    print(f"Thumbnail: {os.path.join(out_dir, 'thumbnail.png')}")
    print(f"Upload text: {os.path.join(out_dir, 'youtube_metadata.txt')}")
    return 0


def _find_example(name):
    here = os.path.dirname(os.path.abspath(__file__))
    for base in (os.getcwd(), os.path.dirname(here), here):
        path = os.path.join(base, "examples", name)
        if os.path.exists(path):
            return path
    raise SystemExit(f"Could not find examples/{name}; run from the repository folder.")


def cmd_sample(args) -> int:
    name = "five-minute-morning.json" if args.kind == "fitness" else "the-little-lantern.json"
    args.story = _find_example(name)
    if not args.out:
        args.out = os.path.join("outputs", "sample-" + args.kind)
    if args.fast:
        args.tts = args.tts or "silent"
    return cmd_render(args)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="optimist_pause",
        description="The Optimist's Pause video pipeline: compact story JSON in, "
                    "finished YouTube video out.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("new", help="create a story JSON (Ollama or manual template)")
    p.add_argument("--topic", default="")
    p.add_argument("--kind", choices=["moral", "fitness"], default="moral")
    p.add_argument("--minutes", type=float, default=3)
    p.add_argument("--scenes", type=int, default=0)
    p.add_argument("--provider", choices=["ollama", "manual"], default="ollama")
    p.add_argument("--host", default=None, help="Ollama host (default $OLLAMA_HOST or http://localhost:11434)")
    p.add_argument("--model", default=None, help="Ollama model (default $OLLAMA_MODEL or llama3.1)")
    p.add_argument("--language", default="en")
    p.add_argument("--out", default=None)
    p.add_argument("--config", default=None)
    p.set_defaults(func=cmd_new)

    p = sub.add_parser("validate", help="check a story JSON file")
    p.add_argument("story")
    p.set_defaults(func=cmd_validate)

    def add_render_options(p):
        p.add_argument("--out", default=None)
        p.add_argument("--preset", choices=sorted(PRESETS), default=None,
                       help="landscape=1920x1080, 720p, shorts=1080x1920, small=640x360")
        p.add_argument("--width", type=int, default=0)
        p.add_argument("--height", type=int, default=0)
        p.add_argument("--fast", action="store_true",
                       help="small 640x360 quick test render")
        p.add_argument("--fps", type=int, default=30)
        p.add_argument("--tts", choices=["auto", "file", "pyttsx3", "edge", "silent"],
                       default=None)
        p.add_argument("--voice", default=None)
        p.add_argument("--rate", default=None)
        p.add_argument("--music", default=None, help="background music file (mp3/wav)")
        p.add_argument("--no-burn-captions", action="store_true")
        p.add_argument("--config", default=None)

    p = sub.add_parser("render", help="render a story JSON into a video")
    p.add_argument("story")
    add_render_options(p)
    p.set_defaults(func=cmd_render)

    p = sub.add_parser("sample", help="render a bundled sample story")
    p.add_argument("--kind", choices=["moral", "fitness"], default="moral")
    add_render_options(p)
    p.set_defaults(func=cmd_sample)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except FileNotFoundError as exc:
        print(f"File not found: {exc.filename}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"Invalid JSON: {exc}", file=sys.stderr)
        return 2
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
