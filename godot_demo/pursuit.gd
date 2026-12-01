extends RefCounted
## Fictional pursuit/observation. Tactical choices never create physical evidence.

const CONTACT_RANGE := 1.05
const CONTACT_HOLD := 0.25
const PICKUP_CLEARANCE := 2.50
const TAIL_GAP := 0.55
const TAIL_METRES := 1.25
const STAMP_FRESH := 1.45
const OFFER_TTL := 3.0
const STAMPS := ["panel", "bypass"]
const SITES := {"watch_market": "market", "watch_yard": "yard", "patrol_entry": "entry",
	"patrol_dispatch": "dispatch", "check_alarm": "cabinet", "file_workshop": "cabinet", "file_dispatch": "exit"}
const PROFILES := {
	"cold": {"patrol":["patrol_dispatch","watch_market","watch_yard"], "acquire":0.18, "gap":4.3, "search":1.45,
		"registry":"file_dispatch", "work":2.45, "line":"Сначала осмотрю улицу."},
	"irony": {"patrol":["watch_market","patrol_entry","watch_yard"], "acquire":0.15, "gap":3.1, "search":0.95,
		"registry":"file_workshop", "work":1.90, "line":"На рынке обычно быстрее видно, кто спешит."},
	"proof": {"patrol":["watch_yard","patrol_dispatch","watch_market"], "acquire":0.22, "gap":3.7, "search":1.75,
		"registry":"file_workshop", "work":2.20, "line":"Проверю проходной двор. По одной догадке не пойду."},
}
const PUBLIC_PATROL := ["watch_market", "watch_yard", "patrol_entry", "patrol_dispatch"]

var game: Node
var profile := "cold"
var case_id := "capture"
var state := "patrol"
var public_line := ""
var target := ""
var done := false
var epoch := 0
var _clock := 0.0
var _armed := false
var _released := false
var _numbered_seen := false
var _pickup := Vector3.INF
var _visible := false
var _raw := 0.0
var _last_seen := Vector3.INF
var _last_seen_t := -99.0
var _los_head := false
var _los_torso := false
var _sight_failure := "not_acquired"
var _probe := Vector3.INF
var _move_goal := Vector3.INF
var _move_deadline := 0.0
var _next_move := 0.0
var _look_from := Vector3.FORWARD
var _scan_until := 0.0
var _hold_view_until := 0.0
var _patrol_step := 0
var _half := {}
var _tail: Array[Dictionary] = []
var _tail_t := -99.0
var _contact := 0.0
var _attempt := 0
var _imprint_open := false
var _pending_stamp := {}
var _stamp := {}
var _file_time := 0.0
var _caught := {}
var _filed := {}
var _offered: Array[String] = []
var _offered_event := ""
var _offered_time := -99.0
var _request_at := -99.0


func reset(host: Node, who: String, scenario: String) -> void:
	game = host
	profile = who if PROFILES.has(who) else "cold"
	case_id = scenario
	state = "patrol"
	target = ""
	done = scenario not in ["capture", "trail"]
	_clock = 0.0
	_armed = false
	_released = false
	_numbered_seen = false
	_pickup = Vector3.INF
	_visible = false
	_raw = 0.0
	_last_seen = Vector3.INF
	_last_seen_t = -99.0
	_probe = Vector3.INF
	_move_goal = Vector3.INF
	_next_move = 0.0
	_scan_until = 0.0
	_hold_view_until = 0.0
	_patrol_step = 0
	_half.clear()
	_tail.clear()
	_tail_t = -99.0
	_contact = 0.0
	_attempt += 1
	_imprint_open = false
	_pending_stamp.clear()
	_stamp.clear()
	_file_time = 0.0
	_caught.clear()
	_filed.clear()
	_offered.clear()
	_request_at = -99.0
	game.actors.enable_ant_contact(scenario == "capture")
	if not done:
		public_line = PROFILES[profile].line
		_offer("initiative", PUBLIC_PATROL, _patrol_action())


