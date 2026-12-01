extends RefCounted
## Local observations, intentions and handoffs. Actors owns capsule translation.

# id, disposition, pace, first pause, patience; routes are in the city graph.
const PEOPLE := [
	["west_doorway", "neighbor", 1.24, 0.0, 1.65], ["south_frontage", "wary", 1.09, 0.0, 2.30],
	["court_visitor", "curious", 1.51, 0.0, 1.57], ["market_wait", "keeper", 0.99, 2.10, 2.60],
	["alley_shift", "helper", 1.35, 0.0, 1.45], ["alley_delivery", "busy", 1.47, 0.0, 1.25],
	["crossing_errand", "busy", 1.62, 0.0, 1.23], ["upper_landing", "neighbor", 1.16, 1.25, 2.15],
]
# Visible action -> inherited motion channel for a closed LLM preference and HUD.
const CHANNEL := {"watch": "pause", "listen": "pause", "remember": "cluster", "queue": "part",
	"yield": "part", "handoff": "cluster", "ack": "pause", "leave": "disperse",
	"pause": "pause", "part": "part", "cluster": "cluster", "disperse": "disperse", "report": "pause"}
const MAP := {
	"record": {"clue": ["watch", "listen"], "panel": ["queue", "watch"],
		"bypass": ["yield", "watch"], "near_crowd": ["watch"], "sprinting": ["yield", "leave"],
		"ant_present": ["watch", "yield"], "signal": ["listen", "watch"]},
	"witness": {"clue": ["remember", "listen"], "signal": ["remember", "listen"],
		"panel": ["listen", "queue"], "bypass": ["yield"], "near_crowd": ["watch"],
		"sprinting": ["yield", "leave"], "ant_present": ["watch", "leave"]},
	"relay": {"clue": ["listen", "watch"], "signal": ["handoff", "queue", "listen"],
		"panel": ["handoff", "queue"], "bypass": ["handoff", "yield"],
		"near_crowd": ["watch"], "sprinting": ["yield", "leave"], "ant_present": ["watch", "yield"]},
	"capture": {"tagged":["watch","listen"], "checkpoint":["queue","watch"],
		"near_crowd":["watch"], "sprinting":["yield","leave"]},
	"trail": {"tagged":["listen","watch"], "imprint":["listen","watch"],
		"near_crowd":["watch"], "sprinting":["yield","leave"]},
}
const PRIORITY := {"tagged":3, "checkpoint":3, "imprint":4, "entered": 0, "near_crowd": 1, "sprinting": 2, "ant_present": 2, "clue": 3,
	"bypass": 3, "panel": 3, "signal": 4, "local_handoff": 5, "legacy": 6}
const LINES := {"remember": "Свидетель: могу подтвердить", "listen": "Слышал", "watch": "Что там?",
	"queue": "Проходите", "yield": "Пропускаю", "handoff": "У меня отметка", "ack": "Принято",
	"report": "Пс-с… Слышал сигнал."}
const LEGACY_START := [
	Vector3(-4.72, 0, 16.7), Vector3(5.21, 0, 16.0), Vector3(5.10, 0, 4.7),
	Vector3(9.21, 0, -7.4), Vector3(-9.29, 0, -6.7), Vector3(-8.99, 0, -16.6),
	Vector3(4.48, 0, 9.1), Vector3(-6.0, 0, -22.5),
]
const LEGACY_LOOP := [
	[Vector3(-5.0, 0, 10.8), Vector3(-6.6, 0, 13.5), Vector3(-5.3, 0, 19.7)],
	[Vector3(6.4, 0, 10.8), Vector3(5.0, 0, 8.1), Vector3(6.1, 0, 18.0)],
	[Vector3(6.1, 0, -7.7), Vector3(9.3, 0, -8.6), Vector3(4.8, 0, -3.1)],
	[Vector3(7.6, 0, -7.8), Vector3(6.0, 0, -3.2), Vector3(8.8, 0, -1.5)],
	[Vector3(-9.1, 0, -10.1), Vector3(-9.2, 0, -18.6), Vector3(-8.8, 0, -7.1)],
	[Vector3(-9.3, 0, -8.7), Vector3(-8.9, 0, -4.6), Vector3(-9.3, 0, -18.7)],
	[Vector3(3.1, 0, -5.8), Vector3(-4.4, 0, -9.0), Vector3(-2.4, 0, 7.0)],
	[Vector3(-4.8, 0, -18.9), Vector3(6.3, 0, -22.0), Vector3(-3.2, 0, -23.4)],
]

