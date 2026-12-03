/* Host-side enemy tests. Build from the repo root:
 *   gcc -std=c99 -Wall -Iinclude tests/test_enemy.c src/enemy.c src/statistics.c
 *       src/collision.c src/object.c src/physics.c src/level_data.c -o enemy_test
 *   ./enemy_test
 * Uses its own small test levels (one enemy each, since LEVEL_MAX_ENEMIES comes
 * from the real levels) so it doesn't break when the real levels change. */
#include <assert.h>
#include <stdio.h>
#include "enemy.h"

#define DT (1.0f / 60.0f)

/* Floor from x 0-160 and 192-320 (a pit in between), plus a wall at x 288. */
static const LevelSolid test_solids[] = {
    {0, 208, 160, 16},
    {192, 208, 128, 16},
    {288, 176, 16, 32},
};

/* type, x, y, w, h, speed, stomp_bounce, points */
static const LevelEnemy walker_spawn[] = {
    {ENEMY_TYPE_ARDUINO, 240, 100, 16u, 16u, 40.0f, 400.0f, 100u},
};
static const LevelEnemy still_spawn[] = {
    {ENEMY_TYPE_ESP, 64, 192, 16u, 16u, 0.0f, 400.0f, 200u},
};

static LevelDefinition make_level(const LevelEnemy *spawns, size_t count){
    LevelDefinition level = {
        .id = (LevelID)0,
        .width = 320,
        .height = 224,
        .spawn_x = 16.0f,
        .spawn_y = 192.0f,
        .solids = test_solids,
        .solid_count = sizeof(test_solids) / sizeof(test_solids[0]),
        .enemies = spawns,
        .enemy_count = count,
    };
    return level;
}

static void run(enemy_group *group, const LevelDefinition *level, int ticks){
    for (int i = 0; i < ticks; ++i){
        /* a view wide enough to wake everything */
        enemy_group_update(group, level, 0.0f, 320.0f, DT);
    }
}

int main(void){
    const LevelDefinition walker_level = make_level(walker_spawn, 1u);
    const LevelDefinition still_level = make_level(still_spawn, 1u);
    enemy_group walkers;
    enemy_group stills;
    enemy *walker;
    enemy *still;

    /* Spawning copies the level data in and starts dormant. */
    enemy_group_spawn(&walkers, &walker_level);
    assert(walkers.count == 1u);
    walker = &walkers.enemies[0];
    assert(walker->type == ENEMY_TYPE_ARDUINO);
    assert(walker->object->x == 240.0f && walker->speed == 40.0f);
    assert(walker->points == 100u && walker->stomp_bounce == 400.0f);
    assert(walker->stats->isAlive && !walker->active);

    /* Dormant enemies don't move while they're off screen. */
    enemy_group_update(&walkers, &walker_level, 0.0f, 100.0f, DT);
    assert(!walker->active && walker->object->y == 100.0f);

    /* Once visible it falls, lands on the floor, and walks. */
    run(&walkers, &walker_level, 60);
    assert(walker->active && walker->stats->isAlive);
    assert(walker->object->y == 192.0f);

    /* Walking right (direction set by hand) it hits the wall at 288 and turns. */
    walker->direction = 1;
    run(&walkers, &walker_level, 180);
    assert(walker->direction == -1);
    assert(walker->object->x < 272.0f);

    /* Walking left it falls into the pit (x 160-192) and dies. */
    run(&walkers, &walker_level, 300);
    assert(!walker->stats->isAlive);

    /* Respawning brings it back to its starting state. */
    enemy_group_spawn(&walkers, &walker_level);
    assert(walker->stats->isAlive && walker->object->x == 240.0f && !walker->active);

    /* A stationary (speed 0) enemy stays put. */
    enemy_group_spawn(&stills, &still_level);
    still = &stills.enemies[0];
    run(&stills, &still_level, 120);
    assert(still->active && still->object->x == 64.0f && still->object->y == 192.0f);

    /* Contact: Tivo falling onto it from above is a stomp... */
    {
        object tivo;
        /* feet now at 194 (2 px into the enemy, whose top is 192); before this
         * tick's movement they were at 190, above its top */
        object_init(&tivo, 64.0f, 178.0f, 16, 16, OBJECT_TYPE_PLAYER);
        assert(enemy_check_player(still, &tivo, 190.0f, 200.0f) == ENEMY_CONTACT_STOMP);
    }
    /* ...walking into its side is not. */
    {
        object tivo;
        object_init(&tivo, 52.0f, 192.0f, 16, 16, OBJECT_TYPE_PLAYER);
        assert(enemy_check_player(still, &tivo, 208.0f, 0.0f) == ENEMY_CONTACT_HURT);
    }
    /* ...jumping up into it from below is not. */
    {
        object tivo;
        object_init(&tivo, 64.0f, 200.0f, 16, 16, OBJECT_TYPE_PLAYER);
        assert(enemy_check_player(still, &tivo, 220.0f, -300.0f) == ENEMY_CONTACT_HURT);
    }
    /* ...and no overlap means no contact. */
    {
        object tivo;
        object_init(&tivo, 120.0f, 192.0f, 16, 16, OBJECT_TYPE_PLAYER);
        assert(enemy_check_player(still, &tivo, 208.0f, 0.0f) == ENEMY_CONTACT_NONE);
    }
    /* Dead enemies can't hurt you. */
    {
        object tivo;
        object_init(&tivo, 64.0f, 192.0f, 16, 16, OBJECT_TYPE_PLAYER);
        still->stats->isAlive = false;
        assert(enemy_check_player(still, &tivo, 208.0f, 0.0f) == ENEMY_CONTACT_NONE);
    }

    /* A level with no enemies spawns none. */
    {
        LevelDefinition empty = make_level(NULL, 0u);
        enemy_group_spawn(&stills, &empty);
        assert(stills.count == 0u);
    }

    puts("enemy tests passed");
    return 0;
}
