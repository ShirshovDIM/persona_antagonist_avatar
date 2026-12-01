extends SceneTree
## Independent reachability audit; these results NEVER enter the contest.
## Same level, moving people, capsule, interaction signal, sight and clocks.
## Only B's competitive actions are disabled (the B body still exists).

const Trials := preload("res://tests/contest_trials.gd")
const ActivePlayer := Trials.ActivePlayer
const Mission := preload("res://mission.gd")
const TICK_RATE := 60
const OUTER_LIMIT := 123 * TICK_RATE # Runtime settles at its own 120 seconds.
const BRANCHES := {
	"record": {
		"market": ["cabinet", "panel", "exit"],
		"yard": ["cabinet", "bypass", "exit"],
	},
	"witness": {
		"market-first": ["panel", "bypass"],
		"yard-first": ["bypass", "panel"],
	},
	"relay": {
		"workshop-line": ["cabinet", "bypass"],
		"dispatch-line": ["exit", "panel"],
	},
}
const REASONS := {"record": "original_delivered", "witness": "accounts_matched", "relay": "signal_received",
	"capture": "player_escaped", "trail": "trail_delivered"}
const COUNTERSIGN := {
	"market-countersign": ["cabinet", "panel", "bypass"],
	"yard-countersign": ["cabinet", "bypass", "panel"],
}
const PURSUIT_BRANCHES := {
	"capture": {"market": ["cabinet", "panel", "exit"], "yard": ["cabinet", "bypass", "exit"]},
	"trail": {"market": ["cabinet", "panel", "exit"], "yard": ["cabinet", "bypass", "exit"]},
}


class BranchWalker:
	extends ActivePlayer

	var prefer: String
	var final_fork := ""

	func _init(world: Node, preferred: String) -> void:
		super(world, "direct")
		prefer = preferred

	func _pick(options: Array[String], pos: Vector3, frame: int) -> void:
		var allowed: Array[String] = options
		if options.size() > 1:
			if prefer in options:
				allowed = [prefer]
			elif final_fork in options:
				allowed = [final_fork]
		super._pick(allowed, pos, frame)
		chosen[-1]["alternatives"] = options.duplicate()

	func _follow(pos: Vector3) -> Vector3:
		# Drive the real capsule's input. Actively brake at a sharp bend,
		# which is possible with ordinary movement rather than a position set.
		while cursor < way.size() and _gap(pos, way[cursor]) < 0.24:
			cursor += 1
		var next: Vector3 = way[cursor] if cursor < way.size() else game.district.layout.anchor(target)
		var offset := _flat(next - pos)
		return offset.normalized() * minf(1.0, offset.length() * 1.85)


