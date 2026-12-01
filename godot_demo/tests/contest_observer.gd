extends RefCounted
## Independent, read-only reconstruction of movement and terminal receipts.

const AUDIENCE_ACTIONS := ["square_word", "doorstep_word"]
const OBSERVED_KINDS := ["ant_plan", "ant_review", "ant_operation", "ant_work", "outcome", "mission", "object", "objection", "counterplay", "pursuit"]
const STUCK_SECONDS := 6.0
const PursuitObserver := preload("res://tests/pursuit_observer.gd")
var game: Node
var evidence: Array[Dictionary] = []
var _cursor := 0
var _station := {"target": "", "stage": "", "action": "", "near_frames": 0, "last_frame": -1,
	"witness": {}, "witness_frame": -1, "phases": {}}
var _motion := {}
var _pursuit: PursuitObserver


func _init(world: Node) -> void:
	game = world
	if game.mission.id in ["capture", "trail"]:
		_pursuit = PursuitObserver.new(game)
	for role in ["player", "antagonist"]:
		_motion[role] = {"at": Vector3.INF, "since": -1, "tail": 0, "peak": 0}


func sample(frame: int) -> void:
	var station := _station
	if station.last_frame != frame:
		_check_motion(frame)
		if _pursuit != null: _pursuit.sample(frame)
	if station.last_frame != frame and not String(station.target).is_empty():
		var goal: Vector3 = game.district.layout.anchor(station.target)
		var feet: Vector3 = game.actors.antagonist.global_position
		if feet.distance_to(goal) <= 1.41:
			station.near_frames = int(station.near_frames) + 1
			if station.action in AUDIENCE_ACTIONS:
				var witness := _physical_witness(goal)
				if not witness.is_empty():
					station.witness = witness
					station.witness_frame = frame
		else:
			station.near_frames = 0
			station.witness = {}
			station.witness_frame = -1
	station.last_frame = frame
	while _cursor < game.trace.size():
		var raw: Dictionary = game.trace[_cursor]
		_cursor += 1
		if raw.get("kind", "") not in OBSERVED_KINDS:
			continue
		var event: Dictionary = _json_value(raw)
		event["physics_frame"] = frame
		event["observer_player"] = _vec(game.player.global_position)
		event["observer_b"] = _vec(game.actors.antagonist.global_position)
		if raw.get("kind") == "mission" and raw.get("case") == "record" and raw.get("at") is Vector3:
			var point: String = raw.get("target", "")
			if point in ["cabinet", "panel", "bypass", "exit"] and game._stations.has(point):
				var feet: Vector3 = raw.at
				event["observer_e_distance"] = feet.distance_to(game.district.layout.anchor(point))
				var use: Vector3 = game._stations[point].use
				var reach := PhysicsRayQueryParameters3D.create(feet + Vector3.UP * 1.13, use, 1)
				event["observer_e_clear"] = game.get_world_3d().direct_space_state.intersect_ray(reach).is_empty()
		if raw.get("kind") == "ant_plan":
			var different: bool = raw.get("target", "") != station.target or \
				str(raw.get("stage", "")) != station.stage or raw.get("action", "") != station.action
			station.target = raw.get("target", "")
			station.stage = str(raw.get("stage", ""))
			station.action = raw.get("action", "")
			if different:
				station.near_frames = 0
				station.witness = {}
				station.witness_frame = -1
				station.phases = {}
		if raw.get("kind") == "objection":
			# An accepted challenge invalidates both activity markers, even if a new route is rejected.
			station.phases = {}
		if raw.get("kind") == "ant_operation" and raw.get("target") == station.target \
				and str(raw.get("stage")) == station.stage and raw.get("action") == station.action:
			var part := int(raw.get("part", -1))
			if part in [0, 1]:
				var anchor: Vector3 = game.district.layout.anchor(station.target)
				var feet: Vector3 = game.actors.antagonist.global_position
				if part == 0: station.phases = {}
				event["observer_phase_distance"] = feet.distance_to(anchor)
				station.phases[part] = event.duplicate()
		if raw.get("kind") == "ant_work":
			var target: String = raw.get("target", "")
			var at: Variant = raw.get("at")
			if at is Vector3 and not target.is_empty():
				var anchor: Vector3 = game.district.layout.anchor(target)
				event["observer_distance"] = (at as Vector3).distance_to(anchor)
				event["observer_foot_delta"] = (at as Vector3).distance_to(game.actors.antagonist.global_position)
				event["observer_hold_seconds"] = float(station.near_frames) / 60.0
				event["observer_operation_phases"] = [station.phases.get(0, {}).duplicate(), station.phases.get(1, {}).duplicate()]
				if raw.get("action", "") in AUDIENCE_ACTIONS:
					event["observer_audience"] = station.witness.duplicate()
					event["observer_audience_age"] = float(frame - int(station.witness_frame)) / 60.0
		if _pursuit != null: _pursuit.record(raw, event)
		evidence.append(event)


