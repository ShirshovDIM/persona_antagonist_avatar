extends Node3D

const District := preload("res://district.gd")
const Player := preload("res://player.gd")
const Actors := preload("res://actors.gd")
const Brains := preload("res://brains.gd")
const Mission := preload("res://mission.gd")
const Contest := preload("res://contest.gd")
const Pursuit := preload("res://pursuit.gd")
const Hud := preload("res://hud.gd")
const Stations := preload("res://stations.gd")
const CIVIC := preload("res://crowd_scenarios.gd")
const ZONES := {"entry":"въезд", "avenue":"жилая улица", "court":"рынок", "service":"дворы и мастерские", "exit":"диспетчерская"}
const PURSUIT_END := {"player_caught":"Антагонист догнал вас и забрал активную метку до передачи диспетчеру.",
	"trail_filed":"Антагонист лично увидел, где появился ваш штамп, и первым зарегистрировал этот адрес."}
const PLAYER_END := {"player_escaped":"Вы удержали метку и добрались до диспетчера до перехвата.",
	"trail_delivered":"Ваш конверт принят раньше, чем Антагонист смог предъявить улику.", "original_delivered":"Ваш подлинник зарегистрирован первым.",
	"original_countersigned":"Два независимых журнала заверили ваш подлинник. Его приняли раньше версии соперника.",
	"accounts_matched":"Вы сверили рассказы двух жильцов раньше Антагониста.",
	"signal_received":"Ваш сигнал принят на парной линии первым."}
var district := District.new()
var player := Player.new()
var actors := Actors.new()
var brains := Brains.new()
var mission := Mission.new()
var contest := Contest.new()
var pursuit := Pursuit.new()
var hud: Hud
var benchmark := false
var seed_override := -1
var playing := false
var trace: Array[Dictionary] = []
var recoveries := 0
var _crowd_cache := {}
var _stations := {}
var _session_time := 0.0
var _sensor := 0.0
var _next_street := 0.0
var _visible := false
var _observed := Vector3.ZERO
var _last_safe := Vector3.ZERO
var _near := 0
var _was_running := false
var _had_crowd := false
var _interact_pending := false
var _object_pending := false
var _settled := false
var _note := ""
var _click: AudioStreamPlayer


func _ready() -> void:
	district.logic_only = benchmark
	district.configure(_choose_seed())
	district.name = "District"
	player.name = "Runner"
	actors.name = "People"
	add_child(district)
	add_child(player)
	player.bind_district(district)
	add_child(actors)
	actors.build(district)
	brains.offline_only = benchmark and "--contest-live" not in OS.get_cmdline_user_args()
	add_child(brains)
	_build_stations()
	player.interact_requested.connect(func() -> void: _interact_pending = true)
	brains.decided.connect(_decision)
	if benchmark:
		player.scripted_walk = true
		return
	hud = Hud.new()
	add_child(hud)
	player.camera_mode_changed.connect(hud.show_camera_mode)
	hud.show_camera_mode(player.camera_mode)
	_prepare_audio()
	hud.offer(Mission.PROFILES, available_cases())
	hud.set_map(district.layout.seed_value, district.has_local_art(), district.has_city_art())
	hud.attach_city(district.layout)
	hud.new_map.connect(_rebuild)
	hud.play.connect(begin)
	hud.restart.connect(select_profile)
	brains.updated.connect(_paint)
	select_profile()
	var args := OS.get_cmdline_user_args()
	for arg in args:
		if arg.begins_with("--capture="):
			_snapshot.call_deferred(arg.trim_prefix("--capture="), "--menu" in args, "--atlas" in args)
	if "--smoke" in args or "--smoke-live" in args:
		var smoke: Node = load("res://tests/smoke.gd").new()
		add_child(smoke)
		smoke.call_deferred("run", self, "--smoke-live" in args)


func available_cases() -> Dictionary:
	return Mission.CASES


