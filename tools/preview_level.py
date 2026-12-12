#!/usr/bin/env python3
"""Preview a level on your laptop without the Tiva.

Uses the game's scene builder to preview the level's starting layout.

Run from the repo root:
    python3 -m tools.preview_level        # level 0
    python3 -m tools.preview_level 1      # level 1

Controls (click the game window first):
    Arrow keys            scroll the camera horizontally or vertically
    Q or Escape           quit
"""

import sys

import pygame

from pi.render import Render, RenderObject, SCREEN_WIDTH, SCREEN_HEIGHT
from pi.level import load_level
from pi.main import add_platform_tiles, build_level_scene

SCROLL_SPEED = 4


def main() -> int:
    level_id = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    level = load_level(level_id)
    max_camera_x = max(0, level["width"] - SCREEN_WIDTH)
    max_camera_y = max(0, level["height"] - SCREEN_HEIGHT)

    with Render() as renderer:
        pygame.display.set_caption(f"Level {level_id} preview")
        tivo = RenderObject("tivo_sprites", *level["spawn"], layer=3)
        _, enemies, *_ = build_level_scene(renderer, level_id, tivo)
        add_platform_tiles(renderer, level)
        for enemy, definition, pipe_mouth in enemies:
            if pipe_mouth is not None:
                mouth_y, bottom = pipe_mouth
                enemy.y = mouth_y if bottom else mouth_y - definition["hitbox"][1]
                enemy.visible = True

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
