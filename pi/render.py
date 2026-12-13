#!/usr/bin/env python3

import pygame
from pathlib import Path
from time import perf_counter

ASSET_DIR = Path(__file__).resolve().parent / "assets" / "sprites"

SCREEN_WIDTH = 256
SCREEN_HEIGHT = 224

class Sprite:
	def __init__(self, image_path):
		self.image = pygame.image.load(image_path).convert_alpha()


class RenderObject:
	def __init__(self, name, x, y, layer=1):
		self.name = name
		self.x = x
		self.y = y
		self.layer = layer
		self.sprites = []
		self.current_sprite = 0
		self.visible = True
		self.source_rect = None

		object_dir = ASSET_DIR / name
		for sprite_file in sorted(object_dir.iterdir()):
			if sprite_file.suffix.lower() == ".png":
				self.sprites.append(
					Sprite(sprite_file)
				)

	def set_position(self, x, y):
		self.x = x
		self.y = y

	def set_sprite(self, sprite_index):
		if 0 <= sprite_index < len(self.sprites):
			self.current_sprite = sprite_index

	def get_sprite(self):
		return self.sprites[self.current_sprite]


class Camera:
	def __init__(self, x=0, y=0):
		self.x = x
		self.y = y

	def set_position(self, x, y):
		self.x = x
		self.y = y

	def world_to_screen(self, world_x, world_y):
		screen_x = world_x - self.x
		screen_y = world_y - self.y

		return screen_x, screen_y


class Render:
	def __init__(self):
		self.screen = None
		self.objects = []
		self.terrain_regions = {}
		self.next_draw_order = 0
		self.camera = Camera()
		self.clock = None
		self.hud_font = None

	def __enter__(self):
		pygame.init()
		self.screen = pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SCALED | pygame.FULLSCREEN)
		pygame.mouse.set_visible(False)
		self.display = self.screen
		self.screen = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT)).convert()
		width, height = self.display.get_size()
		self.safe_size = (width * 9 // 10, height * 9 // 10)
		pygame.display.set_caption("Super Tiva Bros")
		self.clock = pygame.time.Clock()
		self.hud_font = pygame.font.Font(None, 18)
		return self

	def __exit__(self, exception_type, exception, traceback):
		pygame.quit()

	def add_object(self, game_object):
		self.objects.append((self.next_draw_order, game_object))
		self.next_draw_order += 1

	def add_terrain(self, game_object):
		image = game_object.get_sprite().image
		x, y = int(game_object.x), int(game_object.y)
		for region in self.regions_for(x, y, image.get_width(), image.get_height()):
			self.terrain_regions.setdefault(region, {})[self.next_draw_order] = game_object
		self.next_draw_order += 1

	def clear_scene(self):
		self.objects.clear()
		self.terrain_regions.clear()
		self.next_draw_order = 0

	@staticmethod
	def regions_for(x, y, width, height):
		for row in range(y // SCREEN_HEIGHT, (y + height - 1) // SCREEN_HEIGHT + 1):
			for column in range(x // SCREEN_WIDTH, (x + width - 1) // SCREEN_WIDTH + 1):
				yield column, row

	def draw(self, led_count=0, score=0, lives=3, menu_selection=0, *, profile=False):
		if profile:
			scene_start = perf_counter()
		self.screen.fill((0, 0, 0))
		candidates = dict(self.objects)
		for region in self.regions_for(
			int(self.camera.x), int(self.camera.y), SCREEN_WIDTH + 1, SCREEN_HEIGHT + 1
		):
			candidates.update(self.terrain_regions.get(region, {}))

		for _, game_object in sorted(candidates.items(), key=lambda entry: (entry[1].layer, entry[0])):
			if not game_object.visible:
				continue
			sprite = game_object.get_sprite()
			screen_x, screen_y = (
				self.camera.world_to_screen(
					game_object.x,
					game_object.y
				)
			)
			area = game_object.source_rect
			if area is not None:
				screen_x += area.x
				screen_y += area.y
			self.screen.blit(sprite.image, (screen_x, screen_y), area)
		for message, x in (
			(f"LEDs: {led_count}", 5),
			(f"Score: {score}", 95),
			(f"Lives: {lives}", 203),
		):
			label = self.hud_font.render(message, True, (255, 255, 255))
			self.screen.blit(label, (x, 8))
		if menu_selection:
			pygame.draw.rect(self.screen, (20, 24, 32), (52, 65, 152, 94))
			for text, y in (("PAUSED", 78), ("Resume", 105), ("Restart Game", 126)):
				selected = (menu_selection == 1 and y == 105) or (menu_selection == 2 and y == 126)
				color = (255, 220, 90) if selected else (255, 255, 255)
				label = self.hud_font.render(text, True, color)
				self.screen.blit(label, label.get_rect(center=(128, y)))
		if profile:
			scale_start = perf_counter()
		frame = pygame.transform.scale(self.screen, self.safe_size)
		if profile:
			present_start = perf_counter()
		self.display.fill((0, 0, 0))
		self.display.blit(frame, frame.get_rect(center=self.display.get_rect().center))
		pygame.display.flip()
		if profile:
			return scale_start - scene_start, present_start - scale_start, perf_counter() - present_start

	def tick(self, fps=60):
		self.clock.tick(fps)


if __name__ == "__main__":
	BIG_TIVO_OFFSET = 0
	if True:
		BIG_TIVO_OFFSET = 6
	with Render() as renderer:
		world = RenderObject(
			"backgrounds",
			0,
			0,
			layer=1
		)
		renderer.add_object(world)
		tivo = RenderObject(
			"tivo_sprites",
			0,
			208,
			layer=2
		)
		renderer.add_object(tivo)
		tivo.set_sprite(0 + BIG_TIVO_OFFSET)
		tivo.y -= tivo.sprites[tivo.current_sprite].image.get_height()
		renderer.camera.y = 16
		running = True
		hit_wall = False
		while running:
			for event in pygame.event.get():
				if event.type == pygame.QUIT:
					running = False
			if tivo.x % 2 == 0:
				if hit_wall == False:
					tivo.set_sprite(2 + BIG_TIVO_OFFSET)
				else:
					tivo.set_sprite(4 + BIG_TIVO_OFFSET)
			elif tivo.x % 2 != 0:
				if hit_wall == False:
					tivo.set_sprite(3 + BIG_TIVO_OFFSET)
				else:
					tivo.set_sprite(5 + BIG_TIVO_OFFSET)
			renderer.draw()
			renderer.tick(60)
			if tivo.x + tivo.sprites[tivo.current_sprite].image.get_width() < world.sprites[world.current_sprite].image.get_width() and hit_wall == False:
				tivo.x += 1
				if tivo.x + tivo.sprites[tivo.current_sprite].image.get_width() >= world.sprites[world.current_sprite].image.get_width():
					hit_wall = True
			elif tivo.x > 0 and hit_wall == True:
				tivo.x -= 1
				if tivo.x <= 0:
					hit_wall = False
			if renderer.camera.x <= tivo.x - (SCREEN_WIDTH/1.5) and renderer.camera.x + SCREEN_WIDTH - world.sprites[world.current_sprite].image.get_width() <= 0:
				renderer.camera.x = tivo.x - (SCREEN_WIDTH/1.5)
			elif renderer.camera.x >= tivo.x - (SCREEN_WIDTH/4) and tivo.x - (SCREEN_WIDTH/4) >= 0:
				renderer.camera.x = tivo.x - (SCREEN_WIDTH/4)