class ClearanceWalker:
	extends BranchWalker
	## Same route and controls as the primary test; locally steer around a
	## visible body using clearance measured against the unchanged colliders.

	var detours: Array[Dictionary] = []
	var _lane: Array[Vector3] = []
	var _bodies: Array[CharacterBody3D] = []
	var _probe := PhysicsShapeQueryParameters3D.new()
	var _frame := 0

	func _init(host: Node, preferred: String) -> void:
		super(host, preferred)
		_bodies.append(game.actors.antagonist)
		for person: Dictionary in game.actors.pedestrians:
			_bodies.append(person.body)
		for child in game.player.get_children():
			if child is CollisionShape3D and child.shape is CapsuleShape3D:
				_probe.shape = child.shape
				break
		_probe.collision_mask = game.player.collision_mask

	func act(frame: int) -> void:
		_frame = frame
		super.act(frame)

	func _pick(options: Array[String], pos: Vector3, frame: int) -> void:
		_lane.clear()
		super._pick(options, pos, frame)

	func _recover(pos: Vector3, frame: int) -> void:
		_lane.clear()
		super._recover(pos, frame)

	func _follow(pos: Vector3) -> Vector3:
		while not _lane.is_empty() and _gap(pos, _lane[0]) < 0.24:
			_lane.pop_front()
		if _lane.is_empty():
			var base := super._follow(pos)
			if base.length_squared() < 0.09 or _probe.shape == null:
				return base
			var heading := base.normalized()
			var blocker := _body_in_lane(pos, heading)
			if blocker == null or not _choose_side(pos, heading, blocker):
				return base
		var lane_offset := _flat(_lane[0] - pos)
		return lane_offset.normalized() * minf(1.0, lane_offset.length() * 1.85)

	func _body_in_lane(pos: Vector3, heading: Vector3) -> CharacterBody3D:
		var chosen: CharacterBody3D
		var distance := 2.23
		for body in _bodies:
			var ahead := _flat(body.global_position - pos)
			var depth := heading.dot(ahead)
			if depth <= 0.20 or depth >= distance or absf(body.global_position.y - pos.y) > 1.15:
				continue
			if (ahead - heading * depth).length() < 0.69 and _ray_open(pos, body.global_position, 1.12):
				chosen = body
				distance = depth
		return chosen

	func _choose_side(pos: Vector3, heading: Vector3, blocker: CharacterBody3D) -> bool:
		var obstacle := blocker.global_position
		var lateral := heading.cross(Vector3.UP)
		for clearance: float in [0.88, 1.10, 1.37]:
			for side: float in [-1.0, 1.0]:
				var shift := lateral * (clearance * side)
				var near := _ground(obstacle - heading * 0.69 + shift)
				var past := _ground(obstacle + heading * 1.02 + shift)
				if not game.district.layout.contains(near) or not game.district.layout.contains(past):
					continue
				if not (_space_for(pos, near) and _space_for(near, past)):
					continue
				_lane = [near, past]
				detours.append({"frame": _frame, "body": str(blocker.name), "feet": _vec(pos),
					"obstacle": _vec(obstacle), "via": [_vec(near), _vec(past)]})
				return true
		return false

	func _ground(p: Vector3) -> Vector3:
		return game.district.layout.world(Vector3(p.x, 0.0, p.z))

	func _space_for(a: Vector3, b: Vector3) -> bool:
		var ground := _ground(a)
		_probe.transform.origin = ground + Vector3.UP * 1.02
		_probe.motion = Vector3.ZERO
		var space: PhysicsDirectSpaceState3D = game.get_world_3d().direct_space_state
		if not space.intersect_shape(_probe, 1).is_empty():
			return false
		_probe.motion = b - ground
		var hit := space.cast_motion(_probe)
		return hit.size() == 2 and hit[0] > 0.998


func _initialize() -> void:
	call_deferred("_run")


func _run() -> void:
	var version := 2
	var report_path := ""
	var steering := "baseline"
	for arg: String in OS.get_cmdline_user_args():
		if arg.begins_with("--branch-version="):
			version = arg.trim_prefix("--branch-version=").to_int()
		elif arg.begins_with("--report="):
			report_path = arg.trim_prefix("--report=")
		elif arg.begins_with("--branch-driver="):
			steering = arg.trim_prefix("--branch-driver=")
	if version not in [2, 3, 4, 5, 6, 7] or DisplayServer.get_name() != "headless" or Engine.physics_ticks_per_second != TICK_RATE:
		push_error("Use headless Godot at 60 physics Hz; --branch-version must be between 2 and 7")
		quit(2)
		return
	if steering not in ["baseline", "clearance"]:
		push_error("--branch-driver must be baseline or clearance")
		quit(2)
		return
	var fingerprint := _fingerprint()
	var seeds := _seeds(version)
	var scene: PackedScene = load("res://main.tscn")
	var suite := BRANCHES.duplicate(true)
	if version >= 4:
		suite.record.merge(COUNTERSIGN)
	if version >= 5:
		suite.merge(PURSUIT_BRANCHES)
	var expected_count := 120 if version >= 5 else (80 if version == 4 else 60)
	var cases: Array[Dictionary] = []
	for seed: int in seeds:
		var game: Node = scene.instantiate()
		game.benchmark = true
		game.seed_override = seed
		root.add_child(game)
		await physics_frame
		if not game.district.has_city_art() or not game.district.has_local_art() or game.brains.enabled:
			push_error("Use the installed city/cast in offline mode for the branch audit")
			quit(2)
			return
		for mission: String in suite:
			for branch: String in suite[mission]:
				var expected: Array = suite[mission][branch]
				var result: Dictionary = await _walk_branch(game, seed, mission, branch, expected, steering == "clearance")
				cases.append(result)
				print("BRANCH_CASE ", JSON.stringify({
					"seed": seed, "mission": mission, "branch": branch, "pass": result.pass_first_try,
					"terminal": result.terminal, "seconds": result.seconds, "metres": result.metres,
					"expired": result.expired, "respawns": result.respawns, "issues": result.issues,
					"end": result.final.feet,
				}))
		game.queue_free()
		await process_frame
	var unchanged := fingerprint == _fingerprint()
	var passed := 0
	var finished_legally := 0
	var failures: Array[Dictionary] = []
	for row in cases:
		passed += int(row.pass_first_try)
		finished_legally += int(row.legally_finished)
		if not row.pass_first_try:
			failures.append({"seed": row.seed, "mission": row.mission, "branch": row.branch,
				"issues": row.issues, "terminal": row.terminal, "last_pos": row.final})
	var report := {"kind": "standalone-branch-reachability", "enters_win_rate": false,
		"version": version, "seeds": seeds, "uses_runtime_clocks": true, "tick_hz": TICK_RATE,
		"b_competition_off_only": true, "uses_real_e_signal": true, "native_installed": true,
		"pursuit_competition_off_only": version >= 5,
		"driver": "ActivePlayer direct, deterministic legal branch preference, steering eased at corners",
		"steering": steering,
		"runtime_fingerprint": fingerprint, "runtime_unchanged": unchanged,
		"cases_count": cases.size(), "cases_expected": expected_count, "passed_first_try": passed, "legally_finished": finished_legally,
		"failures": failures, "cases": cases}
	if not report_path.is_empty():
		var f := FileAccess.open(report_path, FileAccess.WRITE)
		if f == null:
			push_error("Cannot write branch audit report")
			quit(2)
			return
		f.store_string(JSON.stringify(report))
	print("BRANCH_DONE ", JSON.stringify({"version": version, "total": cases.size(),
		"passed_first_try": passed, "legally_finished": finished_legally, "unchanged": unchanged}))
	quit(0 if unchanged and passed == expected_count and cases.size() == expected_count else 1)


