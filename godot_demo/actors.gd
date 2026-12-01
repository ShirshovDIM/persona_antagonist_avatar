extends Node3D
## CharacterBody executor; tactical targets and local civilian policy live separately.

const Civic := preload("res://crowd_scenarios.gd")
const HOME := Vector3(4.3, 0.0, 4.5)
const PANEL_POST := Vector3(10.0, 0.0, -4.3)
const CABINET_POST := Vector3(-6.5, 0.0, 8.0)
const CLEAR_POST := Vector3(7.5, 0.0, -9.0)
const ANT_SPEED := {
	"watch": 1.35, "observe": 1.35, "patrol": 1.45, "shadow": 2.0, "follow": 2.0,
	"challenge": 4.5, "pressure": 4.5, "intercept": 4.5, "pursuit": 4.5, "inspect": 2.5,
	"search": 2.5, "yield": 2.0, "retreat": 2.0, "cover": 2.3,
	"hunt_cold": 4.66, "hunt_irony": 4.75, "hunt_proof": 4.53,
	"tail_cold": 3.17, "tail_irony": 3.39, "tail_proof": 3.05,
	"collect": 4.25, "present": 4.35, "verify": 4.15, "appeal": 3.85, "file": 4.65, "dispatch": 4.75,
}
const NEAR := 9.3

signal civic_signal(payload: Dictionary)

var antagonist: CharacterBody3D
var pedestrians: Array[Dictionary] = []
var strategy := "watch"
var crowd_action := "flow"
var crowd_affected := 0
var gait_frames: Dictionary
var played_clips: Dictionary
var _district: Node3D
var _civic := Civic.new()
var _nav := {}
var _last_seen := Vector3.ZERO
var _seen_age := 99.0
var _explicit_plan := false
var _pursuit_facing := false
var _shift_home := Vector3.ZERO
var _ant_goal := Vector3.ZERO
var _ant_face := Vector3.ZERO


func build(district: Node3D) -> void:
	_district = district
	antagonist = _person("antagonist", 0)
	_civic.configure(self, district)
	for i in Civic.PEOPLE.size():
		pedestrians.append(_civic.make_person(_person("citizen", i), i))
	reset()


func _person(role: String, variant: int) -> CharacterBody3D:
	var body := CharacterBody3D.new()
	body.name = ("Antagonist" if role == "antagonist" else "Pedestrian%d" % (variant + 1))
	body.collision_layer = 4
	body.collision_mask = 1
	body.floor_snap_length = 0.38
	body.floor_constant_speed = true
	var shape := CapsuleShape3D.new()
	shape.radius = 0.26
	shape.height = 1.66
	var hitbox := CollisionShape3D.new()
	hitbox.shape = shape
	hitbox.position.y = 0.83
	body.add_child(hitbox)
	var visual: Node3D = _district.call("make_actor", role, variant)
	body.add_child(visual)
	body.set_meta("visual", visual)
	add_child(body)
	return body


func reset(profile: String = "") -> void:
	strategy = "watch"
	crowd_action = "flow"
	crowd_affected = 0
	gait_frames = {"walk": 0, "jog": 0, "run": 0}
	played_clips = {}
	_nav.clear()
	_last_seen = Vector3.ZERO
	_seen_age = 99.0
	_explicit_plan = false
	_pursuit_facing = false
	antagonist.set_collision_mask_value(2, false)
	_shift_home = _shift_post(profile)
	_ant_goal = _shift_home
	_ant_face = _anchor("entry", Vector3(0, 0, 18))
	_place_world(antagonist, _ant_goal)
	_face_at_spawn(antagonist, _ant_face)
	_civic.reset()


func _shift_post(profile: String) -> Vector3:
	if profile == "proof":
		return _anchor("workshop", CABINET_POST)
	if profile == "cold":
		var layout: RefCounted = _district.layout
		if layout.has_method("anchor_facing") and layout.has_method("walkable_point"):
			var dispatcher := _anchor("exit", Vector3(0, 0, -25))
			var facing: Vector3 = layout.anchor_facing("exit")
			var side := Vector3(-facing.z, 0, facing.x)
			var stand: Vector3 = layout.walkable_point(dispatcher - facing * 2.2 + side * 0.75)
			var gap := _horizontal(stand, dispatcher)
			if gap >= 1.0 and gap <= 4.5:
				return stand
		return _anchor("yard", CLEAR_POST)
	return _anchor("ant_start", HOME)


