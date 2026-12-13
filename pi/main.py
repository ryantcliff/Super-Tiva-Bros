#!/usr/bin/env python3

import argparse
import json
import sys
from contextlib import nullcontext
from os import getenv
from pathlib import Path
from time import perf_counter
import random

import pygame
from .render import Render, RenderObject
from .tiva_game_state import TivaGameStateReader
from .player_view import select_player_sprite
from .enemy_view import select_enemy_sprite, has_dead_frame, SQUASH_FRAMES
from .level import (
	SPRITE_TYPES, add_custom_pipe_tiles, add_level_tiles, load_level,
	reward_block_sprite, underground_palette, vertical_pipe_tiles,
)
from .game_protocol import MAX_ITEMS, MAX_LED_BLOCKS

ASSET_DIR = Path(__file__).resolve().parent / "assets"
CONFIG_DIR = ASSET_DIR.parent.parent / "config"
EMPTY_BLOCK_FRAME = SPRITE_TYPES["empty_block"][1]

MUSIC_LIBRARY = {
	path.relative_to(ASSET_DIR).as_posix(): path
	for path in (ASSET_DIR / "music").iterdir()
	if path.is_file() and path.suffix.lower() in {".mp3", ".wav"}
}

AUDIO_EVENTS = json.loads(
	(CONFIG_DIR / "audio_events.json").read_text(encoding="utf-8")
)["types"]

ITEM_TYPES = json.loads(
	(CONFIG_DIR / "item_types.json").read_text(encoding="utf-8")
)["types"]

ENEMY_TYPES = json.loads(
	(CONFIG_DIR / "enemy_types.json").read_text(encoding="utf-8")
)["types"]

def play_music_event(event_name):
	event = AUDIO_EVENTS[event_name]
	choices = event.get("files")
	filename = random.choice(choices) if choices else event.get("file")
	track = MUSIC_LIBRARY.get(filename)
	if track is None:
		print(f"Music file missing for {event_name}: {filename}", file=sys.stderr)
		return

	try:
		pygame.mixer.music.load(str(track))
		pygame.mixer.music.set_volume(event["volume"])
		pygame.mixer.music.play(-1 if event["loop"] else 0)
	except (OSError, pygame.error) as error:
		print(f"Music unavailable for {event_name}: {error}", file=sys.stderr)
		return False

	return True


SOUND_CACHE = {}


def preload_sound_effects():
	if not pygame.mixer.get_init():
		return

	for event_name in ("jump", "die", "hurt", "stomp", "player_shoot", "reward_block", "item_pickup", "enemy_shoot"):
		event = AUDIO_EVENTS.get(event_name, {})
		filenames = event.get("files") or [event.get("file")]
		for filename in filenames:
			if not filename or filename in SOUND_CACHE:
				continue

			track = MUSIC_LIBRARY.get(filename)
			if track is None:
				print(f"Sound file is missing for {event_name}: {filename}", file=sys.stderr)
				continue

			try:
				SOUND_CACHE[filename] = pygame.mixer.Sound(str(track))
			except (OSError, pygame.error) as error:
				print(f"Sound unavailable for {event_name}: {error}", file=sys.stderr)


def play_sound_event(event_name):
	event = AUDIO_EVENTS.get(event_name, {})
	choices = event.get("files")
	filename = random.choice(choices) if choices else event.get("file")
	sound = SOUND_CACHE.get(filename)
	if sound is not None:
		channel = sound.play()
		if channel is not None:
			channel.set_volume(event["volume"])


