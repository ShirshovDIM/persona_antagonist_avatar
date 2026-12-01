extends SceneTree
## Native pursuit sensor/actuator verification using the actual city, stations and capsules.

const Pursuit := preload("res://pursuit.gd")
const District := preload("res://district.gd")
const Actors := preload("res://actors.gd")
const Player := preload("res://player.gd")
const Mission := preload("res://mission.gd")
const Stations := preload("res://stations.gd")
const DT := 1.0 / 60.0
const SEED := 1703

class Host extends Node3D:
	var district: Node3D
	var actors: Node3D
	var player: CharacterBody3D
	var mission := Mission.new()
	var trace: Array[Dictionary] = []
	var requests: Array[Dictionary] = []
	var resolved := 0

	func resolve_round() -> void:
		resolved += 1

	func request_pursuit_plan(choices: Array, preferred: String, epoch: int, event: String) -> void:
		requests.append({"choices": choices, "preferred": preferred, "epoch": epoch, "event": event})

var host: Host
var pursuit: RefCounted
var failures: Array[String] = []
var report: Dictionary = {}
var motion: float
var peak: float
var max_step: float


func _initialize() -> void:
	call_deferred("_run")


func _run() -> void:
	Engine.physics_ticks_per_second = 60
	await _capture()
	await _blocked()
	await _lost()
	await _trail(false)
	await _trail(true)
	print("PURSUIT REPORT ", JSON.stringify({"seed": SEED, "cases": report, "errors": failures}))
	quit(int(not failures.is_empty()))


func _level(case_id: String, profile: String) -> void:
	if is_instance_valid(host):
		host.queue_free()
		await process_frame
	host = Host.new()
	root.add_child(host)
	host.district = District.new()
	host.district.configure(SEED)
	host.district.logic_only = true
	host.add_child(host.district)
	var stations := Node3D.new()
	host.add_child(stations)
	for key: String in Mission.POINT_IDS:
		Stations.build(stations, host.district.layout, key, _site(key), Mission.PLACE[key])
	host.player = Player.new()
	host.player.scripted_walk = true
	host.add_child(host.player)
	host.player.spawn_at(_site("entry") + Vector3.UP * 0.025)
	host.player.engage()
	host.actors = Actors.new()
	host.add_child(host.actors)
	host.actors.build(host.district)
	host.mission.reset(profile, case_id)
	pursuit = Pursuit.new()
	motion = 0.0
	peak = 0.0
	max_step = 0.0
	await physics_frame
	await physics_frame


func _capture() -> void:
	await _level("capture", "proof")
	var lane := _open_approach("cabinet", 6.8)
	var pickup := _site("cabinet")
	var direction: Vector3 = lane.heading
	var destination := _ground(pickup + direction * 4.8)
	# Let B approach from the back, half a step to one side, never teleport after kickoff.
	var side := Vector3(-direction.z, 0.0, direction.x)
	_spawn(pickup, _ground(pickup + direction * 0.8 + side * float(lane.side) * 0.88))
	pursuit.reset(host, "proof", "capture")
	_expect(host.requests.size() == 1 and host.requests[0].event == "initiative"
		and host.requests[0].preferred == "watch_yard", "proof did not initiate proactive patrol")
	_expect(not pursuit.apply_choice("file_dispatch", "fake", "initiative"), "filing accepted without any evidence")
	await _idle(22)
	_expect(_use("cabinet") == "tagged", "capture attempted pickup outside the real station")
	await _idle(26)
	_expect(not host.mission.finished, "player caught while standing on the pickup exemption")
	await _walk(destination, 240, 0.30)
	for i in 1200:
		if host.mission.finished:
			break
		await _step(Vector3.ZERO)
	var caught: Dictionary = pursuit.receipt().capture
	_expect(host.mission.winner == "antagonist" and host.mission.end_reason == "player_caught"
		and host.resolved == 1, "no actual physical capture")
	if not caught.is_empty():
		var actual: Vector3 = host.player.global_position
		_expect(caught.los and caught.on_grade and caught.distance_m <= 1.05 and caught.held_s >= 0.2499,
			"capture receipt did not have continuous range, LOS, floor and hold")
		_expect(_gap(actual, pickup) >= 2.5 and absf(_xyz(caught.player_xyz).distance_to(_xyz(caught.b_xyz)) - caught.distance_m) < 0.001,
			"captured before departure or by an incorrect feet distance")
	_expect(peak <= Player.RUN + 0.04 and max_step < 0.095, "capture exceeded player's top speed or teleported")
	report.capture = {"caught": caught, "steps_m": motion, "max_step_m": max_step, "peak_mps": peak,
		"events": _events(), "requests": host.requests}
	if caught.is_empty():
		report.capture.debug = {"player": str(host.player.global_position), "b": str(host.actors.antagonist.global_position),
			"destination": str(destination), "target": pursuit.target, "state": pursuit.state, "trace": host.trace}


