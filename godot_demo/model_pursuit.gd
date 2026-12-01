extends "res://pursuit.gd"
## Model owns the plan. The inherited code supplies only eyesight and contact evidence.
const PLACES := ["cabinet", "market", "yard", "exit", "entry"]
const PROGRESS_WINDOW := 2.0
const MIN_PROGRESS := 0.28
const TEMPERAMENT := {"cold": "patient, quietly boxes the courier in", "irony": "provocative; can only seize a numbered tag after seeing it",
	"proof": "methodical, follows evidence over hunches"}

var _steps: Array = []
var _used := {}
var _current := {}
var _plan_id := 0
var _arrive := Vector3.INF
var _until := 0.0
var _since_watch := -1.0
var _next_review := 0.0
var _notice := ""
var _start_at := Vector3.ZERO
var _motion_at := Vector3.ZERO
var _motion_sample := 0.0
var _road_distance := 0.0
var _recent: Array[Dictionary] = []
var requested := -1
var intent := ""


func reset(host: Node, who: String, scenario: String) -> void:
	_steps.clear()
	_used.clear()
	_current.clear()
	_recent.clear()
	_plan_id = 0
	requested = -1
	_notice = ""
	intent = ""
	_next_review = 0
	super.reset(host, who, scenario)
	public_line = ""
	_stop()


func _offer(event: String, _choices: Array, _preferred: String) -> void:
	# Discard the old script's choices, even when they were computed by the sensor.
	_notice = event


func snapshot(event: String, witness_clue: String) -> Dictionary:
	var own: Vector3 = _feet()
	var layout: RefCounted = game.district.layout
	var sites := {}
	for key: String in PLACES:
		var dest: Vector3 = layout.anchor(key)
		sites[key] = {"metres_air": roundi(own.distance_to(dest)),
			"area": layout.zone_at(dest)}
	return {"role": "B", "character": TEMPERAMENT[profile], "event": event,
		"pickup_alarm": "cabinet" if _armed else "", "carrier_visible": _visible,
		"last_seen_area": layout.zone_at(_last_seen) if _last_seen.is_finite() else "",
		"numbered_tag_seen": _numbered_seen, "witness_report": witness_clue,
		"own_area": layout.zone_at(own), "sites": sites, "recent_steps": _recent.duplicate(true),
		"active_intent": intent if not _current.is_empty() else ""}


func accept(id: int, plan: Dictionary) -> bool:
	var steps: Variant = plan.get("steps")
	if not steps is Array or steps.size() < 1 or steps.size() > 6:
		return false
	var accepted: Array = []
	for value: Variant in steps:
		if not value is Dictionary or value.get("when") not in ["always", "sight", "lost"]:
			_log("model_step_rejected", {"plan": id, "step": value, "reason": "invalid condition"})
			continue
		var op: String = str(value.get("op", ""))
		var at: String = str(value.get("at", ""))
		var valid := false
		if op == "pursue":
			valid = at == "carrier" and value.when == "sight"
		else:
			valid = op in ["go", "watch"] and (at in PLACES or at in ["here", "last"])
		if not valid:
			_log("model_step_rejected", {"plan": id, "step": value, "reason": "invalid action/target pair"})
			continue
		accepted.append(value.duplicate(true))
	if accepted.is_empty():
		return false
	_finish_step("replanned")
	_steps = accepted
	_used.clear()
	_plan_id = id
	intent = str(plan.get("goal", "")).left(72)
	return true


func display_steps() -> Array:
	return _steps


func tick(delta: float) -> void:
	if done or game.mission.finished:
		return
	_clock += delta
	if _armed and not _released:
		_released = _flat_distance(game.player.global_position, _pickup) >= PICKUP_CLEARANCE
	_sample_sight(delta)
	if (_current.get("when") == "sight" and not _visible
			or _current.get("when") == "lost" and _visible):
		_finish_step("condition_changed")
	if not _notice.is_empty():
		var event := _notice
		_notice = ""
		if event not in ["contact", "lost"] or not _has_guard("sight" if event == "contact" else "lost"):
			game.ask_b(event)
	var conditional := _find_step(false)
	if conditional >= 0 and (_current.is_empty() or _current.when == "always"):
		if not _current.is_empty():
			_finish_step("interrupted_by_plan_condition")
		_start_step(conditional)
	if _current.is_empty():
		var regular := _find_step(true)
		if regular >= 0:
			_start_step(regular)
	if not _current.is_empty():
		_execute(delta)
	elif requested < 0 and _clock >= _next_review:
		_next_review = _clock + 2.0
		game.ask_b("needs_plan")


