"""Flat 2D rig tests: no network, no ffmpeg."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from optimist_pause import flat2d

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestFlat2D(unittest.TestCase):
    def test_all_poses_expressions_render(self):
        for pose in flat2d.POSES:
            for expr in flat2d.EXPRESSIONS:
                spr = flat2d.draw_character("meera", pose, expr, t=0.7,
                                            height=400, facing=1)
                self.assertEqual(spr.mode, "RGBA")
                self.assertGreater(spr.width, 100)
                self.assertIsNotNone(spr.getbbox(), f"{pose}/{expr} empty")

    def test_family_variants_render(self):
        for char in flat2d.CHARACTERS:
            spr = flat2d.draw_character(char, "walk", "smile", t=0.4,
                                        height=400, facing=-1)
            self.assertIsNotNone(spr.getbbox(), char)

    def test_scene_frame_size_and_backgrounds(self):
        for bg in ("kitchen", "dining"):
            frame = flat2d.render_scene_frame(
                {"background": bg, "actors": [
                    {"char": "meera", "pose": "serve", "expression": "sad",
                     "x": 540, "ground": 1560, "height": 1000}]},
                1.0, 5.0, caption="Hello world")
            self.assertEqual(frame.size, (flat2d.W, flat2d.H))

    def test_caption_chunks(self):
        chunks = flat2d.caption_chunks("One two three. Four five six seven eight.")
        self.assertTrue(all(len(c.split()) <= 7 for c in chunks))
        self.assertIn("three.", chunks[0])

    def test_a1_story_valid(self):
        story = json.load(open(os.path.join(
            ROOT, "stories", "test-a1-meera.json"), encoding="utf-8"))
        words = sum(len(s["narration"].split()) for s in story["scenes"])
        self.assertTrue(90 <= words <= 140, words)
        for scene in story["scenes"]:
            for actor in scene["actors"]:
                self.assertIn(actor["char"], flat2d.CHARACTERS)
                self.assertIn(actor["pose"], flat2d.POSES)
                self.assertIn(actor["expression"], flat2d.EXPRESSIONS)


if __name__ == "__main__":
    unittest.main()
