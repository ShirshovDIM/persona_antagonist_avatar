extends SceneTree
## Independent regression for the physics sampling order; not a tournament cell.

const PAIR := preload("res://tests/pursuit_observer.gd")
const DRIVE := preload("res://tests/contest_trials.gd")
const OBSERVE := preload("res://tests/contest_observer.gd")
var failures: Array[String] = []


func _initialize() -> void:
	call_deferred("run")


func run() -> void:
	_boundaries()
	var game: Node = (load("res://main.tscn") as PackedScene).instantiate()
	game.benchmark = true
	game.seed_override = 1703
	root.add_child(game)
	await physics_frame
	var rows: Array[Dictionary] = []
	for profile: String in ["cold", "irony", "proof"]:
		rows.append(await _round(game, profile))
	var captured := rows.filter(func(row: Dictionary) -> bool: return row.get("winner") == "antagonist")
	_expect(not captured.is_empty(), "native clock probe had no physical capture")
	game.queue_free()
	await process_frame
	print("CAPTURE_CLOCK_REPORT ", JSON.stringify({"native_rounds": rows, "errors": failures}))
	quit(0 if failures.is_empty() else 1)


func _round(game: Node, profile: String) -> Dictionary:
	game.begin(profile, "capture")
	_expect(game.player.process_physics_priority < game.process_physics_priority, "carrier did not finish its physics step first")
	await physics_frame
	var player := DRIVE.ActivePlayer.new(game, "careful")
	var observer := OBSERVE.new(game)
	var frame := 0
	while frame < 3600:
		observer.sample(frame)
		if not game.playing:
			break
		player.act(frame)
		await physics_frame
		frame += 1
	observer.sample(frame)
	player.stop()
	var won: String = game.mission.winner
	var result := {"profile": profile, "winner": won, "reason": String(game.mission.end_reason)}
	_expect(not won.is_empty(), "native capture clock probe timed out")
	if profile == "irony":
		var signals := observer.evidence.filter(func(event: Dictionary) -> bool: return event.get("event") == "numbered_tag_seen")
		var checkpoints := observer.evidence.filter(func(event: Dictionary) -> bool: return event.get("observer_checkpoint_in_reach", false))
		_expect(checkpoints.size() == 1, "player did not physically reach a checkpoint against irony")
		for signal_row in signals:
			_expect(signal_row.get("observer_numbered_verified", false), "irony accepted a numbered light without real checkpoint and sight")
		if won == "antagonist":
			_expect(signals.size() == 1, "irony caught a player without a verified marked tag")
		result["checkpoint_samples"] = checkpoints.size()
		result["visible_numbered_samples"] = signals.size()
	if won == "antagonist":
		var proof := {}
		for event in observer.evidence:
			if event.get("kind") == "pursuit" and event.get("event") == "caught":
				proof = event
		_expect(proof.get("observer_caught_verified", false), "native end did not reflect simultaneous grounded contact")
		_expect(float(proof.get("observer_contact_seconds", 0.0)) + PAIR.PHYSICS_EPS >= PAIR.CONTACT_HOLD,
			"native end lacked a physically measured quarter-second")
		for key in ["observer_player_pose_drift_m", "observer_b_pose_drift_m"]:
			var value := float(proof.get(key, -1.0))
			_expect(value >= 0.0 and value <= PAIR.CAPTURE_POSE_EPS, "raw and simultaneous measured feet exceed pose tolerance")
			result[key] = value
		result["contact_seconds"] = proof.get("observer_contact_seconds", 0.0)
		result["physical_distance_m"] = proof.get("observer_contact_distance_m", -1.0)
	return result


func _boundaries() -> void:
	# Synthetic inputs here reject a seam explicitly; they never select a round winner.
	var b := Vector3.ZERO
	var p := Vector3(0.90, 0.0, 0.0)
	_expect(PAIR.same_capture_clock(p, b, p, b, 0.90, 0.25, 0.25), "exact simultaneous contact rejected")
	_expect(not PAIR.same_capture_clock(p, b, p, b, 0.90, 0.25, 0.18333333), "short contact accepted")
	_expect(not PAIR.same_capture_clock(p, b, p, b, 0.90, 0.25, 14.0/60.0), "one missing physical tick accepted")
	_expect(not PAIR.same_capture_clock(p, b, p + Vector3(0.021, 0, 0), b, 0.90, 0.25, 0.25), "mixed physical pose accepted")
	var out := Vector3(1.0501, 0, 0)
	_expect(not PAIR.same_capture_clock(out, b, out, b, 1.0501, 0.25, 0.25), "expands the legal radius")


func _expect(condition: bool, message: String) -> void:
	if not condition:
		failures.append(message)
