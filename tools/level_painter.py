"""Paint an existing Super Tiva Bros world on a PC with Pygame.

Run from the repository root with python -m tools.level_painter 1 (World 1-2).
"""

import argparse
import json
import sys
from functools import lru_cache
from pathlib import Path

import pygame

from pi.level import REWARD_BLOCK_SPRITES, SPRITE_TYPES, reward_block_sprite, underground_palette, vertical_pipe_tiles
from pi.render import ASSET_DIR
from .generate_levels import LEVELS_DIR, SOLID_SPRITES
from .level_painter_model import TILE, Brush, LevelDocument

PALETTE = 244
BAR = 60
FOOTER = 58
PALETTE_TOP = BAR + 36
ROW = 30
INK = (230, 237, 244)
MUTED = (153, 173, 188)
PANEL = (21, 30, 42)
ACCENT = (97, 226, 184)
REWARD_KINDS = ("question", "brick", "hidden", "underground_brick")
REWARD_TYPES = ("led", "battery", "one_flower", "zero_flower", "static_shield", "rgb_led")


def tile_art(name):
    return (*SPRITE_TYPES[name], name == "underground_chiseled_block")


@lru_cache(maxsize=None)
def sprite(folder, frame, underground=False):
    files = sorted(path for path in (ASSET_DIR / folder).iterdir() if path.suffix.lower() == ".png")
    image = pygame.image.load(str(files[frame])).convert_alpha()
    return underground_palette(image) if underground else image


@lru_cache(maxsize=192)
def scaled_sprite(folder, frame, underground=False, *, zoom):
    original = sprite(folder, frame, underground)
    return pygame.transform.scale(original, (original.get_width() * zoom, original.get_height() * zoom))


@lru_cache(maxsize=64)
def palette_icon(art):
    image = sprite(*art)
    if image.get_width() > 24 or image.get_height() > 24:
        return pygame.transform.scale(image, image.get_rect().fit((0, 0, 24, 24)).size)
    return image


def item_sprite(definition):
    return definition["sprite"]["folder"], definition["sprite"]["frame"][0]


def points_between(start, end):
    """Include every pixel on a mouse segment before snapping it to the grid."""
    x, y = start
    dx, dy = end[0] - x, end[1] - y
    steps = max(abs(dx), abs(dy), 1)
    for step in range(1, steps + 1):
        yield x + round(dx * step / steps), y + round(dy * step / steps)


