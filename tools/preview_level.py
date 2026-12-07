#!/usr/bin/env python3
"""Preview a level on your laptop without the Tiva.

Draws the background and the level's solids using the real Pi renderer
(pi/render.py + pi/level.py), so what you see here is what the Pi draws.

Run from the repo root:
    python3 -m tools.preview_level        # level 0
    python3 -m tools.preview_level 1      # level 1

Controls (click the game window first):
    Left / Right arrows   scroll the camera
    Q or Escape           quit
"""

import sys

import pygame

from pi.render import Render, RenderObject, SCREEN_WIDTH, SCREEN_HEIGHT
from pi.level import add_level_tiles, load_level, add_custom_pipe_tiles

SCROLL_SPEED = 4


def main() -> int:
    level_id = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    level = load_level(level_id)
    max_camera_x = max(0, level["width"] - SCREEN_WIDTH)
    max_camera_y = max(0, level["height"] - SCREEN_HEIGHT)

    with Render() as renderer:
        pygame.display.set_caption(f"Level {level_id} preview")
        level_object = RenderObject("backgrounds", 0, 0, layer=1)
        level_object.set_sprite(level_id)
        renderer.add_object(level_object)

        add_level_tiles(renderer, level)
        add_level_tiles(renderer, {
            "solids": [
                {
                    "rect": block["rect"],
                    "sprite": "question_block" if block["kind"] == "question" else "brick",
                }
                for block in level.get("reward_blocks", [])
                if block["kind"] in ("question", "brick")
            ]
        })

        for pipe in level.get("pipes", []):
            if "tiles" in pipe:
                add_custom_pipe_tiles(renderer, pipe)
                continue

            if pipe.get("mouth") != "top":
                continue

            x, y, _, height = pipe["rect"]
            tiles = [
                {"rect": [x, y, 16, 16], "sprite": "pipe_top_mouth_left"},
                {"rect": [x + 16, y, 16, 16], "sprite": "pipe_top_mouth_right"},
            ]
            for tile_y in range(y + 16, y + height, 16):
                tiles.extend(
                    [
                        {"rect": [x, tile_y, 16, 16], "sprite": "pipe_body_vertical_left"},
                        {"rect": [x + 16, tile_y, 16, 16], "sprite": "pipe_body_vertical_right"},
                    ]
                )
                add_level_tiles(renderer, {"solids": tiles})

        camera_x = 0
        camera_y = 0
        running = True
        while running:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN and event.key in (pygame.K_q, pygame.K_ESCAPE):
                    running = False

            keys = pygame.key.get_pressed()
            if keys[pygame.K_LEFT]:
                camera_x -= SCROLL_SPEED
            if keys[pygame.K_RIGHT]:
                camera_x += SCROLL_SPEED
            if keys[pygame.K_UP]:
                camera_y -= SCROLL_SPEED
            if keys[pygame.K_DOWN]:
                camera_y += SCROLL_SPEED

            camera_x = max(0, min(camera_x, max_camera_x))
            camera_y = max(0, min(camera_y, max_camera_y))

            renderer.camera.set_position(camera_x, camera_y)
            renderer.draw()
            renderer.tick(60)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
