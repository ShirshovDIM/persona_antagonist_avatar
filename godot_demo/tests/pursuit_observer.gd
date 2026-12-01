extends RefCounted
## Read-only physics evidence; not used by the game or by player steering.

const CONTACT := 1.05
const CONTACT_HOLD := 0.25
const CAPTURE_POSE_EPS := 0.015
const PHYSICS_EPS := 0.00002
const FILE_HOLD := {"cold": 2.45, "irony": 1.90, "proof": 2.20}
const CHECKPOINTS := ["panel", "bypass"]
var game: Node
var mode: String
var _pickup := Vector3.INF
var _farthest := 0.0
var _contact_frames := 0
var _contact_valid := false
var _checkpoint_frame := -1
var _numbered_frame := -1
var _seen_positions: Array[Dictionary] = []
var _stamp_visits := {}
var _imprint_site := ""
var _imprint_frames := 0
var _file_site := ""
var _file_frames := 0
var _seen_stamp := ""
var _stamp_proof := false
var _stamp_confirmed := false
var _done_stamp := ""
var _capture_count := 0
var _file_count := 0
var _errors: Array[String] = []


func _init(world: Node) -> void:
	game = world
	mode = game.mission.id


func sample(frame: int) -> void:
	var player: CharacterBody3D = game.player
	var b: CharacterBody3D = game.actors.antagonist
	var p := player.global_position
	var a := b.global_position
	if mode == "capture":
		if _pickup.is_finite():
			_farthest = maxf(_farthest, _flat_gap(_pickup, p))
		var near := p.distance_to(a) <= CONTACT + PHYSICS_EPS and absf(p.y - a.y) <= 0.38 + PHYSICS_EPS
		_contact_valid = _pickup.is_finite() and _farthest + PHYSICS_EPS >= 2.5 and near \
			and _capture_grounded(player) and _capture_grounded(b) and _vision(true)
		_contact_frames = _contact_frames + 1 if _contact_valid and (not _needs_numbered() or _numbered_frame >= 0) else 0
		return
	var imprinted: String = game.mission.imprint_site
	if game.mission.holding_at_station() and imprinted in CHECKPOINTS:
		if imprinted != _imprint_site:
			_imprint_site = imprinted
			_imprint_frames = 0
		_imprint_frames = _imprint_frames + 1 if _player_has_reach(imprinted, p, 2.45) else 0
	if frame % 3 == 0 and _vision():
		_seen_positions.append({"frame": frame, "p": p})
		if game.mission.holding_at_station() and _imprint_frames > 0 and _station_visible(a, p, imprinted):
			_stamp_visits[imprinted] = frame
	var venue: String = game.pursuit.target
	if game.pursuit.state == "file" and venue in ["cabinet", "exit"]:
		if venue != _file_site:
			_file_site = venue
			_file_frames = 0
		_file_frames = _file_frames + 1 if _station_reach(a, venue) else 0