var summary := "flow"
var _host: Node3D
var _district: Node3D
var _clock := 0.0
var _counts := {}
var _facts: Array[Dictionary] = []
var _history: Array[Dictionary] = []


func configure(host: Node3D, district: Node3D) -> void:
	_host = host
	_district = district


func make_person(body: CharacterBody3D, i: int) -> Dictionary:
	var spec: Array = PEOPLE[i]
	var sign := Label3D.new()
	sign.name = "LocalReaction"
	sign.position.y = 2.02
	sign.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	sign.font_size = 24
	sign.pixel_size = 0.008
	sign.outline_size = 7
	sign.modulate = Color("#f3d4a4")
	sign.outline_modulate = Color("#202923")
	sign.visibility_range_end = 11.5
	sign.hide()
	body.add_child(sign)
	return {"body": body, "sign": sign, "i": i, "routine": spec[0], "kind": spec[1], "pace": spec[2],
		"patience": spec[4], "alley": i in [4, 5], "points": [], "target": 0}


func reset() -> void:
	summary = "flow"
	_clock = 0.0
	_counts = {"noticed": 0, "choose": 0, "act": 0, "hold": 0, "offered": 0,
		"accepted": 0, "rejected": 0, "remembered": 0, "recover": 0}
	_facts.clear()
	_history.clear()
	for info: Dictionary in _host.pedestrians:
		var i: int = info.i
		var start := _spawn(i)
		var stops := _stops(i)
		info.merge({"phase": "routine", "react": "flow", "intent": "", "event": "", "scene": "",
			"focus": start, "goal": start, "stay": start, "wait": PEOPLE[i][3],
			"timer": 0.0, "release": 0.0, "priority": 0, "points": stops, "target": 0,
			"partner": -1, "talked": false, "urgent": false, "last_seen": -20.0,
			"routine_metres": 0.0, "alley_metres": 0.0, "dwell_frames": 0, "arrivals": 0,
			"alley_min_z": INF, "alley_max_z": -INF, "gait_samples": {}}, true)
		info.sign.hide()
		_host._place_world(info.body, start)
		_host._face_at_spawn(info.body, _facade(start) if info.wait > 0.0 else stops[0])


func witnesses(origin: Vector3) -> Array[Dictionary]:
	var result: Array[Dictionary] = []
	for info: Dictionary in _host.pedestrians:
		var from: Vector3 = info.body.global_position
		if from.distance_squared_to(origin) <= 9.3 * 9.3 and _host._clear(from, origin, 1.35):
			result.append(info)
	return result


func observe(scene: String, event: String, origin: Vector3, requested: String) -> int:
	if not origin.is_finite() or not MAP.has(scene) or not PRIORITY.has(event):
		return 0
	var allowed: Array = [requested] if event == "legacy" and CHANNEL.has(requested) else MAP[scene].get(event, [])
	if allowed.is_empty():
		return 0
	var present := witnesses(origin)
	present.sort_custom(func(a, b) -> bool:
		return _preference(a, origin) < _preference(b, origin))
	var lead := true
	var affected := 0
	for info in present:
		if not _can_notice(info, event, origin):
			continue
		if info.scene == scene and info.event == event and _clock - float(info.last_seen) < 2.2:
			if info.phase in ["noticed", "choose", "act"] and not requested.is_empty() \
					and info.intent not in ["remember", "handoff"]:
				var revised := _pick(allowed, info, requested, false)
				if not revised.is_empty() and revised != info.intent and CHANNEL[revised] == requested:
					info.intent = revised
					info.react = CHANNEL[revised]
					# Reconsider a live local cue, without moving anybody retroactively.
					if info.phase != "noticed":
						_phase(info, "choose", 0.10)
					if affected == 0:
						summary = info.react
					affected += 1
			continue
		if info.phase != "routine" and int(PRIORITY[event]) <= int(info.priority):
			continue
		var action := _pick(allowed, info, requested, lead)
		if action.is_empty():
			continue
		_notice(info, scene, event, origin, action, int(PRIORITY[event]))
		if affected == 0:
			summary = CHANNEL[action]
		affected += 1
		lead = false
	return affected


