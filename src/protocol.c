#include "protocol.h"

static void insert_int16(
    uint8_t *packet,
    size_t offset,
    int16_t value
){
    uint16_t encoded_value = (uint16_t)value;
    packet[offset] = (uint8_t)(encoded_value & 0xFFu);
    packet[offset + 1u] = (uint8_t)((encoded_value >> 8u & 0xFFu));
}

size_t protocol_encode(
    const GameSnapshot *snapshot,
    uint8_t packet[PROTOCOL_PACKET_SIZE]
){
    if((snapshot == NULL) || (packet == NULL)){
        return 0u;
    }
    // header
    packet[0] = PROTOCOL_MAGIC;
    packet[1] = PROTOCOL_VERSION;
    packet[2] = snapshot->sequence;

    // player and cam coords
    insert_int16(packet, 3u, snapshot->player_x);
    insert_int16(packet, 5u, snapshot->player_y);
    insert_int16(packet, 7u, snapshot->camera_x);
    insert_int16(packet, 9u, snapshot->camera_y);

    // player flags
    packet[11] = snapshot->player_state;
    packet[12] = snapshot->facing_direction;
    
    packet[13] = snapshot->level_id;

    for(size_t i = 0u; i < PROTOCOL_ITEM_BYTES; ++i){
        packet[14u + i] = snapshot->collected_items[i];
    }
    packet[14u + PROTOCOL_ITEM_BYTES] = (uint8_t)(snapshot->led_count & 0xFFu);
    packet[15u + PROTOCOL_ITEM_BYTES] = (uint8_t)(snapshot->led_count >> 8u);
    packet[16u + PROTOCOL_ITEM_BYTES] = (uint8_t)(snapshot->score & 0xFFu);
    packet[17u + PROTOCOL_ITEM_BYTES] = (uint8_t)(snapshot->score >> 8u);
    packet[18u + PROTOCOL_ITEM_BYTES] = (uint8_t)(snapshot->score >> 16u);
    packet[19u + PROTOCOL_ITEM_BYTES] = (uint8_t)(snapshot->score >> 24u);
    packet[20u + PROTOCOL_ITEM_BYTES] = snapshot->lives;
    packet[21u + PROTOCOL_ITEM_BYTES] = snapshot->flag_drop;
    packet[22u + PROTOCOL_ITEM_BYTES] = snapshot->menu_selection;
    packet[23u + PROTOCOL_ITEM_BYTES] = snapshot->jump_count;
    packet[24u + PROTOCOL_ITEM_BYTES] = snapshot->fall_count;
    packet[25u + PROTOCOL_ITEM_BYTES] = snapshot->stomp_count;

    // enemies: LEVEL_MAX_ENEMIES slots of x, y, flags (unused slots are all 0)
    for(size_t i = 0u; i < LEVEL_MAX_ENEMIES; ++i){
        size_t offset = 26u + PROTOCOL_ITEM_BYTES + i * PROTOCOL_ENEMY_SIZE;
        insert_int16(packet, offset, snapshot->enemies[i].x);
        insert_int16(packet, offset + 2u, snapshot->enemies[i].y);
        packet[offset + 4u] = snapshot->enemies[i].flags;
    }

    for(size_t i = 0u; i < LEVEL_MAX_LED_BLOCKS; i++){
        packet[26u + PROTOCOL_ITEM_BYTES + PROTOCOL_ENEMY_BYTES + i] = snapshot->led_pop_ticks[i];
    }

    size_t reward_offset = 26u + PROTOCOL_ITEM_BYTES + PROTOCOL_ENEMY_BYTES + LEVEL_MAX_LED_BLOCKS;
    for(size_t i = 0; i < LEVEL_MAX_LED_BLOCKS; i++){
        size_t offset = reward_offset + i * PROTOCOL_REWARD_SIZE;
        insert_int16(packet, offset, snapshot->reward_x[i]);
        insert_int16(packet, offset + 2u, snapshot->reward_y[i]);
        packet[offset + 4u] = snapshot->reward_phase[i];
    }

    size_t shot_offset = reward_offset + PROTOCOL_REWARD_BYTES;
    insert_int16(packet, shot_offset, snapshot->one_shot_x);
    insert_int16(packet, shot_offset + 2u, snapshot->one_shot_y);
    packet[shot_offset + 4u] = snapshot->one_shot_active;

    size_t static_offset = shot_offset + 5u;
    insert_int16(packet, static_offset, snapshot->static_shot_x);
    insert_int16(packet, static_offset + 2u, snapshot->static_shot_y);
    packet[static_offset + 4u] = snapshot->static_shot_active;

    packet[static_offset + 5u] = snapshot->player_shoot_count;
    packet[static_offset + 6u] = snapshot->reward_block_count;
    packet[static_offset + 7u] = snapshot->item_pickup_count;
    packet[static_offset + 8u] = snapshot->enemy_shoot_count;
    packet[static_offset + 9u] = snapshot->hurt_count;
    for(size_t i = 0; i < 4u; i++){
        packet[static_offset + 10u + i] = (uint8_t)(snapshot->platform_tick >> (8u * i));
    }

    return PROTOCOL_PACKET_SIZE;
}