func _place_world(body: CharacterBody3D, point: Vector3) -> void:
	body.global_position = point + Vector3.UP * 0.03
	body.velocity = Vector3.ZERO
	body.reset_physics_interpolation()
	_district.call("set_actor_speed", body.get_meta("visual"), 0.0)


func _face_at_spawn(body: CharacterBody3D, face: Vector3) -> void:
	face.y = body.global_position.y
	if body.global_position.distance_squared_to(face) > 0.01:
		body.look_at(face, Vector3.UP)


func _anchor(id: String, old: Vector3) -> Vector3:
	var layout: RefCounted = _district.layout
	if layout.has_method("anchor"):
		var point: Variant = layout.call("anchor", id)
		if point is Vector3 and point.is_finite():
			return point
	return layout.call("world", old)


func glance(player_at: Vector3) -> bool:
	var flat := player_at - antagonist.global_position
	flat.y = 0.0
	if flat.length() > 18.5 or flat.length() < 0.001:
		return false
	if flat.length() > 1.2 and -antagonist.global_basis.z.dot(flat.normalized()) < 0.31:
		return false
	return _clear(antagonist.global_position, player_at, 1.44)


func near(player_at: Vector3) -> int:
	return _civic.witnesses(player_at).size()


func recent_sight() -> bool:
	return _seen_age < 3.5


func _clear(from: Vector3, to: Vector3, height: float) -> bool:
	var ray := PhysicsRayQueryParameters3D.create(from + Vector3.UP * height, to + Vector3.UP * height, 1)
	return get_world_3d().direct_space_state.intersect_ray(ray).is_empty()


func set_strategy(action: String) -> void:
	# Legacy compatibility: modal rules do not stomp an externally planned route.
	if not _explicit_plan and ANT_SPEED.has(action):
		strategy = action


func plan_ant(action: String, at: Vector3) -> bool:
	if not ANT_SPEED.has(action) or not at.is_finite() or not _district.layout.contains(at):
		return false
	if _explicit_plan and action == strategy and _ant_goal.distance_to(at) < 0.08:
		return true
	var path := _route(antagonist.global_position, at)
	if path.is_empty() and not ant_arrived(at, 0.43):
		return false
	strategy = action
	_explicit_plan = true
	_ant_goal = at
	_ant_face = at
	_set_path(antagonist, at, path)
	return true


func ant_arrived(at: Vector3, radius: float = 1.3) -> bool:
	var here := antagonist.global_position
	return at.is_finite() and absf(at.y - here.y) <= 0.64 and _horizontal(here, at) <= radius \
		and _clear(here, at, 0.76)


func enable_ant_contact(enabled: bool) -> void:
	# This executor's idle turns are explicit (following, reading, or scanning a corner).
	_pursuit_facing = true
	antagonist.set_collision_mask_value(2, enabled)


func plan_ant_contact(action: String, at: Vector3, facing: Vector3) -> bool:
	if not ANT_SPEED.has(action) or not at.is_finite() or not facing.is_finite() \
			or not _district.layout.contains(at):
		return false
	var here := antagonist.global_position
	var success := false
	if _horizontal(here, at) < 0.22 or _walk_clear(here, at, 0.27):
		# Use the actual clear stretch of street rather than a new cell-centre zigzag.
		var street: Array[Vector3] = [at]
		strategy = action
		_explicit_plan = true
		_ant_goal = at
		_set_path(antagonist, at, street)
		success = true
	else:
		success = plan_ant(action, at)
	if success:
		_ant_face = facing
	return success


func at_panel() -> bool:
	return strategy in ["challenge", "pressure"] and ant_arrived(_anchor("panel", PANEL_POST), 2.10)


