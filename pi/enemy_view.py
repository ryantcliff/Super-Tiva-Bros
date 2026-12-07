#!/usr/bin/env python3
"""Picks which sprite frame an enemy shows. Frame numbers come from the
"animations" block in config/enemy_types.json, and are positions in the enemy's
sprite folder sorted by file name (the same order RenderObject loads them in)."""

from .game_protocol import EnemyState

ANIMATION_FRAME_TICKS = 8  # same walk speed as Tivo (player_view.py)
SQUASH_FRAMES = 30         # how long a defeated enemy stays on screen (~0.5 s)


def select_enemy_sprite(enemy_def: dict, state: EnemyState, sequence: int) -> int:
    animations = enemy_def["animations"]
    stationary = enemy_def["movement"]["speed"] == 0

    if not state.alive:
        return animations.get("dead", animations["idle"])[0]
    if stationary:
        return animations["idle"][0]

    frames = animations["walk_right"] if state.facing_right else animations["walk_left"]
    return frames[(sequence // ANIMATION_FRAME_TICKS) % len(frames)]


def has_dead_frame(enemy_def: dict) -> bool:
    return "dead" in enemy_def["animations"]
