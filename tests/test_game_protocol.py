#!/usr/bin/env python3

import unittest
from pi.game_protocol import (
    decode_packet,
    encode_packet,
    EnemyState,
    GameSnapshot,
    PACKET_STRUCT,
    ITEM_BYTES,
    MAX_ENEMIES,
    ENEMY_FLAG_ALIVE,
    ENEMY_FLAG_FACING_RIGHT,
)


class GameProtocolTests(unittest.TestCase):
    def test_decodes_hand_built_header(self):
        """Byte-level check of the start of the packet, so the encoder and
        decoder can't both be wrong in the same way without a test noticing."""
        header = bytes([
            0xA5, 0x15, 0x07,
            0x34, 0x12,
            0xFE, 0xFF,
            0x00, 0x00,
            0x00, 0x01,
            0x01, 0x01,
            0x07, 0x05,
        ]) + bytes(ITEM_BYTES - 1) + bytes([
            0x2C, 0x01,
            0x78, 0x56, 0x34, 0x12,
            0x05,
            0x00, 0x00, 0x00, 0x00,
            0x03,
        ])
        enemy_bytes = bytes([0x50, 0x01, 0xF0, 0xFF, 0x03])
        packet = header + enemy_bytes + bytes(PACKET_STRUCT.size - len(header) - len(enemy_bytes))

        snapshot = decode_packet(packet)

        self.assertEqual(snapshot.sequence, 7)
        self.assertEqual(snapshot.player_x, 0x1234)
        self.assertEqual(snapshot.player_y, -2)
        self.assertEqual(snapshot.camera_x, 0)
        self.assertEqual(snapshot.camera_y, 256)
        self.assertEqual(snapshot.player_state, 1)
        self.assertEqual(snapshot.facing_direction, 1)
        self.assertEqual(snapshot.level_id, 0x07)
        self.assertEqual(snapshot.collected_items, bytes([0x05]) + bytes(ITEM_BYTES - 1))
        self.assertEqual(snapshot.led_count, 300)
        self.assertEqual(snapshot.score, 0x12345678)
        self.assertEqual(snapshot.lives, 5)
        self.assertEqual(snapshot.stomp_count, 3)
        self.assertEqual(len(snapshot.enemies), MAX_ENEMIES)
        first = snapshot.enemies[0]
        self.assertEqual((first.x, first.y), (0x0150, -16))
        self.assertTrue(first.alive)
        self.assertTrue(first.facing_right)

    def test_round_trips_through_encoder(self):
        snapshot = GameSnapshot(
            sequence=200, player_x=-5, player_y=190, camera_x=64, camera_y=0,
            player_state=2, facing_direction=0, level_id=1,
            led_count=12, score=999, lives=2, flag_drop=10, menu_selection=1,
            jump_count=4, fall_count=1, stomp_count=9,
            platform_tick=123456,
            enemies=(EnemyState(300, 192, ENEMY_FLAG_ALIVE),) +
                    tuple(EnemyState() for _ in range(MAX_ENEMIES - 1)),
        )
        self.assertEqual(decode_packet(encode_packet(snapshot)), snapshot)

    def test_enemy_flags(self):
        self.assertFalse(EnemyState(0, 0, 0).alive)
        self.assertTrue(EnemyState(0, 0, ENEMY_FLAG_ALIVE).alive)
        self.assertFalse(EnemyState(0, 0, ENEMY_FLAG_ALIVE).facing_right)
        self.assertTrue(EnemyState(0, 0, ENEMY_FLAG_FACING_RIGHT).facing_right)

    def test_rejects_incorrect_packet_length(self):
        short_packet = bytes(12)
        with self.assertRaisesRegex(ValueError, f"{PACKET_STRUCT.size} bytes"):
            decode_packet(short_packet)

    def test_rejects_incorrect_magic(self):
        packet = bytearray(encode_packet(GameSnapshot(0, 0, 0, 0, 0, 0, 0)))
        packet[0] = 0x00
        with self.assertRaisesRegex(ValueError, "magic"):
            decode_packet(bytes(packet))

    def test_rejects_unsupported_version(self):
        packet = bytearray(encode_packet(GameSnapshot(0, 0, 0, 0, 0, 0, 0)))
        packet[1] = 0x02
        with self.assertRaisesRegex(ValueError, "version"):
            decode_packet(bytes(packet))


if __name__ == "__main__":
    unittest.main()