func crowd_event(scenario: String, event: String, origin: Vector3, requested: String = "") -> int:
	crowd_affected = _civic.observe(scenario, event, origin, requested)
	if crowd_affected > 0:
		crowd_action = _civic.summary
	elif event == "entered" or requested == "flow":
		crowd_action = "flow"
	return crowd_affected


func crowd_fact(origin: Vector3) -> bool:
	return _civic.fact_near(origin)


func crowd_status() -> Dictionary:
	return _civic.status()


func react(action: String, origin: Vector3) -> void:
	# The old offline tools still ask for a concrete physical action.
	crowd_affected = _civic.observe("record", "legacy", origin, action)
	crowd_action = action


func tick(delta: float, player_at: Vector3, seen: bool) -> void:
	_seen_age += delta
	if seen:
		_last_seen = player_at
		_seen_age = 0.0
	if _explicit_plan:
		var face := _last_seen if not _pursuit_facing and _seen_age < 3.5 and ant_arrived(_ant_goal, 0.62) else _ant_face
		_travel(antagonist, _ant_goal, ANT_SPEED[strategy], delta, face)
	else:
		_legacy_ant(delta)
	_civic.tick(delta)


func _legacy_ant(delta: float) -> void:
	var post := _shift_home
	var face := _anchor("entry", Vector3(0, 0, 14))
	match strategy:
		"shadow", "follow":
			if _seen_age < 3.5:
				var away := (antagonist.global_position - _last_seen) * Vector3(1, 0, 1)
				post = _last_seen + (away.normalized() if away.length() > 0.2 else Vector3.RIGHT) * 3.1
				if not _district.layout.contains(post):
					post = _last_seen
				face = _last_seen
		"challenge", "pressure":
			if _district.layout.has_method("anchor"):
				post = _anchor("panel", PANEL_POST)
				face = _anchor("ant_start", HOME)
			else:
				post = _district.layout.world(PANEL_POST)
				face = _district.layout.world(Vector3(6, 0, -5))
		"inspect", "search":
			post = _anchor("cabinet", CABINET_POST)
			face = _anchor("cabinet", Vector3(-8, 0, 9))
		"yield", "retreat":
			post = _anchor("yard", CLEAR_POST)
			face = _anchor("ant_start", HOME)
	var speed: float = ANT_SPEED.get(strategy, 1.35)
	var remaining := _horizontal(antagonist.global_position, post)
	if strategy in ["challenge", "pressure"] and remaining < 7.0:
		speed = 2.8 if remaining > 2.5 else 1.8
	if strategy in ["inspect", "search"] and remaining < 5.0:
		speed = 1.65
	_travel(antagonist, post, speed, delta, face)


func _route(from: Vector3, to: Vector3) -> Array[Vector3]:
	var path: Array[Vector3] = []
	if _district.layout.has_method("route_between"):
		for point: Vector3 in _district.layout.route_between(from, to):
			if point.is_finite():
				path.append(point)
	elif _district.layout.contains(to):
		# Compatibility for the old rectangular source-only grade.
		var here: Vector3 = _district.layout.plan(from)
		var goal: Vector3 = _district.layout.plan(to)
		var steps := maxi(1, ceili(_horizontal(here, goal) / 1.9))
		for step in range(1, steps + 1):
			var lead: Vector3 = _district.layout.world(here.lerp(goal, float(step) / steps))
			path.append(lead)
	return path


func _set_path(body: CharacterBody3D, goal: Vector3, path: Array[Vector3]) -> void:
	_nav[body.get_instance_id()] = {"goal": goal, "path": path, "i": 0, "stall": 0.0, "retry": 0.75}