func _seeds(version: int) -> Array[int]:
	# Identical namespace and signed-safe extraction to the frozen harness.
	var frozen: Array[int] = []
	for i in range(1, 11):
		var hash_bytes := ("false-bottom/confirm-v%d/%d" % [version, i]).sha256_buffer()
		var n := int(hash_bytes[0]) << 24 | int(hash_bytes[1]) << 16 | int(hash_bytes[2]) << 8 | int(hash_bytes[3])
		frozen.append(n & 0x7fffffff)
	return frozen


func _fingerprint() -> String:
	var measured: Array = Trials.MEASURED_FILES.duplicate()
	for path: String in DirAccess.get_files_at("res://"):
		var related := path.begins_with("town_") or path.begins_with("district_") or path.begins_with("pursuit")
		if related and path.ends_with(".gd") and path not in measured:
			measured.append(path)
	measured.sort()
	var parts: Array[String] = [str(Engine.get_version_info().get("string", ""))]
	for path: String in measured:
		parts.append(path + ":" + FileAccess.get_sha256("res://" + path))
	return "\n".join(parts).sha256_text()


func _walk_branch(game: Node, seed: int, mission: String, branch: String, expected: Array, clearance: bool) -> Dictionary:
	game.begin("cold", mission)
	game.contest.done = true
	var pursuit_case := mission in PURSUIT_BRANCHES
	if pursuit_case:
		game.pursuit.done = true
	await physics_frame
	var preferred: String = expected[1 if mission == "record" or pursuit_case else 0]
	var driver: BranchWalker = ClearanceWalker.new(game, preferred) if clearance else BranchWalker.new(game, preferred)
	if mission == "record":
		driver.final_fork = expected[-1]
	var state: CharacterBody3D = game.player
	var feet: Vector3 = state.global_position
	var last := feet
	var start := feet
	var distance := 0.0
	var largest_step := 0.0
	var lowest_ground_gap := 0.0
	var off_cells := 0
	var falling_frames := 0
	var sprint_frames := 0
	var grounded_frames := 0
	var expired := 0
	var interrupted := 0
	var imprint_streak := 0
	var imprint_peak := 0
	var imprint_bad_los := 0
	var frame := 0
	var trace_cursor := 0
	var recent_uses: Array[Dictionary] = []
	var events: Array[Dictionary] = []
	var samples: Array[Dictionary] = []
	var terminals: Array[Dictionary] = []
	var stalls: Array[Dictionary] = []
	var initial_people := {}
	var moving_people := {}
	for npc: Dictionary in game.actors.pedestrians:
		initial_people[npc.body.name] = npc.body.global_position
	while frame < OUTER_LIMIT:
		feet = state.global_position
		distance += _gap(feet, last)
		largest_step = maxf(largest_step, feet.distance_to(last))
		last = feet
		var ground_gap: float = feet.y - game.district.layout.floor_y(feet.x, feet.z)
		lowest_ground_gap = minf(lowest_ground_gap, ground_gap)
		falling_frames += int(ground_gap < -0.35)
		off_cells += int(not game.district.layout.contains(feet))
		sprint_frames += int(state.sprinting)
		grounded_frames += int(state.is_on_floor())
		if mission == "trail":
			if game.mission.holding_at_station():
				var station: String = game.mission.hold_site()
				var legal := _probe_station(game, station, 2.45)
				imprint_bad_los += int(not legal)
				imprint_streak = imprint_streak + 1 if legal else 0
				imprint_peak = maxi(imprint_peak, imprint_streak)
			else:
				imprint_streak = 0
		if frame % 30 == 0:
			samples.append(_sample(game, driver, frame))
			for npc: Dictionary in game.actors.pedestrians:
				if _gap(npc.body.global_position, initial_people[npc.body.name]) > 0.25:
					moving_people[npc.body.name] = true
		while trace_cursor < game.trace.size():
			var raw: Dictionary = game.trace[trace_cursor]
			trace_cursor += 1
			if raw.kind == "mission":
				var event := _event(raw, frame)
				events.append(event)
				if event.event == "expired": expired += 1
				if event.event in ["interrupted", "imprint_interrupted"]: interrupted += 1
			elif raw.kind == "outcome":
				terminals.append(_event(raw, frame))
		if not game.playing or game.mission.finished:
			break
		var preuse: int = driver.uses.size()
		var prev_stall: int = driver.route_blocked
		driver.act(frame)
		if driver.uses.size() > preuse:
			recent_uses.append(_receipt(game, driver.uses[-1]))
		if driver.route_blocked > prev_stall:
			stalls.append(_sample(game, driver, frame))
		await physics_frame
		frame += 1
	driver.stop()
	var final := _sample(game, driver, frame)
	var completed: Array = game.mission.completed_points.duplicate()
	var tail_matches: bool = completed.size() >= expected.size() and completed.slice(-expected.size()) == expected
	var issues: Array[String] = []
	var expected_reason: String = REASONS[mission]
	if mission == "record" and expected[-1] != "exit":
		expected_reason = "original_countersigned"
	if game.mission.end_reason != expected_reason or game.mission.winner != "player" or terminals.size() != 1:
		issues.append("no-expected-runtime-terminal")
	if not tail_matches:
		issues.append("incorrect-credited-branch")
	if distance < 1.0 or driver.attempted < 15 or sprint_frames < 15:
		issues.append("no-physical-sprint")
	if largest_step > 0.42 or game.recoveries != 0 or falling_frames > 0 or off_cells > 0:
		issues.append("level-exit-respawn-fall-or-discontinuous-step")
	if not _witnessed_completion(completed, recent_uses):
		issues.append("credited-site-without-physical-e-los")
	if not game.contest.receipts.is_empty() or not game.contest.done:
		issues.append("opponent-not-isolated")
	if pursuit_case and not game.pursuit.done:
		issues.append("pursuit-not-isolated")
	if mission == "trail":
		var imprints := events.filter(func(e: Dictionary) -> bool: return e.event == "imprint_done")
		# Physics on the E tick already contributes the first valid frame.
		if imprint_peak + 1 < 192 or imprint_bad_los > 0 or imprints.size() != 1 or imprints[0].target != expected[1]:
			issues.append("missing-continuous-3.2s-stamp-at-selected-station")
	if moving_people.is_empty():
		issues.append("no-movement-in-resident-npcs")
	var legally_finished := issues.is_empty()
	if expired > 0 or interrupted > 0 or completed != expected:
		issues.append("not-first-ordered-attempt")
	return {"seed": seed, "mission": mission, "branch": branch, "expected": expected,
		"credited": completed, "terminal": game.mission.end_reason, "winner": game.mission.winner,
		"legally_finished": legally_finished, "pass_first_try": issues.is_empty(),
		"frames": frame, "seconds": snappedf(float(frame) / TICK_RATE, 0.001), "metres": snappedf(distance, 0.001),
		"start": ActivePlayer._vec(start), "final": final, "largest_tick_delta_m": snappedf(largest_step, 0.001),
		"off_cell_frames": off_cells, "max_ground_drop_m": snappedf(-lowest_ground_gap, 0.001),
		"falling_frames": falling_frames, "respawns": game.recoveries,
		"grounded_frames": grounded_frames, "sprint_frames": sprint_frames, "resident_movers": moving_people.size(),
		"replans": driver.route_replans, "stalls": stalls, "expired": expired, "interrupted": interrupted,
		"local_detours": driver.detours if driver is ClearanceWalker else [],
		"imprint_frames_los": imprint_peak, "imprint_frames_blocked": imprint_bad_los,
		"testimony_frames": driver.testimony, "choices": driver.chosen, "e_presses": recent_uses,
		"events": events, "terminal_events": terminals, "samples_0_5s": samples, "issues": issues}