func goal_id() -> String:
	return "player_caught" if case_id == "capture" else "trail_filed"


func seeing_player() -> bool:
	return _visible


func observed_feet() -> Vector3:
	return _last_seen if _last_seen.is_finite() else Vector3.ZERO


func active_target_pos() -> Vector3:
	return _move_goal if not done and _file_time <= 0.0 and state in ["patrol", "pursuit", "tail", "lost", "search", "file"] else Vector3.INF


func receipt() -> Dictionary:
	return {"capture": _caught.duplicate(true), "trail": _filed.duplicate(true),
		"stamp": _stamp.duplicate(true), "seeing": _visible, "state": state}


func public_alarm(site: String) -> void:
	if done or _armed or site != "cabinet" or game.mission.phase == "approach":
		return
	_armed = true
	_pickup = _site(site)
	_log("armed", {"site": site})
	if not _visible:
		_offer("alarm", ["check_alarm", "watch_market", "watch_yard"], "check_alarm")


func observed_player_use(event: String, site: String) -> void:
	if done:
		return
	if event == "tagged":
		public_alarm(site)
		return
	if case_id != "trail":
		return
	if event == "imprint" and game.mission.phase == "imprint" and not _imprint_open:
		_attempt += 1
		_pending_stamp.clear()
		_imprint_open = true
	elif event == "imprint_interrupted":
		_attempt += 1
		_imprint_open = false
		_pending_stamp.clear()
	elif event == "imprint_done" and game.mission.phase == "delivery" and game.mission.stamped_site == site and _imprint_open:
		_imprint_open = false
		if site in STAMPS and _pending_stamp.get("site", "") == site \
				and int(_pending_stamp.get("attempt", -1)) == _attempt \
				and _clock - float(_pending_stamp.get("last_seen_t", -99.0)) <= STAMP_FRESH:
			_stamp = _pending_stamp.duplicate(true)
			_stamp["confirmed_t"] = _clock
			_offer("filing", ["file_workshop", "file_dispatch"], PROFILES[profile].registry)
		_pending_stamp.clear()


func tick(delta: float) -> void:
	if done or game.mission.finished or delta <= 0.0:
		return
	_clock += delta
	if case_id == "capture" and _armed and not _released:
		# This referee gate does not supply the current position to any tactic.
		_released = _flat_distance(game.player.global_position, _pickup) >= PICKUP_CLEARANCE
	_sample_sight(delta)
	if case_id == "trail":
		if game.mission.phase == "carrying" and _imprint_open:
			observed_player_use("imprint_interrupted", "")
		_read_imprint()
		if not _stamp.is_empty():
			_filing(delta)
			return
	if _armed and _visible:
		_follow_seen(delta)
	else:
		_walk_or_scan()
	if case_id == "capture":
		_capture(delta)


func _sample_sight(delta: float) -> void:
	var was := _visible
	_probe = game.player.global_position
	var feet := _feet()
	var heading := (_probe - feet) * Vector3(1, 0, 1)
	var dot: float = (-game.actors.antagonist.global_basis.z).dot(heading.normalized())
	_los_head = false
	_los_torso = false
	if heading.length() < 0.17 or heading.length() > 19.5 or absf(_probe.y - feet.y) > 3.1:
		_sight_failure = "outside_range"
	else:
		_los_head = _hit_player(1.42)
		_los_torso = _hit_player(0.88)
		if not _los_head or not _los_torso:
			_sight_failure = "occluded"
		elif heading.length() > 0.78 and dot < 0.20:
			_sight_failure = "outside_fov"
		else:
			_sight_failure = ""
	_raw = _raw + delta if _sight_failure.is_empty() else 0.0
	_visible = _raw >= float(PROFILES[profile].acquire)
	if not _visible:
		if was:
			_log("lost", {"last_seen_xyz": _xyz(_last_seen), "reason": _sight_failure})
			if _armed and _stamp.is_empty():
				_offer("lost", ["check_last", "watch_market", "watch_yard"], "check_last")
		return
	_last_seen = _probe
	_last_seen_t = _clock
	# Only a carrier he can personally see can disclose the newly lit tag.
	# The checkpoint event or a global mission flag alone never starts this chase.
	if case_id == "capture" and profile == "irony" and _armed and not _numbered_seen \
			and game.player.courier_tag == "numbered":
		_numbered_seen = true
		_log("numbered_tag_seen", {"player_xyz": _xyz(_last_seen), "b_xyz": _xyz(feet), "los": true, "phase": game.mission.phase})
	if not was:
		_log("sighted", {"player_xyz": _xyz(_last_seen), "b_xyz": _xyz(feet), "los": true})
	if case_id == "trail" and _armed:
		_confirm_tail(_last_seen)
	if not was and _armed and _stamp.is_empty():
		state = "pursuit" if _may_intercept() else "tail"
		_offer("contact", ["follow_contact", "hold_view"], "follow_contact")


