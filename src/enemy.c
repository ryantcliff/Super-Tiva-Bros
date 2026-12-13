#include "enemy.h"
#include "collision.h"

#define ENEMY_SPEED                 32.0f   /* default when not spawned from level data */
#define ENEMY_GRAVITY               900.0f  /* same as Tivo */
#define ENEMY_DEFAULT_STOMP_BOUNCE  400.0f
#define ENEMY_WAKE_MARGIN           16.0f   /* wake up just before scrolling into view */
#define ENEMY_STOMP_TOLERANCE       4.0f    /* px of slack on "feet above its top" */
#define PICO_HIDDEN_SECONDS         1.2f
#define PICO_TRAVEL_SECONDS         0.4f
#define PICO_EXTENDED_SECONDS       1.1f
#define PICO_PLAYER_CLEARANCE       24.0f

void enemy_set_type(struct enemy *e, enemy_type type){
    e->type = type;
}

enemy_type enemy_get_type(struct enemy *e){
    return e->type;
}

void enemy_set_object(struct enemy *e, struct object *obj){
    e->object = obj;
    obj->type = OBJECT_TYPE_ENEMY;
}

struct object *enemy_get_object(struct enemy *e){
    return e->object;
}

void enemy_set_physics(struct enemy *e, struct physics *phys){
    e->physics = phys;
}

struct physics *enemy_get_physics(struct enemy *e){
    return e->physics;
}

void enemy_set_stats(struct enemy *e, struct enemy_stats *stats){
    e->stats = stats;
}

struct enemy_stats *enemy_get_stats(struct enemy *e){
    return e->stats;
}

void enemy_init(struct enemy *e, enemy_type type, struct object *obj,
                struct physics *phys, struct enemy_stats *stats){
    enemy_set_type(e, type);
    enemy_set_object(e, obj);
    enemy_set_physics(e, phys);
    enemy_set_stats(e, stats);
    init_enemy_stats(stats, type);
    e->direction = -1; /* start moving left */
    e->physics->acceleration_y = ENEMY_GRAVITY;
    e->speed = ENEMY_SPEED;
    e->stomp_bounce = ENEMY_DEFAULT_STOMP_BOUNCE;
    e->points = (uint16_t)stats->value;
    e->health = 1u;
    e->vulnerable_to_projectiles = true;
    e->freeze_ticks = 0u;
    e->attack_interval = 0.0f;
    e->attack_remaining = 0.0f;
    e->pipe_time = 0.0f;
    e->pipe_home_y = obj->y;
    e->pipe_direction = 0;
    e->active = true;
}

void enemy_update(struct enemy *e, const LevelDefinition *level, float delta_time){
    if (!e->active || !e->stats->isAlive || e->pipe_direction != 0){
        return;
    }
    if(e->freeze_ticks > 0u){
        --e->freeze_ticks;
        return;
    }
    if(level==NULL){
        return;
    }
    /* Rebuild velocity from direction every tick: collision_move_static zeroes
     * velocity_x on a wall hit, so direction is the real memory of where we go. */
    e->physics->velocity_x = e->speed * e->direction;
    CollisionContacts contacts = collision_move_static(e->object, e->physics, level->solids, level->solid_count, delta_time);
    if (contacts.hit_left){
        e->direction = 1;
    } else if (contacts.hit_right){
        e->direction = -1;
    }
    else if(contacts.grounded && 
        (e->type == ENEMY_TYPE_ARDUINO || e->type == ENEMY_TYPE_STM) &&
        e->speed > 0.0f
    ){
        float feet_y = e->object->y + e->object->height;
        float ahead_x = e->direction < 0 ? e->object->x - 1.0f : e->object->x + e->object->width + 1.0f;
        bool ground_ahead = false;

        for(size_t i = 0; i < level->solid_count; i++){
            const LevelSolid *solid = &level->solids[i];
            if(feet_y == solid->y &&
                ahead_x >= solid->x && 
                ahead_x < solid->x + solid->width
            ){
                ground_ahead = true;
                break;
            }
        }
        if(!ground_ahead){
            e->direction = -e->direction;
        }
    }

    if (e->object->x <= 0.0f){
        e->direction = 1;
    } else if (e->object->x + e->object->width >= level->width){
        e->direction = -1;
    }

    if (e->object->y > level->height){
        e->stats->isAlive = false;
    }

}

void enemy_spawn(struct enemy *e, struct object *obj, struct physics *phys,
                 struct enemy_stats *stats, const LevelEnemy *spawn){
    object_init(obj, (float)spawn->x, (float)spawn->y,
                spawn->width, spawn->height, OBJECT_TYPE_ENEMY);
    physics_init(phys, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f);
    enemy_init(e, (enemy_type)spawn->type, obj, phys, stats);

    e->speed = spawn->speed;
    e->stomp_bounce = spawn->stomp_bounce;
    e->points = spawn->points;
    e->health = spawn->health;
    e->vulnerable_to_projectiles = spawn->vulnerable_to_projectiles != 0u;
    e->attack_interval = spawn->attack_interval_ms / 1000.0f;
    e->attack_remaining = e->attack_interval;
    e->pipe_direction = spawn->pipe_direction;
    e->active = false;
}

static float pico_mouth_y(const enemy *e){
    return e->pipe_home_y + (e->pipe_direction > 0 ? e->object->height : 0);
}

static void retract_pico(enemy *e){
    e->pipe_time = 0.0f;
    e->object->y = e->pipe_home_y;
}

