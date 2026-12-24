"""Unit tests. No network, no ffmpeg required."""
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from optimist_pause import frames, longform, motion, ollama, puppet, video
from optimist_pause.schema import (
    estimate_duration, manual_template, normalize_story, slugify, validate_story,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_example(name):
    with open(os.path.join(ROOT, "examples", name), encoding="utf-8") as fh:
        return json.load(fh)


class TestSchema(unittest.TestCase):
    def test_examples_are_valid(self):
        for name in ("the-little-lantern.json", "five-minute-morning.json"):
            self.assertEqual(validate_story(load_example(name)), [], name)

    def test_manual_template_is_valid(self):
        self.assertEqual(validate_story(manual_template("fitness", "Morning Run")), [])

    def test_missing_fields_reported(self):
        errors = validate_story({"title": "X"})
        self.assertTrue(any("kind" in e for e in errors))
        self.assertTrue(any("scenes" in e for e in errors))

    def test_bad_enums_and_refs_reported(self):
        story = load_example("the-little-lantern.json")
        story["scenes"][0]["setting"] = "moon"
        story["scenes"][0]["characters"] = [{"id": "ghost", "pose": "fly"}]
        story["scenes"][0]["props"] = ["rocket"]
        errors = validate_story(story)
        self.assertTrue(any("setting" in e for e in errors))
        self.assertTrue(any("ghost" in e for e in errors))
        self.assertTrue(any("pose" in e for e in errors))
        self.assertTrue(any("rocket" in e for e in errors))

    def test_bad_colour_reported(self):
        story = load_example("the-little-lantern.json")
        story["characters"][0]["outfit"] = "red"
        self.assertTrue(any("outfit" in e for e in validate_story(story)))

    def test_normalize_fills_defaults(self):
        story = normalize_story({
            "title": "A Test Story!", "kind": "moral", "moral": "Be kind.",
            "characters": [{"id": "a", "name": "A"}],
            "scenes": [{"narration": "Hello world, this is a scene."}] * 3,
        })
        self.assertEqual(story["slug"], "a-test-story")
        self.assertEqual(story["scenes"][0]["id"], "scene-01")
        self.assertEqual(story["scenes"][0]["characters"][0]["pose"], "stand")
        self.assertTrue(story["youtube"]["title"])

    def test_slugify(self):
        self.assertEqual(slugify("The Little Lantern!"), "the-little-lantern")
        self.assertEqual(slugify("  Five--Minute  Morning "), "five-minute-morning")
        self.assertEqual(slugify("!!!"), "untitled-story")

    def test_estimate_duration(self):
        self.assertEqual(estimate_duration({"duration_hint": 9, "narration": "x"}), 9.0)
        short = estimate_duration({"narration": "One two three."})
        long = estimate_duration({"narration": " ".join(["word"] * 47)})
        self.assertGreaterEqual(short, 3.5)
        self.assertGreater(long, short)


class TestCaptions(unittest.TestCase):
    segments = [(0.0, 2.8, "Title"), (2.8, 12.34, "Hello brave new world, "
                 "this caption is long enough to wrap onto a second line surely.")]

    def test_srt(self):
        srt = video.make_srt(self.segments)
        self.assertIn("00:00:00,000 --> 00:00:02,800", srt)
        self.assertIn("00:00:02,800 --> 00:00:12,340", srt)
        self.assertIn("Hello brave new world", srt)

    def test_ass(self):
        ass = video.make_ass(self.segments, (1280, 720))
        self.assertIn("PlayResX: 1280", ass)
        self.assertIn("Dialogue: 0,0:00:02.80,0:00:12.34", ass)

    def test_chapter_time(self):
        self.assertEqual(video.chapter_time(0), "00:00")
        self.assertEqual(video.chapter_time(125), "02:05")
        self.assertEqual(video.chapter_time(3725), "1:02:05")


class TestFrames(unittest.TestCase):
    def test_scene_renders_png(self):
        story = normalize_story(load_example("the-little-lantern.json"))
        img = frames.draw_scene(story, story["scenes"][3], (640, 360))
        self.assertEqual(img.size, (640, 360))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        self.assertGreater(len(buf.getvalue()), 5000)

    def test_vertical_and_cards(self):
        story = normalize_story(load_example("five-minute-morning.json"))
        self.assertEqual(frames.draw_scene(story, story["scenes"][0], (360, 640)).size,
                         (360, 640))
        self.assertEqual(frames.draw_title_card(story, (640, 360)).size, (640, 360))
        self.assertEqual(frames.draw_end_card(story, (640, 360)).size, (640, 360))
        self.assertEqual(frames.draw_thumbnail(story).size, (1280, 720))

    def test_deterministic(self):
        story = normalize_story(load_example("the-little-lantern.json"))
        a = frames.draw_scene(story, story["scenes"][0], (320, 180)).tobytes()
        b = frames.draw_scene(story, story["scenes"][0], (320, 180)).tobytes()
        self.assertEqual(a, b)

    def test_all_settings_and_poses_draw(self):
        story = normalize_story(load_example("the-little-lantern.json"))
        from optimist_pause.schema import POSES, SETTINGS
        for setting in sorted(SETTINGS):
            scene = dict(story["scenes"][0], setting=setting)
            frames.draw_scene(story, scene, (320, 180))
        for pose in sorted(POSES):
            scene = dict(story["scenes"][0])
            scene["characters"] = [{"id": "mira", "pose": pose, "expression": "happy"}]
            frames.draw_scene(story, scene, (320, 180))


class TestOllamaParsing(unittest.TestCase):
    def test_extract_plain(self):
        self.assertEqual(ollama.extract_json('{"a": 1}'), {"a": 1})

    def test_extract_fenced_with_prose(self):
        text = 'Here is your story:\n```json\n{"title": "X {not} braces", "n": [1, 2]}\n```\nEnjoy!'
        self.assertEqual(ollama.extract_json(text)["title"], "X {not} braces")

    def test_extract_rejects_garbage(self):
        with self.assertRaises(ValueError):
            ollama.extract_json("no json here")


class TestMetadata(unittest.TestCase):
    def test_write_metadata(self):
        story = normalize_story(load_example("the-little-lantern.json"))
        with tempfile.TemporaryDirectory() as tmp:
            meta = video.write_metadata(
                story, [("Title", 0.0, ""), ("Scene 1", 2.8, "")], tmp)
            self.assertIn("00:00 Title", meta["description"])
            self.assertIn("00:02 Scene 1", meta["description"])
            self.assertTrue(os.path.exists(os.path.join(tmp, "youtube_metadata.txt")))
            self.assertTrue(os.path.exists(os.path.join(tmp, "youtube_metadata.json")))

    def test_write_metadata_chapters_only_labelled_scenes(self):
        story = normalize_story(load_example("the-little-lantern.json"))
        segments = [("Title", 0.0, ""), ("The alarm", 2.8, ""),
                    ("Scene 2", 15.0, ""), ("Year 1", 90.0, ""),
                    ("Scene 9", 120.0, ""), ("Takeaway", 300.0, "")]
        with tempfile.TemporaryDirectory() as tmp:
            meta = video.write_metadata(story, segments, tmp)
            self.assertEqual([c["label"] for c in meta["chapters"]],
                             ["The alarm", "Year 1", "Takeaway"])
            self.assertEqual(meta["chapters"][0]["time"], "00:00")
            self.assertNotIn("Scene 2", meta["description"])


class TestLongform(unittest.TestCase):
    def test_caption_chunks_short(self):
        chunks = longform.caption_chunks(
            "Same man. Same alarm. One decision, repeated for ten years. "
            "This is you, Arjun, at twenty five, and this morning your "
            "life quietly splits into two roads.")
        self.assertTrue(all(len(c.split()) <= 9 for c in chunks))
        self.assertEqual(" ".join(chunks).split(),
                         ("Same man. Same alarm. One decision, repeated for "
                          "ten years. This is you, Arjun, at twenty five, "
                          "and this morning your life quietly splits into "
                          "two roads.").split())

    def test_build_ass_and_srt(self):
        scenes = [{"narration": "Hello world, this is a test."},
                  {"narration": "Second scene here."}]
        ass, srt = longform.build_ass(scenes, [4.0, 2.0], offset=3.0)
        self.assertIn("Dialogue: 0,0:00:03.00", ass)
        self.assertIn("00:00:03,000 -->", srt)
        self.assertIn("Second scene here.", srt)

    def test_motion_camera_smooth_monotonic_no_jitter(self):
        for index in range(8):
            states = [motion.camera_state(index, p / 200) for p in range(201)]
            for a, b in zip(states, states[1:]):
                # per-frame steps are tiny and never reverse direction
                self.assertLess(abs(b[0] - a[0]), 0.001)
                self.assertLess(abs(b[1] - a[1]), 0.001)
            scales = [st[0] for st in states]
            self.assertTrue(all(x <= y for x, y in zip(scales, scales[1:]))
                            or all(x >= y for x, y in zip(scales, scales[1:])))

    def test_ep01_v2_third_person_narration(self):
        with open(os.path.join(ROOT, "stories", "ep01-five-minutes-v2.json"),
                  encoding="utf-8") as fh:
            story = json.load(fh)
        body = " ".join(s["narration"] for s in story["scenes"][:-2]).lower()
        self.assertNotIn("you are arjun", body)
        self.assertNotIn("this is you", body)
        self.assertIn("arjun", body)

    def test_ep01_frames_mapping_covers_all_scenes(self):
        with open(os.path.join(ROOT, "stories", "ep01-five-minutes.json"),
                  encoding="utf-8") as fh:
            story = json.load(fh)
        with open(os.path.join(ROOT, "stories", "ep01-frames.json"),
                  encoding="utf-8") as fh:
            frame_map = json.load(fh)["frames"]
        self.assertEqual(sorted(frame_map, key=int),
                         [str(i) for i in range(1, len(story["scenes"]) + 1)])

    def test_puppet_walk_pose_antiphase_and_smooth(self):
        import math
        prev = None
        for i in range(241):
            pose = puppet.walk_pose(i / 24)
            # legs/arms swing in anti-phase
            self.assertAlmostEqual(pose["leg_l"], -pose["leg_r"], places=6)
            self.assertAlmostEqual(pose["arm_l"], -pose["arm_r"], places=6)
            self.assertGreaterEqual(pose["lift_l"], 0)
            self.assertLessEqual(pose["bob"], 0)
            if prev is not None:  # per-frame joint steps tiny -> no jitter
                for k in ("leg_l", "arm_r", "head"):
                    self.assertLess(abs(pose[k] - prev[k]), 6.0)
            prev = pose
        # periodic: one full cycle returns to start
        a = puppet.walk_pose(0.0)
        b = puppet.walk_pose(1 / 1.55)
        self.assertAlmostEqual(a["leg_l"], b["leg_l"], places=5)

    def test_puppet_gesture_envelope(self):
        self.assertEqual(puppet.envelope(0, 1, 2, 3, 4), 0.0)
        self.assertEqual(puppet.envelope(2.5, 1, 2, 3, 4), 1.0)
        self.assertEqual(puppet.envelope(5, 1, 2, 3, 4), 0.0)
        vals = [puppet.envelope(t / 24, 1, 2, 3, 4) for t in range(97)]
        self.assertTrue(all(0 <= v <= 1 for v in vals))

    def test_puppet_rigs_have_all_parts(self):
        for rig in puppet.WALK_RIGS.values():
            for part in ("head", "torso", "arm_l", "arm_r",
                         "leg_l", "leg_r", "ground"):
                self.assertIn(part, rig)


if __name__ == "__main__":
    unittest.main()
