"""Edits to the existing level format, independent of the editor window."""

import json
from copy import deepcopy
from dataclasses import dataclass
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from shutil import copyfile
from tempfile import NamedTemporaryFile, TemporaryDirectory

from . import generate_levels

TILE = 16
GOAL_SIZES = {"flagpole": (8, 152), "castle_door": (30, 31)}


@dataclass(frozen=True)
class Brush:
    layer: str
    name: str
    reward: str = "led"


def overlaps(first, second):
    x, y, w, h = first
    other_x, other_y, other_w, other_h = second
    return x < other_x + other_w and other_x < x + w and y < other_y + other_h and other_y < y + h


class LevelDocument:
    def __init__(self, path, types=None):
        self.path = Path(path).resolve()
        self.types = generate_levels.read_types() if types is None else types
        self.saved_bytes = self.path.read_bytes()
        self.data = json.loads(self.saved_bytes)
        self.saved = deepcopy(self.data)
        floor = next((solid for solid in self.data["solids"] if solid.get("sprite") == "ground"), None)
        self.origin = tuple(floor["rect"][:2]) if floor else (0, 0)
        self.history = []
        self.redo_history = []
        self.before_edit = None

    @property
    def dirty(self):
        return self.data != self.saved

    def snap(self, point, free=False):
        x, y = point
        if free:
            return x, y
        origin_x, origin_y = self.origin
        return x - (x - origin_x) % TILE, y - (y - origin_y) % TILE

    def rect_for(self, layer, entry):
        if layer == "enemies":
            w, h = self.types[layer][entry["type"]]["hitbox"]
            x, y, direction = generate_levels.enemy_placement(self.data, entry, (w, h))
            return x, y + direction * h, w, h
        return entry["rect"]

    def pico_pipe_at(self, point):
        x, y = point
        options = []
        for pipe in self.data.get("pipes", []):
            if pipe.get("mouth") not in ("top", "bottom"):
                continue
            left, top, width, height = pipe["rect"]
            mouth = top if pipe["mouth"] == "top" else top + height
            if left <= x < left + width and abs(y - mouth) < TILE:
                options.append((abs(y - mouth), pipe["id"]))
        return min(options)[1] if options else None

    def erase_pico(self, point):
        pipe_id = self.pico_pipe_at(point)
        for index, enemy in enumerate(self.data.get("enemies", [])):
            if pipe_id is not None and enemy.get("pipe") == pipe_id and enemy["type"] == "pico":
                del self.data["enemies"][index]
                return True
        return False

    def brush_rect(self, brush, start, end=None):
        x, y = start
        if brush.layer == "goal":
            return x, y, *GOAL_SIZES[brush.name]
        if brush.name == "pico":
            pipe_id = self.pico_pipe_at(start)
            if pipe_id is None:
                return None
            try:
                rect = self.rect_for("enemies", {"type": "pico", "pipe": pipe_id})
            except ValueError:
                return None
            x, y, w, h = rect
            return rect if 0 <= x <= self.data["width"] - w and 0 <= y <= self.data["height"] - h else None
        if brush.layer in ("items", "enemies"):
            w, h = self.types[brush.layer][brush.name]["hitbox"]
            return x, y, w, h
        if brush.layer == "solids" and end is not None:
            end_x, end_y = end
            return min(x, end_x), min(y, end_y), abs(x - end_x) + TILE, abs(y - end_y) + TILE
        return x, y, TILE, TILE

    def paint(self, brush, start, end=None):
        if brush.layer == "platforms":
            x, y = start
            end_x = end[0] if end is not None else x
            max_x = self.data["width"] - 2 * TILE
            max_y = self.data["height"] - 8
            if x == end_x or not (0 <= x <= max_x and 0 <= end_x <= max_x and 0 <= y <= max_y):
                return False
            self.data.setdefault("platforms", []).append({
                "rect": [x, y, 2 * TILE, 8], "end": [end_x, y], "speed": 40,
            })
            return True
        if brush.layer == "enemies" and brush.name == "pico":
            pipe_id = self.pico_pipe_at(start)
            enemies = self.data.get("enemies", [])
            if pipe_id is None or any(e["type"] == "pico" and e.get("pipe") == pipe_id for e in enemies):
                return False
            if self.brush_rect(brush, start) is None:
                return False
            self.data.setdefault("enemies", []).append({"type": "pico", "pipe": pipe_id})
            return True
        x, y, w, h = self.brush_rect(brush, start, end)
        if x < 0 or y < 0 or x + w > self.data["width"] or y + h > self.data["height"]:
            return False
        if brush.layer == "spawn":
            self.data["spawn"] = [x, y]
            return True

        rect = [x, y, w, h]
        if brush.layer == "goal":
            goal = self.data.get("goal") or {}
            self.data["goal"] = goal
            entry = {"type": brush.name, "rect": rect}
            if brush.name == "flagpole":
                goal.update(entry)
            else:
                goal["door"] = entry
            return True

        layers = ("solids", "reward_blocks") if brush.layer in ("solids", "reward_blocks") else (brush.layer,)
        if any(overlaps(rect, self.rect_for(layer, entry)) for layer in layers for entry in self.data.get(layer, [])):
            return False
        if brush.layer in ("solids", "decor"):
            entry = {"rect": rect, "sprite": brush.name}
        elif brush.layer == "reward_blocks":
            underground = brush.name == "underground_brick"
            entry = {"kind": "brick" if underground else brush.name, "rect": rect, "reward": brush.reward}
            if underground:
                entry["sprite"] = "underground_brick"
        elif brush.layer == "enemies":
            entry = {"type": brush.name, "x": x, "y": y}
        else:
            entry = {"type": brush.name, "rect": rect}
        self.data.setdefault(brush.layer, []).append(entry)
        return True

    def erase(self, layer, point):
        if layer == "goal":
            return False
        x, y = point
        entries = self.data.get(layer, [])
        for index in range(len(entries) - 1, -1, -1):
            entry = entries[index]
            if layer == "enemies" and entry["type"] == "pico":
                continue
            left, top, width, height = self.rect_for(layer, entry)
            right, bottom = left + width, top + height
            if not (left <= x < right and top <= y < bottom):
                continue
            if layer != "solids":
                del entries[index]
                return True

            tile_x = x - (x - left) % TILE
            tile_y = y - (y - top) % TILE
            tile_right = min(tile_x + TILE, right)
            tile_bottom = min(tile_y + TILE, bottom)
            pieces = (
                [left, top, width, tile_y - top],
                [left, tile_bottom, width, bottom - tile_bottom],
                [left, tile_y, tile_x - left, tile_bottom - tile_y],
                [tile_right, tile_y, right - tile_right, tile_bottom - tile_y],
            )
            entries[index:index + 1] = [{**entry, "rect": piece} for piece in pieces if piece[2] and piece[3]]
            return True
        return False

    def begin_edit(self):
        self.before_edit = deepcopy(self.data)

    def end_edit(self):
        if self.before_edit is not None and self.before_edit != self.data:
            self.history.append(self.before_edit)
            self.redo_history.clear()
        self.before_edit = None

    def undo(self):
        self.end_edit()
        if not self.history:
            return False
        self.redo_history.append(self.data)
        self.data = self.history.pop()
        return True

    def redo(self):
        self.end_edit()
        if not self.redo_history:
            return False
        self.history.append(self.data)
        self.data = self.redo_history.pop()
        return True

    def validate(self, contents):
        # Give a private instance of the generator a complete set of staged levels.
        spec = spec_from_file_location("_level_painter_validator", generate_levels.__file__)
        validator = module_from_spec(spec)
        spec.loader.exec_module(validator)
        with TemporaryDirectory() as directory:
            validator.LEVELS_DIR = Path(directory)
            for path in self.path.parent.glob("*.json"):
                if path != self.path:
                    copyfile(path, validator.LEVELS_DIR / path.name)
            (validator.LEVELS_DIR / self.path.name).write_bytes(contents)
            validator.generate(validator.read_levels(self.types), self.types)

    def save(self):
        if self.path.read_bytes() != self.saved_bytes:
            raise ValueError("The level changed outside the editor. Reopen it before saving.")
        if not self.dirty:
            return False
        contents = (json.dumps(self.data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        self.validate(contents)
        temporary_path = None
        try:
            with NamedTemporaryFile(dir=self.path.parent, suffix=".tmp", delete=False) as temporary:
                temporary_path = Path(temporary.name)
                temporary.write(contents)
            if self.path.read_bytes() != self.saved_bytes:
                raise ValueError("The level changed outside the editor. Reopen it before saving.")
            temporary_path.replace(self.path)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
        self.saved_bytes = contents
        self.saved = deepcopy(self.data)
        return True
