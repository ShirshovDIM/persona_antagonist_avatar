extends SceneTree

const Game := preload("res://model_play.gd")
const Drive := preload("res://tests/contest_trials.gd").ActivePlayer
var errors: Array[String] = []


func _initialize() -> void:
	_run.call_deferred()


func _run() -> void:
	var real := "--model-real" in OS.get_cmdline_user_args()
	var contact_file := ""
	var game := Game.new()
	game.benchmark = true
	game.seed_override = 1703
	game.local_calls = real
	var profile := "cold"
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--profile="):
			profile = arg.trim_prefix("--profile=")
		elif arg.begins_with("--seed="):
			game.seed_override = arg.trim_prefix("--seed=").to_int()
		elif arg.begins_with("--contact-replay="):
			contact_file = arg.trim_prefix("--contact-replay=")
	root.add_child(game)
	await physics_frame
	game.begin(profile, "capture")
	if real:
		Engine.max_fps = 60
		await _observe_real(game)
	elif not contact_file.is_empty():
		await _replay_contact(game, contact_file)
	else:
		await _verify_fixture(game)
		await _verify_blocked(game)
	game.queue_free()
	await process_frame
	print("MODEL_PLAY_RESULT ", JSON.stringify({"real_model": real, "errors": errors}))
	quit(int(not errors.is_empty()))


func _replay_contact(game: Node, source: String) -> void:
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(source))
	var model_reply := {}
	if parsed is Dictionary:
		for row: Dictionary in parsed.get("trace", []):
			if row.kind != "model_reply" or row.get("role") != "B" or not row.get("applied"):
				continue
			if row.result.plan.steps.any(func(step: Dictionary) -> bool:
				return step.op == "pursue" and step.when == "sight"):
				model_reply = row
				break
	if model_reply.is_empty():
		errors.append("source contains no accepted model-authored pursuit")
		return
	var layout: RefCounted = game.district.layout
	var base := Vector3.INF
	var carrier := Vector3.INF
	for id in ["market", "exit", "entry", "yard"]:
		var pos: Vector3 = layout.anchor(id)
		var dir: Vector3 = layout.anchor_facing(id)
		for facing: Vector3 in [dir, -dir, Vector3.LEFT, Vector3.RIGHT]:
			var test: Vector3 = layout.walkable_point(pos + facing * 4.0)
			if (pos.distance_to(test) > 2.8 and test.distance_to(layout.anchor("cabinet")) > 4.0
					and game.actors._walk_clear(pos, test, 0.27)):
				base = pos
				carrier = test
				break
		if base.is_finite():
			break
	if not base.is_finite():
		errors.append("no open real street for contact fixture")
		return
	game.mission.interact("cabinet")
	game.pursuit.observed_player_use("tagged", "cabinet")
	game.player.set_courier_tag("blank")
	game.player.spawn_at(carrier + Vector3.UP * 0.04)
	game.actors._place_world(game.actors.antagonist, base)
	game.actors._face_at_spawn(game.actors.antagonist, carrier)
	game.pursuit._stop()
	for i in 35:
		await physics_frame
	if game.mission.finished or not game.pursuit.seeing_player():
		errors.append("fixture didn't establish uncaught, visible active carrier before model decision")
		return
	var id: int = int(model_reply.id)
	game.pursuit.requested = id
	game._receive({"packet": {"role": "B"}, "meta": {"round": game._round}, "id": id}, model_reply.result)
	for i in 200:
		if not game.playing:
			break
		await physics_frame
	var caught: Dictionary = game.pursuit.receipt().capture
	if game.mission.end_reason != "player_caught" or caught.is_empty():
		errors.append("model guard didn't lead to a measured physical capture")
	print("MODEL_CONTACT_REPLAY ", JSON.stringify({"model_seed": model_reply.result.seed, "source_plan": id,
		"distance_start_m": base.distance_to(carrier), "contact": caught}))


