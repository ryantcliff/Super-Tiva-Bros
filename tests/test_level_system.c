#include <assert.h>
#include <stdio.h>
#include "level_data.h"
#include "collision.h"
#include "camera.h"
#include "object.h"
#include "physics.h"
#include "statistics.h"

int main(void){
    const LevelDefinition *level = level_get(LEVEL_ID_START);
    object body;
    physics motion;
    CollisionContacts contacts;
    camera view;
    player_stats stats;

    assert(level != NULL);
    assert(level->width == 512);
    assert(level->solid_count == 4);
    assert(level->item_count == 3);
    assert(level->items[0].effect_amount == 1u);
    assert(level->items[0].points == 200u);

    // test LED rewards and repeated 100-LED extra lives
    init_player_stats(&stats);
    assert(stats.lives == 3 && stats.LEDs == 0 && stats.score == 0);
    player_award_leds(&stats, 1, level->items[0].points);
    assert(stats.lives == 3 && stats.LEDs == 1 && stats.score == 200);
    for(int i = 1; i < 99; ++i){
        player_award_leds(&stats, 1, 200);
    }
    assert(stats.lives == 3 && stats.LEDs == 99 && stats.score == 19800);
    player_award_leds(&stats, 1, 200);
    assert(stats.lives == 4 && stats.LEDs == 0 && stats.score == 20000);
    for(int i = 0; i < 100; ++i){
        player_award_leds(&stats, 1, 200);
    }
    assert(stats.lives == 5 && stats.LEDs == 0 && stats.score == 40000);

    // test 0: auto level progression
    const LevelDefinition *next_level = level_get_next(LEVEL_ID_START);

    assert(next_level != NULL);
    assert(next_level->id == LEVEL_ID_SECOND);
    assert(level_get_next(LEVEL_ID_SECOND) == NULL);
    assert(level_get_next((LevelID)255) == NULL);

    // test 1: landing on platform
    object_init(&body, 190, 150, 16, 16, OBJECT_TYPE_PLAYER);
    physics_init(&motion, 0, 200, 0, 0, 0);

    contacts = collision_move_static(&body, &motion, level->solids, level->solid_count, 0.1f);

    assert(contacts.grounded);
    assert(body.y == 160.0f);
    assert(motion.velocity_y == 0.0f);

    // test 2: hitting brick bottom
    object_init(&body, 190, 192, 16, 16, OBJECT_TYPE_PLAYER);
    physics_init(&motion, 0, -300, 0, 0, 0);

    contacts = collision_move_static(&body, &motion, level->solids, level->solid_count, 0.1f);

    assert(contacts.hit_ceiling);
    assert(body.y == 192.0f);

    // test 3: walking into a wall
    object_init(&body, 244, 192, 16, 16, OBJECT_TYPE_PLAYER);
    physics_init(&motion, 100, 0, 0, 0, 0);

    contacts = collision_move_static(&body, &motion, level->solids, level->solid_count, 0.2f);

    assert(contacts.hit_right);
    assert(body.x == 256.0f);
    assert(motion.velocity_x == 0.0f);

    // test 4: camera follows player
    camera_init(&view, 0, 0, 256, 224);
    object_set_position(&body, 300, 192);
    camera_follow(&view, &body);

    assert(view.x == 180.0f);

    puts("all level system tests pass");
    return 0;
}