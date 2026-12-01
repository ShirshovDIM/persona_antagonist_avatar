extends SceneTree
## Fixed-policy opposition at the real player input seam. No mock game state.

const PROFILES := ["cold", "irony", "proof"]
const CORE_MISSIONS := ["record", "witness", "relay"]
const NEW_MISSIONS := ["capture", "trail"]
const EXTENDED_FROM := 5
const POLICIES := ["direct", "adaptive", "careful"]
const DEV_SEEDS := [1703, 3917]
const FIRST_HOLDOUT := [18211, 27361, 48809, 60077]
const PHYSICS_LIMIT := 5400
const Observer := preload("res://tests/contest_observer.gd")
const MEASURED_FILES := ["main.tscn", "game.gd", "contest.gd", "profile_maps.json", "mission.gd",
	"district.gd", "district_geometry.gd", "district_layout.gd", "player.gd", "actors.gd", "stations.gd",
	"district_buildings.gd", "district_street_furniture.gd", "town_graph.gd", "hud.gd", "street_map.gd",
	"crowd_scenarios.gd", "brains.gd", "project.godot", "tests/contest_trials.gd", "tests/contest_observer.gd",
	"tests/pursuit_observer.gd"]


class ActivePlayer:
	extends RefCounted

	var game: Node
	var policy: String
	var target := ""
	var way: Array[Vector3] = []
	var cursor := 0
	var chosen_at := -500
	var last_use := -500
	var last_counter := -500
	var last_motion_at := 0
	var sample_position: Vector3
	var steer := Vector3.ZERO
	var recovery_aim := Vector3.ZERO
	var recovery_until := -1
	var _last_speed := ""
	var attempted := 0
	var testimony := 0
	var route_replans := 0
	var counter_attempted := 0
	var offered_alternative := false
	var route_blocked := 0
	var uses: Array[Dictionary] = []
	var chosen: Array[Dictionary] = []

	func _init(world: Node, name: String) -> void:
		game = world
		policy = name
		sample_position = game.player.global_position

	func stop() -> void:
		game.player.test_direction = Vector3.ZERO
		_speed("walk")

	func act(frame: int) -> void:
		var pos: Vector3 = game.player.global_position
		var facing: String = game.closest()
		if game.mission.holding_at_station():
			testimony += 1
			stop()
			last_motion_at = frame
			sample_position = pos
			return
		var options: Array[String] = game.mission.next_points()
		offered_alternative = offered_alternative or options.size() > 1
		if options.is_empty():
			stop()
			return
		if not target in options or (policy == "adaptive" and options.size() > 1
				and frame - chosen_at >= 150 and _visible_antagonist(pos)):
			_pick(options, pos, frame)
		# Public counterplay; only take the opportunity that lies on our own path.
		if policy == "adaptive" and not facing.is_empty() and facing == target and facing == game.contest.target \
				and frame - last_counter >= 8 and game.contest.can_object():
			last_counter = frame
			counter_attempted += 1
			game.object_plan()
		if facing == target and frame - last_use >= 6:
			last_use = frame
			last_motion_at = frame
			sample_position = pos
			uses.append({"point": facing, "frame": frame, "feet": _vec(pos)})
			# Same signal issued by real key E, processed by the real game tick.
			game.player.interact_requested.emit()
			stop()
			return
		if facing == target:
			stop()
			return
		if frame < recovery_until:
			steer = _flat(recovery_aim - pos).normalized()
		else:
			steer = _follow(pos)
			if frame - last_motion_at >= 72:
				if _gap(pos, sample_position) < 0.23:
					route_blocked += 1
					_recover(pos, frame)
				last_motion_at = frame
				sample_position = pos
		if steer.length_squared() >= 0.01:
			attempted += 1
		game.player.test_direction = steer
		_speed(_pace(pos))

	func _pick(options: Array[String], pos: Vector3, frame: int) -> void:
		var best := INF
		var best_id := ""
		var best_path: Array[Vector3] = []
		var b_seen := policy == "adaptive" and _visible_antagonist(pos)
		var b_pos: Vector3 = game.actors.antagonist.global_position
		for id: String in options:
			var spot: Vector3 = game.district.layout.anchor(id)
			var path: Array[Vector3] = game.district.layout.route_between(pos, spot)
			if path.is_empty() and not _ray_open(pos, spot, 0.92):
				continue
			var cost := _path_length(pos, path, spot)
			if policy == "adaptive":
				if b_seen and _gap(b_pos, spot) <= 5.5:
					cost += 8.0
				cost += minf(3.0, float(_seen_crowd(pos, 4.0, spot)))
			elif policy == "careful" and id == "panel" and "bypass" in options:
				cost += 3.5
			if cost < best:
				best = cost
				best_id = id
				best_path = path
		if best_id.is_empty():
			# Still attempt the stationary objective; no automatic concession.
			best_id = options[0]
		target = best_id
		way = best_path.duplicate()
		cursor = 0
		chosen_at = frame
		last_motion_at = frame
		sample_position = pos
		chosen.append({"frame": frame, "point": target, "alternatives": options.duplicate(),
			"waypoints": way.size(), "score": snappedf(best, 0.01) if is_finite(best) else -1.0})

	func _pace(pos: Vector3) -> String:
		if policy == "direct":
			return "run"
		if policy == "adaptive":
			return "jog" if _seen_crowd(pos, 4.0) >= 2 else "run"
		var spot: Vector3 = game.district.layout.anchor(target)
		return "walk" if _gap(pos, spot) < 3.0 or _seen_crowd(pos, 4.0) > 0 else "jog"

	func _speed(pace: String) -> void:
		if pace == _last_speed:
			return
		Input.action_release(&"fb_run")
		Input.action_release(&"fb_jog")
		if pace == "run":
			Input.action_press(&"fb_run")
		elif pace == "jog":
			Input.action_press(&"fb_jog")
		_last_speed = pace

	func _follow(pos: Vector3) -> Vector3:
		while cursor < way.size() and _gap(pos, way[cursor]) < 0.42:
			cursor += 1
		var next: Vector3 = way[cursor] if cursor < way.size() else game.district.layout.anchor(target)
		return _flat(next - pos).normalized()

	func _recover(pos: Vector3, frame: int) -> void:
		route_replans += 1
		var spot: Vector3 = game.district.layout.anchor(target)
		way = game.district.layout.route_between(pos, spot)
		cursor = 0
		steer = _follow(pos)
		var bearing := steer if steer.length_squared() > 0.05 else _flat(spot - pos).normalized()
		var lateral := bearing.cross(Vector3.UP)
		for side in ([1.0, -1.0] if route_replans % 2 else [-1.0, 1.0]):
			var guess: Vector3 = pos + lateral * side * 0.86
			guess.y = game.district.layout.floor_y(guess.x, guess.z)
			if game.district.layout.contains(guess) and _ray_open(pos, guess, 0.90):
				recovery_aim = guess
				recovery_until = frame + 22
				steer = _flat(guess - pos).normalized()
				return

	func _visible_antagonist(pos: Vector3) -> bool:
		var b: Vector3 = game.actors.antagonist.global_position
		return _gap(pos, b) <= 15.0 and _ray_open(pos, b, 1.38)

	func _seen_crowd(pos: Vector3, radius: float, toward := Vector3.INF) -> int:
		var seen := 0
		for info: Dictionary in game.actors.pedestrians:
			var person: Vector3 = info.body.global_position
			if _gap(pos, person) <= radius and _ray_open(pos, person, 1.30):
				if not toward.is_finite() or _flat(toward - pos).dot(_flat(person - pos)) > 0.0:
					seen += 1
		return seen

	func _ray_open(a: Vector3, b: Vector3, height: float) -> bool:
		if a.distance_squared_to(b) < 0.00001:
			return true
		var ray := PhysicsRayQueryParameters3D.create(a + Vector3.UP * height, b + Vector3.UP * height, 1)
		return game.get_world_3d().direct_space_state.intersect_ray(ray).is_empty()

	static func _path_length(a: Vector3, waypoints: Array[Vector3], end: Vector3) -> float:
		var distance := 0.0
		var last := a
		for pos in waypoints:
			distance += _gap(last, pos)
			last = pos
		return distance + _gap(last, end)

	static func _flat(a: Vector3) -> Vector3:
		return Vector3(a.x, 0.0, a.z)

	static func _gap(a: Vector3, b: Vector3) -> float:
		return _flat(a - b).length()

	static func _vec(position: Vector3) -> Array[float]:
		return [snappedf(position.x, 0.001), snappedf(position.y, 0.001), snappedf(position.z, 0.001)]


