extends SceneTree
## Isolated, noncompetitive fixtures. Real Game E signal, walls, and moving capsules.

const Game := preload("res://game.gd")
const SEED := 1703
const TICKS := 60
const MAX_CONTACT := 1.05
const MIN_HOLD := 0.25
const CABINET_RELEASE := 2.50

var game: Node3D
var errors: Array[String] = []
var cases := {}


func _initialize() -> void:
	call_deferred("_run")


func _run() -> void:
	Engine.physics_ticks_per_second = TICKS
	await _blank_close()
	await _numbered_out_of_view()
	var report := {"suite": "numbered_tag_isolation", "scope": "not competitive / prepared positions",
		"seed": SEED, "profile": "irony", "case": "capture", "cases": cases, "errors": errors}
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--tag-report="):
			var file := FileAccess.open(arg.trim_prefix("--tag-report="), FileAccess.WRITE)
			if file:
				file.store_string(JSON.stringify(report, "\t"))
			else:
				_expect(false, "unable to write numbered tag evidence")
	print("NUMBERED TAG REPORT ", JSON.stringify(report))
	quit(int(not errors.is_empty()))


func _fresh() -> void:
	if is_instance_valid(game):
		game.queue_free()
		await process_frame
	game = Game.new()
	game.seed_override = SEED
	game.benchmark = true
	root.add_child(game)
	game.begin("irony", "capture")
	_expect(not game.brains.enabled, "fixture must run without an online director")


func _blank_close() -> void:
	await _fresh()
	var cabinet := _site("cabinet")
	var lane := _approach("cabinet", 6.1)
	var side := Vector3(-lane.z, 0, lane.x)
	var b := _ground(cabinet + lane * 5.30 + side * 0.56)
	_stage(cabinet, b, cabinet)
	await _idle(20)
	var acquired := await _press_e("cabinet", "tagged")
	_expect(acquired and game.player.courier_tag == "blank" and _lens() == "ffbd55",
		"stock E at the cabinet did not produce the visible amber blank")
	# Get close to B by moving the carrier, not by dragging B or setting contact internals.
	for i in 290:
		if game.mission.finished or _range() <= 0.87:
			break
		await _step(_b() - _p())
	var consecutive := 0
	var largest_run := 0
	var min_gap := INF
	var max_gap := 0.0
	var release_distance := _flat(_p(), cabinet)
	for i in 90:
		await _step(Vector3.ZERO)
		if _range() <= MAX_CONTACT and _flat(_p(), cabinet) >= CABINET_RELEASE and _on_grade(game.player) \
				and _on_grade(game.actors.antagonist) and _visibly_hit(0.88) and _visibly_hit(1.42) and game.pursuit.seeing_player():
			consecutive += 1
			largest_run = maxi(largest_run, consecutive)
			min_gap = minf(min_gap, _range())
			max_gap = maxf(max_gap, _range())
		else:
			consecutive = 0
	_expect(largest_run >= 55, "blank test did not establish prolonged, grounded close LOS outside the pickup exemption")
	_expect(not game.mission.finished and game.pursuit.state == "tail" and _pursuit_event("contact_started").is_empty()
		and _pursuit_event("numbered_tag_seen").is_empty() and game.pursuit.receipt().capture.is_empty(),
		"irony tried to intercept a blank despite the unchanged amber tag")
	cases.blank = {"pickup": acquired, "tag": game.player.courier_tag, "lens_rgb": _lens(), "state": game.pursuit.state,
		"pickup_clearance_m": release_distance, "close_visible_s": float(largest_run) / TICKS,
		"range_min_m": min_gap if is_finite(min_gap) else -1.0, "range_max_m": max_gap,
		"player_xyz": _xyz(_p()), "b_xyz": _xyz(_b()), "outcome": game.mission.end_reason}