func _hit_player(height: float) -> bool:
	var query := PhysicsRayQueryParameters3D.create(_feet() + Vector3.UP * 1.44,
		_probe + Vector3.UP * height, 7)
	query.exclude = [game.actors.antagonist.get_rid()]
	# A bystander or a solid surface containing the eye must block the ray too.
	query.hit_from_inside = true
	var hit: Dictionary = game.actors.get_world_3d().direct_space_state.intersect_ray(query)
	return hit.get("collider") == game.player


func _confirm_tail(feet: Vector3) -> void:
	if not _tail.is_empty() and _clock - _tail_t <= 12.0:
		_tail_t = _clock
		return
	if not _tail.is_empty():
		_tail.clear()
		_half.clear()
	if _half.is_empty() or _clock - float(_half.t) > 6.4:
		_half = {"t": _clock, "feet_xyz": _xyz(feet), "at": feet}
		return
	if _clock - float(_half.t) >= TAIL_GAP and _flat_distance(_half.at, feet) >= TAIL_METRES:
		_tail.assign([{"t": _half.t, "feet_xyz": _half.feet_xyz}, {"t": _clock, "feet_xyz": _xyz(feet)}])
		_tail_t = _clock
		_log("tail_confirmed", {"seen_positions": _tail.duplicate(true)})


func _read_imprint() -> void:
	if not _imprint_open or not _visible or _tail.size() != 2 or _clock - _tail_t > 12.0 \
			or game.mission.phase != "imprint" or not _grounded(game.player):
		return
	for site: String in STAMPS:
		var entry := _site(site)
		if _probe.distance_to(entry) > 2.12 or not game.actors._clear(_feet(), entry, 1.08) \
				or not game.actors._clear(_probe, entry, 1.00):
			continue
		# State is checked only AFTER identifying a real nearby device by physical sight.
		if game.mission.imprint_site != site:
			continue
		if _pending_stamp.get("site", "") != site:
			_pending_stamp = {"site": site, "attempt": _attempt, "t": _clock, "seen_positions": _tail.duplicate(true),
				"player_xyz": _xyz(_probe), "b_xyz": _xyz(_feet()), "los": true, "phase": "imprint"}
			_log("imprint_seen", _pending_stamp)
		_pending_stamp["last_seen_t"] = _clock
		return


func _may_intercept() -> bool:
	return case_id == "capture" and _released and (profile != "irony" or _numbered_seen)


