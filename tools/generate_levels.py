#!/usr/bin/env python3
"""Generate Tiva C level registry from authored levels/*.json.

The Pi reads the same JSON directly. This script does not require pygame.
Run from any directory: python3 tools/generate_levels.py [--check]
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEVELS_DIR = ROOT / "levels"
HEADER = ROOT / "include" / "level_data.h"
SOURCE = ROOT / "src" / "level_data.c"
ITEM_TYPES_FILE = ROOT / "config" / "item_types.json"
SOLID_SPRITES = (
    "brick", "ground", "question_block", "chiseled_block",
    "underground_block", "underground_brick", "underground_chiseled_block",
    "treetop_left", "treetop_middle", "treetop_right" 
)


def integer(value, field, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{field} must be an integer in [{minimum}, {maximum}]")
    return value

def read_types():
    config_dir = ROOT / "config"

    return {
        "items": read_item_types(),
        "blocks": json.loads(
            (config_dir / "block_types.json").read_text(encoding="utf-8")
        )["types"],
        "enemies": json.loads(
            (config_dir / "enemy_types.json").read_text(encoding="utf-8")
        )["types"],
        "projectiles": json.loads(
            (config_dir / "projectile_types.json").read_text(encoding="utf-8")
        )["types"],
        "interactables": json.loads(
            (config_dir / "interactable_types.json").read_text(encoding="utf-8")
        )["types"],
        "audio": json.loads(
            (config_dir / "audio_events.json").read_text(encoding="utf-8")
        )["types"],
        "rules": json.loads(
            (config_dir / "game_rules.json").read_text(encoding="utf-8")
        )["types"],
        "player": json.loads(
            (config_dir / "player.json").read_text(encoding="utf-8")
        )["types"],
        "hazards": json.loads(
            (config_dir / "hazard_types.json").read_text(encoding="utf-8")
        )["types"],
        "effects": json.loads(
            (config_dir / "status_effects.json").read_text(encoding="utf-8")
        )["types"]
    }

def read_item_types():
    item_types = json.loads(
        ITEM_TYPES_FILE.read_text(encoding="utf-8")
    )["types"]
    for name, definition in item_types.items():
        integer(definition["points"], f"{name}: points", 0, 65535)
        effects = definition.get("effects")
        if not isinstance(effects, list) or not effects:
            raise ValueError(f"{name}: effects must be a populated list")

        for effect in effects:
            if not isinstance(effect, dict) or not isinstance(effect.get("kind"), str):
                raise ValueError(f"{name}: each effects needs a kind")

            if effect["kind"] == "increment_counter":
                if effect.get("counter") not in ("leds", "health", "lives"):
                    raise ValueError(f"{name}: unknown counter")
                integer(effect.get("amount"), f"{name}: effect amount", 1, 65535)

    return item_types


def enemy_placement(level, spawn, hitbox):
    """Return spawn coordinates and the emergence direction (0 for normal enemies)."""
    if spawn["type"] != "pico":
        return spawn.get("x"), spawn.get("y"), 0
    pipe = next((p for p in level.get("pipes", []) if p["id"] == spawn.get("pipe")), None)
    if pipe is None or pipe.get("mouth") not in ("top", "bottom"):
        raise ValueError(f"Pico needs an existing top or bottom pipe, got {spawn.get('pipe')!r}")
    x, y, width, height = pipe["rect"]
    hit_width, hit_height = hitbox
    if width < hit_width or height < hit_height:
        raise ValueError(f"Pipe {pipe['id']} is too small for Pico")
    x += (width - hit_width) // 2
    if pipe["mouth"] == "top":
        return x, y, -1
    return x, y + height - hit_height, 1


def read_levels(types):
    paths = sorted(LEVELS_DIR.glob("*.json"))
    if not paths:
        raise ValueError("No level JSON files in levels/")

    item_types = types["items"]
    levels = []
    ids = set()
    symbols = set()
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        ident = integer(data["id"], f"{path.name}: id", 0, 255)
        symbol = data["symbol"]
        if not isinstance(symbol, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]*", symbol):
            raise ValueError(f"{path.name}: symbol must be C-safe uppercase identifier")
        if ident in ids or symbol in symbols:
            raise ValueError(f"{path.name}: duplicate ID or symbol")
        ids.add(ident)
        symbols.add(symbol)

        width = integer(data["width"], f"{path.name}: width", 1, 32767)
        height = integer(data["height"], f"{path.name}: height", 1, 32767)
        spawn = data["spawn"]
        if not isinstance(spawn, list) or len(spawn) != 2:
            raise ValueError(f"{path.name}: spawn must be [x, y]")
        sx = integer(spawn[0], f"{path.name}: spawn x", 0, width - 1)
        sy = integer(spawn[1], f"{path.name}: spawn y", 0, height - 1)

        solids = data["solids"]
        if not isinstance(solids, list):
            raise ValueError(f"{path.name}: solids must be a list")
        for i, solid in enumerate(solids):
            rect = solid["rect"]
            if not isinstance(rect, list) or len(rect) != 4:
                raise ValueError(f"{path.name}: solid {i} needs rect [x,y,w,h]")
            x = integer(rect[0], f"{path.name}: solid {i} x", 0, width-1)
            y = integer(rect[1], f"{path.name}: solid {i} y", 0, height-1)
            w = integer(rect[2], f"{path.name}: solid {i} width", 1, 65535)
            h = integer(rect[3], f"{path.name}: solid {i} height", 1, 65535)
            if x+w > width or y+h > height:
                raise ValueError(f"{path.name}: solid {i} extends outside level")
            sprite = solid.get("sprite")
            if sprite is not None and sprite not in SOLID_SPRITES:
                raise ValueError(f"{path.name}: unsupported sprite '{sprite}' (add renderer mapping first)")
            if sprite is not None and (w % 16 or h % 16):
                raise ValueError(f"{path.name}: {sprite} dimensions must be multiples of 16")
        for block in data.get("reward_blocks", []):
            sprite = block.get("sprite")
            if sprite is not None and (block["kind"] != "brick" or sprite not in ("brick", "underground_brick")):
                raise ValueError(f"{path.name}: unsupported reward block sprite {sprite!r}")
        if not isinstance(data.get("background"), str) or not data["background"]:
            raise ValueError(f"{path.name}: background folder required")
        integer(data.get("background_frame", 0), f"{path.name}: background frame", 0, 255)

        # goal validation
        goal = data.get("goal")
        if goal is not None:
            if not isinstance(goal, dict):
                raise ValueError(f"{path.name}: goal must be an object")

            for label, entry, action in (
                ("flagpole", goal, "start_finish_sequence"),
                ("door", goal.get("door"), "finish_level"), 
            ):
                if not isinstance(entry, dict):
                    raise ValueError(f"{path.name}: goal needs a {label} object")
                name = entry.get("type")
                definition = types["interactables"].get(name) if isinstance(name, str) else None
                if definition is None or definition.get("action") != action:
                    raise ValueError(f"{path.name}: unsupported {label} type {name!r}")

                rect = entry.get("rect")
                if not isinstance(rect, list) or len(rect) != 4:
                    raise ValueError(f"{path.name}: {label} needs rect [x, y, w, h]")

                x = integer(rect[0], f"{label} x", 0, width - 1)
                y = integer(rect[1], f"{label} y", 0, height - 1)
                integer(rect[2], f"{label} width", 1, width - x)
                integer(rect[3], f"{label} height", 1, height - y)
            
            rect = goal.get("rect")

            if not isinstance(rect, list) or len(rect) != 4:
                raise ValueError(f"{path.name}: goal needs rect [x, y, w, h]")

            gx = integer(rect[0], "goal x", 0, width - 1)
            gy = integer(rect[1], "goal y", 0, height - 1)
            gw = integer(rect[2], "goal width", 1, width)
            gh = integer(rect[3], "goal height", 1, height)

            if gx + gw > width or gy + gh > height:
                raise ValueError(f"{path.name}: goal extends outside level")

        # Check item types against the shared registry
        for item in data.get("items", []):
            if item["type"] not in item_types:
                raise ValueError(f"Unknown item: {item['type']}")

        for i, platform in enumerate(data.get("platforms", [])):
            label = f"{path.name}: platform {i}"
            x, y, w, h = platform["rect"]
            end_x, end_y = platform["end"]
            integer(w, f"{label} width", 16, width)
            integer(h, f"{label} height", 8, 8)
            integer(x, f"{label} x", 0, width - w)
            integer(y, f"{label} y", 0, height - h)
            integer(end_x, f"{label} end x", 0, width - w)
            integer(end_y, f"{label} end y", y, y)
            integer(platform["speed"], f"{label} speed", 1, 65535)
            if w % 16 or x == end_x:
                raise ValueError(f"{label} needs a tile-aligned width and a nonzero horizontal route")

        # Check enemies against the shared registry (config/enemy_types.json)
        enemies = data.get("enemies", [])
        if not isinstance(enemies, list):
            raise ValueError(f"{path.name}: enemies must be a list")
        pico_pipes = set()
        for i, spawn in enumerate(enemies):
            if not isinstance(spawn, dict):
                raise ValueError(f"{path.name}: enemy {i} must be an object")
            definition = types["enemies"].get(spawn.get("type"))
            if definition is None:
                raise ValueError(f"{path.name}: enemy {i} has unknown type {spawn.get('type')!r}")
            hit_w, hit_h = definition["hitbox"]
            x, y, direction = enemy_placement(data, spawn, (hit_w, hit_h))
            integer(x, f"{path.name}: enemy {i} x", 0, width - hit_w)
            integer(y, f"{path.name}: enemy {i} y", 0, height - hit_h)
            if direction:
                pipe_id = spawn["pipe"]
                if pipe_id in pico_pipes:
                    raise ValueError(f"{path.name}: pipe {pipe_id!r} already has a Pico")
                pico_pipes.add(pipe_id)
                integer(y + direction * hit_h, f"{path.name}: Pico {pipe_id} extended y", 0, height - hit_h)

        levels.append(data)
    return sorted(levels, key=lambda item: item["id"])


def generate(levels, types):
    header = [
        "/* GENERATED by tools/generate_levels.py; DO NOT EDIT. */",
        "#ifndef LEVEL_DATA_H", "#define LEVEL_DATA_H", "",
        "#include <stddef.h>", "#include <stdint.h>", "",
        "typedef enum {",
    ]
    for level in levels:
        header.append(f"    LEVEL_ID_{level['symbol']} = {level['id']},")
    header += [
        "} LevelID;", "",
        "typedef struct {",
        "    int16_t x;", "    int16_t y;",
        "    uint16_t width;", "    uint16_t height;",
        "} LevelSolid;", "",
    ]
    item_types = types["items"]
    header += ["typedef enum {"]
    for name, definition in item_types.items():
        header.append(f"    ITEM_TYPE_{name.upper()} = {definition['id']},")
    header += [
        "} item_type;", "",
        "typedef enum {",
        "    ITEM_EFFECT_INCREMENT_COUNTER,",
        "} ItemEffectKind;", "",
        "typedef enum {",
        "    ITEM_COUNTER_LEDS,",
        "} ItemCounter;", "",
        "typedef struct {",
        "    item_type type;",
        "    LevelSolid rect;",
        "    ItemEffectKind effect_kind;",
        "    ItemCounter effect_counter;",
        "    uint16_t effect_amount;",
        "    uint16_t points;",
        "} LevelItem;", "",
        "typedef struct{",
        "   LevelSolid rect;",
        "   item_type reward;",
        "   uint8_t hidden;",
        "} LevelRewardBlock;", "",
        "typedef enum{",
        "   PIPE_MOUTH_TOP, PIPE_MOUTH_BOTTOM, PIPE_MOUTH_LEFT, PIPE_MOUTH_RIGHT,",
        "} PipeMouth;", "",
        "typedef struct {",
        "   LevelSolid entrance;",
        "   LevelSolid exit;",
        "   PipeMouth entrance_mouth;",
        "   PipeMouth exit_mouth;",
        "   int16_t exit_camera_y;",
        "} LevelPipeLink;", "",
        "/* One enemy spawn. type is the id from config/enemy_types.json, which",
        " * matches the enemy_type enum in statistics.h. Per-type numbers are",
        " * copied in so the Tiva never has to read the config. */",
        "typedef struct {",
        "    uint8_t type;",
        "    int16_t x;",
        "    int16_t y;",
        "    uint8_t width;",
        "    uint8_t height;",
        "    float speed;",
        "    float stomp_bounce;",
        "    uint16_t points;",
        "   uint8_t health;",
        "   uint8_t vulnerable_to_projectiles;",
        "   uint16_t attack_interval_ms;",
        "   int8_t pipe_direction; /* -1 up, 1 down, 0 normal enemy */",
        "} LevelEnemy;", "",
        "typedef struct {",
        "    LevelSolid rect;",
        "    int16_t end_x;",
        "    uint16_t speed;",
        "} LevelPlatform;", "",
        "typedef struct {",
        "    LevelID id;", "    uint16_t width;", "    uint16_t height;",
        "    float spawn_x;", "    float spawn_y;",
        "    const LevelSolid *solids;", "    size_t solid_count;",
        "   LevelSolid goal;",
        "   uint8_t has_goal;",
        "   LevelSolid goal_door;",
        "    const LevelItem *items;",
        "    size_t item_count;",
        "    const LevelEnemy *enemies;",
        "    size_t enemy_count;",
        "    const LevelPipeLink *pipe_links;",
        "    size_t pipe_link_count;",
        "   const LevelRewardBlock *led_blocks;",
        "   size_t led_block_count;",
        "    const LevelPlatform *platforms;",
        "    size_t platform_count;",
        "} LevelDefinition;", "",
        "const LevelDefinition *level_get(LevelID id);",
        "const LevelDefinition *level_get_next(LevelID id);",
        "",
        "#endif", "",
    ]

    source = [
        "/* GENERATED by tools/generate_levels.py; DO NOT EDIT. */",
        '#include "level_data.h"', "", "#define ARRAY_COUNT(a) (sizeof(a) / sizeof((a)[0]))", "",
    ]

    solids_by_level = {}

    for level in levels:
        
        solids = level["solids"] + [
            block
            for block in level.get("reward_blocks", [])
            if block["kind"] in ("question", "brick")
        ]

        for pipe in level.get("pipes", []):
            if "tiles" not in pipe:
                solids.append({"rect": pipe["rect"]})
                continue

            x, y, _, _ = pipe["rect"]
            for tile in pipe["tiles"]:
                offset_x, offset_y = tile["at"]
                solids.append({"rect": [x + offset_x, y + offset_y, 16, 16] })
        
        solids_by_level[level["id"]] = solids

        arr = f"level_{level['id']}_solids"
        if solids:
            source.append(f"static const LevelSolid {arr}[] = {{")
            for solid in solids:
                x, y, w, h = solid["rect"]
                source.append(f"    {{{x}, {y}, {w}, {h}}},")
            source += ["};", ""]

    for level in levels:
        items = level.get("items", [])
        if items:
            source.append(f"static const LevelItem level_{level['id']}_items[] = {{")
            for item in items:
                x, y, w, h = item["rect"]
                effect = item_types[item["type"]]["effects"][0]
                source.append(
                    f"    {{ITEM_TYPE_{item['type'].upper()}, {{{x}, {y}, {w}, {h}}}, "
                    f"ITEM_EFFECT_{effect['kind'].upper()}, "
                    f"ITEM_COUNTER_{effect['counter'].upper()}, "
                    f"{effect['amount']}u, "
                    f"{item_types[item['type']]['points']}u}},"
                )
            source += ["};", ""]

    enemy_types = types["enemies"]
    for level in levels:
        enemies = level.get("enemies", [])
        if enemies:
            source.append(f"static const LevelEnemy level_{level['id']}_enemies[] = {{")
            for spawn in enemies:
                definition = enemy_types[spawn["type"]]
                health = integer(definition["health"], "enemy health", 1, 255)
                vulnerable = int(definition["combat"]["vulnerable_to_projectiles"])
                hit_w, hit_h = definition["hitbox"]
                x, y, direction = enemy_placement(level, spawn, (hit_w, hit_h))
                bounce = definition["combat"]["stomp_bounce"]
                bounce_strength = bounce["strength"] if bounce.get("enabled") else 0
                source.append(
                    f"    {{{definition['id']}u, {x}, {y}, "
                    f"{hit_w}u, {hit_h}u, "
                    f"{float(definition['movement']['speed'])}f, "
                    f"{float(bounce_strength)}f, "
                    f"{definition['defeat_points']}u, {health}u, {vulnerable}u, "
                    f"{definition['attack']['interval_ms']}u, {direction}}},  /* {spawn['type']} */"
                )
            source += ["};", ""]

    pipe_arrays = {}
    for level in levels:
        pipes = level.get("pipes", [])
        pipes_by_id = {pipe["id"]: pipe for pipe in pipes}
        rows = []
        for pipe in pipes:
            if pipe["kind"] != "departure":
                continue
            destination = pipes_by_id[pipe["exit"]]
            entrance_rect = ", ".join(map(str, pipe["rect"]))
            entrance_mouth = f"PIPE_MOUTH_{pipe['mouth'].upper()}"
            exit_rect = ", ".join(map(str, destination["rect"]))
            exit_mouth = f"PIPE_MOUTH_{destination['mouth'].upper()}"
            exit_camera_y = integer(
                destination.get("camera_y", -1),
                f"{destination['id']}: camera_y",
                -1,
                max(0, level["height"] - 224),
            )
            rows.append(
                f"  {{{{{entrance_rect}}}, {{{exit_rect}}}, "
                f"{entrance_mouth}, {exit_mouth}, {exit_camera_y}}},"
            )

        if rows:
            name = f"level_{level['id']}_pipe_links"
            pipe_arrays[level["id"]] = name
            source += [f"static const LevelPipeLink {name}[] = {{", *rows, "};", ""]

    led_block_data = {}
    max_led_blocks = 1
    for level in levels:
        blocks = [
            block for block in level.get("reward_blocks", [])
            if block["kind"] in ("question", "brick", "hidden")
            and block["reward"] in ("led", "battery", "one_flower", "zero_flower", "static_shield", "rgb_led")
        ]
        if not blocks:
            continue

        name = f"level_{level['id']}_led_blocks"
        source.append(f"static const LevelRewardBlock {name}[] = {{")
        for block in blocks:
            x, y, w, h = block["rect"]
            reward = block["reward"].upper()
            hidden = int(block["kind"] == "hidden")
            source.append(f"    {{{{{x}, {y}, {w}, {h}}}, ITEM_TYPE_{reward}, {hidden}}},")
        source += ["};", ""]

        led_block_data[level["id"]] = f"{name}, ARRAY_COUNT({name})"
        max_led_blocks = max(max_led_blocks, len(blocks))

    max_solids = max(1, max(map(len, solids_by_level.values())))
    header.insert(header.index("#endif"), f"#define LEVEL_MAX_SOLIDS {max_solids}")
    header.insert(header.index("#endif"), f"#define LEVEL_MAX_LED_BLOCKS {max_led_blocks}")

    for level in levels:
        platforms = level.get("platforms", [])
        if platforms:
            source.append(f"static const LevelPlatform level_{level['id']}_platforms[] = {{")
            for platform in platforms:
                rect = ", ".join(map(str, platform["rect"]))
                source.append(f"    {{{{{rect}}}, {platform['end'][0]}, {platform['speed']}u}},")
            source += ["};", ""]
    source.append("static const LevelDefinition levels[] = {")

    for level in levels:
        arr = f"level_{level['id']}_solids"

        ptr, count = (
            (arr, f"ARRAY_COUNT({arr})")
            if solids_by_level[level["id"]]
            else ("NULL", "0u")
        )

        items = level.get("items", [])
        item_arr = f"level_{level['id']}_items"
        item_ptr, item_count = (
            (item_arr, f"ARRAY_COUNT({item_arr})")
            if items
            else ("NULL", "0u")
        )

        goal = level.get("goal")

        if goal is not None:
            gx, gy, gw, gh = goal["rect"]
            goal_data = f"{{{gx}, {gy}, {gw}, {gh}}}"
            has_goal = "1u"
            dx, dy, dw, dh = goal["door"]["rect"]
            door_data = f"{{{dx}, {dy}, {dw}, {dh}}}"
        else:
            goal_data = "{0, 0, 0, 0}"
            has_goal = "0u"
            door_data = "{0, 0, 0, 0}"

        enemy_arr = f"level_{level['id']}_enemies"
        enemy_ptr, enemy_count = (
            (enemy_arr, f"ARRAY_COUNT({enemy_arr})")
            if level.get("enemies", [])
            else ("NULL", "0u")
        )

        pipe_array = pipe_arrays.get(level["id"])
        pipe_data = f"{pipe_array}, ARRAY_COUNT({pipe_array})" if pipe_array else "NULL, 0u"

        led_data = led_block_data.get(level["id"], "NULL, 0u")
        platform_array = f"level_{level['id']}_platforms"
        platform_data = f"{platform_array}, ARRAY_COUNT({platform_array})" if level.get("platforms") else "NULL, 0u"

        source.append(
            f"    {{LEVEL_ID_{level['symbol']}, "
            f"{level['width']}, {level['height']}, "
            f"{level['spawn'][0]}.0f, "
            f"{level['spawn'][1]}.0f, "
            f"{ptr}, {count}, "
            f"{goal_data}, {has_goal}, {door_data}, {item_ptr}, {item_count}, "
            f"{enemy_ptr}, {enemy_count}, {pipe_data}, {led_data}, {platform_data}}},"
        )

    source += [
        "};", "",
        "const LevelDefinition *level_get(LevelID id) {",
        "    size_t i;",
        "    for (i = 0; i < ARRAY_COUNT(levels); ++i) {",
        "        if (levels[i].id == id) {", "            return &levels[i];",
        "        }", "    }", "    return NULL;", "}", "",
    ]
    source += [
        "const LevelDefinition *level_get_next(LevelID id) {",
        "   size_t i;",
        "   for(i = 0; i < ARRAY_COUNT(levels); ++i){",
        "       if(levels[i].id == id){",
        "           if(i + 1u < ARRAY_COUNT(levels)){",
        "               return &levels[i + 1u];",
        "           }",
        "           return NULL;",
        "       }",
        "   }",
        "   return NULL;",
        "}",
        "",
    ]
    max_items = max(1, *(len(level.get("items", [])) for level in levels))
    header.insert(
        header.index("#endif"),
        f"#define LEVEL_MAX_ITEMS {max_items}"
    )
    max_enemies = max(1, *(len(level.get("enemies", [])) for level in levels))
    header.insert(
        header.index("#endif"),
        f"#define LEVEL_MAX_ENEMIES {max_enemies}"
    )
    return "\n".join(header), "\n".join(source)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="Fail if generated C files are out of date")
    args = parser.parse_args()
    try:
        types = read_types()
        levels = read_levels(types)
        expected = generate(levels, types)
        files = ((HEADER, expected[0]), (SOURCE, expected[1]))
        stale = [p for p, content in files if not p.exists() or p.read_text(encoding="utf-8") != content]
        if args.check:
            if stale:
                print("Stale generated files: " + ", ".join(str(p.relative_to(ROOT)) for p in stale))
                return 1
            print(f"Level data current: {len(levels)} level(s)")
        else:
            for path, content in files:
                path.write_text(content, encoding="utf-8", newline="\n")
            print(f"Generated level_data.h and level_data.c for {len(levels)} level(s)")
        return 0
    except (ValueError, KeyError, OSError, json.JSONDecodeError) as exc:
        print(f"Level generation error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