func round_time_limit() -> float:
	return 120.0


func _choose_seed() -> int:
	if seed_override >= 0: return seed_override
	var tree := get_tree()
	if tree.has_meta("fb_next_seed"):
		var selected := int(tree.get_meta("fb_next_seed"))
		tree.remove_meta("fb_next_seed")
		return selected
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--seed=") and arg.trim_prefix("--seed=").is_valid_int():
			return clampi(arg.trim_prefix("--seed=").to_int(), 0, 2147483647)
	return 1703 if "--smoke" in OS.get_cmdline_user_args() else randi_range(0, 2147483647)


func _rebuild(requested: int) -> void:
	var chosen := requested if requested >= 0 else randi_range(0,2147483646)
	if requested < 0 and chosen == district.layout.seed_value: chosen += 1
	get_tree().set_meta("fb_next_seed", chosen)
	get_tree().call_deferred("reload_current_scene")


func _place_player() -> void:
	_last_safe = district.layout.anchor("entry") + Vector3.UP * 0.04
	var facing: Vector3 = district.layout.anchor_facing("entry")
	player.spawn_at(_last_safe, atan2(-facing.x, -facing.z))
	recoveries = 0


func select_profile() -> void:
	playing = false
	player.set_courier_tag("hidden")
	player.controls = false
	_place_player()
	mission.reset("cold")
	actors.reset()
	brains.reset()
	_note = ""
	if not benchmark:
		hud.show_start()
		hud.hint("")


func begin(profile: String, scenario: String = "record") -> void:
	playing = false
	mission.reset(profile, scenario)
	player.set_courier_tag("hidden")
	# A tag is an interaction between two moving bodies. Finish the carrier's real
	# slide first; actors.tick then moves B, and pursuit measures their SAME tick.
	# Otherwise a just-vacated position could contribute to the contact timer.
	player.process_physics_priority = process_physics_priority - 1 if mission.id == "capture" else process_physics_priority
	trace.clear()
	_crowd_cache.clear()
	brains.reset()
	actors.reset(mission.profile)
	_place_player()
	_session_time = 0
	_sensor = 0.0
	_next_street = 0.0
	_settled = false
	_visible = false
	_near = 0
	_observed = Vector3.ZERO
	_was_running = false
	_had_crowd = false
	_interact_pending = false
	_object_pending = false
	playing = true
	player.engage()
	if not benchmark: hud.show_game()
	if is_pursuit():
		contest.done = true
		contest.target = ""
		contest.receipts.clear()
		pursuit.reset(self, mission.profile, mission.id)
		_note = "Диспетчер: метку принимаю лично." if mission.id=="capture" else "Пункт штампа выбираете вы. В конверте его не видно."
	else:
		pursuit.done = true
		contest.reset(self, mission.profile, mission.id)
		_note = "По районной связи: «%s»" % contest.card.line
	_paint()


func _unhandled_input(event: InputEvent) -> void:
	if benchmark or not (event is InputEventKey and event.pressed and not event.echo): return
	match event.physical_keycode:
		KEY_R:
			if playing: begin(mission.profile, mission.id)
			else: select_profile()
		KEY_N: select_profile()
		KEY_F: _object_pending = playing
		KEY_TAB:
			if playing: hud.toggle_map()
		KEY_F1:
			if playing: hud.toggle_diagnostics()