func record(raw: Dictionary, event: Dictionary) -> void:
	if raw.get("kind") == "mission":
		match str(raw.get("event", "")):
			"tagged":
				var feet := _point(raw.get("at"))
				if raw.get("target") == "cabinet" and feet.is_finite() and _player_has_reach("cabinet", feet, 2.05):
					_pickup = game.district.layout.anchor("cabinet")
					_farthest = 0.0
					event["observer_tag_in_reach"] = true
			"checkpoint":
				var site: String = raw.get("target", "")
				var feet := _point(raw.get("at"))
				var current: Vector3 = game.player.global_position
				if mode == "capture" and site in CHECKPOINTS and _pickup.is_finite() and feet.is_finite() \
						and feet.distance_to(current) <= CAPTURE_POSE_EPS and _player_has_reach(site, feet, 2.05):
					_checkpoint_frame = int(event.physics_frame)
					event["observer_checkpoint_in_reach"] = true
			"imprint_interrupted":
				_imprint_frames = 0
				_imprint_site = ""
				_seen_stamp = ""
				_stamp_proof = false
				_stamp_confirmed = false
			"imprint_done":
				var site: String = raw.get("target", "")
				var feet := _point(raw.get("at"))
				var age: float = float(event.physics_frame - int(_stamp_visits.get(site, -500))) / 60.0
				event["observer_imprint_seconds"] = float(_imprint_frames) / 60.0
				event["observer_imprint_last_visibility_s"] = age
				if site in CHECKPOINTS and site == _imprint_site and feet.is_finite() and _player_has_reach(site, feet, 2.45) \
						and float(_imprint_frames) / 60.0 + 0.07 >= 3.2:
					_done_stamp = site
					event["observer_imprint_completed"] = true
					# The result can use an earlier genuine view of this active window, never a hidden future location.
					_stamp_confirmed = age <= 1.54 and _stamp_proof and _seen_stamp == site
				else:
					_errors.append("trail-stamp-unverified-real-hold")
		return
	if raw.get("kind") != "pursuit":
		return
	match str(raw.get("event", "")):
		"numbered_tag_seen":
			var ok := _numbered_seen(raw, event)
			event["observer_numbered_verified"] = ok
			if ok:
				_numbered_frame = int(event.physics_frame)
				# This frame was measured before its events were read; at most its single sample counts.
				_contact_frames = 1 if _contact_valid else 0
			else:
				_errors.append("numbered-signal-without-visible-real-checkpoint")
		"caught":
			var ok := _capture_seen(raw, event)
			if ok: _capture_count += 1
			else: _errors.append("capture-without-sustained-visible-contact")
			event["observer_caught_verified"] = ok
		"imprint_seen":
			var site: String = raw.get("site", "")
			var history: Variant = raw.get("seen_positions", [])
			var p_at := _point(raw.get("player_xyz"))
			var b_at := _point(raw.get("b_xyz"))
			_stamp_proof = mode == "trail" and site in CHECKPOINTS and _imprint_site == site and raw.get("phase") == "imprint" \
				and raw.get("los", false) and history is Array and _valid_tail(history) and _station_visible(b_at, p_at, site) \
				and _vision() and _same_feet(p_at, game.player.global_position) and _same_feet(b_at, game.actors.antagonist.global_position)
			if _stamp_proof:
				_seen_stamp = site
				_stamp_visits[site] = int(event.physics_frame)
			event["observer_stamp_seen_verified"] = _stamp_proof
			if not _stamp_proof: _errors.append("trail-acquired-unobserved-stamp")
		"filed":
			var ok := _filing_seen(raw, event)
			if ok: _file_count += 1
			else: _errors.append("trail-filed-without-observation-or-work")
			event["observer_filing_verified"] = ok


func judge(winner: String, reason: String, completed: Array[String]) -> Array[String]:
	var errors := _errors.duplicate()
	if mode == "capture":
		if (winner == "antagonist") != (_capture_count == 1 and reason == "player_caught") or _capture_count > 1:
			errors.append("capture-terminal-not-tied-to-one-authentic-contact")
		if winner == "player" and (reason != "player_escaped" or not _proper_player_route(completed)):
			errors.append("capture-player-escape-missing-checkpoint")
	else:
		if (winner == "antagonist") != (_file_count == 1 and reason == "trail_filed") or _file_count > 1:
			errors.append("trail-terminal-not-tied-to-one-authentic-filing")
		if winner == "player" and (reason != "trail_delivered" or not _proper_player_route(completed) \
				or _done_stamp != completed[1]):
			errors.append("trail-player-delivery-without-confirmed-stamp")
	return errors