func _travel(body: CharacterBody3D, destination: Vector3, speed: float, delta: float,
		face: Vector3, separate: bool = false) -> void:
	if speed <= 0 or _horizontal(body.global_position, destination) <= 0.27:
		_move(body, body.global_position, 0.0, delta, face)
		return
	var id := body.get_instance_id()
	var nav: Dictionary = _nav.get(id, {})
	if not nav.is_empty():
		nav.retry = maxf(0.0, float(nav.retry) - delta)
	if nav.is_empty() or _horizontal(nav.goal, destination) > 0.55 \
			or (nav.retry <= 0 and (nav.path.is_empty() or nav.stall > 0.64)):
		_set_path(body, destination, _route(body.global_position, destination))
		nav = _nav[id]
	var path: Array[Vector3] = nav.path
	var i: int = nav.i
	# Do not skip a corner unless the whole available-width straight step is open.
	while i < path.size() - 1:
		if _horizontal(body.global_position, path[i]) <= 0.36 \
				or (_horizontal(body.global_position, path[i + 1]) < 1.45
					and _walk_clear(body.global_position, path[i + 1], 0.27)):
			i += 1
		else:
			break
	nav.i = i
	if i >= path.size():
		_move(body, body.global_position, 0.0, delta, face)
		return
	var goal: Vector3 = path[i]
	if separate and _horizontal(body.global_position, goal) > 0.37:
		var offset := _avoid_neighbors(body, goal)
		if offset.length_squared() > 0.002 and _walk_clear(body.global_position, goal + offset, 0.25):
			goal += offset
	_move(body, goal, speed, delta, face)
	var actual := body.get_real_velocity() * Vector3(1, 0, 1)
	if actual.length() < 0.12 and _horizontal(body.global_position, destination) > 0.52:
		nav.stall = float(nav.stall) + delta
	else:
		nav.stall = 0.0


func _walk_clear(from: Vector3, to: Vector3, half_width: float) -> bool:
	var direction := (to - from) * Vector3(1, 0, 1)
	var side := Vector3(-direction.z, 0, direction.x).normalized() * half_width
	for offset: Vector3 in [Vector3.ZERO, side, -side]:
		if not _district.layout.contains(to + offset) or not _clear(from + offset, to + offset, 0.77):
			return false
	return true


func _avoid_neighbors(body: CharacterBody3D, goal: Vector3) -> Vector3:
	var heading := ((goal - body.global_position) * Vector3(1, 0, 1)).normalized()
	var right := Vector3(-heading.z, 0, heading.x)
	var result := Vector3.ZERO
	for other in pedestrians:
		if other.body == body:
			continue
		var near_by: Vector3 = (other.body.global_position - body.global_position) * Vector3(1, 0, 1)
		var front := heading.dot(near_by)
		var lateral := right.dot(near_by)
		if front > 0.04 and front < 1.30 and absf(lateral) < 0.64:
			var side := -signf(lateral)
			result += right * (side if not is_zero_approx(side) else 1.0) * (1.30 - front) * 0.36
	return result.limit_length(0.38)


func _horizontal(a: Vector3, b: Vector3) -> float:
	return Vector2(a.x - b.x, a.z - b.z).length()


func _move(body: CharacterBody3D, target: Vector3, speed: float, delta: float, idle_facing: Vector3) -> void:
	var diff := (target - body.global_position) * Vector3(1, 0, 1)
	var gap := diff.length()
	var desired := diff.normalized() * minf(speed, maxf(1.04, gap * 3.8)) if gap > 0.22 else Vector3.ZERO
	var direction := (diff if desired != Vector3.ZERO else idle_facing - body.global_position) * Vector3(1, 0, 1)
	if direction.length_squared() > 0.03:
		body.rotation.y = lerp_angle(body.rotation.y, atan2(-direction.x, -direction.z), minf(1.0, delta * 6.4))
	body.velocity.x = move_toward(body.velocity.x, desired.x, delta * 10.0)
	body.velocity.z = move_toward(body.velocity.z, desired.z, delta * 10.0)
	if not body.is_on_floor():
		body.velocity.y -= 16.0 * delta
	else:
		body.velocity.y = 0.0
	body.move_and_slide()
	var actual := Vector2(body.get_real_velocity().x, body.get_real_velocity().z).length()
	var visual: Node3D = body.get_meta("visual")
	_district.call("set_actor_speed", visual, actual)
	if body == antagonist:
		if actual > 0.15:
			var gait := "run" if actual >= 3.7 else ("jog" if actual >= 2.2 else "walk")
			gait_frames[gait] += 1
		var clip: String = visual.get_meta("active_gait", "")
		if not clip.is_empty():
			played_clips[clip] = int(played_clips.get(clip, 0)) + 1