def build_level_scene(renderer, level_id, tivo):
	level = load_level(level_id)

	background = RenderObject(
		level["background"],
		0,
		0,
		layer=1,
	)
	background.set_sprite(level.get("background_frame", 0))

	renderer.clear_scene()

	renderer.add_object(background)
	add_level_tiles(renderer, {"solids": level.get("decor", [])})
	add_level_tiles(renderer, level)
	
	led_block_objects = []
	for block in level.get("reward_blocks", []):
		kind = block["kind"]
		if kind not in ("question", "brick", "hidden") or block["reward"] not in (
			"led", "battery", "one_flower", "zero_flower", "static_shield", "rgb_led"
		):
			continue

		x, y, _, _ = block["rect"]
		block_object = RenderObject("block_sprites", x, y, layer=2)
		sprite_name = reward_block_sprite(block)
		initial_frame = SPRITE_TYPES[sprite_name][1]
		if sprite_name == "underground_brick":
			empty_sprite = block_object.sprites[EMPTY_BLOCK_FRAME]
			empty_sprite.image = underground_palette(empty_sprite.image)
		block_object.set_sprite(initial_frame)
		block_object.visible = kind != "hidden"
		renderer.add_object(block_object)
		
		pop = RenderObject("item_sprites", x, y, layer=1)
		pop.visible = False
		renderer.add_object(pop)
		led_block_objects.append((block_object, initial_frame, pop))
	
	for pipe in level.get("pipes", []):
		if "tiles" in pipe:
			add_custom_pipe_tiles(renderer, pipe)
			continue

		if pipe.get("mouth") == "left":
			x, y, width, _ = pipe["rect"]
			for offset in range(0, width, 16):
				for row, frame in enumerate((9, 8) if offset == 0 else (7, 6)):
					tile = RenderObject("pipe_sprites", x + offset, y + row * 16, layer=2)
					tile.set_sprite(frame)
					renderer.add_object(tile)
			continue

		if pipe.get("mouth") in ("top", "bottom"):
			add_level_tiles(renderer, {"solids": vertical_pipe_tiles(pipe)})


	flag = None
	flag_top = 0
	flag_travel = 0
	goal = level.get("goal")

	if goal is not None and goal["type"] == "flagpole":
		gx, gy, _, pole_height = goal["rect"]
		pole_x = gx - 4

		flagpole = RenderObject(
			"interactable_sprites",
			pole_x,
			gy,
			layer=2,
		)
		flagpole.set_sprite(3)
		pole_sprite = flagpole.get_sprite()
		pole_sprite.image = pygame.transform.scale(
			pole_sprite.image, (pole_sprite.image.get_width(), pole_height)
		)
		renderer.add_object(flagpole)

		flag_top = gy + 8
		flag = RenderObject("interactable_sprites", gx, flag_top, layer=2)
		flag.set_sprite(2)  # 02_guat_flag.png
		flag_image = flag.get_sprite().image
		flag_travel = max(0, pole_height - 8 - flag_image.get_height())
		flag.set_position(pole_x + 8 - flag_image.get_width(), flag_top)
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
		frames = sprite_info["frame"]
		item_object.set_sprite(frames[0])
		renderer.add_object(item_object)
		item_objects.append((item_object, frames))

	# One sprite per enemy, in the same order as the level JSON, which is the
	# same order as the enemy slots in the snapshot.
	enemy_objects = []
	pipes_by_id = {pipe["id"]: pipe for pipe in level.get("pipes", [])}
	for spawn in level.get("enemies", []):
		enemy_def = ENEMY_TYPES[spawn["type"]]
		pipe_mouth = None
		x, y = spawn.get("x", 0), spawn.get("y", 0)
		if spawn["type"] == "pico":
			pipe = pipes_by_id[spawn["pipe"]]
			x, y, width, height = pipe["rect"]
			hit_width, hit_height = enemy_def["hitbox"]
			x += (width - hit_width) // 2
			bottom = pipe["mouth"] == "bottom"
			pipe_mouth = (y + height if bottom else y, bottom)
			if bottom:
				y += height - hit_height
		enemy_object = RenderObject(
			enemy_def["sprite"]["folder"], x, y, layer=2
		)
		enemy_object.set_sprite(enemy_def["animations"]["idle"][0])
		if pipe_mouth is not None:
			enemy_object.visible = False
			if pipe_mouth[1]:
				for frame in enemy_object.sprites:
					frame.image = pygame.transform.flip(frame.image, False, True)
		renderer.add_object(enemy_object)
		enemy_objects.append((enemy_object, enemy_def, pipe_mouth))

	renderer.add_object(tivo)
	return item_objects, enemy_objects, flag, flag_top, flag_travel, led_block_objects


def add_platform_tiles(renderer, level):
	platform_tiles = []
	for platform in level.get("platforms", []):
		x, y, width, _ = platform["rect"]
		tiles = []
		for offset in range(0, width, 16):
			tile = RenderObject("interactable_sprites", x + offset, y, layer=2)
			tile.set_sprite(5)
			renderer.add_object(tile)
			tiles.append(tile)
		platform_tiles.append((platform, tiles))
	return platform_tiles


