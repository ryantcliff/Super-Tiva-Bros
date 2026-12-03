/* Build from the repo root:
 *   gcc -std=c99 -Wall -Iinclude tests/test_protocol.c src/protocol.c -o protocol_test && ./protocol_test
 * Checks each field at its offset, so it keeps working when LEVEL_MAX_ITEMS or
 * LEVEL_MAX_ENEMIES change. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "protocol.h"

#define IB PROTOCOL_ITEM_BYTES

int main(void){
    GameSnapshot snapshot;
    uint8_t packet[PROTOCOL_PACKET_SIZE];

    memset(&snapshot, 0, sizeof(snapshot));
    snapshot.sequence = 7u;
    snapshot.player_x = 0x1234;
    snapshot.player_y = -2;
    snapshot.camera_x = 0;
    snapshot.camera_y = 256;
    snapshot.player_state = PLAYER_WALKING;
    snapshot.facing_direction = FACING_RIGHT;
    snapshot.level_id = 7u;
    snapshot.collected_items[0] = 0x05u;
    snapshot.led_count = 300u;
    snapshot.score = 0x12345678u;
    snapshot.lives = 5u;
    snapshot.flag_drop = 0x80u;
    snapshot.menu_selection = 2u;
    snapshot.jump_count = 9u;
    snapshot.fall_count = 4u;
    snapshot.stomp_count = 3u;
    snapshot.enemies[0].x = 0x0150;
    snapshot.enemies[0].y = -16;
    snapshot.enemies[0].flags = ENEMY_FLAG_ALIVE | ENEMY_FLAG_FACING_RIGHT;

    memset(packet, 0xEE, sizeof(packet));
    assert(protocol_encode(&snapshot, packet) == PROTOCOL_PACKET_SIZE);

    /* header */
    assert(packet[0] == PROTOCOL_MAGIC);
    assert(packet[1] == PROTOCOL_VERSION);
    assert(packet[2] == 7u);
    /* player and camera, little endian */
    assert(packet[3] == 0x34 && packet[4] == 0x12);
    assert(packet[5] == 0xFE && packet[6] == 0xFF);
    assert(packet[7] == 0x00 && packet[8] == 0x00);
    assert(packet[9] == 0x00 && packet[10] == 0x01);
    assert(packet[11] == PLAYER_WALKING && packet[12] == FACING_RIGHT);
    assert(packet[13] == 7u);
    assert(packet[14] == 0x05u);
    /* counters */
    assert(packet[14 + IB] == 0x2C && packet[15 + IB] == 0x01);
    assert(packet[16 + IB] == 0x78 && packet[17 + IB] == 0x56 &&
           packet[18 + IB] == 0x34 && packet[19 + IB] == 0x12);
    assert(packet[20 + IB] == 5u);
    assert(packet[21 + IB] == 0x80u);
    assert(packet[22 + IB] == 2u);
    assert(packet[23 + IB] == 9u);
    assert(packet[24 + IB] == 4u);
    assert(packet[25 + IB] == 3u);
    /* first enemy slot */
    assert(packet[26 + IB] == 0x50 && packet[27 + IB] == 0x01);
    assert(packet[28 + IB] == 0xF0 && packet[29 + IB] == 0xFF);
    assert(packet[30 + IB] == (ENEMY_FLAG_ALIVE | ENEMY_FLAG_FACING_RIGHT));
    /* every byte got written (nothing left at the 0xEE fill value by accident) */
    for(size_t i = 31u + IB; i < PROTOCOL_PACKET_SIZE; ++i){
        assert(packet[i] == 0u);
    }
    assert(PROTOCOL_PACKET_SIZE == 26u + IB + LEVEL_MAX_ENEMIES * PROTOCOL_ENEMY_SIZE);

    assert(protocol_encode(NULL, packet) == 0u);
    assert(protocol_encode(&snapshot, NULL) == 0u);

    puts("Protocol encoding test passed");
    return 0;
}
