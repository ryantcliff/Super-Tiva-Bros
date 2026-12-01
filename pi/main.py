#!/usr/bin/env python3

import argparse
import json
import sys
from contextlib import nullcontext
from pathlib import Path

import pygame
from .render import Render, RenderObject
from .tiva_game_state import TivaGameStateReader
from .player_view import select_player_sprite
from .level import load_level, add_level_tiles

BACKGROUND_MUSIC = Path(__file__).resolve().parent / "assets" / "music" / "tes_theme.wav"

ITEM_TYPES = json.loads(
    (Path(__file__).resolve().parents[1] / "config" / "item_types.json")
    .read_text(encoding="utf-8")
)["types"]


def build_level_scene(renderer, level_id, tivo):
	level = load_level(level_id)

	background = RenderObject(
		level["background"],
		0,
		0,
		layer=1,
	)
	background.set_sprite(level.get("background_frame", 0))

	renderer.objects.clear()

	renderer.add_object(background)
	add_level_tiles(renderer, {"solids": level.get("decor", [])})
	add_level_tiles(renderer, level)


	flag = None
	flag_top = 0
	flag_travel = 0
	goal = level.get("goal")

	if goal is not None and goal["type"] == "flagpole":
		gx, gy, _, pole_height = goal["rect"]

		flagpole = RenderObject(
			"interactable_sprites",
			gx,
			gy,
			layer=2,
		)
		flagpole.set_sprite(3)
		renderer.add_object(flagpole)

		flag_top = gy + 8
		flag = RenderObject("interactable_sprites", gx, flag_top, layer=2)
		flag.set_sprite(2)  # 02_guat_flag.png
		flag_image = flag.get_sprite().image
		flag_travel = max(0, pole_height - 8 - flag_image.get_height())
		flag.set_position(gx + 8 - flag_image.get_width(), flag_top)
		renderer.add_object(flag)

		door = goal.get("door")
		if door is not None:
			dx, dy, _, _ = door["rect"]
			door_object = RenderObject("interactable_sprites", dx, dy, layer=2)
			door_object.set_sprite(0)
			renderer.add_object(door_object)

	item_objects = []
	for item in level.get("items", []):
		x, y, _, _ = item["rect"]
		sprite_info = ITEM_TYPES[item["type"]]["sprite"]
		item_object = RenderObject(sprite_info["folder"], x, y, layer=2)
		item_object.set_sprite(sprite_info["frame"])
		renderer.add_object(item_object)
		item_objects.append(item_object)

	renderer.add_object(tivo)
	return item_objects, flag, flag_top, flag_travel


def main(argv=None) -> int:
	parser = argparse.ArgumentParser(description="Run Super Tiva Bros")
	parser.add_argument(
		"--controller",
		action="store_true",
		help="use the physical controller connected to the Tiva",
	)
	args = parser.parse_args(argv)
	keyboard_context = nullcontext()
	if not args.controller:
		from .ssh_keyboard_input import SshKeyboardInput

		keyboard_context = SshKeyboardInput()

	with (
		keyboard_context as keyboard,
		TivaGameStateReader() as reader,
		Render() as renderer
	):
		tivo = RenderObject(
            		"tivo_sprites",
            		0,
            		0,
            		layer=3
        	)
		tivo.set_sprite(0)

		active_level_id = None
		item_objects = []
		running = True

		try:
			while running:
				for event in pygame.event.get():
					if event.type == pygame.QUIT:
						running = False
					elif (
						event.type == pygame.KEYDOWN
						and event.key in (pygame.K_ESCAPE, pygame.K_q)
					):
						running = False

				if not running:
					break

				buttons = keyboard.poll() if keyboard is not None else 0
				if keyboard is not None and not keyboard.running:
					break
				snapshot = reader.poll(buttons)

				if snapshot.level_id != active_level_id:
					item_objects, flag, flag_top, flag_travel = build_level_scene(
						renderer,
						snapshot.level_id,
						tivo,
					)
					if active_level_id is None:
						try:
							pygame.mixer.music.load(str(BACKGROUND_MUSIC))
							pygame.mixer.music.set_volume(0.5)
							pygame.mixer.music.play(-1)
						except (OSError, pygame.error) as error:
							print(f"Background music unavailable: {error}", file=sys.stderr)
					active_level_id = snapshot.level_id
					print(f"Loaded level {active_level_id}")

				for i, item in enumerate(item_objects):
					item.visible = not bool(
						snapshot.collected_items[i // 8] & (1 << (i % 8))
					)

				tivo.set_position(
					snapshot.player_x,
					snapshot.player_y,
				)
				tivo.set_sprite(select_player_sprite(snapshot))
				renderer.camera.set_position(
					snapshot.camera_x,
					snapshot.camera_y
				)

				if flag is not None:
					flag.set_position(
						flag.x, flag_top + flag_travel * snapshot.flag_drop // 255
					)

				renderer.draw(snapshot.led_count, snapshot.score, snapshot.lives, snapshot.menu_selection)
				renderer.tick(60)

		except KeyboardInterrupt:
			pass

	return 0


if __name__ == "__main__":
    raise SystemExit(main())
