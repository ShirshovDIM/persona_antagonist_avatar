extends "res://game.gd"
## Playable experiment: no old planner, no cloud, no automatic narrative fallback.
const ModelPursuit := preload("res://model_pursuit.gd")
const Jobs := preload("res://model_jobs.gd")
const EVENTS := {"near_crowd": 0, "sprinting": 1, "tagged": 3, "checkpoint": 3}
const LABELS := {"near_crowd": "a passerby approached", "sprinting": "someone sprinted past",
	"tagged": "public alarm at the workshop", "checkpoint": "a green light flashed at this checkpoint"}

var jobs := Jobs.new()
var local_calls := true
var _round := 0
var _last_request := -99.0
var _crowd_status := "живут своей жизнью"
var _b_status := "ждёт план"
var _clue := ""
var _clue_until := 0.0


func _ready() -> void:
	pursuit = ModelPursuit.new()
	add_child(jobs)
	jobs.reply.connect(_receive)
	# Keep the renderer from monopolizing the GPU shared with the local model.
	if not benchmark:
		Engine.max_fps = 60
	super._ready()
	brains.enabled = false
	if hud != null:
		hud.describe_experiment("Кто идёт следом?", "Возьмите метку в мастерской и успейте к диспетчеру. Жители что-то замечают, а B выбирает, где ждать. Для первого прохода оставьте F1 выключенной.")


func available_cases() -> Dictionary:
	return {"capture": ["Перехват · Qwen локально",
		"Шкаф → площадь или двор → диспетчер. B и жители получают планы от Qwen, обычные прогулки идут своим ходом. Повтор R: та же карта, новая выборка. F1: решения, F2: сохранить журнал."]}


func round_time_limit() -> float:
	return 0.0


func select_profile() -> void:
	_round += 1
	jobs.reset()
	super.select_profile()


func begin(profile: String, _scenario: String = "capture") -> void:
	_round += 1
	jobs.reset()
	_last_request = -99.0
	_crowd_status = "живут своей жизнью"
	_b_status = "ждёт план"
	_clue = ""
	_clue_until = 0.0
	super.begin(profile, "capture")


func _unhandled_input(event: InputEvent) -> void:
	if (event is InputEventKey and event.pressed and not event.echo
			and event.physical_keycode == KEY_R and mission.finished):
		begin(mission.profile, "capture")
		return
	if event is InputEventKey and event.pressed and not event.echo and event.physical_keycode == KEY_F2:
		_save()
		_note = "Журнал сохранён: user://model-play-latest.json"
		_paint()
		return
	super._unhandled_input(event)


func ask_b(event: String) -> void:
	if not playing or not local_calls:
		return
	if (_session_time - _last_request < 0.85 and event not in ["alarm", "witness", "blocked"]
			or pursuit.requested >= 0 and event in ["needs_plan", "search_update"]):
		return
	var clue := _clue if _session_time < _clue_until else ""
	var packet: Dictionary = pursuit.snapshot(event, clue)
	var priority := 5 if event in ["alarm", "contact", "lost", "witness", "blocked"] else 2
	var id := jobs.submit(packet, {"round": _round}, priority)
	if id >= 0:
		pursuit.requested = id
		_last_request = _session_time
		_b_status = "Qwen обдумывает ход"
		_record("model_request", {"role": "B", "id": id, "input": packet})


func _crowd(event: String, pos: Vector3) -> void:
	if not EVENTS.has(event):
		return
	var candidates: Array = []
	var watcher: RefCounted = actors._civic
	for info: Dictionary in watcher.witnesses(pos):
		if not watcher._can_notice(info, event, pos):
			continue
		candidates.append({"id": str(info.routine), "character": str(info.kind),
			"metres": roundi(info.body.global_position.distance_to(pos)), "can_report": _can_report(info.body)})
	if candidates.is_empty() or not local_calls:
		return
	var packet := {"role": "crowd", "event": LABELS[event], "area": district.layout.zone_at(pos),
		"witnesses": candidates}
	var importance := int(EVENTS[event])
	var priority := 3 if importance >= 3 else importance
	var id := jobs.submit(packet, {"round": _round, "event": event, "origin": pos, "t": _session_time}, priority)
	if id >= 0:
		_crowd_status = "Qwen: местная реакция в очереди"
		_record("model_request", {"role": "crowd", "id": id, "input": packet})