func _verify_fixture(game: Node) -> void:
	game._session_time = 119.95
	var first: Vector3 = game.actors.antagonist.global_position
	for i in 30:
		await physics_frame
	if game._session_time <= 120.0 or not game.playing or game.mission.finished:
		errors.append("round expired without a gameplay outcome")
	if game.actors.antagonist.global_position.distance_to(first) > 0.08:
		errors.append("B moved without a model step")
	var job := {"packet": {"role": "B"}, "meta": {"round": game._round}, "id": 1}
	game.pursuit.requested = 1
	game._receive(job, {"plan": {"goal": "fixture", "steps": [
		{"op": "go", "at": "market", "when": "always"},
		{"op": "pursue", "at": "carrier", "when": "lost"}]}})
	for i in 75:
		await physics_frame
	if game.actors.antagonist.global_position.distance_to(first) < 0.6:
		errors.append("model route did not move body")
	if not game.trace.any(func(row: Dictionary) -> bool:
		return row.get("event") == "model_step" and row.get("plan") == 1 and row.get("target") == "market"):
		errors.append("runtime did not execute exact plan step")
	if not game.trace.any(func(row: Dictionary) -> bool: return row.get("event") == "model_step_rejected"):
		errors.append("invalid optional command did not get a rejection receipt")
	var npc: Dictionary = game.actors.pedestrians[0]
	var origin: Vector3 = npc.body.global_position
	game.actors._place_world(game.actors.antagonist, origin + Vector3(0.30, 0, 0))
	await physics_frame
	var crowd := {"packet": {"role": "crowd", "event": "public cue", "area": "entry",
		"witnesses": [{"id": npc.routine, "can_report": true}]},
		"meta": {"round": game._round, "origin": origin, "t": game._session_time}, "id": 2}
	game._receive(crowd, {"plan": {"goal": "fixture", "steps": [{"op": "report", "by": npc.routine}]}})
	if not game.trace.any(func(row: Dictionary) -> bool: return row.kind == "witness_heard_by_B"):
		errors.append("eligible model-authored witness report did not reach B")
	game.begin("cold", "capture")
	game.pursuit.requested = 1
	game._receive(job, {"plan": {"steps": [{"op": "go", "at": "exit", "when": "always"}]}})
	if game.pursuit.intent != "" or not game.trace.is_empty():
		errors.append("previous-round reply applied after reset")


func _verify_blocked(game: Node) -> void:
	game.begin("cold", "capture")
	var body: CharacterBody3D = game.actors.antagonist
	var origin := body.global_position
	var walls: Array[StaticBody3D] = []
	for offset: Vector3 in [Vector3.LEFT, Vector3.RIGHT, Vector3.BACK, Vector3.FORWARD]:
		var obstacle := StaticBody3D.new()
		var hitbox := CollisionShape3D.new()
		var shape := BoxShape3D.new()
		shape.size = Vector3(0.09, 2.0, 0.84) if offset.x != 0 else Vector3(0.84, 2.0, 0.09)
		hitbox.shape = shape
		obstacle.add_child(hitbox)
		game.add_child(obstacle)
		obstacle.global_position = origin + offset * 0.40 + Vector3.UP
		walls.append(obstacle)
	await physics_frame
	game.pursuit.requested = 21
	game._receive({"packet": {"role": "B"}, "meta": {"round": game._round}, "id": 21},
		{"plan": {"goal": "fixture", "steps": [{"op": "go", "at": "market", "when": "always"}]}})
	for i in 165:
		await physics_frame
	var found: bool = game.trace.any(func(row: Dictionary) -> bool:
		return (row.get("event") == "model_step_result" and row.get("plan") == 21
			and row.step.result == "blocked" and float(row.step.metres) < 0.28))
	if not found or not game.pursuit._current.is_empty():
		errors.append("physical blockage did not stop the plan and produce an observation")
	var packet: Dictionary = game.pursuit.snapshot("blocked", "")
	if packet.recent_steps.is_empty() or packet.recent_steps[-1].result != "blocked":
		errors.append("blocked movement was not exposed to the next model request")
	for wall in walls:
		wall.queue_free()


func _observe_real(game: Node) -> void:
	var player := Drive.new(game, "careful")
	var movement_at_start: Vector3 = game.actors.antagonist.global_position
	var full := "--model-full" in OS.get_cmdline_user_args()
	# Stay briefly in the world; then run the same player driver as the demo's smoke.
	for frame in (3600 if full else 2300):
		if not game.playing:
			break
		if frame >= 330:
			player.act(frame - 330)
		await physics_frame
		var b: bool = game.trace.any(func(row: Dictionary) -> bool:
			return row.get("event") == "model_step" and row.get("op") in ["go", "watch", "pursue"])
		var crowd: bool = game.trace.any(func(row: Dictionary) -> bool:
			return row.kind == "model_step" and row.get("role") == "crowd" and row.get("op") != "ignore")
		if not full and frame > 1260 and b and crowd:
			break
	player.stop()
	var b_count: int = game.trace.filter(func(row: Dictionary) -> bool: return row.get("event") == "model_step").size()
	var crowd_count: int = game.trace.filter(func(row: Dictionary) -> bool:
		return row.kind == "model_step" and row.get("role") == "crowd" and row.get("op") != "ignore").size()
	if b_count == 0 or game.actors.antagonist.global_position.distance_to(movement_at_start) < 0.5:
		errors.append("no applied moving B plan in this live sample")
	if crowd_count == 0:
		errors.append("no applied visible crowd action in this live sample")
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--model-report="):
			game._save(arg.trim_prefix("--model-report="))
	var output: Array[Dictionary] = []
	for row: Dictionary in game.trace:
		if (row.get("event") in ["model_step", "sighted", "lost", "caught"] or row.kind in ["model_step", "witness_heard_by_B", "outcome"]
				or row.kind == "model_reply"):
			output.append(row)
	print("MODEL_PLAY_TRACE ", JSON.stringify({"b_steps": b_count, "crowd_steps": crowd_count,
		"winner": game.mission.winner, "trace": output}))
