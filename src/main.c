#include "block.h"
#include "camera.h"
#include "collision.h"
#include "enemy.h"
#include "game.h"
#include "input.h"
#include "interactable.h"
#include "item.h"
#include "level.h"
#include "object.h"
#include "physics.h"
#include "player.h"
#include "projectile.h"
#include "spi.h"
#include "statistics.h"
#include "timing.h"
#include "uart.h"
#include "tick.h"
#include "protocol.h"
#include "system.h"
#include "level_data.h"
#include <string.h>

#define GAME_UPDATE_HZ		60u
#define FIXED_DELTA_TIME	(1.0f/60.0f)
#define GAME_TICK_UNITS		1000u
#define MAX_GAME_BACKLOG	(2u * GAME_TICK_UNITS)

#ifndef DEVELOPMENT_SPI_KEYBOARD_INPUT
#define DEVELOPMENT_SPI_KEYBOARD_INPUT 0
#endif

#define SPI_INPUT_TIMEOUT_TICKS 6u

#define PLAYER_MIN_X	0.0f
#define PLAYER_WIDTH	16
#define PLAYER_HEIGHT	16

#define SCREEN_WIDTH	256
#define SCREEN_HEIGHT	224

#define PLAYER_MOVE_SPEED			60.0f
#define PLAYER_GRAVITY				900.0f
#define PLAYER_JUMP_SPEED			370.0f
#define PLAYER_BIG_JUMP_SPEED		400.0f
#define PLAYER_GROUND_DECELERATION 	300.0f


uint32_t previous_ms;
uint32_t game_accumulator;

// Every enemy in the active level, respawned by game_load_level
static enemy_group level_enemies;

#define LED_POP_TICKS 24u

static bool led_block_used[LEVEL_MAX_LED_BLOCKS];
static uint8_t led_pop_ticks[LEVEL_MAX_LED_BLOCKS];

typedef struct{
	bool active;
	object body;
	physics motion;
	uint8_t rise_remaining;
	float slide_speed;
} SpawnedReward;

static SpawnedReward spawned_rewards[LEVEL_MAX_LED_BLOCKS];

static bool battery_growth_pending;
static uint8_t hurt_immunity_ticks;

static uint16_t super_ticks;

static object one_shot_body;
static physics one_shot_motion;
static uint16_t one_shot_ticks;

static bool one_shot_is_zero;
static bool zero_shot_hit[LEVEL_MAX_ENEMIES];

static object static_shot_body;
static physics static_shot_motion;
static uint16_t static_shot_ticks;

static bool is_underground = false;
static int16_t room_camera_y = -1;

static LevelDefinition runtime_level;
static int platform_x(const LevelPlatform *platform, uint32_t tick){
	int start = platform->rect.x;
	int span = platform->end_x - start;
	int length = span < 0 ? -span : span;
	if(length == 0){
		return start;
	}
	unsigned distance = (unsigned)(((uint64_t)tick * platform->speed / GAME_UPDATE_HZ) % (2u * length));
	int offset = distance <= (unsigned)length ? (int)distance : 2 * length - (int)distance;
	return start + (span < 0 ? -offset : offset);
}

static bool over_platform(const object *player_object, const LevelPlatform *platform, int x){
	return player_object->x < x + platform->rect.width &&
		player_object->x + player_object->width > x;
}
static LevelSolid runtime_solids[LEVEL_MAX_SOLIDS + LEVEL_MAX_LED_BLOCKS];

static const LevelDefinition *build_runtime_level(const LevelDefinition *base){
	runtime_level = *base;
	for(size_t i = 0; i < base->solid_count; i++){
		runtime_solids[i] = base->solids[i];
	}
	for(size_t i = 0; i < base->led_block_count; i++){
		const LevelRewardBlock *block = &base->led_blocks[i];
		if(block->hidden && led_block_used[i]){
			runtime_solids[runtime_level.solid_count++] = block->rect;
		}
	}
	runtime_level.solids = runtime_solids;
	return &runtime_level;
}

static bool game_load_level(
	LevelID level_id,
	const LevelDefinition **active_level,
	player *player_entity,
	camera *game_camera,
	GameSnapshot *snapshot
){
	const LevelDefinition *next = level_get(level_id);
	CollisionContacts contacts;

	if(next == NULL){
		return false;
	}

	next = build_runtime_level(next);
	*active_level = next;
	snapshot->platform_tick = 0u;

	one_shot_ticks = 0u;

	static_shot_ticks = 0u;

	memset(spawned_rewards, 0, sizeof(spawned_rewards));
	battery_growth_pending = false;
	hurt_immunity_ticks = 0u;
	super_ticks = 0u;
	player_entity->stats->size = NORMAL;
	player_entity->object->height = PLAYER_HEIGHT;

	is_underground = false;
	room_camera_y = -1;

	object_set_position(
		player_entity->object,
		next->spawn_x,
		next->spawn_y
	);

	physics_set_velocity(
		player_entity->physics,
		0.0f,
		0.0f
	);

	contacts = collision_move_static(
		player_entity->object,
		player_entity->physics,
		next->solids,
		next->solid_count,
		FIXED_DELTA_TIME
	);

	player_entity->grounded = contacts.grounded;

	camera_set_position(game_camera, 0.0f, 0.0f);

	enemy_group_spawn(&level_enemies, next);

	snapshot->level_id = (uint8_t)next->id;
	snapshot->player_x = (int16_t)player_entity->object->x;
	snapshot->player_y = (int16_t)player_entity->object->y;
	snapshot->camera_x = 0;
	snapshot->camera_y = 0;
	snapshot->player_state = PLAYER_IDLE;
	snapshot->facing_direction = FACING_RIGHT;

	return true;
}