func _numbered_out_of_view() -> void:
	await _fresh()
	var cabinet := _site("cabinet")
	var panel := _site("panel")
	var lane := _approach("panel", 8.6)
	var side := Vector3(-lane.z, 0, lane.x)
	var watch := _ground(panel + lane * 1.70 - side * 1.33)
	# First obtain the real blank via E, then prepare the deliberately isolated wall observation.
	_stage(cabinet, watch, watch + lane)
	await _idle(18)
	_expect(await _press_e("cabinet", "tagged"), "wall fixture could not obtain a real blank")
	var hidden := _ground(panel + lane * 1.48)
	var screen_center := _ground(panel + lane * 1.35 - side * 0.48)
	var wall := _screen(screen_center, lane, 2.58)
	var reappear_at := _ground(panel + lane * 4.45)
	_stage(hidden, watch, hidden + lane * 0.95)
	await _idle(16)
	var last: Vector3 = game.pursuit.observed_feet()
	var initial_goal: Vector3 = game.pursuit.active_target_pos()
	var old_plans := _plans()
	_expect(_wall_hit(wall, 0.88) and _wall_hit(wall, 1.42) and not game.pursuit.seeing_player(),
		"the fixture did not place real wall collision between B and the amber tag")
	var checkpoint := await _press_e("panel", "checkpoint")
	var checkpoint_row := _mission_event("checkpoint")
	var checkpoint_t := float(checkpoint_row.get("time", -1.0))
	_expect(checkpoint and game.mission.phase == "escape" and game.mission.route == "panel"
		and game.player.courier_tag == "numbered" and _lens() == "5be7cc",
		"stock E at the real checkpoint failed to turn the carrier's tag green")
	var hidden_ticks := 0
	var stayed_unknown := true
	for i in 48:
		await _step(Vector3.ZERO)
		if _wall_hit(wall, 0.88) and _wall_hit(wall, 1.42):
			hidden_ticks += 1
		stayed_unknown = stayed_unknown and not game.pursuit.seeing_player() and not game.mission.finished \
			and _pursuit_event("numbered_tag_seen").is_empty() and _pursuit_event("contact_started").is_empty() \
			and game.pursuit.observed_feet().distance_to(last) < 0.005 and game.pursuit.target != "panel"
	var same_plan: bool = _plans() == old_plans and game.pursuit.active_target_pos() == initial_goal
	_expect(hidden_ticks == 48 and stayed_unknown and same_plan,
		"the checkpoint leaked a numbered tag or its address to B through the wall")
	cases.hidden = {"checkpoint": checkpoint, "checkpoint_t": checkpoint_t, "tag": game.player.courier_tag,
		"lens_rgb": _lens(), "wall_occluded_s": float(hidden_ticks) / TICKS, "no_discovery": stayed_unknown,
		"no_new_plan": same_plan, "last_observed_xyz": _xyz(last), "target_public": game.pursuit.target,
		"player_xyz": _xyz(_p()), "b_xyz": _xyz(_b())}
	var start_p := _p()
	var start_b := _b()
	var previous_p := start_p
	var previous_b := start_b
	var max_step := 0.0
	var distance_p := 0.0
	var distance_b := 0.0
	var observed_clear := false
	var saw_pursuit := false
	for i in 1450:
		if game.mission.finished:
			break
		await _step(reappear_at - _p() if _flat(_p(), reappear_at) > 0.27 else Vector3.ZERO)
		var p_step := _flat(previous_p, _p())
		var b_step := _flat(previous_b, _b())
		max_step = maxf(max_step, maxf(p_step, b_step))
		distance_p += p_step
		distance_b += b_step
		previous_p = _p()
		previous_b = _b()
		if not _pursuit_event("numbered_tag_seen").is_empty() and game.pursuit.seeing_player() \
				and _visibly_hit(0.88) and _visibly_hit(1.42):
			observed_clear = true
		saw_pursuit = saw_pursuit or game.pursuit.state == "pursuit"
	var seen := _pursuit_event("numbered_tag_seen")
	var contact := _pursuit_event("contact_started")
	var caught: Dictionary = game.pursuit.receipt().capture
	_expect(not seen.is_empty() and observed_clear and bool(seen.get("los", false)) and seen.get("phase") == "escape"
		and float(seen.get("t", -1.0)) > checkpoint_t + 0.75 and saw_pursuit,
		"B never personally saw the numbered tag after the capsule returned to LOS")
	_expect(game.mission.winner == "antagonist" and game.mission.end_reason == "player_caught" and not contact.is_empty()
		and not caught.is_empty() and bool(caught.get("los", false)) and bool(caught.get("on_grade", false))
		and float(caught.get("distance_m", INF)) <= MAX_CONTACT and float(caught.get("held_s", 0.0)) >= MIN_HOLD - 0.0001,
		"there was no legal physical capture after the observation")
	_expect(not caught.is_empty() and float(contact.get("t", -1.0)) >= float(seen.get("t", INF))
		and float(_pursuit_event("caught").get("t", -1.0)) - float(contact.get("t", INF)) >= MIN_HOLD - 1.01 / TICKS,
		"receipt order or physical contact duration was wrong")
	_expect(max_step < 0.096 and distance_p > 1.0 and distance_b > 0.55 and game.recoveries == 0,
		"reappearance or pursuit skipped physical movement")
	cases.returned = {"numbered_seen": seen, "contact": contact, "caught": caught, "outcome": game.mission.end_reason,
		"max_step_m": max_step, "player_walked_m": distance_p, "b_walked_m": distance_b, "actual_los": observed_clear,
		"state": game.pursuit.state, "current_p_xyz": _xyz(_p()), "current_b_xyz": _xyz(_b())}
	if seen.is_empty() or caught.is_empty():
		cases.returned["trace"] = game.trace.duplicate(true)