class LevelPainter:
    def __init__(self, document, screen):
        self.document = document
        self.screen = screen
        self.font = pygame.font.Font(None, 22)
        self.small = pygame.font.Font(None, 19)
        self.brushes = [
            *(Brush("solids", name) for name in SOLID_SPRITES if name not in ("question_block", "tree_trunk")),
            Brush("decor", "tree_trunk"),
            Brush("goal", "flagpole"),
            Brush("goal", "castle_door"),
            *(Brush("reward_blocks", kind) for kind in REWARD_KINDS),
            Brush("items", "led"),
            *(Brush("enemies", name) for name in document.types["enemies"]),
            Brush("platforms", "Floating platform"),
            Brush("spawn", "Spawn point"),
        ]
        self.selected = 0
        self.reward = 0
        self.palette_scroll = 0
        self.free = False
        self.zoom = 2
        self.camera = pygame.Vector2()
        self.stroke = None
        self.dragging_view = False
        self.quit_deadline = 0
        self.message = "Choose a brush to paint, or scroll the palette for more tools."
        self.running = True

    @property
    def view(self):
        return pygame.Rect(PALETTE, BAR, max(1, self.screen.get_width() - PALETTE),
                           max(1, self.screen.get_height() - BAR - FOOTER))

    @property
    def palette_view(self):
        return pygame.Rect(0, PALETTE_TOP, PALETTE, max(0, self.reward_rect().top - 12 - PALETTE_TOP))

    @property
    def brush(self):
        brush = self.brushes[self.selected]
        if brush.layer == "reward_blocks":
            return Brush(brush.layer, brush.name, REWARD_TYPES[self.reward])
        return brush

    def world_point(self, position):
        return tuple(
            int(camera) + (coordinate - offset) // self.zoom
            for camera, coordinate, offset in zip(self.camera, position, self.view.topleft)
        )

    def screen_rect(self, rect):
        x, y, width, height = rect
        return pygame.Rect(
            self.view.x + (x - int(self.camera.x)) * self.zoom,
            self.view.y + (y - int(self.camera.y)) * self.zoom,
            width * self.zoom, height * self.zoom,
        )

    def clamp_camera(self):
        data = self.document.data
        self.camera.x = max(0, min(self.camera.x, data["width"] - self.view.width // self.zoom))
        self.camera.y = max(0, min(self.camera.y, data["height"] - self.view.height // self.zoom))

    def change_zoom(self, direction, position):
        anchor = self.world_point(position)
        self.zoom = max(1, min(4, self.zoom + direction))
        moved = self.world_point(position)
        self.camera += pygame.Vector2(anchor[0] - moved[0], anchor[1] - moved[1])
        self.clamp_camera()

    def place(self, point):
        action, previous, end, changed = self.stroke
        brush = self.brush
        if action == "box":
            self.stroke = action, previous, self.document.snap(point), changed
            return
        if brush.name == "pico":
            if action == "erase":
                changed |= self.document.erase_pico(point)
            else:
                changed |= self.document.paint(brush, point)
            self.stroke = action, point, end, changed
            return
        if brush.layer == "goal":
            if action == "paint" and not changed:
                changed = self.document.paint(brush, self.document.snap(point, self.free))
            self.stroke = action, point, end, changed
            return
        points = (point,) if previous == point else points_between(previous, point)
        seen = set()
        for candidate in points:
            position = candidate if action == "erase" else self.document.snap(candidate, self.free)
            if position in seen:
                continue
            seen.add(position)
            if action == "erase":
                changed |= self.document.erase(brush.layer, position)
            else:
                changed |= self.document.paint(brush, position)
        self.stroke = action, point, end, changed

    def finish_stroke(self):
        action, start, end, changed = self.stroke
        if action == "box":
            changed = self.document.paint(self.brush, start, end)
        self.document.end_edit()
        self.stroke = None
        if changed:
            self.message = "Edited. Ctrl+S to save."
        elif self.brush.name == "pico" and action == "paint":
            self.message = "Choose an empty top or bottom pipe mouth for Pico."
        elif action != "erase":
            self.message = "Choose an empty spot inside the level."

    def save(self):
        try:
            changed = self.document.save()
            self.message = "Saved JSON. Regenerate level data before flashing." if changed else "No changes to save."
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.message = str(error)
            print(f"Save failed: {error}", file=sys.stderr)

    def undo(self):
        self.message = "Undid last stroke." if self.document.undo() else "Nothing to undo."

    def redo(self):
        self.message = "Redid last stroke." if self.document.redo() else "Nothing to redo."

    def quit(self):
        now = pygame.time.get_ticks()
        if not self.document.dirty or (self.quit_deadline and now <= self.quit_deadline):
            self.running = False
        else:
            self.quit_deadline = now + 3000
            self.message = "Unsaved changes. Press Esc again to discard, or Ctrl+S to save."

    def handle_event(self, event):
        if event.type == pygame.QUIT:
            self.quit()
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.quit()
            elif self.stroke is None:
                if event.key == pygame.K_s and event.mod & pygame.KMOD_CTRL:
                    self.save()
                elif event.mod & pygame.KMOD_CTRL and (
                    event.key == pygame.K_y or (event.key == pygame.K_z and event.mod & pygame.KMOD_SHIFT)
                ):
                    self.redo()
                elif event.key == pygame.K_z and event.mod & pygame.KMOD_CTRL:
                    self.undo()
                elif event.key == pygame.K_f:
                    self.free = not self.free
                elif event.key == pygame.K_HOME:
                    self.camera.update(0, 0)
                elif event.key in (pygame.K_UP, pygame.K_DOWN) and event.mod & pygame.KMOD_ALT:
                    self.select_brush(self.selected + (1 if event.key == pygame.K_DOWN else -1))
        elif event.type == pygame.MOUSEWHEEL and self.stroke is None:
            mouse = pygame.mouse.get_pos()
            if self.view.collidepoint(mouse):
                self.change_zoom(event.y, mouse)
            elif self.palette_view.collidepoint(mouse):
                self.scroll_palette(-event.y * ROW * 2)
        elif event.type == pygame.MOUSEBUTTONDOWN and self.stroke is None:
            if not self.view.collidepoint(event.pos):
                if event.button == 1:
                    self.click_controls(event.pos)
            elif event.button == 2:
                self.dragging_view = True
            elif event.button in (1, 3):
                point = self.world_point(event.pos)
                box = event.button == 1 and (
                    self.brush.layer == "platforms"
                    or (self.brush.layer == "solids" and pygame.key.get_mods() & pygame.KMOD_SHIFT)
                )
                action = "box" if box else "erase" if event.button == 3 else "paint"
                if box:
                    point = self.document.snap(point)
                self.document.begin_edit()
                self.stroke = action, point, point, False
                self.place(point)
        elif event.type == pygame.MOUSEMOTION:
            if self.dragging_view:
                self.camera -= pygame.Vector2(event.rel) / self.zoom
                self.clamp_camera()
            elif self.stroke is not None and self.view.collidepoint(event.pos):
                self.place(self.world_point(event.pos))
        elif event.type == pygame.MOUSEBUTTONUP:
            if event.button == 2:
                self.dragging_view = False
            elif self.stroke is not None:
                button = 3 if self.stroke[0] == "erase" else 1
                if event.button == button:
                    if self.view.collidepoint(event.pos):
                        self.place(self.world_point(event.pos))
                    self.finish_stroke()
        elif event.type in (pygame.VIDEORESIZE, pygame.WINDOWRESIZED):
            self.clamp_camera()
            self.scroll_palette(0)
        elif event.type == pygame.WINDOWFOCUSLOST:
            self.dragging_view = False
            if self.stroke is not None:
                self.finish_stroke()

    def click_controls(self, mouse):
        x, y = mouse
        for label, rect, action in self.toolbar():
            if rect.collidepoint(mouse):
                action()
                return
        if self.palette_view.collidepoint(mouse):
            index = (y - PALETTE_TOP + self.palette_scroll) // ROW
            if index < len(self.brushes):
                self.select_brush(index)
        elif self.brush.layer == "reward_blocks" and self.reward_rect().collidepoint(mouse):
            self.reward = (self.reward + (-1 if x < PALETTE // 2 else 1)) % len(REWARD_TYPES)

    def toolbar(self):
        right = self.screen.get_width() - 14
        return [
            (label, pygame.Rect(right - 76 * i - 68, 13, 68, 34), action)
            for i, (label, action) in enumerate((("Save", self.save), ("Redo", self.redo), ("Undo", self.undo)))
        ]

    def scroll_palette(self, distance):
        maximum = max(0, len(self.brushes) * ROW - self.palette_view.height)
        self.palette_scroll = max(0, min(maximum, self.palette_scroll + distance))

    def select_brush(self, index):
        self.selected = max(0, min(len(self.brushes) - 1, index))
        top = self.selected * ROW
        bottom = top + ROW
        if top < self.palette_scroll:
            self.scroll_palette(top - self.palette_scroll)
        elif bottom > self.palette_scroll + self.palette_view.height:
            self.scroll_palette(bottom - self.palette_scroll - self.palette_view.height)
        if self.brush.layer == "platforms":
            self.message = "Drag horizontally to set the route. Right-click the platform to erase."
        elif self.brush.name == "pico":
            self.message = "Click a top or bottom pipe mouth to attach Pico. Right-click to remove."
        elif self.brush.layer == "reward_blocks":
            self.message = "Choose a reward at the bottom of the palette, then paint."

    def reward_rect(self):
        return pygame.Rect(12, self.screen.get_height() - FOOTER - 42, PALETTE - 24, 32)

    def icon(self, brush):
        if brush.layer in ("solids", "decor"):
            return tile_art(brush.name)
        if brush.layer == "goal":
            definition = self.document.types["interactables"][brush.name]["sprite"]
            return definition["folder"], definition["frame"]
        if brush.layer == "reward_blocks":
            return tile_art(REWARD_BLOCK_SPRITES.get(brush.name, brush.name))
        if brush.layer == "items":
            return item_sprite(self.document.types["items"][brush.name])
        if brush.layer == "enemies":
            definition = self.document.types["enemies"][brush.name]
            return definition["sprite"]["folder"], definition["animations"]["idle"][0]
        if brush.layer == "platforms":
            return "interactable_sprites", 5
        return "tivo_sprites", 0

    def label(self, text, position, color=INK, small=False):
        self.screen.blit((self.small if small else self.font).render(text, True, color), position)

    def draw_controls(self):
        data = self.document.data
        self.screen.fill((14, 22, 32), (0, 0, self.screen.get_width(), BAR))
        self.label(data.get("name", self.document.path.stem), (14, 11))
        self.label("Unsaved changes" if self.document.dirty else self.document.path.name,
                   (14, 34), ACCENT if self.document.dirty else MUTED, small=True)
        for label, rect, _ in self.toolbar():
            enabled = (
                self.document.dirty if label == "Save"
                else bool(self.document.redo_history) if label == "Redo"
                else bool(self.document.history)
            )
            pygame.draw.rect(self.screen, (38, 87, 75) if label == "Save" and enabled else PANEL,
                             rect, border_radius=5)
            surface = self.small.render(label, True, INK if enabled else MUTED)
            self.screen.blit(surface, surface.get_rect(center=rect.center))

        self.label("Brushes", (14, BAR + 10))
        self.label("scroll", (PALETTE - 55, BAR + 11), MUTED, small=True)
        palette = self.palette_view
        self.screen.set_clip(palette)
        for index, brush in enumerate(self.brushes):
            y = PALETTE_TOP + index * ROW - self.palette_scroll
            if y + ROW <= palette.top or y >= palette.bottom:
                continue
            selected = index == self.selected
            if selected:
                pygame.draw.rect(self.screen, (39, 61, 69), (8, y, PALETTE - 20, ROW - 2), border_radius=4)
            icon = palette_icon(self.icon(brush))
            self.screen.blit(icon, icon.get_rect(center=(23, y + ROW // 2)))
            title = brush.name.replace("_", " ").capitalize()
            if brush.layer == "reward_blocks":
                title = {
                    "question": "Question block", "brick": "Reward brick", "hidden": "Hidden block",
                    "underground_brick": "Underground reward brick",
                }[brush.name]
            self.label(title, (39, y + 7), ACCENT if selected else INK, small=True)
        self.screen.set_clip(None)
        total = len(self.brushes) * ROW
        if 0 < palette.height < total:
            thumb = max(8, palette.height * palette.height // total)
            y = palette.top + (palette.height - thumb) * self.palette_scroll // (total - palette.height)
            pygame.draw.rect(self.screen, (75, 102, 118), (PALETTE - 6, y, 3, thumb), border_radius=1)
        if self.brush.layer == "reward_blocks":
            reward_rect = self.reward_rect()
            pygame.draw.rect(self.screen, (39, 61, 69), reward_rect, border_radius=4)
            name = self.brush.reward.replace("_", " ").capitalize()
            self.label(f"<  Reward: {name}  >", (19, reward_rect.y + 8), ACCENT, small=True)
        y = self.screen.get_height() - FOOTER
        self.screen.fill((14, 22, 32), (0, y, self.screen.get_width(), FOOTER))
        self.label("Paint LMB   Erase RMB   Box Shift+drag   Pan MMB/arrows   Zoom wheel   Undo Ctrl+Z   Redo Ctrl+Y",
                   (12, y + 8), MUTED, small=True)
        self.screen.set_clip((0, y + 26, max(0, self.screen.get_width() - 196), FOOTER - 26))
        self.label(self.message, (12, y + 32), ACCENT, small=True)
        self.screen.set_clip(None)
        pointer = pygame.mouse.get_pos()
        if self.view.collidepoint(pointer):
            x, world_y = self.world_point(pointer)
            info = f"{x}, {world_y}  |  {self.zoom}x  |  {'Free' if self.free else 'Grid'} (F)"
        else:
            info = f'{data["width"]} x {data["height"]}  |  {self.zoom}x'
        self.label(info, (self.screen.get_width() - 184, y + 32), MUTED, small=True)

    def draw_sprite(self, art, x, y):
        image = scaled_sprite(*art, zoom=self.zoom)
        position = self.screen_rect((x, y, 0, 0)).topleft
        target = image.get_rect(topleft=position)
        if target.colliderect(self.view):
            self.screen.blit(image, target)

    def draw_tiles(self, entries):
        left, top = self.world_point(self.view.topleft)
        right, bottom = self.world_point(self.view.bottomright)
        for entry in entries:
            name = entry.get("sprite")
            if name not in SPRITE_TYPES:
                continue
            asset = tile_art(name)
            x, y, w, h = entry["rect"]
            start_x = max(x, left - (left - x) % TILE)
            start_y = max(y, top - (top - y) % TILE)
            for tile_y in range(start_y, min(y + h, bottom + 1), TILE):
                for tile_x in range(start_x, min(x + w, right + 1), TILE):
                    self.draw_sprite(asset, tile_x, tile_y)

    def draw_pipes(self):
        for pipe in self.document.data.get("pipes", []):
            x, y, w, h = pipe["rect"]
            if "tiles" in pipe:
                for tile in pipe["tiles"]:
                    dx, dy = tile["at"]
                    self.draw_sprite(SPRITE_TYPES[tile["sprite"]], x + dx, y + dy)
            elif pipe.get("mouth") in ("top", "bottom"):
                self.draw_tiles(vertical_pipe_tiles(pipe))
            pygame.draw.rect(self.screen, (84, 191, 172), self.screen_rect((x, y, w, h)), 1)

    def draw_world(self):
        data = self.document.data
        self.screen.set_clip(self.view)
        self.screen.fill((8, 13, 20), self.view)
        world_rect = self.screen_rect((0, 0, data["width"], data["height"]))
        pygame.draw.rect(self.screen, (46, 67, 92), world_rect)
        background = sprite(data["background"], data.get("background_frame", 0))
        left, top = self.world_point(self.view.topleft)
        visible = pygame.Rect(left, top, self.view.width // self.zoom + 1, self.view.height // self.zoom + 1)
        source = visible.clip(background.get_rect())
        if source.width and source.height:
            target = self.screen_rect(source)
            self.screen.blit(pygame.transform.scale(background.subsurface(source), target.size), target)
        self.draw_tiles(data.get("decor", []))
        self.draw_tiles(data["solids"])
        self.draw_pipes()
        for platform in data.get("platforms", []):
            x, y, width, _ = platform["rect"]
            for offset in range(0, width, TILE):
                self.draw_sprite(("interactable_sprites", 5), x + offset, y)
            if self.brush.layer == "platforms":
                end_x, _ = platform["end"]
                pygame.draw.rect(self.screen, MUTED, self.screen_rect((end_x, y, width, 8)), 1)
                pygame.draw.line(self.screen, MUTED, self.screen_rect((x, y, width, 8)).center,
                                 self.screen_rect((end_x, y, width, 8)).center)
        for layer in ("reward_blocks", "items", "enemies"):
            for entry in data.get(layer, []):
                x, y, w, h = self.document.rect_for(layer, entry)
                if layer == "reward_blocks":
                    art = tile_art(reward_block_sprite(entry))
                else:
                    art = self.icon(Brush(layer, entry["type"]))
                self.draw_sprite(art, x, y)
                if layer == "reward_blocks" and entry["kind"] == "hidden":
                    pygame.draw.rect(self.screen, (245, 190, 93), self.screen_rect((x, y, w, h)), 1)
        self.draw_sprite(("tivo_sprites", 0), *data["spawn"])
        goal = data.get("goal") or {}
        if "rect" in goal:
            x, y, _, height = goal["rect"]
            pole = sprite(*self.icon(Brush("goal", "flagpole")))
            target = self.screen_rect((x - 4, y, pole.get_width(), height))
            if target.colliderect(self.view):
                self.screen.blit(pygame.transform.scale(pole, target.size), target.topleft)
            flag = sprite("interactable_sprites", 2)
            self.draw_sprite(("interactable_sprites", 2), x + 4 - flag.get_width(), y + 8)
        if "door" in goal:
            self.draw_sprite(self.icon(Brush("goal", "castle_door")), *goal["door"]["rect"][:2])

        mouse = pygame.mouse.get_pos()
        if self.view.collidepoint(mouse):
            if self.stroke is not None and self.stroke[0] == "box":
                _, start, end, _ = self.stroke
            elif self.brush.name == "pico":
                start = self.world_point(mouse)
                end = None
            else:
                start = self.document.snap(self.world_point(mouse), self.free)
                end = None
            if self.brush.layer == "platforms":
                preview = (*start, 2 * TILE, 8)
                if end is not None:
                    destination = self.screen_rect((end[0], start[1], 2 * TILE, 8))
                    pygame.draw.rect(self.screen, ACCENT, destination, 1)
                    pygame.draw.line(self.screen, ACCENT, self.screen_rect(preview).center, destination.center)
            else:
                preview = self.document.brush_rect(self.brush, start, end)
            if preview is not None:
                pygame.draw.rect(self.screen, ACCENT, self.screen_rect(preview), 2)
        self.screen.set_clip(None)

    def run(self):
        clock = pygame.time.Clock()
        while self.running:
            for event in pygame.event.get():
                self.handle_event(event)
            if self.stroke is None and not pygame.key.get_mods() & pygame.KMOD_ALT:
                keys = pygame.key.get_pressed()
                self.camera.x += (keys[pygame.K_RIGHT] - keys[pygame.K_LEFT]) * 6 / self.zoom
                self.camera.y += (keys[pygame.K_DOWN] - keys[pygame.K_UP]) * 6 / self.zoom
                self.clamp_camera()
            self.screen.fill(PANEL)
            self.draw_world()
            self.draw_controls()
            pygame.display.flip()
            clock.tick(60)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("level", nargs="?", default="1", help="Numeric level ID or path to the level JSON")
    parser.add_argument("--list", action="store_true", help="List the levels in this checkout and exit")
    args = parser.parse_args(argv)
    try:
        if args.list or args.level.isdecimal():
            levels = sorted(
                (data["id"], data.get("name", path.stem), path)
                for path in LEVELS_DIR.glob("*.json")
                for data in (json.loads(path.read_bytes()),)
            )
            if args.list:
                for level_id, name, path in levels:
                    print(f"{level_id:>2}  {name}  ({path.name})")
                return
            path = next((path for level_id, _, path in levels if level_id == int(args.level)), None)
            if path is None:
                parser.error(f"level ID {args.level} does not exist (see --list)")
        else:
            path = Path(args.level)
        document = LevelDocument(path)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
    pygame.init()
    try:
        pygame.display.set_caption("Super Tiva Bros Level Painter")
        screen = pygame.display.set_mode((1152, 720), pygame.RESIZABLE)
        LevelPainter(document, screen).run()
    finally:
        palette_icon.cache_clear()
        scaled_sprite.cache_clear()
        sprite.cache_clear()
        pygame.quit()


if __name__ == "__main__":
    main()