func _blocked() -> void:
	await _level("capture", "cold")
	var at := _site("market")
	var forward := Vector3.FORWARD
	# Small test-only shop partition. The actor's collider, not a stubbed sensor, blocks both rays.
	var wall := _partition(at, Vector3(3.8, 2.55, 0.12))
	var player_at := _ground(at + forward * 0.46)
	var b_at := _ground(at - forward * 0.43)
	_spawn(player_at, b_at)
	pursuit.reset(host, "cold", "capture")
	host.mission.interact("cabinet")
	pursuit.public_alarm("cabinet")
	# Hold the body in an explicitly instrumented test position, but let real gravity and rays run.
	for i in 98:
		await physics_frame
		pursuit.tick(DT)
		host.actors.plan_ant_contact("observe", host.actors.antagonist.global_position, host.player.global_position)
		host.actors.tick(DT, Vector3.ZERO, false)
	var feet: Vector3 = host.actors.antagonist.global_position
	var ray := PhysicsRayQueryParameters3D.create(feet + Vector3.UP * 1.44, host.player.global_position + Vector3.UP * 0.88, 1)
	var hit: Dictionary = host.get_world_3d().direct_space_state.intersect_ray(ray)
	var distance_m := feet.distance_to(host.player.global_position)
	_expect(hit.get("collider") == wall and distance_m <= 1.05 and host.player.is_on_floor()
		and host.actors.antagonist.is_on_floor(), "blocked fixture was not two grounded, contact-range bodies through a real wall")
	_expect(not pursuit.seeing_player() and not host.mission.finished and _first("contact_started").is_empty(),
		"wall or an idle clock produced a phantom catch")
	report.blocked = {"distance_m": distance_m, "blocked_ray": hit.get("collider") == wall, "result": host.mission.end_reason}


func _lost() -> void:
	await _level("trail", "cold")
	var lane := _open_approach("panel", 8.8)
	var panel := _site("panel")
	var walk: Vector3 = lane.heading
	var right := Vector3(-walk.z, 0, walk.x)
	var wall := _partition(_ground(panel + walk * 2.05 - right * 0.49), Vector3(0.12, 2.55, 3.2))
	wall.rotation.y = atan2(walk.x, walk.z)
	var begin := _ground(panel + walk * 4.15)
	var hide := _ground(panel + walk * 0.45)
	var watch := _ground(panel + walk * 5.75 - right * 1.22)
	_spawn(begin, watch)
	pursuit.reset(host, "cold", "trail")
	# Establish an already watching actor in the fixture, using its regular stop-and-turn actuator.
	# After that setup there is no override of either the sensing or the opponent's movement.
	host.actors.plan_ant_contact("observe", watch, begin)
	await _idle(25)
	_expect(pursuit.seeing_player(), "test street corner did not have sight initially")
	host.mission.interact("cabinet")
	pursuit.public_alarm("cabinet")
	var stopped_at := Vector3.INF
	var stopped_time := 0.0
	var lost_m := 0.0
	var expected := Vector3.INF
	var exact_goal := false
	for i in 145:
		if _gap(hide, host.player.global_position) < 0.35:
			break
		await _step(hide - host.player.global_position)
		var loss := _first("lost")
		if loss.is_empty():
			continue
		if not stopped_at.is_finite():
			stopped_at = host.player.global_position
			stopped_time = i * DT
			expected = _xyz(loss.last_seen_xyz)
			var last_walkable: Vector3 = host.district.layout.walkable_point(expected)
			exact_goal = pursuit.active_target_pos().distance_to(last_walkable) < 0.10
		if pursuit.seeing_player():
			break
		lost_m = maxf(lost_m, _gap(stopped_at, host.player.global_position))
		_expect(pursuit.observed_feet().distance_to(expected) < 0.01, "tracking followed the unseen capsule through the partition")
	host.player.test_direction = Vector3.ZERO
	var loss := _first("lost")
	_expect(not loss.is_empty() and loss.reason == "occluded" and lost_m > 0.55 and exact_goal,
		"no actual movement under loss of sight or search failed to target the last observed feet")
	_expect(not host.mission.finished and pursuit.receipt().stamp.is_empty(), "an unobserved street location created evidence")
	report.lost = {"loss": loss, "sighting": _first("sighted"), "seconds_to_occlusion": stopped_time,
		"unobserved_player_travel_m": lost_m, "search_pins_last_seen": exact_goal,
		"events": _events(), "start_xyz": str(begin), "watch_xyz": str(watch),
		"end_xyz": str(host.player.global_position)}


