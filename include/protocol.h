#ifndef PROTOCOL_H
#define PROTOCOL_H

#include <stddef.h>
#include <stdint.h>
#include "level_data.h"

#define PROTOCOL_MAGIC          0xA5u
#define PROTOCOL_VERSION        22u
#define PROTOCOL_ITEM_BYTES     ((LEVEL_MAX_ITEMS + LEVEL_MAX_LED_BLOCKS + 7u) / 8u)
#define PROTOCOL_ENEMY_SIZE     5u  /* x (2), y (2), flags (1) */
#define PROTOCOL_ENEMY_BYTES    (LEVEL_MAX_ENEMIES * PROTOCOL_ENEMY_SIZE)

#define PROTOCOL_REWARD_SIZE    5u
#define PROTOCOL_REWARD_BYTES   (LEVEL_MAX_LED_BLOCKS * PROTOCOL_REWARD_SIZE)

#define PROTOCOL_PACKET_SIZE    (26u + PROTOCOL_ITEM_BYTES + PROTOCOL_ENEMY_BYTES + LEVEL_MAX_LED_BLOCKS + PROTOCOL_REWARD_BYTES + 19u)

/* bits in EnemySnapshot.flags */
#define ENEMY_FLAG_ALIVE        0x01u
#define ENEMY_FLAG_FACING_RIGHT 0x02u

#define PLAYER_STATE_BIG_FLAG 0x80u
#define PLAYER_STATE_SUPER_FLAG 0x40u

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
    int16_t x;
    int16_t y;
    uint8_t flags;
} EnemySnapshot;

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
    uint8_t fall_count;     /* counts deaths (pit or enemy); Pi plays "die" on change */
    uint8_t stomp_count;    /* counts stomps; Pi plays "stomp" on change */
    EnemySnapshot enemies[LEVEL_MAX_ENEMIES];
    uint8_t led_pop_ticks[LEVEL_MAX_LED_BLOCKS];
    int16_t reward_x[LEVEL_MAX_LED_BLOCKS];
    int16_t reward_y[LEVEL_MAX_LED_BLOCKS];
    uint8_t reward_phase[LEVEL_MAX_LED_BLOCKS];
    int16_t one_shot_x;
    int16_t one_shot_y;
    uint8_t one_shot_active;
    int16_t static_shot_x;
    int16_t static_shot_y;
    uint8_t static_shot_active;
    uint8_t player_shoot_count;
    uint8_t reward_block_count;
    uint8_t item_pickup_count;
    uint8_t enemy_shoot_count;
    uint8_t hurt_count;
    uint32_t platform_tick;
} GameSnapshot;

size_t protocol_encode(const GameSnapshot *snapshot, uint8_t packet[PROTOCOL_PACKET_SIZE]);

#endif