func _physics_process(delta: float) -> void:
	if not playing: return
	_session_time += delta
	var pos := player.global_position
	if player.is_on_floor() and district.layout.contains(pos):
		_last_safe = pos + Vector3.UP * 0.04
	elif pos.y < district.layout.floor_y(pos.x, pos.z) - 1.8:
		player.spawn_at(_last_safe, player.rotation.y)
		recoveries += 1
	_sensor -= delta
	if _sensor <= 0.0:
		_sensor = 0.22
		_senses()
		_paint()
	if is_pursuit(): actors.tick(delta, pursuit.observed_feet(), pursuit.seeing_player())
	else: actors.tick(delta, _observed, _visible)
	if _object_pending:
		_object_pending = false
		object_plan()
	if _interact_pending:
		_interact_pending = false
		perform()
	if mission.finished: return
	var listening := mission.holding_at_station()
	var station := mission.hold_site()
	var result := mission.tick(delta, listening and _can_use(station, 2.45),
		mission.witness_in_progress() and actors.crowd_fact(pos))
	if result != "":
		trace.append({"kind":"mission", "event":result, "time":_session_time, "target":station, "at":player.global_position})
		if is_pursuit(): pursuit.observed_player_use(result,station)
		_note = {"imprint_done":"Штамп готов. До диспетчерской конверт несёте сами.",
			"imprint_interrupted":"Оттиск не проявился. Вы можете сменить пункт.","testimony":"Рассказ записан. Теперь проверьте его по другому адресу.",
			"interrupted":"Связь прервалась. Первого свидетеля придётся вызвать снова.",
			"expired":"Окно закрылось. Линию можно открыть заново."}.get(result, "")
		_paint()
	if is_pursuit(): pursuit.tick(delta)
	else: contest.tick(delta)
	var limit := round_time_limit()
	if playing and limit > 0.0 and _session_time >= limit:
		if mission.finish("", "time_limit"): resolve_round()


func _senses() -> void:
	var pos := player.global_position
	_visible = actors.glance(pos)
	if _visible:
		_observed = pos
		if not is_pursuit(): contest.observe(zone())
	_near = actors.near(pos)
	if _near > 0 and _session_time >= _next_street:
		if player.sprinting and not _was_running:
			_crowd("sprinting", pos)
			_next_street = _session_time + 4.0
		elif not _had_crowd:
			_crowd("near_crowd", pos)
	_had_crowd = _near > 0
	_was_running = player.sprinting


func _can_use(point: String, limit: float) -> bool:
	if not _stations.has(point): return false
	var pos := player.global_position
	if pos.distance_squared_to(district.layout.anchor(point)) >= limit * limit: return false
	var sight := PhysicsRayQueryParameters3D.create(pos + Vector3.UP * 1.13, _stations[point].use, 1)
	return get_world_3d().direct_space_state.intersect_ray(sight).is_empty()


func closest() -> String:
	var best := ""
	var gap := 2.05
	for key: String in Mission.POINT_IDS:
		if _can_use(key, gap):
			best = key
			gap = player.global_position.distance_to(district.layout.anchor(key))
	return best


func perform() -> String:
	if not playing: return ""
	var station := closest()
	var result := mission.interact(station)
	if result.is_empty(): return ""
	var event: String = result.event
	if event.is_empty(): return ""
	if mission.id == "capture":
		if event == "tagged": player.set_courier_tag("blank")
		elif event == "checkpoint": player.set_courier_tag("numbered")
	_note = result.line
	trace.append({"kind":"mission","event":event,"target":station,"case":mission.id,
		"at":player.global_position,"time":_session_time})
	if _click != null: _click.play()
	if mission.finished:
		resolve_round()
	else:
		if is_pursuit():
			pursuit.observed_player_use(event,station)
		elif actors.glance(player.global_position):
			contest.observe(zone())
			contest.noticed_filing(station)
		_crowd(event, player.global_position)
		_paint()
	return event


func object_plan() -> bool:
	if not playing or is_pursuit() or not contest.can_object() or not _can_use(contest.target, 2.05): return false
	var challenged := contest.target
	if not contest.object_here(challenged): return false
	_note = "Возражение зарегистрировано. Антагонисту придётся менять адрес."
	_crowd("signal", player.global_position)
	_paint()
	return true


func zone() -> String:
	return district.layout.zone_at(player.global_position)


func is_pursuit() -> bool:
	return mission.id in ["capture","trail"]