// Tivo died (fell in a pit or touched an enemy): lose a life and restart the
// level. Running out of lives starts the whole game over from the first level
static void game_player_died(
	const LevelDefinition **active_level,
	player *player_entity,
	camera *game_camera,
	GameSnapshot *snapshot,
	uint8_t collected[LEVEL_MAX_ITEMS]
){
	player_stats *stats = player_entity->stats;
	LevelID restart_id = (*active_level)->id;

	stats->lives -= 1;
	stats->onePower = false;
	stats->zeroPower = false;
	if(stats->lives <= 0){
		init_player_stats(stats);
		memset(collected, 0, LEVEL_MAX_ITEMS);
		memset(led_block_used, 0, sizeof(led_block_used));
		memset(led_pop_ticks, 0, sizeof(led_pop_ticks));
		restart_id = LEVEL_ID_START;
	}

	if(game_load_level(restart_id, active_level, player_entity, game_camera, snapshot)){
		++snapshot->fall_count;
	}
}

typedef enum {
    FINISH_PLAYING,
    FINISH_SLIDING,
    FINISH_WALKING,
    FINISH_DONE
} FinishPhase;

#define FLAG_SLIDE_SPEED 90.0f
#define FLAG_DROP_SECONDS 0.75f

#define SPI_FLAG_AUDIO_DONE INPUT_BUTTON_SELECT

typedef enum{
	MENU_CLOSED,
	MENU_RESUME,
	MENU_RESTART
} MenuSelection;

static void exit_pipe(
	player *player_entity,
	object *player_object,
	physics *player_physics,
	const LevelPipeLink *link
){
	float exit_x = link->exit.x + (link->exit.width - player_object->width) / 2.0f;
	float exit_y = link->exit.y + (link->exit.height - player_object->height) / 2.0f;
	switch(link->exit_mouth){
		case PIPE_MOUTH_TOP:
			exit_y = link->exit.y - player_object->height;
			break;
		case PIPE_MOUTH_BOTTOM:
			exit_y = link->exit.y + link->exit.height;
			break;
		case PIPE_MOUTH_LEFT:
			exit_x = link->exit.x - player_object->width;
			break;
		case PIPE_MOUTH_RIGHT:
			exit_x = link->exit.x + link->exit.width;
			break;
	}
	player_object->x = exit_x;
	player_object->y = exit_y;
	enemy_retract_from_pipe(&level_enemies, &link->entrance, link->entrance_mouth);
	enemy_retract_from_pipe(&level_enemies, &link->exit, link->exit_mouth);
	is_underground = exit_y >= SCREEN_HEIGHT;
	room_camera_y = link->exit_camera_y;
	physics_set_velocity(player_physics, 0.0f, 0.0f);
	player_entity->grounded = false;

}