func _follow_seen(_delta: float) -> void:
	var pursuit := _may_intercept()
	state = "pursuit" if pursuit else "tail"
	target = ""
	public_line = "Вижу вас." if pursuit else "Посмотрим, куда вы пойдёте."
	if case_id == "capture" and profile == "irony" and not _numbered_seen:
		public_line = "Пустых у меня хватает. Вы сначала номер получите."
	var feet := _feet()
	if _clock < _hold_view_until:
		game.actors.plan_ant_contact("observe", feet, _last_seen)
		_move_goal = Vector3.INF
		return
	var desired := _last_seen
	var speed := "hunt_" + profile if pursuit else "tail_" + profile
	if not pursuit:
		var offset := (feet - _last_seen) * Vector3(1, 0, 1)
		var preferred := float(PROFILES[profile].gap) if case_id == "trail" else 2.7
		if offset.length() <= preferred + 0.34:
			game.actors.plan_ant_contact("observe", feet, _last_seen)
			_move_goal = Vector3.INF
			return
		desired += offset.normalized() * preferred
		desired = game.district.layout.walkable_point(desired)
	if _clock >= _next_move or not _move_goal.is_finite():
		_next_move = _clock + (0.12 if pursuit else 0.20)
		if game.actors.plan_ant_contact(speed, desired, _last_seen):
			_move_goal = desired


func _capture(delta: float) -> void:
	var feet := _feet()
	var exact: Vector3 = game.player.global_position
	var range_m := feet.distance_to(exact)
	var grade := absf(feet.y - exact.y) <= 0.38 and _grounded(game.player) and _grounded(game.actors.antagonist)
	var clear := _visible and _los_torso and _los_head
	var active: bool = _armed and _may_intercept() and game.mission.phase != "approach"
	if not active or not clear or not grade or range_m > CONTACT_RANGE:
		if _contact > 0.0:
			_log("contact_broken", {"held_s": _contact, "reason": "los" if not clear else ("grade" if not grade else "distance"),
				"last_seen_xyz": _xyz(_last_seen)})
		_contact = 0.0
		return
	var began := _contact <= 0.0
	_contact += delta
	var proof := {"distance_m": range_m, "held_s": _contact, "los": true, "on_grade": true,
		"player_xyz": _xyz(exact), "b_xyz": _xyz(feet), "phase": game.mission.phase}
	if began:
		_log("contact_started", proof)
	if _contact + 0.00001 >= CONTACT_HOLD and game.mission.finish("antagonist", "player_caught"):
		done = true
		state = "done"
		_caught = proof
		_log("caught", proof)
		game.resolve_round()


func _filing(delta: float) -> void:
	if state != "file" or target.is_empty() or target == _stamp.site:
		return
	var at := _site(target)
	if not game.actors.ant_arrived(at, 1.20) or not _grounded(game.actors.antagonist):
		_file_time = 0.0
		return
	# Interrupt a walk before counting desk time. Move_and_slide decelerates normally.
	game.actors.plan_ant_contact("observe", _feet(), at)
	var velocity: Vector3 = game.actors.antagonist.get_real_velocity()
	if Vector2(velocity.x, velocity.z).length() > 0.24:
		_file_time = 0.0
		return
	if _file_time <= 0.0:
		_log("filing_started", {"site": target, "stamp": _stamp.site, "b_xyz": _xyz(_feet())})
	_file_time += delta
	if _file_time < float(PROFILES[profile].work):
		return
	var proof := {"site": target, "stamp": _stamp.site, "held_s": _file_time,
		"b_xyz": _xyz(_feet()), "imprint": _stamp.duplicate(true)}
	if game.mission.finish("antagonist", "trail_filed"):
		_filed = proof
		done = true
		state = "done"
		_log("filed", proof)
		game.resolve_round()


func _patrol_action() -> String:
	var loop: Array = PROFILES[profile].patrol
	var next: String = loop[_patrol_step % loop.size()]
	_patrol_step += 1
	return next