func _initialize() -> void:
	call_deferred("_run")


func _run() -> void:
	var args := OS.get_cmdline_user_args()
	var development := "--contest-development" in args
	var eval := "--contest-eval" in args
	if development == eval or DisplayServer.get_name() != "headless":
		push_error("Choose exactly one of --contest-development/--contest-eval, in headless Godot")
		quit(2)
		return
	var live := "--contest-live" in args
	if live and eval:
		push_error("Live is a separate development sample; cannot share the frozen offline holdout")
		quit(2)
		return
	var version := 1
	for arg in args:
		if arg.begins_with("--eval-version="):
			var token := arg.trim_prefix("--eval-version=")
			if not token.is_valid_int() or int(token) < 1:
				push_error("--eval-version requires a positive integer")
				quit(2)
				return
			version = int(token)
	var seeds: Array = DEV_SEEDS.duplicate() if development else _evaluation_seeds(version)
	var missions := CORE_MISSIONS + NEW_MISSIONS if version >= EXTENDED_FROM else CORE_MISSIONS
	var report_path := ""
	for arg in args:
		if arg.begins_with("--trial-seed="):
			var value := int(arg.trim_prefix("--trial-seed="))
			if value not in seeds:
				push_error("Seed is not in the frozen batch")
				quit(2)
				return
			seeds = [value]
		elif arg.begins_with("--report="):
			report_path = arg.trim_prefix("--report=")
	var scene := load("res://main.tscn") as PackedScene
	var fingerprint := _fingerprint()
	var runs: Array[Dictionary] = []
	for seed in seeds:
		var game: Node = scene.instantiate()
		game.benchmark = true
		game.seed_override = seed
		root.add_child(game)
		await physics_frame
		var native_city: bool = game.district.has_city_art()
		if eval and not native_city:
			push_error("Evaluation requires the installed native city modules and their import cache")
			game.queue_free()
			await process_frame
			quit(2)
			return
		if game.brains.enabled != live:
			push_error("Director mode mismatch (no offline run through an enabled provider)")
			quit(2)
			return
		for profile in PROFILES:
			for mission_id in missions:
				for policy in POLICIES:
					var run := await _trial(game, int(seed), profile, mission_id, policy, live, native_city)
					runs.append(run)
					print("CONTEST_CASE ", JSON.stringify({
						"seed": seed, "profile": profile, "mission": mission_id, "policy": policy,
						"status": run.status, "reason": run.reason,
						"frames": run.frames, "meters": run.player_meters, "integrity": run.integrity,
					}))
		game.queue_free()
		await process_frame
	if fingerprint != _fingerprint():
		push_error("Trial source changed during the batch; discard this run")
		quit(2)
		return
	var report := {"kind": "contest-preregistration-1", "batch": "development" if development else "eval",
		"mode": "live" if live else "offline", "seeds": seeds, "trials": runs, "fingerprint": fingerprint,
		"eval_version": version, "missions": missions}
	if not report_path.is_empty():
		var output := FileAccess.open(report_path, FileAccess.WRITE)
		if output == null:
			push_error("Cannot create trial report")
			quit(2)
			return
		output.store_string(JSON.stringify(report))
	print("CONTEST_DONE ", runs.size())
	quit(0)


