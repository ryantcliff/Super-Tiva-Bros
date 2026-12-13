#!/usr/bin/env python3

import struct
import json
from pathlib import Path
from dataclasses import dataclass

LEVELS_DIR = Path(__file__).resolve().parents[1] / "levels"


def _max_per_level(key):
    """Most entries of `key` in any level (at least 1), same rule as the generator."""
    return max(1, *(
        len(json.loads(path.read_text(encoding="utf-8")).get(key, []))
        for path in LEVELS_DIR.glob("*.json")
    ))


MAX_ITEMS = _max_per_level("items")

MAX_LED_BLOCKS = max(1, *(
    sum(
        block["kind"] in ("question", "brick", "hidden") 
        and block["reward"] in ("led", "battery", "one_flower", "zero_flower", "static_shield", "rgb_led")
        for block in json.loads(path.read_text(encoding="utf-8")).get("reward_blocks", [])
    )
    for path in LEVELS_DIR.glob("*.json")
))

ITEM_BYTES = (MAX_ITEMS + MAX_LED_BLOCKS + 7) // 8

# Each enemy slot: x (int16), y (int16), flags (uint8). Must match protocol.h.
MAX_ENEMIES = _max_per_level("enemies")
ENEMY_STRUCT = struct.Struct("<hhB")
ENEMY_BYTES = MAX_ENEMIES * ENEMY_STRUCT.size
ENEMY_FLAG_ALIVE = 0x01
ENEMY_FLAG_FACING_RIGHT = 0x02

REWARD_STRUCT = struct.Struct("<hhB")
REWARD_BYTES = MAX_LED_BLOCKS * REWARD_STRUCT.size

PACKET_STRUCT = struct.Struct(f"<BBBhhhhBBB{ITEM_BYTES}sHIBBBBBB{ENEMY_BYTES}s{MAX_LED_BLOCKS}s{REWARD_BYTES}shhBhhB5BI")
PROTOCOL_MAGIC = 0xA5
PROTOCOL_VERSION = 0x16

PLAYER_IDLE = 0
PLAYER_WALKING = 1
PLAYER_JUMPING = 2

PLAYER_STATE_BIG_FLAG = 0x80
PLAYER_STATE_SUPER_FLAG = 0x40

FACING_LEFT = 0
FACING_RIGHT = 1


@dataclass(frozen=True)
class EnemyState:
    x: int = 0
    y: int = 0
    flags: int = 0

    @property
    def alive(self) -> bool:
        return bool(self.flags & ENEMY_FLAG_ALIVE)

    @property
    def facing_right(self) -> bool:
        return bool(self.flags & ENEMY_FLAG_FACING_RIGHT)


NO_ENEMIES = tuple(EnemyState() for _ in range(MAX_ENEMIES))


@dataclass(frozen=True)
class GameSnapshot:
    sequence: int
    player_x: int
    player_y: int
    camera_x: int
    camera_y: int
    player_state: int
    facing_direction: int
    level_id: int = 0
    collected_items: bytes = bytes(ITEM_BYTES)
    led_count: int = 0
    score: int = 0
    lives: int = 3
    flag_drop: int = 0
    menu_selection: int = 0
    jump_count: int = 0
    fall_count: int = 0
    stomp_count: int = 0
    enemies: tuple = NO_ENEMIES
    led_pop_ticks: bytes = bytes(MAX_LED_BLOCKS)
    rewards: tuple[tuple[int, int, int], ...] = ((0, 0, 0),) * MAX_LED_BLOCKS
    player_big: bool = False
    player_super: bool = False
    one_shot_x: int = 0
    one_shot_y: int = 0
    one_shot_active: int = 0
    static_shot_x: int = 0
    static_shot_y: int = 0
    static_shot_active: int = 0
    player_shoot_count: int = 0
    reward_block_count: int = 0
    item_pickup_count: int = 0
    enemy_shoot_count: int = 0
    hurt_count: int = 0
    platform_tick: int = 0


def _decode_enemies(raw: bytes) -> tuple:
    return tuple(
        EnemyState(*ENEMY_STRUCT.unpack_from(raw, i * ENEMY_STRUCT.size))
        for i in range(MAX_ENEMIES)
    )