void main(void){
	GameSnapshot snapshot = {
		.sequence = 0u,
		.player_x = 100,
		.player_y = 192,
		.camera_x = 0,
		.camera_y = 0,
		.player_state = PLAYER_IDLE,
		.facing_direction = FACING_RIGHT
	};
	object player_object;
	physics player_physics;
	player_stats player_statistics;
	player player_entity;
	camera game_camera;
	const LevelDefinition *active_level;
	CollisionContacts contacts;
	input controls;
	uint8_t pi_packet[PROTOCOL_PACKET_SIZE];
	uint8_t buttons = 0u;
	uint8_t collected[LEVEL_MAX_ITEMS] = {0};
	FinishPhase finish_phase = FINISH_PLAYING;
	MenuSelection menu_selection = MENU_CLOSED;
	float flag_progress = 0.0f;

	#if DEVELOPMENT_SPI_KEYBOARD_INPUT
	uint32_t last_spi_input_generation = 0u;
	uint32_t spi_input_stale_ticks = SPI_INPUT_TIMEOUT_TICKS;
	#endif

	system_clock_init();
	tick_init();

	active_level = level_get(LEVEL_ID_START);

	if(active_level == NULL){
		while(1){
			// level entered is invalid
			// enter infinite loop for safety
		}
	}

	active_level = build_runtime_level(active_level);

	snapshot.level_id = (uint8_t)active_level->id;
	enemy_group_spawn(&level_enemies, active_level);

	#if !DEVELOPMENT_SPI_KEYBOARD_INPUT
	input_controller_init(16000000u);
	#endif

	object_init(
		&player_object,
		active_level->spawn_x,
		active_level->spawn_y,
		PLAYER_WIDTH,
		PLAYER_HEIGHT,
		OBJECT_TYPE_PLAYER
	);
	physics_init(
		&player_physics,
		0.0f,
		0.0f,
		0.0f,
		PLAYER_GRAVITY,
		0.0f
	);
	player_init(
		&player_entity,
		&player_object,
		&player_physics,
		&player_statistics
	);
	contacts = collision_move_static(
		&player_object,
		&player_physics,
		active_level->solids,
		active_level->solid_count,
		FIXED_DELTA_TIME
	);

	player_entity.grounded = contacts.grounded;

	camera_init(
		&game_camera,
		0.0f,
		0.0f,
		SCREEN_WIDTH,
		SCREEN_HEIGHT
	);

	#if DEVELOPMENT_SPI_KEYBOARD_INPUT
	input_init(&controls, KEYBOARD_INPUT);
	#else
	input_init(&controls, CONTROLLER_INPUT);
	#endif

	snapshot.player_x = (int16_t)player_object.x;
	snapshot.player_y = (int16_t)player_object.y;
	snapshot.lives = (uint8_t)player_statistics.lives;

	if(protocol_encode(&snapshot, pi_packet) != PROTOCOL_PACKET_SIZE){
		while(1){}
	}
	spi_slave_init(pi_packet);

	previous_ms = tick_millis();
	game_accumulator = 0u;

	for(;;){
		uint32_t current_ms = tick_millis();
		uint32_t elapsed_time = current_ms - previous_ms;
		previous_ms = current_ms;

		/* Drop excess backlog so a stall cannot trigger a long burst of ticks. */
		if(elapsed_time > (MAX_GAME_BACKLOG - game_accumulator) / GAME_UPDATE_HZ){
			game_accumulator = MAX_GAME_BACKLOG;
		}
		else{
			game_accumulator += elapsed_time * GAME_UPDATE_HZ;
		}

		while(game_accumulator >= GAME_TICK_UNITS){

			#if DEVELOPMENT_SPI_KEYBOARD_INPUT
			{
			    uint32_t input_generation =
			        spi_slave_input_generation();

			    if (input_generation != last_spi_input_generation) {
			        buttons = spi_slave_input_read();
			        last_spi_input_generation = input_generation;
			        spi_input_stale_ticks = 0u;
			    }
			    else if (spi_input_stale_ticks < SPI_INPUT_TIMEOUT_TICKS) {
			        ++spi_input_stale_ticks;
			    }

			    if (spi_input_stale_ticks >= SPI_INPUT_TIMEOUT_TICKS) {
			        buttons = 0u;
			    }
			}
			#else
			buttons = input_controller_read();
			#endif

			bool flag_audio_done = (spi_slave_input_read() & SPI_FLAG_AUDIO_DONE) != 0u;

			#if DEVELOPMENT_SPI_KEYBOARD_INPUT
			buttons &= (uint8_t)~SPI_FLAG_AUDIO_DONE;
			#endif

			input_update(&controls, buttons);
			bool menu_tick = menu_selection != MENU_CLOSED;
			if(input_pressed(&controls, INPUT_BUTTON_START)){
				menu_selection = menu_selection == MENU_CLOSED ? MENU_RESUME : MENU_CLOSED;
				menu_tick = true;
			}
			else if(menu_selection != MENU_CLOSED){
				if(input_pressed(&controls, INPUT_BUTTON_UP | INPUT_BUTTON_DOWN)){
					menu_selection = menu_selection == MENU_RESUME ? MENU_RESTART : MENU_RESUME;
				}
				if(input_pressed(&controls, INPUT_BUTTON_A)){
					if(menu_selection == MENU_RESUME){
						menu_selection = MENU_CLOSED;
					}
					else if(game_load_level(LEVEL_ID_START, &active_level, &player_entity, &game_camera, &snapshot)){
						init_player_stats(&player_statistics);
						memset(collected, 0, sizeof(collected));
						memset(led_block_used, 0, sizeof(led_block_used));
						active_level = build_runtime_level(level_get(active_level->id));
						memset(led_pop_ticks, 0, sizeof(led_pop_ticks));
						finish_phase = FINISH_PLAYING;
						flag_progress = 0.0f;
						menu_selection = MENU_CLOSED;
					}
				}
			}

			// update player movement
			if(!menu_tick && finish_phase == FINISH_PLAYING){

				if(super_ticks > 0u){
					--super_ticks;
				}
				float move_speed = super_ticks > 0u ? 80.0f : PLAYER_MOVE_SPEED;

				if(hurt_immunity_ticks > 0u){
					hurt_immunity_ticks--;
				}

				if(input_down(&controls, INPUT_BUTTON_LEFT) != 0){
					physics_set_velocity_x(&player_physics, -PLAYER_MOVE_SPEED);
					snapshot.facing_direction = FACING_LEFT;
				}
				else if(input_down(&controls, INPUT_BUTTON_RIGHT) != 0u){
					physics_set_velocity_x(&player_physics, PLAYER_MOVE_SPEED);
					snapshot.facing_direction = FACING_RIGHT;
				}
				else if(
				    (buttons & (INPUT_BUTTON_LEFT | INPUT_BUTTON_RIGHT)) ==
				    (INPUT_BUTTON_LEFT | INPUT_BUTTON_RIGHT)
				){
				    physics_set_velocity_x(&player_physics, 0.0f);
				}
				else if(
				    player_is_grounded(&player_entity) &&
				    (input_pressed(&controls, INPUT_BUTTON_A) == 0u)
				){
				    player_apply_ground_deceleration(
				        &player_entity,
				        PLAYER_GROUND_DECELERATION,
				        FIXED_DELTA_TIME
				    );
				}

				float jump_speed = player_statistics.size == BIG ? PLAYER_BIG_JUMP_SPEED : PLAYER_JUMP_SPEED;
				
				if(super_ticks > 0u){
					jump_speed = 430.0f;
				}

				if(
					input_pressed(&controls, INPUT_BUTTON_A) != 0u &&
					player_try_jump(&player_entity, jump_speed)
				){
					++snapshot.jump_count;
				}

				float player_prev_top = player_object.y;
				float player_prev_bottom = player_object.y + (float)player_object.height;
				uint32_t previous_platform_tick = snapshot.platform_tick++;
				float player_speed = player_physics.velocity_x;
				int carry_dx = 0;
				if(player_entity.grounded){
					for(size_t i = 0; i < active_level->platform_count; i++){
						const LevelPlatform *platform = &active_level->platforms[i];
						int old_x = platform_x(platform, previous_platform_tick);
						if(player_prev_bottom == platform->rect.y && over_platform(&player_object, platform, old_x)){
							carry_dx = platform_x(platform, snapshot.platform_tick) - old_x;
							player_physics.velocity_x += carry_dx / FIXED_DELTA_TIME;
							break;
						}
					}
				}

				contacts = collision_move_static(
					&player_object,
					&player_physics,
					active_level->solids,
					active_level->solid_count,
					FIXED_DELTA_TIME
				);
				player_entity.grounded = contacts.grounded;
				if(carry_dx != 0 && !contacts.hit_left && !contacts.hit_right){
					player_physics.velocity_x = player_speed;
				}
				if(player_physics.velocity_y >= 0.0f){
					for(size_t i = 0; i < active_level->platform_count; i++){
						const LevelPlatform *platform = &active_level->platforms[i];
						int x = platform_x(platform, snapshot.platform_tick);
						float top = platform->rect.y;
						if(player_prev_bottom <= top && player_object.y + player_object.height >= top &&
							over_platform(&player_object, platform, x)){
							player_object.y = top - player_object.height;
							player_physics.velocity_y = 0.0f;
							player_entity.grounded = true;
						}
					}
				}

				// check if player hit a reward block
				// with an led in it
				for(size_t i = 0; i < active_level->led_block_count; i++){
					if(led_pop_ticks[i] > 0u){
						led_pop_ticks[i]--;
						if(led_pop_ticks[i] == 0u){
							player_award_leds(&player_statistics, 1, 200);
						}
					}
				}
				
				for(size_t i = 0; i < active_level->led_block_count; i++){
					SpawnedReward *item = &spawned_rewards[i];

					if(!item->active) continue;

					item_type reward_type = active_level->led_blocks[i].reward;

					if(item->rise_remaining > 0u){
						item->body.y -= 1.0f;
						item->rise_remaining--;
					}
					else if(reward_type == ITEM_TYPE_BATTERY){
						item->motion.velocity_x = item->slide_speed;
						CollisionContacts contacts = collision_move_static(
							&item->body, &item->motion, active_level->solids, active_level->solid_count, FIXED_DELTA_TIME
						);
						if(contacts.hit_left || contacts.hit_right){ // hit wall, turn around
							item->slide_speed = -item->slide_speed;
						}
						if(
							item->body.y >= active_level->height ||
							item->body.x + item->body.width <= 0.0f ||
							item->body.x > active_level->width
						){
							item->active = false;
							continue;
						}
					}

					if(item->rise_remaining > 0u) continue;

					collision pickup;
					collision_init(&pickup, &player_object, &item->body);
					if(!collision_check(&pickup)) continue;			// skip if item not picked up yet
					// therefore item has now been picked up
					item->active = false;
					++snapshot.item_pickup_count;
					
					if(reward_type != ITEM_TYPE_STATIC_SHIELD){
						player_statistics.score += 1000;
					}

					switch (reward_type)
					{
					case ITEM_TYPE_BATTERY:
						battery_growth_pending = player_statistics.size != BIG;
						break;

					case ITEM_TYPE_ONE_FLOWER:
						player_statistics.onePower = true;
						player_statistics.zeroPower = false;
						break;

					case ITEM_TYPE_ZERO_FLOWER:
						player_statistics.onePower = false;
						player_statistics.zeroPower = true;
						break;

					case ITEM_TYPE_STATIC_SHIELD:
						player_statistics.lives++;
						break;

					case ITEM_TYPE_RGB_LED:
						super_ticks = 12u * GAME_UPDATE_HZ;
						break;

					default:
						break;
					}


				}

				if(battery_growth_pending && player_entity.grounded){
					float new_y = player_object.y + player_object.height - 32.0f;
					bool room_to_grow = new_y >= 0.0f;

					for(size_t i = 0; room_to_grow && i < active_level->solid_count; i++){
						const LevelSolid *solid = &active_level->solids[i];
						if(player_object.x < solid->x + solid->width &&
							player_object.x + player_object.width > solid->x &&
							new_y < solid->y + solid->height &&
							player_object.y > solid->y
						){
							room_to_grow = false;
						}
					}
					if(room_to_grow){
						player_object.y = new_y;
						player_object.height = 32;
						player_statistics.size = BIG;
						battery_growth_pending = false;
					}
				}

				const LevelSolid *hit = contacts.ceiling_solid;

				if(player_object.y < player_prev_top){
					for(size_t i = 0; i < active_level->led_block_count; i++){
						const LevelRewardBlock *entry = &active_level->led_blocks[i];
						const LevelSolid *block = &entry->rect;
						float underside = (float)block->y + block->height;

						if(entry->hidden && !led_block_used[i] &&
							player_prev_top >= underside && player_object.y <= underside &&
							player_object.x + player_object.width > block->x &&
							player_object.x < block->x + block->width
						){
							player_object.y = underside;
							player_physics.velocity_y = 0.0f;
							hit = block;
						}
					}
				}

				if(hit != NULL){
					for(size_t i = 0; i < active_level->led_block_count; i++){
						const LevelRewardBlock *entry = &active_level->led_blocks[i];
						const LevelSolid *block = &entry->rect;
						if(
							!led_block_used[i] &&
							hit->x == block->x &&
							hit->y == block->y &&
							hit->width == block->width &&
							hit->height == block->height
						){
							if(entry->reward == ITEM_TYPE_LED){
								led_block_used[i] = true;
								++snapshot.reward_block_count;
								led_pop_ticks[i] = LED_POP_TICKS;
							}
							else if((entry->reward == ITEM_TYPE_BATTERY ||
								entry->reward == ITEM_TYPE_ONE_FLOWER ||
								entry->reward == ITEM_TYPE_ZERO_FLOWER ||
								entry->reward == ITEM_TYPE_STATIC_SHIELD ||
								entry->reward == ITEM_TYPE_RGB_LED)){
									
									led_block_used[i] = true;

									if(entry->hidden){
										active_level = build_runtime_level(level_get(active_level->id));
									}

									++snapshot.reward_block_count;
									SpawnedReward *item = &spawned_rewards[i];
									object_init(&item->body, block->x, block->y, 16, 16, OBJECT_TYPE_ITEM);
									physics_init(&item->motion, 0.0f, 0.0f, 0.0f, PLAYER_GRAVITY, 0.0f);
									item->rise_remaining = 16u;
									item->slide_speed = 40.0f;
									item->active = true;
								}
							break;
						}
					}
				}

				if(one_shot_ticks > 0u){
					one_shot_ticks--;
					CollisionContacts shot_contacts = collision_move_static(
						&one_shot_body, &one_shot_motion,
						active_level->solids, active_level->solid_count, FIXED_DELTA_TIME
					);
					if(shot_contacts.grounded && !one_shot_is_zero){
						if(one_shot_is_zero){
							one_shot_ticks = 0u;
						}
						else{
							one_shot_motion.velocity_y = -180.0f;
						}
					}
					if(shot_contacts.hit_left || shot_contacts.hit_right ||
						one_shot_body.x + one_shot_body.width <= 0.0f ||
						one_shot_body.x >= active_level->width ||
						one_shot_body.y >= active_level->height
					){
						one_shot_ticks = 0u;
					}
				}
				if(one_shot_ticks == 0u && (player_statistics.onePower || player_statistics.zeroPower) && input_pressed(&controls, INPUT_BUTTON_B) != 0u){
					one_shot_is_zero = player_statistics.zeroPower;
					memset(zero_shot_hit, 0, sizeof(zero_shot_hit));
					float shot_x = player_object.x + (player_object.width - 8) * 0.5f;
					float shot_y = player_object.y + (player_object.height - 8) * 0.5f;
					float shot_speed = snapshot.facing_direction == FACING_RIGHT ? 180.0f : -180.0f;
					object_init(&one_shot_body, shot_x, shot_y, 8, 8, OBJECT_TYPE_PROJECTILE);
					physics_init(&one_shot_motion, shot_speed, 0.0f, 0.0f, PLAYER_GRAVITY, 0.0f);
					one_shot_ticks = 3u * GAME_UPDATE_HZ;
					++snapshot.player_shoot_count;
				}

				// Pipe Traversal
				if(player_entity.grounded && input_pressed(&controls, INPUT_BUTTON_DOWN) != 0u){
					float bottom_of_player_y = player_object.y + player_object.height;
					float center_of_player_x = player_object.x + (player_object.width / 2.0f);
					for(size_t i = 0; i < active_level->pipe_link_count; i++){
						const LevelPipeLink *link = &active_level->pipe_links[i];

						if(link->entrance_mouth == PIPE_MOUTH_TOP &&
							bottom_of_player_y == link->entrance.y &&
							center_of_player_x >= link->entrance.x &&
							center_of_player_x < (link->entrance.x + link->entrance.width)
						){
							exit_pipe(
								&player_entity,
								&player_object,
								&player_physics,
								link
							);
							break;
						}
					}
				}
				else if(input_pressed(&controls, INPUT_BUTTON_UP) != 0u){
					float center_of_player_x = player_object.x + (player_object.width / 2.0f);
					float top_of_player_y = player_object.y;
					for(size_t i = 0; i < active_level->pipe_link_count; i++){
						const LevelPipeLink *link = &active_level->pipe_links[i];

						if(link->entrance_mouth == PIPE_MOUTH_BOTTOM &&
							top_of_player_y == link->entrance.y + link->entrance.height &&
							center_of_player_x >= link->entrance.x &&
							center_of_player_x < (link->entrance.x + link->entrance.width)
						){
							exit_pipe(
								&player_entity,
								&player_object,
								&player_physics,
								link
							);
							break;
						}
					}
				}
				else if(input_down(&controls, INPUT_BUTTON_RIGHT) != 0u){
					float right_of_player_x = player_object.x + player_object.width;
					float center_of_player_y = player_object.y + (player_object.height / 2.0f);
					for(size_t i = 0; i < active_level->pipe_link_count; i++){
						const LevelPipeLink *link = &active_level->pipe_links[i];

						if(link->entrance_mouth == PIPE_MOUTH_LEFT &&
							right_of_player_x == link->entrance.x &&
							center_of_player_y >= link->entrance.y &&
							center_of_player_y < (link->entrance.y + link->entrance.height)
						){
							exit_pipe(
								&player_entity,
								&player_object,
								&player_physics,
								link
							);
							break;
						}
					}
				}
				else if(input_pressed(&controls, INPUT_BUTTON_LEFT) != 0u){
					float left_of_player_x = player_object.x;
					float center_of_player_y = player_object.y + (player_object.height / 2.0f);
					for(size_t i = 0; i < active_level->pipe_link_count; i++){
						const LevelPipeLink *link = &active_level->pipe_links[i];

						if(link->entrance_mouth == PIPE_MOUTH_RIGHT &&
							left_of_player_x == (link->entrance.x + link->entrance.width) &&
							center_of_player_y >= link->entrance.y &&
							center_of_player_y < (link->entrance.y + link->entrance.height)
						){
							exit_pipe(
								&player_entity,
								&player_object,
								&player_physics,
								link
							);
							break;
						}
					}
				}

				// world bounds check
				float max_player_x = (float)active_level->width - player_object.width;

				if(max_player_x < PLAYER_MIN_X){
				    max_player_x = PLAYER_MIN_X;
				}

				if(player_object.x < PLAYER_MIN_X){
				    player_object.x = PLAYER_MIN_X;
				    if(player_physics.velocity_x < 0.0f){
				        player_physics.velocity_x = 0.0f;
				    }
				}
				else if(player_object.x > max_player_x){
				    player_object.x = max_player_x;
				    if(player_physics.velocity_x > 0.0f){
				        player_physics.velocity_x = 0.0f;
				    }
				}
				//

				// pit death check
				float death_y = is_underground ? (float)active_level->height : (float)SCREEN_HEIGHT;
				if(player_object.y >= death_y){
					game_player_died(&active_level, &player_entity, &game_camera, &snapshot, collected);
				}
				//

				if(static_shot_ticks > 0u){
					--static_shot_ticks;
					CollisionContacts shot_contacts = collision_move_static(
						&static_shot_body, &static_shot_motion, active_level->solids,
						active_level->solid_count, FIXED_DELTA_TIME
					);
					if(shot_contacts.hit_left || shot_contacts.hit_right ||
						static_shot_body.x + static_shot_body.width <= 0.0f ||
						static_shot_body.x >= active_level->width
					){
						static_shot_ticks = 0u; 
					}
				}

				bool player_hit = false;
				enemy_group_update(
					&level_enemies,
					active_level,
					game_camera.x,
					game_camera.x + SCREEN_WIDTH,
					FIXED_DELTA_TIME
				);

				for(size_t i = 0; i < level_enemies.count; i++){
					enemy *foe = &level_enemies.enemies[i];
					if(foe->pipe_direction != 0){
						enemy_update_pico(foe, &player_object, FIXED_DELTA_TIME);
					}

					if(foe->type == ENEMY_TYPE_STM && foe->active &&
						foe->stats->isAlive && foe->attack_interval > 0.0f && foe->freeze_ticks == 0u){
							foe->attack_remaining -= FIXED_DELTA_TIME;
							if(foe->attack_remaining <= 0.0f && static_shot_ticks == 0u){
								float x = foe->object->x + (foe->object->width - 8) * 0.5f;
								float y = foe->object->y + (foe->object->height - 8) * 0.5f;
								float speed = player_object.x < x ? -180.0f : 180.0f;
								object_init(&static_shot_body, x, y, 8, 8, OBJECT_TYPE_PROJECTILE);
								physics_init(&static_shot_motion, speed, 0.0f, 0.0f, 0.0f, 0.0f);
								static_shot_ticks = 3u * GAME_UPDATE_HZ;
								foe->attack_remaining = foe->attack_interval;
								++snapshot.enemy_shoot_count;
							}
						}

					EnemyContact contact = enemy_check_player(
						foe,
						&player_object,
						player_prev_bottom,
						player_physics.velocity_y
					);

					object foe_hitbox;
					if(one_shot_ticks > 0u && foe->stats->isAlive && foe->vulnerable_to_projectiles &&
						enemy_hitbox(foe, &foe_hitbox)){
						collision shot_contact;
						collision_init(&shot_contact, &one_shot_body, &foe_hitbox);
						if(collision_check(&shot_contact)){
							if(one_shot_is_zero){
								if(foe->active && !zero_shot_hit[i]){
									zero_shot_hit[i] = true;
									foe->freeze_ticks = 2u * GAME_UPDATE_HZ;
								}
							}
							else{
								one_shot_ticks = 0u;
								if(--foe->health == 0u){
									foe->stats->isAlive = false;
									player_statistics.score += foe->points;
									continue;
								}
							}
						}
					}

					if(super_ticks > 0u && contact != ENEMY_CONTACT_NONE){
						foe->health = 0u;
						foe->stats->isAlive = false;
						player_statistics.score += foe->points;
						continue;
					}

					if(contact == ENEMY_CONTACT_STOMP){
						if(--foe->health == 0u){
							foe->stats->isAlive = false;
							player_statistics.score += foe->points;
						}
						player_object.y = foe->object->y - player_object.height;
						player_physics.velocity_y = -foe->stomp_bounce;
						player_entity.grounded = false;
						++snapshot.stomp_count;
					}
					else if(contact == ENEMY_CONTACT_HURT && hurt_immunity_ticks == 0u){
						player_hit = true;
						break;
					}
				}

				if(static_shot_ticks > 0u){
					collision static_contact;
					collision_init(&static_contact, &player_object, &static_shot_body);
					if(collision_check(&static_contact)){
						static_shot_ticks = 0u;
						player_hit = true;
					}
				}

				if(player_hit && hurt_immunity_ticks == 0u && super_ticks == 0u){
					if(player_statistics.size == BIG){
						player_object.y += player_object.height - PLAYER_HEIGHT;
						player_object.height = PLAYER_HEIGHT;
						player_statistics.size = NORMAL;
						hurt_immunity_ticks = GAME_UPDATE_HZ;
						++snapshot.hurt_count;
					}
					else{
						game_player_died(&active_level, &player_entity, &game_camera, &snapshot, collected);
					}
				}

				for(size_t i = 0; i < active_level->item_count; i++){
				    if(collected[i]){
				        continue;
				    }

				    const LevelItem *item = &active_level->items[i];
				    object item_object;
				    collision item_collision;

				    object_init(
				        &item_object,
				        item->rect.x,
				        item->rect.y,
				        item->rect.width,
				        item->rect.height,
				        OBJECT_TYPE_ITEM
				    );

				    collision_init(
				        &item_collision,
				        &player_object,
				        &item_object
				    );

				    if(collision_check(&item_collision)){
				        collected[i] = 1;
						++snapshot.item_pickup_count;
				        if(item->effect_kind == ITEM_EFFECT_INCREMENT_COUNTER){
				            switch(item->effect_counter){
				            case ITEM_COUNTER_LEDS:
				                player_award_leds(&player_statistics, item->effect_amount, item->points);
				                break;
				            }
				        }
				    }
				}
			}

			if(!menu_tick && active_level->has_goal != 0u){
			    const LevelSolid *pole = &active_level->goal;
				const LevelSolid *door = &active_level->goal_door;


				if(finish_phase == FINISH_PLAYING) {
			object pole_object;
			collision pole_contact;

			object_init(&pole_object, pole->x, pole->y,
						pole->width, pole->height, OBJECT_TYPE_INTERACTIVE);
			collision_init(&pole_contact, &player_object, &pole_object);

			if(collision_check(&pole_contact)) {
				physics_set_velocity(&player_physics, 0.0f, 0.0f);
				player_object.x = (float)pole->x;
				snapshot.facing_direction = FACING_RIGHT;
				float floor_y = (float)pole->y + pole->height - player_object.height;
				float height_above_floor = floor_y - player_object.y;
				if(height_above_floor < 0.0f){
					height_above_floor = 0.0f;
				}
				player_statistics.score += 100 + 100 * (int)(height_above_floor / 16.0f);
				flag_progress = 0.0f;
				finish_phase = FINISH_SLIDING;
			}
		}
		else if (finish_phase == FINISH_SLIDING) {
			float floor_y = (float)pole->y + pole->height - player_object.height;

			player_object.y += FLAG_SLIDE_SPEED * FIXED_DELTA_TIME;
			if(player_object.y >= floor_y){
				player_object.y = floor_y;
			}
			flag_progress += FIXED_DELTA_TIME / FLAG_DROP_SECONDS;
			if(flag_progress > 1.0f){
				flag_progress = 1.0f;
			}
			if(player_object.y >= floor_y && flag_progress >= 1.0f){
				player_entity.grounded = true;
				player_physics.velocity_x = PLAYER_MOVE_SPEED;
				finish_phase = FINISH_WALKING;
			}
		}
		else if (finish_phase == FINISH_WALKING) {
			float door_x = (float)door->x
			             + ((float)door->width - player_object.width) / 2.0f;

			if(player_object.x < door_x){
				player_physics.velocity_x = PLAYER_MOVE_SPEED;
				contacts = collision_move_static(
					&player_object,
					&player_physics,
					active_level->solids,
					active_level->solid_count,
					FIXED_DELTA_TIME
				);
				player_entity.grounded = contacts.grounded;
			}

			if (player_object.x >= door_x) {
				player_object.x = door_x;
				physics_set_velocity(&player_physics, 0.0f, 0.0f);

				if (flag_audio_done) {
					const LevelDefinition *next_level =
					    level_get_next(active_level->id);

					finish_phase = FINISH_DONE;
					if (next_level != NULL &&
					    game_load_level(next_level->id, &active_level,
					                    &player_entity, &game_camera, &snapshot)) {
						memset(collected, 0, sizeof(collected));
						memset(led_block_used, 0, sizeof(led_block_used));
						active_level = build_runtime_level(level_get(active_level->id));
						memset(led_pop_ticks, 0, sizeof(led_pop_ticks));
						flag_progress = 0.0f;
						finish_phase = FINISH_PLAYING;
					}
				}
			}
		}
	}

			snapshot.player_x = (int16_t)player_object.x;
			snapshot.player_y = (int16_t)player_object.y;

			if(!player_is_grounded(&player_entity)){
				snapshot.player_state = PLAYER_JUMPING;
			}
			else if(player_physics.velocity_x != 0.0f){
				snapshot.player_state = PLAYER_WALKING;
			}
			else{
				snapshot.player_state = PLAYER_IDLE;
			}

			if(player_statistics.size == BIG){
				snapshot.player_state |= PLAYER_STATE_BIG_FLAG;
			}

			if(super_ticks > 0u){
				snapshot.player_state |= PLAYER_STATE_SUPER_FLAG;
			}

			// update physics / game

			// update camera
			camera_follow(&game_camera, &player_object);
			float max_camera_x = (float)active_level->width - SCREEN_WIDTH;

			if(max_camera_x < 0.0f){
				max_camera_x = 0.0f;
			}
			if(game_camera.x < 0.0f){
				game_camera.x = 0.0f;
			}
			else if(game_camera.x > max_camera_x){
				game_camera.x = max_camera_x;
			}
			game_camera.y = 0.0f;
			snapshot.camera_x = (int16_t)game_camera.x;

			if(room_camera_y >= 0){
				snapshot.camera_y = room_camera_y;
			}
			else if(is_underground){
				snapshot.camera_y = (int16_t)(active_level->height - SCREEN_HEIGHT);
			}
			else{
				snapshot.camera_y = 0;
			}

			snapshot.level_id = (uint8_t)active_level->id;

			memset(snapshot.collected_items, 0, sizeof(snapshot.collected_items));
			for(size_t i = 0; i < active_level->item_count; i++){
			    if(collected[i]){
			        snapshot.collected_items[i / 8u] |=
			            (uint8_t)(1u << (i % 8u));
			    }
			}

			for(size_t i = 0; i < active_level->led_block_count; i++){
				if(led_block_used[i]){
					size_t bit = LEVEL_MAX_ITEMS + i;
					snapshot.collected_items[bit / 8u] |= (uint8_t)(1u << (bit % 8u));
				}
			}

			memset(snapshot.enemies, 0, sizeof(snapshot.enemies));
			for(size_t i = 0; i < level_enemies.count; i++){
				const enemy *foe = &level_enemies.enemies[i];
				snapshot.enemies[i].x = (int16_t)foe->object->x;
				snapshot.enemies[i].y = (int16_t)foe->object->y;
				snapshot.enemies[i].flags =
					(uint8_t)((foe->stats->isAlive ? ENEMY_FLAG_ALIVE : 0u) |
					          (foe->direction > 0 ? ENEMY_FLAG_FACING_RIGHT : 0u));
			}

			memcpy(snapshot.led_pop_ticks, led_pop_ticks, sizeof(led_pop_ticks));
			snapshot.led_count = (uint16_t)player_statistics.LEDs;
			snapshot.score = (uint32_t)player_statistics.score;
			snapshot.lives = (uint8_t)player_statistics.lives;
			snapshot.flag_drop = (uint8_t)(flag_progress * 255.0f);
			snapshot.menu_selection = (uint8_t)menu_selection;
			
			for(size_t i = 0; i < LEVEL_MAX_LED_BLOCKS; i++){
				const SpawnedReward *item = &spawned_rewards[i];
				snapshot.reward_x[i] = 0;
				snapshot.reward_y[i] = 0;
				snapshot.reward_phase[i] = 0u;

				if(i >= active_level->led_block_count || !item->active) continue;

				uint8_t phase = item->rise_remaining > 0u ? 1u : 2u;
				item_type reward_type = active_level->led_blocks[i].reward;
				snapshot.reward_x[i] = (int16_t)item->body.x;
				snapshot.reward_y[i] = (int16_t)item->body.y;
				snapshot.reward_phase[i] = (uint8_t)((reward_type << 2u) | phase);
			}

			snapshot.one_shot_active = 0u;
			if(one_shot_ticks > 0u){
				snapshot.one_shot_active = one_shot_is_zero ? 2u : 1u;
			}
			if(snapshot.one_shot_active){
				snapshot.one_shot_x = (int16_t)one_shot_body.x;
				snapshot.one_shot_y = (int16_t)one_shot_body.y;
			}

			snapshot.static_shot_active = static_shot_ticks > 0u;
			if(snapshot.static_shot_active){
				snapshot.static_shot_x = (int16_t)static_shot_body.x;
				snapshot.static_shot_y = (int16_t)static_shot_body.y;
			}

			if(!menu_tick){
				++snapshot.sequence;
			}

			if(protocol_encode(&snapshot, pi_packet) == PROTOCOL_PACKET_SIZE){
				(void)spi_slave_publish(pi_packet);
			}

			game_accumulator -= GAME_TICK_UNITS;
		}
	}
}