func _walk_or_scan() -> void:
	if state in ["pursuit", "tail"] and not _visible:
		_offer("lost", ["check_last", "watch_market", "watch_yard"], "check_last")
	if not _move_goal.is_finite() and state not in ["watch", "search"]:
		_offer("search_cycle", PUBLIC_PATROL, _patrol_action())
	if state in ["patrol", "lost"] and (game.actors.ant_arrived(_move_goal, 0.64) or _clock >= _move_deadline):
		var lost := state == "lost"
		state = "search" if lost else "watch"
		_look_from = -game.actors.antagonist.global_basis.z
		_scan_until = _clock + (float(PROFILES[profile].search) if lost else 0.82)
		if lost:
			_log("search_started", {"last_seen_xyz": _xyz(_last_seen), "b_xyz": _xyz(_feet())})
	elif state in ["watch", "search"]:
		var angle := lerpf(-1.15, 1.15, clampf((_scan_until - _clock) / 1.43, 0.0, 1.0))
		game.actors.plan_ant_contact("observe", _feet(), _feet() + _look_from.rotated(Vector3.UP, angle) * 4.0)
		_move_goal = Vector3.INF
		if _clock >= _scan_until:
			_offer("search_cycle", PUBLIC_PATROL, _patrol_action())


func _offer(event: String, choices: Array, preferred: String) -> void:
	_offered.assign(choices)
	_offered_event = event
	_offered_time = _clock
	epoch += 1
	apply_choice(preferred, "local", event)
	if game.has_method("request_pursuit_plan") and _clock - _request_at >= 1.9:
		_request_at = _clock
		game.request_pursuit_plan(_offered.duplicate(), preferred, epoch, event)


func apply_choice(action: String, source: String, event: String) -> bool:
	if done or action not in _offered or event != _offered_event or _clock - _offered_time > OFFER_TTL:
		return false
	if action in ["follow_contact", "hold_view"]:
		if not _visible or not _armed or not _stamp.is_empty():
			return false
		_hold_view_until = _clock + 0.64 if action == "hold_view" else _clock
		_next_move = 0.0
	elif action == "check_last":
		if _visible or not _last_seen.is_finite() or not _stamp.is_empty():
			return false
		var point: Vector3 = game.district.layout.walkable_point(_last_seen)
		if not _go("search", point, "", "lost"):
			return false
		public_line = "Последний след здесь. Дальше не видел."
	elif action in ["file_workshop", "file_dispatch"]:
		if _stamp.is_empty() or _file_time > 0.0:
			return false
		var desk: String = SITES[action]
		if desk == _stamp.site or not _go("file", _site(desk), desk, "file"):
			return false
		public_line = "Видел отметку. Теперь её надо сверить."
	else:
		if not _stamp.is_empty() or (_visible and _armed):
			return false
		var site: String = SITES[action]
		if not _go("search" if action == "check_alarm" else "patrol", _site(site), site, "patrol"):
			return false
		public_line = "Сигнал был у мастерской." if action == "check_alarm" else PROFILES[profile].line
	_log("plan", {"tactic": action, "source": source, "trigger": event, "site": target})
	return true


func _go(speed: String, at: Vector3, site: String, mode: String) -> bool:
	if not game.actors.plan_ant(speed, at):
		return false
	_move_goal = at
	_move_deadline = _clock + (16.0 if mode == "lost" else 42.0)
	target = site
	state = mode
	return true


func _grounded(body: CharacterBody3D) -> bool:
	var feet := body.global_position
	var layout: RefCounted = game.district.layout
	return body.is_on_floor() and layout.contains(feet) and absf(feet.y - layout.floor_y(feet.x, feet.z)) <= 0.24


func _feet() -> Vector3:
	return game.actors.antagonist.global_position


func _site(id: String) -> Vector3:
	return game.district.layout.anchor(id)


func _flat_distance(a: Vector3, b: Vector3) -> float:
	return Vector2(a.x - b.x, a.z - b.z).length()


func _xyz(p: Vector3) -> Array:
	return [p.x, p.y, p.z] if p.is_finite() else []


func _log(event: String, details: Dictionary) -> void:
	var row := {"kind": "pursuit", "event": event, "t": _clock, "profile": profile, "case": case_id}
	row.merge(details.duplicate(true), true)
	game.trace.append(row)
