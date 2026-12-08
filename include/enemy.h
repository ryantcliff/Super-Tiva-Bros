#ifndef ENEMY_H
#define ENEMY_H

#include "object.h"
#include "statistics.h"
#include "physics.h"
#include "level_data.h"
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct enemy{
    enemy_type type;
    object *object;
    enemy_stats *stats;
    physics *physics;
    int8_t direction;      /* -1 = left, 1 = right */
    float speed;           /* walking speed in px/s (0 = stationary) */
    float stomp_bounce;    /* how hard Tivo bounces up after a stomp, px/s */
    uint16_t points;       /* score for defeating it */
    uint8_t health;
    bool vulnerable_to_projectiles;
    uint16_t freeze_ticks;
    float attack_interval;
    float attack_remaining;
    float pipe_time;
    float pipe_home_y;
    int8_t pipe_direction;
    bool active;           /* dormant until it first comes on screen */
} enemy;

/* What happened when Tivo and an enemy touched this tick. */
typedef enum {
    ENEMY_CONTACT_NONE,
    ENEMY_CONTACT_STOMP,   /* Tivo landed on top: the enemy is defeated */
    ENEMY_CONTACT_HURT     /* anything else: Tivo gets hurt */
} EnemyContact;

/* Every enemy in the current level. The enemy struct only holds pointers to
 * its object, physics and stats, so those live here too, side by side. */
typedef struct {
    enemy enemies[LEVEL_MAX_ENEMIES];
    object objects[LEVEL_MAX_ENEMIES];
    physics motions[LEVEL_MAX_ENEMIES];
    enemy_stats stats[LEVEL_MAX_ENEMIES];
    size_t count;
} enemy_group;

void enemy_set_type(struct enemy *e, enemy_type type);
enemy_type enemy_get_type(struct enemy *e);
void enemy_set_object(struct enemy *e, struct object *obj);
struct object *enemy_get_object(struct enemy *e);
void enemy_set_physics(struct enemy *e, struct physics *phys);
struct physics *enemy_get_physics(struct enemy *e);
void enemy_set_stats(struct enemy *e, struct enemy_stats *stats);
struct enemy_stats *enemy_get_stats(struct enemy *e);

void enemy_init(struct enemy *e, enemy_type type, struct object *obj,
                struct physics *phys, struct enemy_stats *stats);
void enemy_update(struct enemy *e, const LevelDefinition *level, float delta_time);
void enemy_update_pico(enemy *e, const object *player, float delta_time);
bool enemy_hitbox(const enemy *e, object *visible);

/* Sets an enemy up from one spawn entry in the level data. It starts dormant. */
void enemy_spawn(struct enemy *e, struct object *obj, struct physics *phys,
                 struct enemy_stats *stats, const LevelEnemy *spawn);

/* Wakes a dormant enemy once it is within the visible area (plus a margin). */
void enemy_activate_if_visible(struct enemy *e, float view_left, float view_right);

/* player_prev_bottom is the y of Tivo's feet BEFORE this tick's movement.
 * A stomp needs Tivo falling with his feet starting at or above the enemy's top. */
EnemyContact enemy_check_player(const struct enemy *e, const struct object *player,
                                float player_prev_bottom, float player_velocity_y);

/* (Re)creates every enemy listed in the level. Call on every level load. */
void enemy_group_spawn(enemy_group *group, const LevelDefinition *level);
void enemy_retract_from_pipe(enemy_group *group, const LevelSolid *pipe, PipeMouth mouth);

/* Wakes enemies that are on screen and moves every awake, living enemy. */
void enemy_group_update(enemy_group *group, const LevelDefinition *level,
                        float view_left, float view_right, float delta_time);

#endif