func _trail(cancel: bool) -> void:
	await _level("trail", "irony")
	var lane := _open_approach("panel", 9.1)
	var at := _site("panel")
	var heading: Vector3 = lane.heading
	var player_at := _ground(at + heading * 5.8)
	var b_at := _ground(at + heading * 8.85)
	# Start on the street after handoff to isolate the motion, reading and desk mechanics.
	_spawn(player_at, b_at)
	pursuit.reset(host, "irony", "trail")
	host.mission.interact("cabinet")
	pursuit.public_alarm("cabinet")
	await _walk(at, 295, 0.85)
	var imprint := _use("panel")
	_expect(imprint == "imprint", "trail fixture could not physically operate the panel")
	_expect(not _first("tail_confirmed").is_empty(), "two separated actual tail observations never formed")
	var duration := 0.0
	var saw := false
	if cancel:
		for i in 66:
			await _step(Vector3.ZERO)
			duration += DT
			if not _first("imprint_seen").is_empty():
				saw = true
				break
		await _walk(_ground(at + heading * 4.6), 190, 0.65)
		_expect(host.mission.phase == "carrying", "walking away did not cancel the original imprint")
		pursuit.observed_player_use("imprint_done", "panel") # stale callback against an aborted attempt
		await _idle(250)
		_expect(saw and pursuit.receipt().stamp.is_empty() and not host.mission.finished,
			"aborted personal observation became a valid filing")
		report.interrupted = {"saw_before_abort": saw, "seen_after_s": duration, "phase": host.mission.phase,
			"stored_stamp": pursuit.receipt().stamp, "events": _events()}
		return
	for i in 2400:
		if host.mission.finished:
			break
		await _step(Vector3.ZERO)
	var filed: Dictionary = pursuit.receipt().trail
	var proof := _first("imprint_seen")
	_expect(host.mission.winner == "antagonist" and host.mission.end_reason == "trail_filed"
		and host.resolved == 1 and not proof.is_empty() and not filed.is_empty(), "B did not personally read and physically file a valid stamp")
	_expect(_first("caught").is_empty(), "trailing was settled by contact rather than the stamp")
	if not filed.is_empty():
		var a: Dictionary = filed.imprint.seen_positions[0]
		var b: Dictionary = filed.imprint.seen_positions[1]
		_expect(filed.held_s >= 1.90 and filed.site in ["cabinet", "exit"] and filed.stamp == "panel"
			and _gap(_xyz(filed.b_xyz), _site(filed.site)) <= 1.2, "filing was not held at the actual second physical address")
		_expect(b.t - a.t >= 0.55 and _gap(_xyz(a.feet_xyz), _xyz(b.feet_xyz)) >= 1.25 and filed.imprint.los,
			"trailing substituted a teleport or same-position refresh for two observations")
	_expect(peak <= Player.RUN + 0.04 and max_step < 0.095, "trail exceeded player top speed or teleported")
	report.trail = {"filed": filed, "walked_m": motion, "max_step_m": max_step, "peak_mps": peak,
		"events": _events(), "requests": host.requests}
	if filed.is_empty():
		report.trail.debug = {"player": str(host.player.global_position), "b": str(host.actors.antagonist.global_position),
			"target": pursuit.target, "state": pursuit.state, "phase": host.mission.phase, "trace": host.trace}