func _physical_witness(goal: Vector3) -> Dictionary:
	# Independent witness reconstruction from NPC feet and the static physics world.
	var space: PhysicsDirectSpaceState3D = game.get_world_3d().direct_space_state
	var head := Vector3.UP * 1.35
	for person: Dictionary in game.actors.pedestrians:
		var at: Vector3 = person.body.global_position
		var distance := at.distance_to(goal)
		if distance > 9.3:
			continue
		var ray := PhysicsRayQueryParameters3D.create(at + head, goal + head, 1)
		if space.intersect_ray(ray).is_empty():
			return {"actor": String(person.body.name), "feet": _vec(at), "distance": distance}
	return {}


func _check_motion(frame: int) -> void:
	var human_at: Vector3 = game.player.global_position
	var direction: Vector3 = game.player.test_direction
	_advance_motion("player", frame, human_at,
		direction.length_squared() >= 0.01 and not game.mission.holding_at_station())
	var b_at: Vector3 = game.actors.antagonist.global_position
	var target: String = game.contest.target
	var dest := Vector3.INF
	if _pursuit != null:
		dest = game.pursuit.active_target_pos()
	elif not target.is_empty():
		dest = game.district.layout.anchor(target)
	var needs_route := dest.is_finite()
	if needs_route:
		if b_at.distance_to(dest) <= 1.41:
			var lift := Vector3.UP * 0.76
			var ray := PhysicsRayQueryParameters3D.create(b_at + lift, dest + lift, 1)
			needs_route = not game.get_world_3d().direct_space_state.intersect_ray(ray).is_empty()
	_advance_motion("antagonist", frame, b_at, needs_route)


func _advance_motion(role: String, frame: int, at: Vector3, needs_route: bool) -> void:
	var state: Dictionary = _motion[role]
	var previous: Vector3 = state.at
	var advance := Vector2(previous.x - at.x, previous.z - at.z).length_squared()
	if int(state.since) < 0 or not needs_route or advance >= 0.32 * 0.32:
		state.at = at
		state.since = frame
	state.tail = frame - int(state.since)
	state.peak = maxi(int(state.peak), int(state.tail))


func motion_completion() -> Dictionary:
	var result := {}
	for role: String in _motion:
		var state: Dictionary = _motion[role]
		result[role] = {"terminal_stationary_seconds": float(state.tail) / 60.0,
			"peak_stationary_seconds": float(state.peak) / 60.0,
			"unrecovered_stuck": float(state.tail) / 60.0 >= STUCK_SECONDS}
	return result