func _capture_seen(raw: Dictionary, event: Dictionary) -> bool:
	var player_pos := _point(raw.get("player_xyz"))
	var b_pos := _point(raw.get("b_xyz"))
	var player_feet: Vector3 = game.player.global_position
	var b_feet: Vector3 = game.actors.antagonist.global_position
	var actual := player_feet.distance_to(b_feet)
	var recorded := float(raw.get("distance_m", INF))
	var held := float(raw.get("held_s", 0.0))
	var physical_held := float(_contact_frames) / 60.0
	event["observer_contact_seconds"] = physical_held
	event["observer_clearance_from_pickup_m"] = _farthest
	event["observer_contact_distance_m"] = actual
	event["observer_player_pose_drift_m"] = player_pos.distance_to(player_feet) if player_pos.is_finite() else -1.0
	event["observer_b_pose_drift_m"] = b_pos.distance_to(b_feet) if b_pos.is_finite() else -1.0
	if _needs_numbered():
		if _numbered_frame < 0 or raw.get("phase") != "escape" or _numbered_frame > int(event.physics_frame):
			return false
		event["observer_numbered_frame"] = _numbered_frame
	return mode == "capture" and _pickup.is_finite() and _contact_valid \
		and bool(raw.get("los", false)) and bool(raw.get("on_grade", false)) \
		and same_capture_clock(player_pos, b_pos, player_feet, b_feet, recorded, held, physical_held)


func _needs_numbered() -> bool:
	return mode == "capture" and game.mission.profile == "irony"


func _numbered_seen(raw: Dictionary, event: Dictionary) -> bool:
	var p := _point(raw.get("player_xyz"))
	var b := _point(raw.get("b_xyz"))
	var frame := int(event.physics_frame)
	return _needs_numbered() and _checkpoint_frame >= 0 and _checkpoint_frame <= frame and _numbered_frame < 0 \
		and bool(raw.get("los", false)) and raw.get("phase") == "escape" and game.mission.phase == "escape" \
		and game.player.courier_tag == "numbered" \
		and absf(float(raw.get("t", -99.0)) - float(frame) / 60.0) <= 0.035 \
		and p.is_finite() and b.is_finite() and p.distance_to(game.player.global_position) <= CAPTURE_POSE_EPS \
		and b.distance_to(game.actors.antagonist.global_position) <= CAPTURE_POSE_EPS and _vision(true)


static func same_capture_clock(log_p: Vector3, log_b: Vector3, actual_p: Vector3, actual_b: Vector3,
		log_distance: float, log_seconds: float, actual_seconds: float) -> bool:
	if not (log_p.is_finite() and log_b.is_finite() and actual_p.is_finite() and actual_b.is_finite()):
		return false
	var actual := actual_p.distance_to(actual_b)
	return actual <= CONTACT + PHYSICS_EPS and log_distance <= CONTACT + PHYSICS_EPS \
		and absf(actual - log_distance) <= CAPTURE_POSE_EPS \
		and absf(log_p.distance_to(log_b) - log_distance) <= CAPTURE_POSE_EPS \
		and actual_p.distance_to(log_p) <= CAPTURE_POSE_EPS and actual_b.distance_to(log_b) <= CAPTURE_POSE_EPS \
		and log_seconds + PHYSICS_EPS >= CONTACT_HOLD and actual_seconds + PHYSICS_EPS >= CONTACT_HOLD \
		and actual_seconds + PHYSICS_EPS >= log_seconds


func _filing_seen(raw: Dictionary, event: Dictionary) -> bool:
	var site: String = raw.get("site", "")
	var held := float(raw.get("held_s", 0.0))
	var b_pos := _point(raw.get("b_xyz"))
	var physical_held := float(_file_frames) / 60.0
	event["observer_filing_seconds"] = physical_held
	var stamp: Variant = raw.get("stamp", "")
	var stamp_site := str(stamp.get("site", "")) if stamp is Dictionary else str(stamp)
	return mode == "trail" and _stamp_confirmed and not _done_stamp.is_empty() and site != _done_stamp \
		and stamp_site == _done_stamp and site == _file_site and site in ["cabinet", "exit"] \
		and held + 0.003 >= float(FILE_HOLD.get(game.mission.profile, INF)) and physical_held + 0.07 >= held \
		and _same_feet(b_pos, game.actors.antagonist.global_position) and _station_reach(b_pos, site)


