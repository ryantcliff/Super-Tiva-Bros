#!/usr/bin/env python3

import json
import unittest
from pathlib import Path

from pi.enemy_view import select_enemy_sprite, ANIMATION_FRAME_TICKS
from pi.game_protocol import EnemyState, ENEMY_FLAG_ALIVE, ENEMY_FLAG_FACING_RIGHT

ROOT = Path(__file__).resolve().parents[1]
ENEMY_TYPES = json.loads((ROOT / "config" / "enemy_types.json").read_text())["types"]
SPRITES = ROOT / "pi" / "assets" / "sprites"

ALIVE_LEFT = EnemyState(0, 0, ENEMY_FLAG_ALIVE)
ALIVE_RIGHT = EnemyState(0, 0, ENEMY_FLAG_ALIVE | ENEMY_FLAG_FACING_RIGHT)
DEAD = EnemyState(0, 0, 0)


def sprite_files(enemy_def):
    """Same order RenderObject loads them in: sorted by file name."""
    return sorted(p.name for p in (SPRITES / enemy_def["sprite"]["folder"]).iterdir())


class EnemyViewTests(unittest.TestCase):
    def test_arduino_frames_match_files(self):
        arduino = ENEMY_TYPES["arduino"]
        files = sprite_files(arduino)
        pick = lambda state, seq: files[select_enemy_sprite(arduino, state, seq)]

        self.assertIn("left", pick(ALIVE_LEFT, 0))
        self.assertIn("left", pick(ALIVE_LEFT, ANIMATION_FRAME_TICKS))
        self.assertNotEqual(pick(ALIVE_LEFT, 0), pick(ALIVE_LEFT, ANIMATION_FRAME_TICKS))
        self.assertIn("right", pick(ALIVE_RIGHT, 0))
        self.assertIn("dead", pick(DEAD, 0))

    def test_stationary_enemy_stays_idle(self):
        esp = ENEMY_TYPES["esp"]
        files = sprite_files(esp)
        for seq in range(0, 40, 4):
            self.assertIn("idle", files[select_enemy_sprite(esp, ALIVE_RIGHT, seq)])

    def test_every_animation_frame_exists(self):
        for name, enemy_def in ENEMY_TYPES.items():
            count = len(sprite_files(enemy_def))
            for animation, frames in enemy_def["animations"].items():
                for frame in frames:
                    self.assertLess(frame, count, f"{name} {animation} frame {frame}")


if __name__ == "__main__":
    unittest.main()