func _preference(info: Dictionary, origin: Vector3) -> float:
	var bias := -1.4 if info.kind in ["neighbor", "keeper", "helper"] else 0.0
	return info.body.global_position.distance_to(origin) + bias + float(info.i) * 0.001


func _can_notice(info: Dictionary, event: String, origin: Vector3) -> bool:
	if event == "legacy":
		return true
	var body: CharacterBody3D = info.body
	var rel := (origin - body.global_position) * Vector3(1, 0, 1)
	var reach := 8.4 if event in ["signal", "sprinting", "panel", "bypass"] else 7.0
	if rel.length() > reach:
		return false
	# A nearby sound can turn the head, but never reaches across an opaque wall.
	return rel.length() < 1.8 or event in ["signal", "sprinting", "panel", "bypass"] \
		or (-body.global_basis.z).dot(rel.normalized()) >= -0.12


func _pick(allowed: Array, info: Dictionary, requested: String, lead: bool) -> String:
	var options: Array = allowed.duplicate()
	# Only one initiating witness per cue. Others listen or make room.
	if lead and options[0] in ["remember", "handoff"]:
		return options[0]
	options.erase("remember")
	options.erase("handoff")
	if options.is_empty():
		return ""
	var matching := options.filter(func(a) -> bool: return CHANNEL[a] == requested or a == requested)
	if not matching.is_empty():
		return matching[int(info.i) % matching.size()]
	if info.kind == "busy" and options == ["watch"]:
		return ""
	var order := {"wary": ["leave", "yield", "watch"], "helper": ["queue", "yield", "listen"],
		"keeper": ["queue", "listen", "watch"], "curious": ["listen", "watch"],
		"neighbor": ["listen", "watch"], "busy": ["yield", "queue", "leave"]}
	for action: String in order[info.kind]:
		if options.has(action):
			return action
	return options[int(info.i) % options.size()]


func _notice(info: Dictionary, scene: String, event: String, origin: Vector3, action: String, priority: int) -> void:
	info.merge({"scene": scene, "event": event, "intent": action, "priority": priority, "focus": origin,
		"release": float(int(info.i) % 4) * 0.13 + (0.18 if event != "legacy" else 0.0),
		"react": CHANNEL[action], "urgent": info.body.global_position.distance_to(origin) < 4.45,
		"partner": -1, "talked": false, "last_seen": _clock}, true)
	info.sign.hide()
	_phase(info, "noticed", float(info.release))


func tick(delta: float) -> void:
	_clock += delta
	for index in range(_facts.size() - 1, -1, -1):
		if float(_facts[index].until) < _clock:
			_facts.remove_at(index)
	for info: Dictionary in _host.pedestrians:
		var body: CharacterBody3D = info.body
		info.timer = float(info.timer) - delta
		match info.phase:
			"routine":
				_routine(info, delta)
			"noticed":
				info.release = maxf(0.0, float(info.timer))
				if info.timer > 0.0:
					_routine(info, delta)
				else:
					_idle(info, delta)
					_phase(info, "choose", 0.04)
			"choose":
				_idle(info, delta)
				if info.timer <= 0.0:
					_choose(info)
			"act":
				var face: Vector3 = info.goal if info.react in ["part", "disperse"] else info.focus
				_host._travel(body, info.goal, _action_speed(info), delta, face, true)
				_sample(info, info.react)
				if _host._horizontal(body.global_position, info.goal) <= 0.48:
					_hold(info)
				elif info.timer <= 0.0:
					_recover(info)
			"hold":
				_idle(info, delta)
				_sample(info, info.react)
				if info.intent in ["remember", "handoff"] and not info.talked and info.timer < float(info.patience):
					info.talked = true
					_offer(info)
				elif info.timer <= 0.0:
					_recover(info)
			"offered":
				_idle(info, delta)
				_relay_step(info)
			"recover":
				_idle(info, delta)
				if info.timer <= 0.0:
					info.react = "flow"
					info.priority = 0
					_phase(info, "routine", 0.0)