func _valid_tail(tail: Array) -> bool:
	if tail.size() != 2 or not tail[0] is Dictionary or not tail[1] is Dictionary:
		return false
	var a: Dictionary = tail[0]
	var b: Dictionary = tail[1]
	var p0 := _point(a.get("feet_xyz"))
	var p1 := _point(b.get("feet_xyz"))
	return p0.is_finite() and p1.is_finite() and _flat_gap(p0, p1) >= 1.24 \
		and float(b.get("t", 0.0)) - float(a.get("t", INF)) >= 0.54 \
		and _had_view(float(a.t), p0) and _had_view(float(b.t), p1)


func _had_view(time: float, player_at: Vector3) -> bool:
	for sample: Dictionary in _seen_positions:
		if absf(float(sample.frame) / 60.0 - time) <= 0.14 and _same_feet(player_at, sample.p):
			return true
	return false


func _proper_player_route(points: Array[String]) -> bool:
	return points.size() == 3 and points[0] == "cabinet" and points[1] in CHECKPOINTS and points[2] == "exit"


func _player_has_reach(site: String, feet: Vector3, limit: float) -> bool:
	if not game._stations.has(site) or feet.distance_to(game.district.layout.anchor(site)) >= limit + 0.02:
		return false
	var aim: Vector3 = game._stations[site].use
	return _ray(feet + Vector3.UP * 1.13, aim, 1).is_empty()


func _station_reach(feet: Vector3, site: String) -> bool:
	if not feet.is_finite(): return false
	var anchor: Vector3 = game.district.layout.anchor(site)
	var offset := Vector3.UP * 0.76
	return feet.distance_to(anchor) <= 1.42 and _ray(feet + offset, anchor + offset, 1).is_empty()


func _station_visible(b: Vector3, p: Vector3, site: String) -> bool:
	if not b.is_finite() or not p.is_finite(): return false
	var anchor: Vector3 = game.district.layout.anchor(site)
	var b_eye := Vector3.UP * 1.08
	return p.distance_to(anchor) <= 2.16 and _ray(b + b_eye, anchor + b_eye, 1).is_empty() \
		and _ray(p + Vector3.UP, anchor + Vector3.UP, 1).is_empty()


func _vision(strict_capture: bool = false) -> bool:
	var a: CharacterBody3D = game.actors.antagonist
	var p: CharacterBody3D = game.player
	var dir := (p.global_position - a.global_position) * Vector3(1, 0, 1)
	if strict_capture:
		if dir.length() < 0.17 or dir.length() > 19.5 or absf(p.global_position.y - a.global_position.y) > 3.1 \
				or (dir.length() > 0.78 and (-a.global_basis.z).dot(dir.normalized()) < 0.20):
			return false
	elif dir.length() > 19.7 or (dir.length() > 0.82 and (-a.global_basis.z).dot(dir.normalized()) < 0.17):
		return false
	var from := a.global_position + Vector3.UP * 1.44
	for height: float in [1.42, 0.88]:
		if _ray(from, p.global_position + Vector3.UP * height, 7, [a.get_rid()]).get("collider") != p:
			return false
	return true


func _ray(from: Vector3, to: Vector3, mask: int, excluded: Array[RID] = []) -> Dictionary:
	var query := PhysicsRayQueryParameters3D.create(from, to, mask, excluded)
	query.hit_from_inside = true
	return game.get_world_3d().direct_space_state.intersect_ray(query)


func _capture_grounded(body: CharacterBody3D) -> bool:
	var p := body.global_position
	return body.is_on_floor() and game.district.layout.contains(p) \
		and absf(p.y - game.district.layout.floor_y(p.x, p.z)) <= 0.24 + PHYSICS_EPS


static func _point(value: Variant) -> Vector3:
	if value is Vector3: return value
	if value is Array and value.size() == 3:
		return Vector3(float(value[0]), float(value[1]), float(value[2]))
	return Vector3.INF


static func _same_feet(a: Vector3, b: Vector3) -> bool:
	return a.is_finite() and b.is_finite() and a.distance_to(b) <= 0.24


static func _flat_gap(a: Vector3, b: Vector3) -> float:
	return Vector2(a.x - b.x, a.z - b.z).length()