func _has_guard(predicate: String) -> bool:
	for i in _steps.size():
		if i not in _used and _steps[i].when == predicate:
			return true
	return false


func _find_step(regular: bool) -> int:
	for i in _steps.size():
		if i in _used:
			continue
		var predicate: String = _steps[i].when
		if regular and predicate == "always":
			return i
		if not regular and (predicate == "sight" and _armed and _visible or
				predicate == "lost" and _armed and not _visible and _last_seen.is_finite()):
			return i
	return -1


func _start_step(index: int) -> void:
	_used[index] = true
	_current = _steps[index]
	var op: String = _current.op
	var at: String = _current.at
	_until = _clock + (12.0 if op == "pursue" else 20.0)
	_since_watch = -1
	_next_move = 0
	_start_at = _feet()
	_motion_at = _start_at
	_motion_sample = _clock
	_road_distance = 0.0
	_arrive = _feet() if at == "here" else (_last_seen if at == "last" else _site(at))
	var success := op == "pursue"
	if op != "pursue" and _arrive.is_finite():
		_arrive = game.district.layout.walkable_point(_arrive)
		success = game.actors.plan_ant("search", _arrive)
	if not success:
		_finish_step("route_unavailable")
		game.ask_b("route_unavailable")
		return
	_log("model_step", {"plan": _plan_id, "op": op, "target": at, "when": _current.when,
		"from_xyz": _xyz(_start_at), "goal_xyz": _xyz(_arrive)})


func _execute(delta: float) -> void:
	if _clock >= _until:
		_finish_step("step_limit")
		return
	match str(_current.op):
		"go":
			if game.actors.ant_arrived(_arrive, 0.70):
				_finish_step("arrived")
			else:
				_check_progress()
		"watch":
			if not game.actors.ant_arrived(_arrive, 0.75):
				_check_progress()
				return
			if _since_watch < 0:
				_since_watch = _clock
				_look_from = -game.actors.antagonist.global_basis.z
				if _find_step(true) < 0 and requested < 0:
					game.ask_b("search_update")
			var age := _clock - _since_watch
			var facing := _feet() + _look_from.rotated(Vector3.UP, age * TAU / 2.7) * 4
			game.actors.plan_ant_contact("observe", _feet(), facing)
			if age >= 2.5:
				_finish_step("watch_complete")
		"pursue":
			if not _visible:
				_finish_step("lost_sight")
				return
			if _clock >= _next_move:
				_next_move = _clock + 0.13
				var goal := _last_seen
				if not _may_intercept():
					var away := (_feet() - goal) * Vector3(1, 0, 1)
					goal = _feet() if away.length() < 2.6 else game.district.layout.walkable_point(goal + away.normalized() * 2.5)
				game.actors.plan_ant_contact(("hunt_" if _may_intercept() else "tail_") + profile, goal, _last_seen)
			_capture(delta)
			if not done and _may_intercept() and _flat_distance(_feet(), _last_seen) > CONTACT_RANGE:
				_check_progress()


func _check_progress() -> void:
	if _clock - _motion_sample < PROGRESS_WINDOW:
		return
	var feet := _feet()
	var moved := _flat_distance(_motion_at, feet)
	_motion_sample = _clock
	_motion_at = feet
	_road_distance += moved
	if moved < MIN_PROGRESS:
		_finish_step("blocked")
		game.ask_b("blocked")


func _finish_step(reason: String) -> void:
	if not _current.is_empty():
		var feet := _feet()
		var op: String = _current.op
		var at: String = _current.at
		var road := _road_distance + _flat_distance(_motion_at, feet)
		var fact := {"op": op, "target": at, "result": reason,
			"metres": snappedf(maxf(road, _flat_distance(_start_at, feet)), 0.01)}
		_recent.append(fact)
		if _recent.size() > 4:
			_recent.pop_front()
		_log("model_step_result", {"plan": _plan_id, "step": fact,
			"from_xyz": _xyz(_start_at), "end_xyz": _xyz(feet)})
	_stop()


func _stop() -> void:
	_current = {}
	_contact = 0
	_arrive = Vector3.INF
	var feet := _feet()
	game.actors.plan_ant_contact("observe", feet, feet - game.actors.antagonist.global_basis.z)