func judge(player: RefCounted, winner: String,
		reason: String, distance: float, frame: int) -> Array[String]:
	var errors: Array[String] = []
	if winner not in ["", "antagonist", "player"]:
		errors.append("unexpected-winner")
	if frame > 60 and (distance < 1.0 or player.attempted < 15):
		errors.append("player-did-not-actively-move")
	if game.recoveries > 0:
		errors.append("geometry-required-respawn")
	var terminal: Array[Dictionary] = []
	var plans: Array[Dictionary] = []
	var work: Array[Dictionary] = []
	for event in evidence:
		match event.get("kind"):
			"ant_plan":
				plans.append(event)
			"ant_work":
				work.append(event)
				var preceding := false
				for plan in plans:
					if str(plan.get("target", "")) == str(event.get("target", "")) \
							and str(plan.get("stage", "")) == str(event.get("stage", "")) and plan.get("action") == event.get("action"):
						preceding = true
				if not preceding:
					errors.append("work-without-earlier-public-plan")
				var actual := float(event.get("observer_distance", INF))
				# Station interaction uses actual body position, not target label.
				if actual > 1.41 or absf(actual - float(event.get("distance", -99.0))) > 0.15 \
						or float(event.get("observer_foot_delta", INF)) > 0.32 or float(event.get("dwell", 0.0)) <= 0.0 \
						or float(event.get("observer_hold_seconds", 0.0)) + 0.09 < float(event.get("dwell", INF)):
					errors.append("work-unverified-physical-station")
				if event.get("action", "") in AUDIENCE_ACTIONS and (not event.get("audience", false) \
						or event.get("observer_audience", {}).is_empty() or float(event.get("observer_audience_age", INF)) > 0.42):
					errors.append("work-without-observed-listener")
				if not _ordered_operation(event):
					errors.append("work-missing-two-visible-phases")
				if game.mission.profile == "cold":
					var original: Dictionary = work[0]
					if original.get("stage", -1) != 0 or original.get("numbered_stub", "") != original.get("target", "") \
							or event.get("numbered_stub", "") != original.get("numbered_stub", ""):
						errors.append("cold-work-missing-verified-stub")
				if game.mission.profile == "proof":
					var measured: Dictionary = work[0]
					if measured.get("stage", -1) != 0 or measured.get("source_mark", "") != measured.get("target", "") \
							or event.get("source_mark", "") != measured.get("source_mark", "") \
							or (event.get("stage", -1) == 1 and event.get("target") == measured.get("target")):
						errors.append("proof-work-missing-independent-measurement")
			"outcome":
				terminal.append(event)
	if terminal.size() > 1 or (not winner.is_empty() and terminal.size() != 1):
		errors.append("ambiguous-or-missing-terminal")
	if not terminal.is_empty():
		if str(terminal[-1].get("winner", "")) != winner or str(terminal[-1].get("reason", "")) != reason:
			errors.append("terminal-disagrees-with-game")
	if _pursuit != null:
		errors.append_array(_pursuit.judge(winner, reason, game.mission.completed_points))
	if winner == "antagonist" and _pursuit == null:
		var goal := str(terminal[-1].get("goal", "")) if not terminal.is_empty() else ""
		if work.size() != 2 or plans.is_empty() or goal.is_empty() \
				or work[0].get("stage", -1) != 0 or work[1].get("stage", -1) != 1 \
				or work[0].get("target") == work[1].get("target") \
				or (str(work[-1].get("target", "")) != goal and str(work[-1].get("goal", "")) != goal):
			errors.append("antagonist-did-not-complete-announced-goal")
	elif winner == "player":
		var goal := str(terminal[-1].get("goal", "")) if not terminal.is_empty() else ""
		var completed: Array[String] = game.mission.completed_points
		var physical: Array = player.uses.map(func(row: Dictionary) -> String: return row.point)
		var consistent := completed.size() >= 2 and not physical.is_empty()
		var cursor := 0
		for point in completed:
			var next := physical.find(point, cursor)
			if next < 0:
				consistent = false
				break
			cursor = next + 1
		if consistent and goal in ["panel", "bypass", "exit", "cabinet"] and completed[-1] != goal:
			consistent = false
		if not consistent:
			errors.append("player-complete-without-physical-interaction")
		if reason == "original_countersigned" and not _independent_player_submission(completed):
			errors.append("player-counterseal-missing-independent-physical-route")
	return errors


func _independent_player_submission(points: Array[String]) -> bool:
	if points != ["cabinet", "panel", "bypass"] and points != ["cabinet", "bypass", "panel"]:
		return false
	var filed: Array[String] = []
	var last_frame := -1
	for event in evidence:
		if event.get("kind") != "mission" or event.get("case") != "record":
			continue
		if float(event.get("observer_e_distance", INF)) >= 2.06 or not event.get("observer_e_clear", false) \
				or int(event.physics_frame) <= last_frame:
			return false
		filed.append(str(event.target))
		last_frame = int(event.physics_frame)
	return filed == points


func _ordered_operation(receipt: Dictionary) -> bool:
	var phases: Array = receipt.get("observer_operation_phases", [])
	if phases.size() != 2 or phases[0].is_empty() or phases[1].is_empty():
		return false
	var a: Dictionary = phases[0]
	var b: Dictionary = phases[1]
	for event in phases:
		if event.target != receipt.target or event.action != receipt.action or event.stage != receipt.stage \
				or float(event.observer_phase_distance) > 1.41 or str(event.activity).is_empty():
			return false
	return a.part == 0 and b.part == 1 and a.activity != b.activity and a.time < b.time and b.time <= receipt.time


func _json_value(value: Variant) -> Variant:
	if value is Vector3:
		return _vec(value)
	if value is Dictionary:
		var clean := {}
		for key in value:
			clean[key] = _json_value(value[key])
		return clean
	if value is Array:
		var clean: Array = []
		for part in value:
			clean.append(_json_value(part))
		return clean
	return value


static func _vec(position: Vector3) -> Array[float]:
	return [snappedf(position.x, 0.001), snappedf(position.y, 0.001), snappedf(position.z, 0.001)]
