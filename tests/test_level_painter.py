import json
import tempfile
import unittest
from pathlib import Path

from tools.level_painter_model import Brush, LevelDocument


class LevelPainterTests(unittest.TestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.path = Path(temp_dir.name) / "world_test.json"
        self.level = {
            "id": 0, "symbol": "TEST", "name": "Test", "width": 128, "height": 96,
            "spawn": [0, 15], "background": "backgrounds",
            "solids": [{"rect": [0, 63, 96, 16], "sprite": "ground"}],
            "pipes": [{"id": "pipe", "kind": "phony", "mouth": "top", "rect": [96, 47, 32, 32]}],
            "goal": None, "notes": {"author_data": True},
        }
        self.path.write_text(json.dumps(self.level), encoding="utf-8")
        self.doc = LevelDocument(self.path)

    def test_grid_and_rectangle_preserve_world_alignment(self):
        self.assertEqual(self.doc.snap((24, 40)), (16, 31))
        self.doc.paint(Brush("solids", "brick"), (16, 31), (48, 47))
        self.assertEqual(self.doc.data["solids"][-1], {"rect": [16, 31, 48, 32], "sprite": "brick"})

    def test_redo_restores_an_undone_stroke_and_new_strokes_clear_redo(self):
        self.doc.begin_edit()
        self.assertTrue(self.doc.paint(Brush("solids", "brick"), (16, 31)))
        self.doc.end_edit()
        self.assertTrue(self.doc.undo())
        self.assertFalse(self.doc.dirty)
        self.assertTrue(self.doc.redo())
        self.assertEqual(self.doc.data["solids"][-1]["rect"], [16, 31, 16, 16])

        self.assertTrue(self.doc.undo())
        self.doc.begin_edit()
        self.assertTrue(self.doc.paint(Brush("solids", "brick"), (32, 31)))
        self.doc.end_edit()
        self.assertFalse(self.doc.redo())
        self.assertEqual(self.doc.data["solids"][-1]["rect"], [32, 31, 16, 16])

    def test_erase_one_tile_from_long_ground_and_undo(self):
        self.doc.begin_edit()
        self.doc.erase("solids", (34, 68))
        self.doc.end_edit()
        self.assertEqual([row["rect"] for row in self.doc.data["solids"]], [[0, 63, 32, 16], [48, 63, 48, 16]])
        self.doc.undo()
        self.assertEqual(self.doc.data, self.level)

    def test_save_validates_without_changing_unedited_level_data(self):
        self.doc.paint(Brush("reward_blocks", "question", "led"), (16, 31))
        self.doc.paint(Brush("items", "led"), (32, 31))
        self.doc.paint(Brush("enemies", "arduino"), (48, 31))
        self.doc.save()
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        for key, value in self.level.items():
            self.assertEqual(saved[key], value)
        self.assertEqual(saved["reward_blocks"], [{"kind": "question", "rect": [16, 31, 16, 16], "reward": "led"}])
        self.assertEqual(saved["items"], [{"type": "led", "rect": [32, 31, 16, 16]}])
        self.assertEqual(saved["enemies"], [{"type": "arduino", "x": 48, "y": 31}])

    def test_save_preserves_external_edits_and_rejects_invalid_data(self):
        original = self.path.read_bytes()
        self.doc.data["solids"][0]["rect"][1] = -1
        with self.assertRaises(ValueError):
            self.doc.save()
        self.assertEqual(self.path.read_bytes(), original)
        self.doc.data["solids"][0]["rect"][1] = 63
        self.doc.paint(Brush("items", "led"), (32, 31))
        self.path.write_bytes(original + b"\n")
        with self.assertRaisesRegex(ValueError, "outside the editor"):
            self.doc.save()
        self.assertEqual(self.path.read_bytes(), original + b"\n")

    def test_underground_brushes_save_a_solid_and_a_working_reward_brick(self):
        self.assertTrue(self.doc.paint(Brush("solids", "underground_chiseled_block"), (16, 31)))
        self.assertTrue(self.doc.paint(Brush("reward_blocks", "underground_brick", "battery"), (32, 31)))
        self.doc.save()
        saved = json.loads(self.path.read_bytes())
        self.assertEqual(saved["solids"][-1], {"rect": [16, 31, 16, 16], "sprite": "underground_chiseled_block"})
        self.assertEqual(saved["reward_blocks"], [
            {"kind": "brick", "rect": [32, 31, 16, 16], "reward": "battery", "sprite": "underground_brick"},
        ])

    def test_pico_brush_preserves_top_departure_and_bottom_arrival(self):
        pipes = [
            {"id": "out", "kind": "departure", "rect": [32, 32, 32, 16], "mouth": "top", "exit": "in"},
            {"id": "in", "kind": "arrival", "rect": [80, 48, 32, 16], "mouth": "bottom"},
        ]
        self.doc.data["pipes"] = pipes
        pico = Brush("enemies", "pico")
        self.assertEqual(self.doc.brush_rect(pico, (34, 32)), (40, 16, 16, 16))
        self.assertEqual(self.doc.brush_rect(pico, (62, 32)), (40, 16, 16, 16))
        self.assertIsNone(self.doc.brush_rect(pico, (1, 1)))
        self.assertTrue(self.doc.paint(pico, (46, 32)))
        self.assertTrue(self.doc.paint(pico, (91, 63)))
        self.assertFalse(self.doc.paint(pico, (91, 63)))
        self.doc.save()
        saved = json.loads(self.path.read_bytes())
        self.assertEqual(saved["pipes"], pipes)
        self.assertEqual(saved["enemies"], [{"type": "pico", "pipe": "out"}, {"type": "pico", "pipe": "in"}])
        self.assertTrue(self.doc.erase_pico((91, 63)))
        self.assertEqual(self.doc.data["enemies"], [{"type": "pico", "pipe": "out"}])