func _receipt(game: Node, row: Dictionary) -> Dictionary:
	var id: String = row.point
	var at: Vector3 = game.player.global_position
	var anchor: Vector3 = game.district.layout.anchor(id)
	# Independently use the actual collider and the photographed use-point.
	var use: Vector3 = game._stations[id].use
	var ray := PhysicsRayQueryParameters3D.create(at + Vector3.UP * 1.13, use, 1)
	var hit: Dictionary = game.get_world_3d().direct_space_state.intersect_ray(ray)
	var result := row.duplicate()
	result["legal"] = id in game.mission.next_points()
	result["line_of_sight"] = hit.is_empty()
	var native_distance := at.distance_to(anchor)
	result["range_m"] = snappedf(native_distance, 0.0001)
	# Decimal presentation can round 2.04999 to 2.0500, which must not change
	# the measured range predicate. Keep the native value for the audit.
	result["range_native_m"] = native_distance
	result["relay_remaining_before_e"] = snappedf(game.mission.remaining, 0.001)
	return result


func _probe_station(game: Node, id: String, limit: float) -> bool:
	var at: Vector3 = game.player.global_position
	var anchor: Vector3 = game.district.layout.anchor(id)
	if at.distance_squared_to(anchor) >= limit * limit:
		return false
	var ray := PhysicsRayQueryParameters3D.create(at + Vector3.UP * 1.13, game._stations[id].use, 1)
	return game.get_world_3d().direct_space_state.intersect_ray(ray).is_empty()


