#!/usr/bin/env python3

from .render import RenderObject
import json
from pathlib import Path

import pygame

class Tile:
	def __init__(self, image_name, x, y):
		self.image_name = image_name
		self.x = x
		self.y = y


class Level:
	def __init__(self):
		self.tiles = []
		self.width = 0
		self.height = 0
		self.background = None

	def add_tile(self, tile):
		self.tiles.append(tile)


TILE_SIZE = 16

LEVELS_DIR = Path(__file__).resolve().parents[1] / "levels"

SPRITE_TYPES = {
	"brick": ("block_sprites", 1),
	"ground": ("block_sprites", 0),
	"question_block": ("block_sprites", 2),
	"chiseled_block": ("block_sprites", 3),
	"underground_chiseled_block": ("block_sprites", 3),
	"underground_block": ("block_sprites", 6),
	"underground_brick": ("block_sprites", 5),
	"empty_block": ("block_sprites", 7),
	"tree_trunk": ("treetop_sprites", 0),
	"treetop_left": ("treetop_sprites", 1),
	"treetop_middle": ("treetop_sprites", 2),
	"treetop_right": ("treetop_sprites", 3),
	"pipe_body_vertical_left": ("pipe_sprites", 0),
	"pipe_body_vertical_right": ("pipe_sprites", 1),
	"pipe_top_mouth_left": ("pipe_sprites", 2),
	"pipe_top_mouth_right": ("pipe_sprites", 3),
	"pipe_left_intersect_bottom": ("pipe_sprites", 4),
	"pipe_left_intersect_top": ("pipe_sprites", 5),
	"pipe_body_horizontal_bottom": ("pipe_sprites", 6),
	"pipe_body_horizontal_top": ("pipe_sprites", 7),
	"pipe_left_mouth_bottom": ("pipe_sprites", 8),
	"pipe_left_mouth_top": ("pipe_sprites", 9),
	"pipe_bottom_mouth_left": ("pipe_sprites", 10),
	"pipe_bottom_mouth_right": ("pipe_sprites", 11),
	"pipe_right_intersect_bottom": ("pipe_sprites", 12),
	"pipe_right_intersect_top": ("pipe_sprites", 13),
	"pipe_right_mouth_bottom": ("pipe_sprites", 14),
	"pipe_right_mouth_top": ("pipe_sprites", 15)
}

REWARD_BLOCK_SPRITES = {"question": "question_block", "brick": "brick", "hidden": "empty_block"}


def reward_block_sprite(block):
	return block.get("sprite", REWARD_BLOCK_SPRITES[block["kind"]])


def underground_palette(surface):
	"""Use the highlight and face colors of the existing underground ground tile."""
	result = surface.copy()
	with pygame.PixelArray(result) as pixels:
		pixels.replace((252, 188, 176, 255), (156, 252, 240, 255))
		pixels.replace((200, 76, 12, 255), (0, 128, 136, 255))
	return result


def load_level(level_id):
	for path in sorted(LEVELS_DIR.glob("*.json")):
		with path.open("r", encoding="utf-8") as file:
			data = json.load(file)

		if data["id"] == level_id:
			return data

	raise ValueError(f"Level {level_id} not found")


def add_level_tiles(renderer, level):
	for solid in level["solids"]:
		sprite_name = solid.get("sprite")

		if sprite_name is None:
			continue

		if sprite_name not in SPRITE_TYPES:
			raise ValueError(f"Unknown sprite type: {sprite_name}")

		sprite_folder, sprite_frame = SPRITE_TYPES[sprite_name]

		x, y, width, height = solid["rect"]
		for tile_y in range(y, y + height, TILE_SIZE):
			for tile_x in range(x, x + width, TILE_SIZE):
				block = RenderObject(
					sprite_folder,
					tile_x,
					tile_y,
					layer=2
				)
				block.set_sprite(sprite_frame)
				if sprite_name == "underground_chiseled_block":
					block_sprite = block.get_sprite()
					block_sprite.image = underground_palette(block_sprite.image)
				renderer.add_terrain(block)


def add_custom_pipe_tiles(renderer, pipe):
	x, y, _, _ = pipe["rect"]
	tiles = []
	for tile in pipe["tiles"]:
		offset_x, offset_y = tile["at"]
		tiles.append(
			{
				"rect": [x + offset_x, y + offset_y, TILE_SIZE, TILE_SIZE],
				"sprite": tile["sprite"]
			}
		)
	add_level_tiles(renderer, {"solids": tiles})


def vertical_pipe_tiles(pipe):
	x, y, _, height = pipe["rect"]
	mouth = pipe["mouth"]
	mouth_y = y if mouth == "top" else y + height - TILE_SIZE
	for tile_y in range(y, y + height, TILE_SIZE):
		prefix = f"pipe_{mouth}_mouth" if tile_y == mouth_y else "pipe_body_vertical"
		for column, side in enumerate(("left", "right")):
			yield {"rect": [x + column * TILE_SIZE, tile_y, TILE_SIZE, TILE_SIZE], "sprite": f"{prefix}_{side}"}