func active_board_target() -> String:
	return pursuit.target if is_pursuit() else contest.target


func request_pursuit_plan(choices: Array, preferred: String, generation: int, event: String) -> void:
	if not playing or not brains.enabled or not is_pursuit() or choices.is_empty(): return
	var feet: Vector3 = actors.antagonist.global_position
	brains.submit({"version":3,"role":"antagonist","profile":mission.profile,"mission":mission.id,
		"state":pursuit.state,"event":event,"zone":district.layout.zone_at(feet),
		"near_count":clampi(actors.near(feet),0,12),"seen":pursuit.seeing_player(),
		"choices":choices,"preferred":preferred,"_epoch":generation})


func _packet(role: String, event: String, zone_id: String, people: int, choices: Array, preferred: String) -> Dictionary:
	return {"version":2, "role":role, "profile":mission.profile if role == "antagonist" else "public",
		"mission":mission.id, "stage":contest.stage if role == "antagonist" else 0, "event":event,
		"zone":zone_id,"near_count":clampi(people,0,12),
		"seen":_visible if role == "antagonist" else false, "sprinting":player.sprinting and (role == "crowd" or _visible),
		"choices":choices, "preferred":preferred}


func request_plan(choices: Array, preferred: String, generation: int, trigger: String) -> void:
	if not brains.enabled or not playing or choices.is_empty(): return
	var pos: Vector3 = actors.antagonist.global_position
	var packet := _packet("antagonist", trigger, district.layout.zone_at(pos), actors.near(pos), choices, preferred)
	packet["last_public_use"] = contest.seen_filing
	packet["travel"] = contest.trip.duplicate()
	packet["_epoch"] = generation
	brains.submit(packet)


func _crowd(event: String, pos: Vector3) -> void:
	if not CIVIC.MAP[mission.id].has(event) or actors.near(pos) == 0: return
	var modes: Array[String] = []
	for intent: String in CIVIC.MAP[mission.id][event]:
		var mode: String = CIVIC.CHANNEL[intent]
		if mode not in modes: modes.append(mode)
	var key := "%s:%s" % [event, district.layout.zone_at(pos)]
	var prior: Dictionary = _crowd_cache.get(key,{})
	var choice := str(prior.action) if not prior.is_empty() and float(prior.until) >= _session_time and prior.action in modes else ""
	var hit := actors.crowd_event(mission.id, event, pos, choice)
	trace.append({"kind":"crowd","event":event,"affected":hit,"time":_session_time,"source":("local" if choice.is_empty() else Brains.MODELS.crowd)})
	if not brains.enabled or modes.is_empty(): return
	var packet := _packet("crowd", event, district.layout.zone_at(pos), actors.near(pos), modes, modes[0])
	packet.merge({"_origin":pos, "_time":_session_time})
	brains.submit(packet)


func _decision(packet: Dictionary, action: String, source: String) -> void:
	if not playing or mission.finished: return
	var applied := false
	if packet.role == "antagonist":
		if packet.get("version",2) == 3:
			if is_pursuit() and packet.get("_epoch",-1)==pursuit.epoch:
				applied = pursuit.apply_choice(action,source,packet.event)
		elif not is_pursuit() and packet.get("_epoch",-1) == contest.epoch:
			applied = contest.apply_choice(action, source, packet.event)
	else:
		var at: Vector3 = packet._origin
		if source == Brains.MODELS.crowd:
			_crowd_cache["%s:%s" % [packet.event,packet.zone]] = {"action":action,"until":_session_time+16.0}
		if _session_time - float(packet._time) <= 2.1 and actors.near(at) > 0:
			applied = actors.crowd_event(mission.id, packet.event, at, action) > 0
	trace.append({"kind":"decision","role":packet.role,"source":source,"applied":applied,
		"action":action,"event":packet.event,"time":_session_time})