void enemy_update_pico(enemy *e, const object *player, float delta_time){
    if(!e->active || !e->stats->isAlive){
        return;
    }
    if(e->freeze_ticks > 0u){
        --e->freeze_ticks;
        return;
    }

    float mouth_y = pico_mouth_y(e);
    if(e->pipe_time < PICO_HIDDEN_SECONDS &&
        player->x < e->object->x + e->object->width + PICO_PLAYER_CLEARANCE &&
        player->x + player->width > e->object->x - PICO_PLAYER_CLEARANCE &&
        player->y < mouth_y + PICO_PLAYER_CLEARANCE &&
        player->y + player->height > mouth_y - PICO_PLAYER_CLEARANCE){
        retract_pico(e);
        return;
    }

    e->pipe_time += delta_time;
    float elapsed = e->pipe_time - PICO_HIDDEN_SECONDS;
    float retract_at = PICO_TRAVEL_SECONDS + PICO_EXTENDED_SECONDS;
    if(elapsed >= retract_at + PICO_TRAVEL_SECONDS){
        retract_pico(e);
        return;
    }
    float exposure = 0.0f;
    if(elapsed >= retract_at){
        exposure = 1.0f - (elapsed - retract_at) / PICO_TRAVEL_SECONDS;
    }
    else if(elapsed >= PICO_TRAVEL_SECONDS){
        exposure = 1.0f;
    }
    else if(elapsed > 0.0f){
        exposure = elapsed / PICO_TRAVEL_SECONDS;
    }
    e->object->y = e->pipe_home_y + e->pipe_direction * e->object->height * exposure;
}

void enemy_retract_from_pipe(enemy_group *group, const LevelSolid *pipe, PipeMouth mouth){
    if(mouth != PIPE_MOUTH_TOP && mouth != PIPE_MOUTH_BOTTOM){
        return;
    }
    int8_t direction = mouth == PIPE_MOUTH_TOP ? -1 : 1;
    float mouth_y = pipe->y + (direction > 0 ? pipe->height : 0);
    for(size_t i = 0; i < group->count; i++){
        enemy *e = &group->enemies[i];
        if(e->pipe_direction == direction && pico_mouth_y(e) == mouth_y &&
            e->object->x >= pipe->x && e->object->x + e->object->width <= pipe->x + pipe->width){
            retract_pico(e);
        }
    }
}

bool enemy_hitbox(const enemy *e, object *visible){
    *visible = *e->object;
    if(e->pipe_direction == 0){
        return true;
    }
    /* Use the same pixel coordinates that are sent to the Pi for clipping. */
    int y = (int)e->object->y;
    int exposed = (y - (int)e->pipe_home_y) * e->pipe_direction;
    if(exposed <= 0){
        return false;
    }
    visible->y = e->pipe_direction < 0 ? (float)y : pico_mouth_y(e);
    visible->height = exposed;
    return true;
}

void enemy_activate_if_visible(struct enemy *e, float view_left, float view_right){
    float left = e->object->x;
    float right = left + (float)e->object->width;

    if (!e->active &&
        left < view_right + ENEMY_WAKE_MARGIN &&
        right > view_left - ENEMY_WAKE_MARGIN){
        e->active = true;
    }
}

EnemyContact enemy_check_player(const struct enemy *e, const struct object *player,
                                float player_prev_bottom, float player_velocity_y){
    object visible;
    bool overlapping;

    if (e == NULL || player == NULL || !e->active || !e->stats->isAlive){
        return ENEMY_CONTACT_NONE;
    }

    if(!enemy_hitbox(e, &visible)){
        return ENEMY_CONTACT_NONE;
    }
    const object *body = &visible;
    overlapping =
        player->x < body->x + (float)body->width &&
        body->x < player->x + (float)player->width &&
        player->y < body->y + (float)body->height &&
        body->y < player->y + (float)player->height;

    if (!overlapping){
        return ENEMY_CONTACT_NONE;
    }

    /* Use where his feet WERE: after one tick of falling they're already a few
     * pixels inside the enemy, so "feet above its top" right now is never true. */
    if (e->pipe_direction == 0 && player_velocity_y > 0.0f &&
        player_prev_bottom <= body->y + ENEMY_STOMP_TOLERANCE){
        return ENEMY_CONTACT_STOMP;
    }

    return ENEMY_CONTACT_HURT;
}

void enemy_group_spawn(enemy_group *group, const LevelDefinition *level){
    size_t i;

    group->count = 0u;
    if (level == NULL || level->enemies == NULL){
        return;
    }

    for (i = 0u; i < level->enemy_count && i < LEVEL_MAX_ENEMIES; ++i){
        enemy_spawn(&group->enemies[i], &group->objects[i], &group->motions[i],
                    &group->stats[i], &level->enemies[i]);
    }
    group->count = i;
}

void enemy_group_update(enemy_group *group, const LevelDefinition *level,
                        float view_left, float view_right, float delta_time){
    size_t i;

    for (i = 0u; i < group->count; ++i){
        struct enemy *foe = &group->enemies[i];
        enemy_activate_if_visible(foe, view_left, view_right);
        if(foe->type == ENEMY_TYPE_STM){
            float left = foe->object->x;
            float right = left + (float)foe->object->width;
            if(right <= view_left - ENEMY_WAKE_MARGIN ||
                left >= view_right + ENEMY_WAKE_MARGIN
            ){
                continue;
            }
        }
        enemy_update(foe, level, delta_time);
    }
}