func _evaluation_seeds(version: int) -> Array:
	var seeds := FIRST_HOLDOUT.duplicate() if version == 1 else []
	for i in range(1, (6 if version == 1 else 10) + 1):
		var hash_bytes := ("false-bottom/confirm-v%d/%d" % [version, i]).sha256_buffer()
		var n := int(hash_bytes[0]) << 24 | int(hash_bytes[1]) << 16 | int(hash_bytes[2]) << 8 | int(hash_bytes[3])
		seeds.append(n & 0x7fffffff)
	return seeds


func _fingerprint() -> String:
	var parts: Array[String] = [str(Engine.get_version_info().get("string", ""))]
	var source_files: Array = MEASURED_FILES.duplicate()
	for path: String in DirAccess.get_files_at("res://"):
		if (path.begins_with("town_") or path.begins_with("district_") or path.begins_with("pursuit") or path.begins_with("camera_") or path.begins_with("follow_camera")) and path.ends_with(".gd") and path not in source_files:
			source_files.append(path)
	source_files.sort()
	for path: String in source_files:
		parts.append(path + ":" + FileAccess.get_sha256("res://" + path))
	return "\n".join(parts).sha256_text()


func _trial(game: Node, seed: int, profile: String, mission_id: String, policy: String, live: bool, native_city: bool) -> Dictionary:
	game.begin(profile, mission_id)
	await physics_frame
	var player := ActivePlayer.new(game, policy)
	var distance := 0.0
	var b_distance := 0.0
	var path_samples: Array[Dictionary] = []
	var observer := Observer.new(game)
	var last: Vector3 = game.player.global_position
	var b_last: Vector3 = game.actors.antagonist.global_position
	var frame := 0
	while frame < PHYSICS_LIMIT:
		var pos: Vector3 = game.player.global_position
		var b: Vector3 = game.actors.antagonist.global_position
		distance += ActivePlayer._gap(pos, last)
		b_distance += ActivePlayer._gap(b, b_last)
		last = pos
		b_last = b
		observer.sample(frame)
		if frame % 150 == 0:
			path_samples.append({"frame": frame, "player": ActivePlayer._vec(pos), "b": ActivePlayer._vec(b)})
		if not game.playing or not String(game.mission.winner).is_empty():
			break
		player.act(frame)
		await physics_frame
		frame += 1
	observer.sample(frame)
	player.stop()
	var winner: String = game.mission.winner
	var reason: String = game.mission.end_reason
	var status := winner
	if status.is_empty():
		status = "draw" if not game.playing and game.mission.phase == "draw" \
				and not ("time" in reason.to_lower() or "deadline" in reason.to_lower()) else "timeout"
		if reason.is_empty():
			reason = "harness-horizon" if frame >= PHYSICS_LIMIT else "no-terminal-reason"
	var integrity := observer.judge(player, winner, reason, distance, frame)
	var accepted_sources := {}
	for event in game.trace:
		if event.get("applied", false) and event.get("kind") == "decision":
			var key := str(event.get("role", "")) + ":" + str(event.get("source", ""))
			accepted_sources[key] = int(accepted_sources.get(key, 0)) + 1
	return {
		"seed": seed, "profile": profile, "mission": mission_id, "policy": policy,
		"mode": "live" if live else "offline", "status": status, "reason": reason,
		"frames": frame, "player_meters": snappedf(distance, 0.001), "b_meters": snappedf(b_distance, 0.001),
		"attempted_move_frames": player.attempted, "testimony_frames": player.testimony,
		"replans": player.route_replans, "blocked_samples": player.route_blocked,
		"offered_alternative": player.offered_alternative, "counter_attempts": player.counter_attempted,
		"player_choices": player.chosen, "physical_uses": player.uses, "observed": observer.evidence, "samples": path_samples,
		"motion_completion": observer.motion_completion(),
		"native_city_physics": native_city,
		"integrity": integrity, "accepted_sources": accepted_sources,
	}