func on_ant_work(site: String, label: String) -> void:
	_note = "По районной связи: %s — %s." % [Mission.PLACE.get(site, site),label]
	if mission.profile != "irony": _crowd("ant_present", district.layout.anchor(site))


func resolve_round() -> void:
	if _settled or not mission.finished: return
	_settled = true
	playing = false
	player.test_direction = Vector3.ZERO
	player.controls = false
	trace.append({"kind":"outcome","winner":mission.winner,"reason":mission.end_reason,
		"goal":(pursuit.goal_id() if is_pursuit() else contest.card.reason),"time":_session_time})
	if benchmark: return
	var line := str(PLAYER_END.get(mission.end_reason,"Никто не успел закончить своё дело."))
	if mission.winner=="antagonist": line = str(PURSUIT_END.get(mission.end_reason,"Перехват")) if is_pursuit() else str(contest.card.ending)
	var title := "Антагонист успел первым" if mission.winner == "antagonist" else ("Вы успели первым" if mission.winner == "player" else "Время вышло")
	hud.hint("")
	if mission.end_reason == "player_caught": title = "Вас поймали"
	elif mission.end_reason == "trail_filed": title = "Ваш маршрут раскрыт"
	elif mission.end_reason == "player_escaped": title = "Метка у диспетчера"
	elif mission.end_reason == "trail_delivered": title = "Конверт доставлен"
	hud.show_end(line,title)


func _paint() -> void:
	if benchmark or not playing: return
	var places := mission.next_points()
	var crowd := {"flow":"идут по своим делам","pause":"прислушиваются","part":"освобождают дорогу",
		"cluster":"собираются у события","disperse":"расходятся"}
	hud.display(mission.objective(), "Квартал %d · %s" % [district.layout.seed_value, ZONES.get(zone(),zone())],
		(pursuit.public_line if is_pursuit() else contest.public_line()), "Прохожие: %s · %s" % [crowd.get(actors.crowd_action,"на улице"),brains.status.get("crowd","")])
	hud.feedback(_note)
	var point := closest()
	var hint := "E · %s" % Mission.PLACE[point] if point in places else ""
	if not is_pursuit() and contest.can_object() and point == contest.target:
		hint += ("     " if hint != "" else "") + "F · оспорить этот адрес (один раз)"
	hud.hint(hint)
	hud.street_state(player.global_position, player.rotation.y, places, active_board_target(), not is_pursuit() and contest.can_object())
	for key: String in _stations:
		var active := key in places
		_stations[key].label.modulate = Color("#ffe4b9") if active else Color("#becec3")
		_stations[key].pip.material_override.emission_energy_multiplier = 1.1 if active else 0.14


func _build_stations() -> void:
	for key: String in Mission.POINT_IDS:
		_stations[key] = Stations.build(self,district.layout,key,district.layout.anchor(key),Mission.PLACE[key])


func _prepare_audio() -> void:
	if DisplayServer.get_name() == "headless": return
	var ambient := _audio("res://art_local/town_evening.ogg",-28.0)
	if ambient != null and ambient.stream is AudioStreamOggVorbis:
		ambient.stream.loop = true
		ambient.play()
	_click = _audio("res://art_local/panel_click.ogg",-18.0)


func _audio(path: String, volume: float) -> AudioStreamPlayer:
	if not ResourceLoader.exists(path): return null
	var voice := AudioStreamPlayer.new()
	voice.stream = load(path)
	voice.volume_db = volume
	add_child(voice)
	return voice


func _snapshot(path: String, menu: bool, atlas: bool) -> void:
	if DisplayServer.get_name() == "headless": return
	player.scripted_walk = true
	if not menu:
		begin("proof","witness")
		if atlas: hud.toggle_map()
	await get_tree().create_timer(1.2).timeout
	await RenderingServer.frame_post_draw
	var err := get_viewport().get_texture().get_image().save_png(path)
	print("DEMO capture: ",err)
	get_tree().quit(int(err != OK))