func _choose(info: Dictionary) -> void:
	var pos: Vector3 = info.body.global_position
	if not _host._clear(pos, info.focus, 1.35):
		_recover(info)
		return
	var away: Vector3 = ((pos - info.focus) * Vector3(1, 0, 1)).normalized()
	var side := Vector3(-away.z, 0, away.x)
	if side.length_squared() < 0.01:
		side = Vector3.RIGHT
	side *= (1.0 if int(info.i) % 2 == 0 else -1.0)
	var candidates: Array[Vector3] = []
	match info.intent:
		"part", "yield", "queue":
			candidates = [pos + away * 1.4 + side * 1.35, pos + away * 1.65, pos + side * 1.52]
		"cluster", "remember", "handoff":
			candidates = [info.focus + away * 2.45 + side * 0.58, pos.lerp(info.focus, 0.31) + side * 0.42]
		"disperse", "leave":
			candidates = [pos + away * 6.7 + side * 1.25, pos + away * 4.4, pos + side * 3.4]
	info.goal = _safe_goal(info, candidates)
	var seconds := clampf(pos.distance_to(info.goal) / maxf(0.5, _action_speed(info)) + 1.7, 2.0, 5.8)
	_phase(info, "act", seconds)


func _safe_goal(info: Dictionary, options: Array[Vector3]) -> Vector3:
	var pos: Vector3 = info.body.global_position
	var layout: RefCounted = _district.layout
	for desired in options:
		var goal: Vector3 = layout.walkable_point(desired) if layout.has_method("walkable_point") else desired
		if not goal.is_finite() or not layout.contains(goal):
			continue
		goal.y = layout.floor_y(goal.x, goal.z)
		if _host._horizontal(pos, goal) < 0.49 or _host._horizontal(goal, info.focus) < 1.65:
			continue
		if not _host._clear(pos, goal, 0.79):
			continue
		for route_goal: Vector3 in _host._route(pos, goal):
			if _host._horizontal(route_goal, goal) < 0.55:
				return goal
	return pos


func _action_speed(info: Dictionary) -> float:
	match info.react:
		"part": return 2.55
		"cluster": return minf(1.75, float(info.pace) + 0.20)
		"disperse": return (4.4 if info.urgent else 2.90)
	return 0.0


func _hold(info: Dictionary) -> void:
	_phase(info, "hold", float(info.patience) + (2.7 if info.intent == "remember" else 0.6))
	if LINES.has(info.intent) and info.event not in ["legacy", "near_crowd"]:
		info.sign.text = LINES[info.intent]
		info.sign.show()
	if info.intent == "remember":
		var feet: Vector3 = info.body.global_position
		if feet.distance_to(info.focus) <= 6.3 and _host._clear(feet, info.focus, 1.35):
			_facts.append({"point": feet, "until": _clock + 15.0, "person": info.i})
			_note(info, "remembered")


func _offer(info: Dictionary) -> void:
	var origin: Vector3 = info.body.global_position
	var other := {}
	for person in witnesses(origin):
		var receptive: bool = person.phase == "routine" or (person.phase == "hold"
			and person.scene == info.scene and person.intent in ["listen", "watch"])
		if person.i == info.i or not receptive or person.kind == "busy":
			continue
		if person.body.global_position.distance_to(origin) <= 2.95:
			other = person
			break
	if other.is_empty():
		return
	info.partner = other.i
	info.sign.text = "Передаю отметку"
	info.sign.show()
	_phase(info, "offered", 1.35)
	_notice(other, info.scene, "local_handoff", origin, "ack", 5)


func _relay_step(info: Dictionary) -> void:
	var other: Dictionary = _host.pedestrians[int(info.partner)]
	var a: Vector3 = info.body.global_position
	var b: Vector3 = other.body.global_position
	if other.phase == "hold" and other.event == "local_handoff" and a.distance_to(b) <= 2.95 \
			and _host._clear(a, b, 1.35):
		_note(info, "accepted")
		info.sign.text = "Отметка передана"
		_phase(info, "hold", 1.3)
	elif info.timer <= 0.0:
		_note(info, "rejected")
		_recover(info)