def update_enemy_objects(enemy_objects, snapshot, squash_timers):
	"""Moves and animates every enemy sprite from the latest snapshot. A
	defeated enemy shows its "dead" frame for a moment, then disappears."""
	for i, (enemy_object, enemy_def, pipe_mouth) in enumerate(enemy_objects):
		if i >= len(snapshot.enemies):
			enemy_object.visible = False
			continue
		state = snapshot.enemies[i]
		enemy_object.set_position(state.x, state.y)
		enemy_object.set_sprite(select_enemy_sprite(enemy_def, state, snapshot.sequence))

		if state.alive:
			squash_timers[i] = SQUASH_FRAMES if has_dead_frame(enemy_def) else 0
			enemy_object.visible = True
		elif squash_timers.get(i, 0) > 0:
			squash_timers[i] -= 1
			enemy_object.visible = True
		else:
			enemy_object.visible = False

		if pipe_mouth is not None and enemy_object.visible:
			mouth_y, bottom = pipe_mouth
			area = enemy_object.get_sprite().image.get_rect()
			if bottom:
				area.y = min(area.height, max(0, mouth_y - state.y))
				area.height -= area.y
			else:
				area.height = min(area.height, max(0, mouth_y - state.y))
			enemy_object.source_rect = area
			enemy_object.visible = area.height > 0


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
		preload_sound_effects()
		tivo = RenderObject(
            		"tivo_sprites",
            		0,
            		0,
            		layer=3
        	)
		tivo.set_sprite(0)

		one_shot = RenderObject("projectile_sprites", 0, 0, layer=2)
		one_shot.set_sprite(0)
		one_shot.visible = False

		static_shot = RenderObject("projectile_sprites", 0, 0, layer=2)
		static_shot.set_sprite(2)
		static_shot.visible = False

		reward_objects = [
			RenderObject("item_sprites", 0, 0, layer=1)
			for _ in range(MAX_LED_BLOCKS)
		]
		reward_frames = {
			ITEM_TYPES[name]["id"]: ITEM_TYPES[name]["sprite"]["frame"]
			for name in ("battery", "one_flower", "zero_flower", "static_shield", "rgb_led")
		}

		active_level_id = None
		previous_snapshot = None
		background_event = None
		flag_clip_playing = False
		flag_audio_done = False
		item_objects = []
		enemy_objects = []
		platform_tiles = []
		squash_timers = {}
		was_paused = False
		item_animation_tick = 0
		size_flash_ticks = 0
		running = True
		profile = getenv("STB_PROFILE") == "1"
		profile_start = None
		profile_samples = []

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

				spi_buttons = (buttons & ~0x04) | (0x04 if flag_audio_done else 0)
				if profile:
					poll_start = perf_counter()
				snapshot = reader.poll(spi_buttons)
				if profile:
					poll_end = perf_counter()
				level_changed = snapshot.level_id != active_level_id
				desired_background = "super_music" if snapshot.player_super else "background_music"

				if level_changed:
					item_objects, enemy_objects, flag, flag_top, flag_travel, led_block_objects = build_level_scene(
						renderer, snapshot.level_id, tivo,
					)
					for reward_object in reward_objects:
						renderer.add_object(reward_object)
					platform_tiles = add_platform_tiles(renderer, load_level(snapshot.level_id))
					renderer.add_object(one_shot)
					renderer.add_object(static_shot)
					squash_timers = {}
					item_animation_tick = 0
					active_level_id = snapshot.level_id
					flag_clip_playing = False
					flag_audo_done = False
					play_music_event(desired_background)
					background_event = desired_background
					print(f"Loaded Level {active_level_id}")
					
				paused = snapshot.menu_selection != 0
				if pygame.mixer.get_init() and (paused != was_paused or (paused and level_changed)):
					if paused:
						pygame.mixer.music.pause()
						pygame.mixer.pause()
					else:
						pygame.mixer.music.unpause()
						pygame.mixer.unpause()
					was_paused = paused

				previous_drop = previous_snapshot.flag_drop if previous_snapshot else 0
				if not level_changed and not paused:
					if snapshot.flag_drop > 0 and previous_drop == 0:
						flag_clip_playing = play_music_event("flag_reached")
						flag_audio_done = not flag_clip_playing
					elif snapshot.flag_drop == 0:
						if previous_drop > 0:
							flag_clip_playing = False
							flag_audio_done = False
							background_event = None
						if desired_background != background_event:
							play_music_event(desired_background)
							background_event = desired_background

					if previous_snapshot is not None:
						if snapshot.jump_count != previous_snapshot.jump_count:
							play_sound_event("jump")
						if snapshot.fall_count != previous_snapshot.fall_count:
							play_sound_event("die")
						if snapshot.hurt_count != previous_snapshot.hurt_count:
							play_sound_event("hurt")
						if snapshot.stomp_count != previous_snapshot.stomp_count:
							play_sound_event("stomp")
						if snapshot.player_shoot_count != previous_snapshot.player_shoot_count:
							play_sound_event("player_shoot")
						if snapshot.reward_block_count != previous_snapshot.reward_block_count:
							play_sound_event("reward_block")
						if snapshot.item_pickup_count != previous_snapshot.item_pickup_count:
							play_sound_event("item_pickup")
						if snapshot.enemy_shoot_count != previous_snapshot.enemy_shoot_count:
							play_sound_event("enemy_shoot")

				if not paused and flag_clip_playing and not pygame.mixer.music.get_busy():
						flag_clip_playing = False
						flag_audio_done = True

				if level_changed or previous_snapshot is None:
					size_flash_ticks = 0
				elif snapshot.fall_count != previous_snapshot.fall_count:
					size_flash_ticks = 0
				elif snapshot.player_big != previous_snapshot.player_big:
					size_flash_ticks = 30
				elif not paused and size_flash_ticks > 0:
					size_flash_ticks -= 1

				previous_snapshot = snapshot

				# empty blocks
				for i, (block_object, initial_frame, pop) in enumerate(led_block_objects):
					bit = MAX_ITEMS + i
					used = snapshot.collected_items[bit // 8] & (1 << (bit % 8))
					block_object.set_sprite(EMPTY_BLOCK_FRAME if used else initial_frame)
					block_object.visible = initial_frame != EMPTY_BLOCK_FRAME or bool(used)
					# animate reward
					ticks = snapshot.led_pop_ticks[i]
					pop.visible = ticks > 0
					if pop.visible:
						elapsed = 24 - ticks
						pop.set_position(block_object.x, block_object.y - elapsed)
						pop.set_sprite(1 - (elapsed // 3) % 2)
				
				# animate visible items
				if not paused:
					item_animation_tick +=1
				for i, (item, frames) in enumerate(item_objects):
					item.visible = not bool(
						snapshot.collected_items[i // 8] & (1 << (i % 8))
					)
					if item.visible:
						frame_index = (item_animation_tick // 8) % len(frames)
						item.set_sprite(frames[frame_index])

				if not paused:
					update_enemy_objects(enemy_objects, snapshot, squash_timers)

				visual_big = snapshot.player_big
				if size_flash_ticks > 0 and ((30 - size_flash_ticks) // 5) % 2 == 0:
					visual_big = not visual_big
				hitbox_height = 32 if snapshot.player_big else 16
				sprite_height = 32 if visual_big else 16
				tivo.set_position(
					snapshot.player_x,
					snapshot.player_y + hitbox_height - sprite_height,
				)
				tivo.set_sprite(select_player_sprite(snapshot, visual_big))
				renderer.camera.set_position(
					snapshot.camera_x,
					snapshot.camera_y
				)

				if flag is not None:
					flag.set_position(
						flag.x, flag_top + flag_travel * snapshot.flag_drop // 255
					)

				for reward_object, (x, y, phase_and_type) in zip(reward_objects, snapshot.rewards):
					phase = phase_and_type & 0x03
					reward_object.visible = phase != 0
					if not reward_object.visible:
						continue
					reward_id = phase_and_type >> 2
					frames = reward_frames[reward_id]
					frame_index = (item_animation_tick // 8) % len(frames)
					reward_object.set_sprite(frames[frame_index])
					reward_object.set_position(x, y)
					reward_object.layer = 1 if phase == 1 else 2

				one_shot.visible = bool(snapshot.one_shot_active)
				if one_shot.visible:
					one_shot.set_position(snapshot.one_shot_x, snapshot.one_shot_y)
					one_shot.set_sprite(snapshot.one_shot_active - 1)

				static_shot.visible = bool(snapshot.static_shot_active)
				if static_shot.visible:
					static_shot.set_position(snapshot.static_shot_x, snapshot.static_shot_y)

				for platform, tiles in platform_tiles:
					start, y, _, _ = platform["rect"]
					span = platform["end"][0] - start
					length = abs(span)
					distance = (snapshot.platform_tick * platform["speed"] // 60) % (2 * length)
					offset = min(distance, 2 * length - distance)
					x = start + (offset if span > 0 else -offset)
					for i, tile in enumerate(tiles):
						tile.set_position(x + 16 * i, y)
				draw_times = renderer.draw(
					snapshot.led_count, snapshot.score, snapshot.lives, snapshot.menu_selection,
					profile=profile,
				)
				if profile:
					now = perf_counter()
					tick = snapshot.platform_tick
					level = snapshot.level_id
					if (profile_start is None or level != profile_start[1]
							or tick < profile_start[2]):
						profile_start = (now, level, tick)
						profile_samples.clear()
					else:
						profile_samples.append((poll_end - poll_start, *draw_times))
						elapsed = now - profile_start[0]
						if elapsed >= 1.0:
							spi, scene, scale, present = zip(*profile_samples)
							average_ms = [
								1000 * sum(samples) / len(samples)
								for samples in (spi, scene, scale, present)
							]
							print(
								f"level={level} fps={len(spi) / elapsed:.1f} "
								f"game_ticks/s={(tick - profile_start[2]) / elapsed:.1f} "
								f"avg ms SPI={average_ms[0]:.1f} scene={average_ms[1]:.1f} "
								f"scale={average_ms[2]:.1f} present={average_ms[3]:.1f}",
								file=sys.stderr, flush=True,
							)
							profile_start = (now, level, tick)
							profile_samples.clear()
				renderer.tick(60)

		except KeyboardInterrupt:
			pass

	return 0


if __name__ == "__main__":
    raise SystemExit(main())
