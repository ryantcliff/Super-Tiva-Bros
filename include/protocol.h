#ifndef PROTOCOL_H
#define PROTOCOL_H

#include <stddef.h>
#include <stdint.h>
#include "level_data.h"

#define PROTOCOL_MAGIC          0xA5u
#define PROTOCOL_VERSION        7u
#define PROTOCOL_ITEM_BYTES     ((LEVEL_MAX_ITEMS + 7u) / 8u)
#define PROTOCOL_PACKET_SIZE    (14u + PROTOCOL_ITEM_BYTES + 11u)

typedef enum{
    PLAYER_IDLE,
    PLAYER_WALKING,
    PLAYER_JUMPING
} PlayerState;

typedef enum{
    FACING_LEFT,
    FACING_RIGHT
} FacingDirection;

typedef struct{
    uint8_t sequence;
    int16_t player_x;
    int16_t player_y;
    int16_t camera_x;
    int16_t camera_y;
    uint8_t player_state;
    uint8_t facing_direction;
    uint8_t level_id;
    uint8_t collected_items[PROTOCOL_ITEM_BYTES];
    uint16_t led_count;
    uint32_t score;
    uint8_t lives;
    uint8_t flag_drop;
    uint8_t menu_selection;
    uint8_t jump_count;
    uint8_t fall_count;
} GameSnapshot;

size_t protocol_encode(const GameSnapshot *snapshot, uint8_t packet[PROTOCOL_PACKET_SIZE]);

#endif