func _receive(job: Dictionary, result: Dictionary) -> void:
	if not playing or int(job.meta.round) != _round:
		return
	var role: String = job.packet.role
	var id: int = job.id
	if role == "B":
		if pursuit.requested != id:
			# The opening strategy doesn't assert a live contact. Until B has any
			# plan, it may run while a newer request about the alarm is pending.
			if not pursuit.intent.is_empty() or job.packet.get("event") != "initiative":
				_record("model_discard", {"role": role, "id": id, "reason": "superseded"})
				return
		else:
			pursuit.requested = -1
	var step_plan: Variant = result.get("plan")
	var applied := false
	var receipt := {"kind": "model_reply", "time": _session_time, "role": role,
		"id": id, "applied": false, "result": result}
	trace.append(receipt)
	if step_plan is Dictionary:
		if role == "B":
			applied = pursuit.accept(id, step_plan)
			_b_status = _readable_plan(pursuit.display_steps()) if applied else "ход не принят"
		elif Time.get_ticks_msec() - int(job.get("queued", Time.get_ticks_msec())) <= 14000:
			applied = _crowd_execute(job, step_plan)
			_crowd_status = str(step_plan.get("goal", "")).left(72) if applied else "событие уже прошло"
		else:
			_crowd_status = "ответ опоздал"
	elif role == "B":
		_b_status = "нет ответа; новый ход не задан"
	else:
		_crowd_status = "нет ответа; обычные дела"
	receipt.applied = applied
	_paint()


func _readable_plan(steps: Array) -> String:
	var lines := PackedStringArray()
	var names := {"market": "рынок", "yard": "двор", "entry": "вход", "exit": "диспетчерская",
		"cabinet": "мастерская", "here": "здесь", "last": "последний след", "carrier": "носитель"}
	for step: Dictionary in steps:
		var verb: String = {"go": "идти", "watch": "ждать", "pursue": "догонять"}.get(step.op, step.op)
		var predicate: String = {"sight": " при видимости", "lost": " при потере"}.get(step.when, "")
		lines.append("%s: %s%s" % [verb, names.get(step.at, step.at), predicate])
	return " · ".join(lines)


func _crowd_execute(job: Dictionary, plan: Dictionary) -> bool:
	var steps: Variant = plan.get("steps")
	if not steps is Array or steps.size() < 1 or steps.size() > 2:
		return false
	var eligible := {}
	for value: Dictionary in job.packet.witnesses:
		eligible[value.id] = value
	var assigned := {}
	for step: Variant in steps:
		if (not step is Dictionary or step.get("by") not in eligible or step.by in assigned
				or step.get("op") not in ["watch", "yield", "leave", "ignore", "report"]):
			return false
		assigned[step.by] = true
	var any := false
	var origin: Vector3 = job.meta.origin
	var watcher: RefCounted = actors._civic
	for step: Dictionary in steps:
		for info: Dictionary in actors.pedestrians:
			if info.routine != step.by:
				continue
			var pos: Vector3 = info.body.global_position
			if pos.distance_to(origin) > 10.0 or not actors._clear(pos, origin, 1.35):
				break
			var op: String = step.op
			if op == "report" and (not eligible[step.by].can_report or not _can_report(info.body)):
				break
			if op != "ignore":
				watcher._notice(info, "capture", "model_cue", origin, op, 3)
				actors.crowd_action = CIVIC.CHANNEL[op]
			_record("model_step", {"role": "crowd", "plan": job.id, "op": op, "by": step.by})
			any = true
			if op == "report":
				_clue = "%s: %s in %s" % [step.by, job.packet.event, job.packet.area]
				_clue_until = _session_time + 18.0
				_record("witness_heard_by_B", {"plan": job.id, "clue": _clue})
				ask_b("witness")
			break
	return any


func _can_report(body: CharacterBody3D) -> bool:
	var at := body.global_position
	var b: Vector3 = actors.antagonist.global_position
	return at.distance_to(b) <= 5.5 and actors._clear(at, b, 1.30)


func _paint() -> void:
	if not benchmark and playing and hud != null:
		var show := hud._diagnostics
		brains.status["crowd"] = _crowd_status if show else "местная реакция"
		pursuit.public_line = "B · %s" % _b_status if show else ""
	super._paint()


func _record(kind: String, details: Dictionary) -> void:
	var row := {"kind": kind, "time": _session_time}
	row.merge(details)
	trace.append(row)


func resolve_round() -> void:
	super.resolve_round()
	jobs.reset()
	if not benchmark:
		_save()


func _save(path: String = "user://model-play-latest.json") -> void:
	var handle := FileAccess.open(path, FileAccess.WRITE)
	if handle != null:
		handle.store_string(JSON.stringify({"seed": district.layout.seed_value,
			"round": _round, "winner": mission.winner, "trace": trace}, "  "))