func _idle(info: Dictionary, delta: float) -> void:
	_host._travel(info.body, info.body.global_position, 0.0, delta, info.focus)


func _recover(info: Dictionary) -> void:
	info.sign.hide()
	_phase(info, "recover", 0.42 + float(int(info.i) % 3) * 0.13)


func _phase(info: Dictionary, name: String, seconds: float) -> void:
	info.phase = name
	info.timer = seconds
	if name != "routine":
		_note(info, name)


func _note(info: Dictionary, step: String) -> void:
	_counts[step] = int(_counts.get(step, 0)) + 1
	var record := {"stage": step, "person": info.i, "scene": info.scene, "event": info.event,
		"intent": info.intent, "zone": _zone(info.body.global_position)}
	_history.append(record)
	if _history.size() > 96:
		_history.pop_front()
	_host.civic_signal.emit(record)


func fact_near(origin: Vector3) -> bool:
	if not origin.is_finite():
		return false
	for fact in _facts:
		if _clock < fact.until and origin.distance_to(fact.point) < 5.2 and _host._clear(origin, fact.point, 1.15):
			return true
	return false


func status() -> Dictionary:
	return {"counts": _counts.duplicate(), "history": _history.duplicate(true), "facts": _facts.size()}


func _routine(info: Dictionary, delta: float) -> void:
	var body: CharacterBody3D = info.body
	var before := body.global_position
	var point: Vector3 = info.points[info.target]
	if info.wait <= 0.0 and _host._horizontal(before, point) <= 0.46:
		info.arrivals += 1
		info.stay = point
		if (int(info.arrivals) + int(info.i)) % 3 == 0:
			info.wait = float(info.patience)
		info.target = (int(info.target) + 1) % info.points.size()
		point = info.points[info.target]
	var pause: bool = info.wait > 0.0
	if pause:
		point = info.stay
		info.wait = maxf(0.0, float(info.wait) - delta)
		if _host._horizontal(before, point) < 0.48:
			info.dwell_frames += 1
	_host._travel(body, point, minf(info.pace, 1.10) if pause else info.pace, delta,
		_facade(point) if pause else point, true)
	var travel: float = _host._horizontal(before, body.global_position)
	info.routine_metres += travel
	if info.alley and _zone(before) == "service":
		info.alley_metres += travel
		info.alley_min_z = minf(info.alley_min_z, before.z)
		info.alley_max_z = maxf(info.alley_max_z, before.z)
	_sample(info, "flow")


func _sample(info: Dictionary, activity: String) -> void:
	var velocity: Vector3 = info.body.get_real_velocity()
	var speed := Vector2(velocity.x, velocity.z).length()
	var gait := "idle" if speed < 0.15 else ("walk" if speed < 2.2 else ("jog" if speed < 3.7 else "run"))
	if not info.gait_samples.has(activity):
		info.gait_samples[activity] = {"idle": 0, "walk": 0, "jog": 0, "run": 0, "peak_mps": 0.0}
	info.gait_samples[activity][gait] += 1
	info.gait_samples[activity].peak_mps = maxf(info.gait_samples[activity].peak_mps, speed)


func _zone(at: Vector3) -> String:
	if _district.layout.has_method("zone_at"):
		return _district.layout.zone_at(at)
	var plan: Vector3 = _district.layout.plan(at)
	return "service" if plan.x < -8.12 else ("court" if plan.x > 6.5 else "avenue")


func _spawn(i: int) -> Vector3:
	if _district.layout.has_method("crowd_spawn"):
		return _district.layout.crowd_spawn(i)
	return _district.layout.world(LEGACY_START[i])


func _stops(i: int) -> Array[Vector3]:
	var result: Array[Vector3] = []
	if _district.layout.has_method("crowd_stops"):
		for point: Vector3 in _district.layout.crowd_stops(i):
			result.append(point)
	else:
		for point: Vector3 in LEGACY_LOOP[i]:
			result.append(_district.layout.world(point))
		result.append(_spawn(i))
	if result.is_empty():
		result.append(_spawn(i))
	return result


func _facade(point: Vector3) -> Vector3:
	var plan: Vector3 = _district.layout.plan(point)
	plan.x += -3.0 if plan.x < 0.0 else 3.0
	return _district.layout.world(plan)