func _stage(player_at: Vector3, b_at: Vector3, facing: Vector3) -> void:
	# Only pre-observation apparatus placement. Never called within the measured
	# stationary, hidden, resurfacing, or post-observation chase intervals.
	game.player.spawn_at(player_at + Vector3.UP * 0.035)
	game.actors._place_world(game.actors.antagonist, b_at)
	game.actors._face_at_spawn(game.actors.antagonist, facing)
	game.actors.plan_ant_contact("observe", b_at, facing)


func _screen(at: Vector3, along: Vector3, length_m: float) -> StaticBody3D:
	var wall := StaticBody3D.new()
	wall.name = "FixtureWall"
	wall.collision_layer = 1
	wall.collision_mask = 0
	var collision := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = Vector3(0.12, 2.75, length_m)
	collision.shape = box
	wall.add_child(collision)
	game.add_child(wall)
	wall.global_position = at + Vector3.UP
	wall.rotation.y = atan2(along.x, along.z)
	return wall


func _press_e(site: String, event: String) -> bool:
	if game.closest() != site or not game.player.is_on_floor():
		return false
	game.player.interact_requested.emit() # same signal issued by KEY_E; no fake Mission action.
	await _idle(3)
	return _mission_event(event).get("target", "") == site


func _idle(ticks: int) -> void:
	for i in ticks:
		await _step(Vector3.ZERO)


func _step(direction: Vector3) -> void:
	game.player.test_direction = (direction * Vector3(1, 0, 1)).normalized()
	await physics_frame


func _approach(site: String, length_m: float) -> Vector3:
	var at := _site(site)
	var head: Vector3 = -game.district.layout.anchor_facing(site)
	for angle: float in [0.0, 0.25, -0.25, 0.52, -0.52, 0.75, -0.75, 1.05, -1.05, 1.5, -1.5]:
		var line := head.rotated(Vector3.UP, angle)
		if game.actors._walk_clear(at, _ground(at + line * length_m), 0.37):
			return line
	_expect(false, "no real open lane into " + site)
	return head


func _plans() -> int:
	return game.trace.filter(func(row: Dictionary) -> bool: return row.kind == "pursuit" and row.event == "plan").size()


func _pursuit_event(name: String) -> Dictionary:
	return _event("pursuit", name)


func _mission_event(name: String) -> Dictionary:
	return _event("mission", name)


func _event(kind: String, name: String) -> Dictionary:
	for row: Dictionary in game.trace:
		if row.kind == kind and row.event == name:
			return row
	return {}


func _lens() -> String:
	var lens: MeshInstance3D = game.player.get_node("CourierTag")
	return lens.material_override.emission.to_html(false) if lens.is_visible_in_tree() else "hidden"


func _on_grade(body: CharacterBody3D) -> bool:
	var at := body.global_position
	return body.is_on_floor() and game.district.layout.contains(at) and absf(at.y - game.district.layout.floor_y(at.x, at.z)) <= 0.24


func _visibly_hit(height: float) -> bool:
	return _ray(height, 7).get("collider") == game.player


func _wall_hit(wall: StaticBody3D, height: float) -> bool:
	return _ray(height, 1).get("collider") == wall


func _ray(height: float, mask: int) -> Dictionary:
	var query := PhysicsRayQueryParameters3D.create(_b() + Vector3.UP * 1.44, _p() + Vector3.UP * height, mask)
	query.exclude = [game.actors.antagonist.get_rid()]
	query.hit_from_inside = true
	return game.get_world_3d().direct_space_state.intersect_ray(query)


func _site(id: String) -> Vector3:
	return game.district.layout.anchor(id)


func _ground(at: Vector3) -> Vector3:
	at.y = game.district.layout.floor_y(at.x, at.z)
	return at


func _p() -> Vector3:
	return game.player.global_position


func _b() -> Vector3:
	return game.actors.antagonist.global_position


func _range() -> float:
	return _b().distance_to(_p())


func _flat(a: Vector3, b: Vector3) -> float:
	return Vector2(a.x - b.x, a.z - b.z).length()


func _xyz(p: Vector3) -> Array:
	return [p.x, p.y, p.z] if p.is_finite() else []


func _expect(ok: bool, detail: String) -> void:
	if not ok:
		errors.append(detail)
		push_error(detail)