func _use(site: String) -> String:
	if not _reachable(site):
		return ""
	var msg: Dictionary = host.mission.interact(site)
	var event: String = msg.get("event", "")
	if not event.is_empty():
		pursuit.observed_player_use(event, site)
	return event


func _reachable(site: String) -> bool:
	var at := _site(site)
	return host.player.global_position.distance_to(at) <= 2.06 and host.player.is_on_floor() \
		and host.actors._clear(host.player.global_position, at, 1.0)


func _walk(to: Vector3, frames: int, radius: float) -> void:
	for i in frames:
		var feet: Vector3 = host.player.global_position
		if host.mission.finished or _gap(to, feet) <= radius:
			break
		await _step((to - feet) * Vector3(1, 0, 1))
	host.player.test_direction = Vector3.ZERO


func _idle(frames: int) -> void:
	for i in frames:
		await _step(Vector3.ZERO)


func _step(direction: Vector3) -> void:
	host.player.test_direction = direction.normalized()
	await physics_frame
	if host.mission.holding_at_station():
		var site := host.mission.hold_site()
		var result := host.mission.tick(DT, _reachable(site))
		if not result.is_empty():
			pursuit.observed_player_use(result, site)
	pursuit.tick(DT)
	var before: Vector3 = host.actors.antagonist.global_position
	host.actors.tick(DT, pursuit.observed_feet(), pursuit.seeing_player())
	var step := _gap(before, host.actors.antagonist.global_position)
	motion += step
	max_step = maxf(max_step, step)
	var velocity: Vector3 = host.actors.antagonist.get_real_velocity()
	peak = maxf(peak, Vector2(velocity.x, velocity.z).length())


func _open_approach(site: String, length_m: float) -> Dictionary:
	var at := _site(site)
	var facing: Vector3 = host.district.layout.anchor_facing(site)
	for angle: float in [0.0, 0.25, -0.25, 0.52, -0.52, 0.75, -0.75, 1.05, -1.05, 1.5, -1.5]:
		var heading := (-facing).rotated(Vector3.UP, angle)
		var end := _ground(at + heading * length_m)
		if not host.actors._walk_clear(at, end, 0.37):
			continue
		var fitting := true
		for i in range(1, ceili(length_m) + 1):
			if not host.district.layout.contains(at.lerp(end, float(i) / ceili(length_m))):
				fitting = false
				break
		if fitting:
			var right := Vector3(-heading.z, 0.0, heading.x)
			var first := _ground(at + heading * 0.8 + right * 0.88)
			return {"heading": heading, "side": 1 if host.actors._walk_clear(at, first, 0.32) else -1}
	_expect(false, "fixture found no visible native approach to %s" % site)
	return {"heading": -facing, "side": 1}


func _spawn(player_at: Vector3, b_at: Vector3) -> void:
	host.player.spawn_at(player_at + Vector3.UP * 0.032)
	host.actors._place_world(host.actors.antagonist, b_at)
	host.actors._face_at_spawn(host.actors.antagonist, player_at)


func _partition(at: Vector3, size: Vector3) -> StaticBody3D:
	var wall := StaticBody3D.new()
	wall.collision_layer = 1
	wall.collision_mask = 0
	var shape := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = size
	shape.shape = box
	wall.add_child(shape)
	host.add_child(wall)
	wall.global_position = at + Vector3.UP * size.y * 0.38
	return wall


func _ground(at: Vector3) -> Vector3:
	at.y = host.district.layout.floor_y(at.x, at.z)
	return at


func _site(key: String) -> Vector3:
	return host.district.layout.anchor(key)


func _gap(a: Vector3, b: Vector3) -> float:
	return Vector2(a.x - b.x, a.z - b.z).length()


func _xyz(x: Array) -> Vector3:
	return Vector3(x[0], x[1], x[2])


func _first(event: String) -> Dictionary:
	for row: Dictionary in host.trace:
		if row.event == event:
			return row
	return {}


func _events() -> Array[String]:
	var events: Array[String] = []
	for row: Dictionary in host.trace:
		events.append(row.event)
	return events


func _expect(value: bool, note: String) -> void:
	if not value:
		failures.append(note)
		push_error(note)