def _encode_enemies(enemies) -> bytes:
    slots = list(enemies)[:MAX_ENEMIES]
    slots += [EnemyState()] * (MAX_ENEMIES - len(slots))
    return b"".join(ENEMY_STRUCT.pack(e.x, e.y, e.flags) for e in slots)


def decode_packet(packet: bytes) -> GameSnapshot:
    if len(packet) != PACKET_STRUCT.size:
        raise ValueError(f"packet must be exactly {PACKET_STRUCT.size} bytes")

    (
        magic,
        version,
        sequence,
        player_x,
        player_y,
        camera_x,
        camera_y,
        player_state,
        facing_direction,
        level_id,
        collected_items,
        led_count,
        score,
        lives,
        flag_drop,
        menu_selection,
        jump_count,
        fall_count,
        stomp_count,
        enemy_bytes,
        led_pop_ticks,
        reward_bytes,
        one_shot_x,
        one_shot_y,
        one_shot_active,
        static_shot_x,
        static_shot_y,
        static_shot_active,
        player_shoot_count,
        reward_block_count,
        item_pickup_count,
        enemy_shoot_count,
        hurt_count,
        platform_tick,
    ) = PACKET_STRUCT.unpack(packet)

    if magic != PROTOCOL_MAGIC:
        raise ValueError("packet magic byte is invalid")

    if version != PROTOCOL_VERSION:
        raise ValueError("packet version is invalid")

    return GameSnapshot(
        sequence=sequence,
        player_x=player_x,
        player_y=player_y,
        camera_x=camera_x,
        camera_y=camera_y,
        player_state=player_state & 0x3F,
        facing_direction=facing_direction,
        level_id=level_id,
        collected_items=collected_items,
        led_count=led_count,
        score=score,
        lives=lives,
        flag_drop=flag_drop,
        menu_selection=menu_selection,
        jump_count=jump_count,
        fall_count=fall_count,
        stomp_count=stomp_count,
        enemies=_decode_enemies(enemy_bytes),
        led_pop_ticks=led_pop_ticks,
        rewards=tuple(REWARD_STRUCT.iter_unpack(reward_bytes)),
        player_big=bool(player_state & PLAYER_STATE_BIG_FLAG),
        player_super=bool(player_state & PLAYER_STATE_SUPER_FLAG),
        one_shot_x=one_shot_x,
        one_shot_y=one_shot_y,
        one_shot_active=one_shot_active,
        static_shot_x=static_shot_x,
        static_shot_y=static_shot_y,
        static_shot_active=static_shot_active,
        player_shoot_count=player_shoot_count,
        reward_block_count=reward_block_count,
        item_pickup_count=item_pickup_count,
        enemy_shoot_count=enemy_shoot_count,
        hurt_count=hurt_count,
        platform_tick=platform_tick,
    )


def encode_packet(snapshot: GameSnapshot) -> bytes:
    """Builds the packet the Tiva would send. Used by tests and fake SPI devices."""
    return PACKET_STRUCT.pack(
        PROTOCOL_MAGIC,
        PROTOCOL_VERSION,
        snapshot.sequence,
        snapshot.player_x,
        snapshot.player_y,
        snapshot.camera_x,
        snapshot.camera_y,
        snapshot.player_state | (PLAYER_STATE_BIG_FLAG if snapshot.player_big else 0) | (PLAYER_STATE_SUPER_FLAG if snapshot.player_super else 0),
        snapshot.facing_direction,
        snapshot.level_id,
        snapshot.collected_items,
        snapshot.led_count,
        snapshot.score,
        snapshot.lives,
        snapshot.flag_drop,
        snapshot.menu_selection,
        snapshot.jump_count,
        snapshot.fall_count,
        snapshot.stomp_count,
        _encode_enemies(snapshot.enemies),
        snapshot.led_pop_ticks,
        b"".join(REWARD_STRUCT.pack(*reward) for reward in snapshot.rewards),
        snapshot.one_shot_x,
        snapshot.one_shot_y,
        snapshot.one_shot_active,
        snapshot.static_shot_x,
        snapshot.static_shot_y,
        snapshot.static_shot_active,
        snapshot.player_shoot_count,
        snapshot.reward_block_count,
        snapshot.item_pickup_count,
        snapshot.enemy_shoot_count,
        snapshot.hurt_count,
        snapshot.platform_tick,
    )