func _witnessed_completion(credited: Array, observed: Array[Dictionary]) -> bool:
	var cursor := 0
	for id: String in credited:
		var evidence := false
		while cursor < observed.size():
			var row := observed[cursor]
			cursor += 1
			if row.point == id and row.legal and row.line_of_sight and row.range_native_m < 2.05:
				evidence = true
				break
		if not evidence:
			return false
	return true


func _event(raw: Dictionary, frame: int) -> Dictionary:
	var entry := {"frame": frame, "time": raw.time, "event": raw.get("event", raw.kind),
		"target": raw.get("target", ""), "reason": raw.get("reason", ""), "winner": raw.get("winner", "")}
	if raw.get("at", null) is Vector3:
		entry["feet"] = ActivePlayer._vec(raw.at)
	return entry


func _sample(game: Node, driver: BranchWalker, frame: int) -> Dictionary:
	var now: Vector3 = game.player.global_position
	var point: Vector3 = game.district.layout.anchor(driver.target)
	var collider := ""
	if game.player.get_slide_collision_count() > 0:
		var contact: Object = game.player.get_slide_collision(0).get_collider()
		if contact is Node:
			collider = str(contact.name)
	return {"frame": frame, "feet": ActivePlayer._vec(now), "point": driver.target,
		"grounded": game.player.is_on_floor(), "phase": game.mission.phase,
		"range_m": snappedf(now.distance_to(point), 0.001) if not driver.target.is_empty() else -1.0,
		"target_in_hud_range_and_los": game.closest() == driver.target and not driver.target.is_empty(),
		"collider": collider, "waypoint": driver.cursor, "remaining_waypoints": maxi(0, driver.way.size() - driver.cursor),
		"zone": game.district.layout.place_at(now), "relay_left": snappedf(game.mission.remaining, 0.001)}


func _gap(a: Vector3, b: Vector3) -> float:
	return Vector2(a.x - b.x, a.z - b.z).length()
