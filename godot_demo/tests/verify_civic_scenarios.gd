extends SceneTree
## Actual district and capsules. No game services or model calls.

const District := preload("res://district.gd")
const Actors := preload("res://actors.gd")
const Player := preload("res://player.gd")
const Mission := preload("res://mission.gd")
const Stations := preload("res://stations.gd")
const EXPECTED := {"collect": 4.25, "present": 4.35, "verify": 4.15, "appeal": 3.85, "file": 4.65, "dispatch": 4.75}
const CENSUS_SECONDS := 90
const CENSUS_STEP_SECONDS := 2
const RELAY_SITES := ["cabinet", "exit"]
const HANDOFF_REACH := 2.95
var _district: Node3D
var _actors: Node3D
var _errors: Array[String] = []
var _report := {}


func _initialize() -> void:
	call_deferred("_run")


func _run() -> void:
	var args := OS.get_cmdline_user_args()
	var seed_id := 1703
	var probes := PackedStringArray()
	for arg in args:
		if arg.begins_with("--civic-seed="):
			seed_id = int(arg.trim_prefix("--civic-seed="))
		elif arg.begins_with("--civic-relay-probe="):
			probes = arg.trim_prefix("--civic-relay-probe=").split(",", false)
	_district = District.new()
	_district.configure(seed_id)
	root.add_child(_district)
	var stations := Node3D.new()
	root.add_child(stations)
	for key in Mission.POINT_IDS:
		Stations.build(stations, _district.layout, key, _district.layout.anchor(key), Mission.PLACE[key])
	_actors = Actors.new()
	root.add_child(_actors)
	_actors.build(_district)
	await _frames(12)
	if not probes.is_empty():
		var attempts: Array[Dictionary] = []
		for spec: String in probes:
			var parts := spec.split(":", false)
			if parts.size() not in [2, 3] or parts[0] not in RELAY_SITES or not parts[1].is_valid_float() \
					or float(parts[1]) < 0.0 or float(parts[1]) > CENSUS_SECONDS or (parts.size() == 3 and parts[2] not in ["pause", "part"]):
				_expect(false, "invalid civic probe: " + spec)
				continue
			var requested := parts[2] if parts.size() == 3 else ""
			attempts.append(await _relay_attempt(parts[0], roundi(float(parts[1]) * Engine.physics_ticks_per_second), requested))
		_report["relay_probes"] = attempts
	elif "--civic-relay-discover" in args:
		await _relay_census()
	else:
		if "--civic-relay-census" in args:
			await _relay_census()
		await _witness()
		await _relay()
		await _passing()
		await _shift_starts()
		await _ant_movement()
	var payload := {"seed": _district.layout.seed_value, "operations": _report, "errors": _errors}
	for arg in args:
		if arg.begins_with("--civic-report="):
			var file := FileAccess.open(arg.trim_prefix("--civic-report="), FileAccess.WRITE)
			if file:
				file.store_string(JSON.stringify(payload, "\t"))
			else:
				_expect(false, "civic report could not be written")
	print("CIVIC REPORT ", JSON.stringify(payload))
	quit(int(not _errors.is_empty()))


func _witness() -> void:
	_actors.reset()
	await _frames(20)
	var origin: Vector3 = _district.layout.anchor("panel")
	var outsiders := _non_witnesses(origin)
	_expect(outsiders.size() >= 1, "fixture must include invisible or distant residents")
	var before := _positions()
	var count: int = _actors.crowd_event("witness", "signal", origin)
	_expect(count > 0 and count < _actors.pedestrians.size(), "the signal should be local")
	_expect(not _actors.crowd_fact(origin), "hearing a cue cannot precreate a statement")
	var reporter := _member("remember")
	_expect(not reporter.is_empty(), "no eligible witness offered testimony")
	var fact_at := -1.0
	for i in range(212):
		await _frames(1)
		if fact_at < 0.0 and _actors.crowd_fact(origin):
			fact_at = float(i + 1) / Engine.physics_ticks_per_second
	var status: Dictionary = _actors.crowd_status()
	var marked: bool = _actors.crowd_fact(origin)
	var label: bool = _showing("могу подтвердить")
	_expect(marked and status.counts.remembered == 1, "witness must stop, then leave exactly one reachable statement")
	_expect(fact_at > 0.0 and fact_at < 2.2, "witness's bonus arrived after the actual interview window")
	_expect(label, "testimony has no readable world label")
	for i: int in outsiders:
		var info: Dictionary = _actors.pedestrians[i]
		_expect(info.phase == "routine" and info.event.is_empty(), "remote resident learned the hidden cue")
	var routine_movers := 0
	for i: int in outsiders:
		if _gap(before[i], _actors.pedestrians[i].body.global_position) > 0.6:
			routine_movers += 1
	_expect(routine_movers > 0, "unaffected residents stopped living their routines")
	if not reporter.is_empty():
		_expect(reporter.gait_samples.has("cluster") and reporter.gait_samples.cluster.idle > 12,
			"witness did not actually hold still for testimony")
	_report["witness"] = {"visible_receivers": count, "unaffected_moving": routine_movers,
		"ready_fact": marked, "fact_after_s": snappedf(fact_at, 0.01), "readable_label": label, "counts": status.counts}
	await _frames(940)
	_expect(not _actors.crowd_fact(origin), "a stale fact stayed permanently visible")


func _relay() -> void:
	var rate := Engine.physics_ticks_per_second
	var alone := await _relay_attempt("cabinet", roundi(0.3 * rate))
	_expect(alone.visible_receivers == 1, "opening the workshop alone should attract just one observer")
	_expect(alone.counts.offered == 0 and alone.counts.accepted == 0 and alone.ack_contact.is_empty(),
		"the isolated workshop observer handed a mark to nobody")
	_expect(alone.holding_label_ids.size() == 1 and alone.holding_label_peak == 1 and alone.holding_label_frames > 0,
		"the lone observer must display exactly one 'У меня отметка' label")
	_expect(not alone.sender_text and not alone.ack_text, "an isolated observer announced a transfer without a counterpart")
	# Named site/time were selected from a bounded passive census, not a synthetic pair.
	var contact := await _relay_attempt("cabinet", 78 * rate)
	_verify_relay_contact(contact)
	_report["relay"] = {"alone": alone, "contact": contact}
	if "--civic-relay-census" not in OS.get_cmdline_user_args():
		return
	var dispatcher := await _relay_attempt("exit", 82 * rate)
	_verify_relay_contact(dispatcher)
	# Same scheduled people give us the counterfactual: default queue vs legal listen.
	var routine := await _relay_attempt("exit", 18 * rate)
	_expect(routine.visible_receivers == 2 and routine.counts.offered == 0 and routine.counts.accepted == 0
		and _had_relay_intent(routine, 3, "queue"), "crowded counterfactual no longer reflects its default queue")
	var preferred := await _relay_attempt("exit", 18 * rate, "pause")
	_expect(_had_relay_intent(preferred, 3, "listen"), "the same natural resident did not choose to listen")
	_verify_relay_contact(preferred)
	_report["relay"]["dispatcher_default"] = dispatcher
	_report["relay"]["same_time_default"] = routine
	_report["relay"]["same_time_pause"] = preferred
	_report["relay"]["neighbouring_attempts"] = [
		await _relay_attempt("cabinet", 20 * rate), await _relay_attempt("exit", 12 * rate, "pause")]


func _verify_relay_contact(contact: Dictionary) -> void:
	var label := "%s at %.2fs" % [contact.site, contact.cue_at_s]
	_expect(contact.visible_receivers == 2, label + " lost its two natural observers")
	_expect(contact.counts.offered == 1 and contact.counts.accepted == 1 and contact.delivery_label,
		label + " never produced one physical offer and acknowledgement")
	_expect(not contact.offer_contact.is_empty() and not contact.ack_contact.is_empty(),
		label + " transfer trace lacks participant positions")
	if not contact.ack_contact.is_empty():
		var sender: int = contact.ack_contact.sender
		var receiver: int = contact.ack_contact.receiver
		_expect(sender in contact.delivery_people.sender_ids and receiver in contact.delivery_people.receiver_ids,
			"the measured pair did not display both world labels")
		_expect(contact.before_signal.physical_pairs.any(func(pair: Dictionary) -> bool:
			return pair.lead == sender and pair.other == receiver), "the participants were not in natural local contact before the cue")
	for stage: Dictionary in [contact.offer_contact, contact.ack_contact]:
		if stage.is_empty():
			continue
		_expect(stage.los and stage.grounded and stage.distance_m <= HANDOFF_REACH and stage.sender != stage.receiver,
			"handoff broke locality: %.2fm, LOS=%s, feet on street=%s" % [stage.distance_m, stage.los, stage.grounded])
		_expect(stage.sender_routine_m > 0.6 and stage.receiver_routine_m > 0.6,
			"participants did not physically travel before meeting")
	_expect(contact.largest_step_m < 0.09, "a resident changed place without a physical step")


func _had_relay_intent(attempt: Dictionary, person: int, intent: String) -> bool:
	return attempt.choices.any(func(step: Dictionary) -> bool: return step.person == person and step.intent == intent)


func _relay_attempt(site: String, before_ticks: int, requested: String = "") -> Dictionary:
	# Only a real round restart resets positions. The whole lead-in is ordinary physics.
	_actors.reset()
	await _frames(before_ticks)
	var origin: Vector3 = _district.layout.anchor(site)
	var start := _relay_context(site, before_ticks)
	var count: int = _actors.crowd_event("relay", "signal", origin, requested)
	var source := _member("handoff")
	var offer := {}
	var ack := {}
	var sender_text := false
	var ack_text := false
	var delivery_people := {"sender_ids": [], "receiver_ids": []}
	var holding_people := {}
	var holding_peak := 0
	var holding_frames := 0
	var largest_step := 0.0
	var snapshot: Dictionary = _actors.crowd_status()
	for i in range(410):
		var last := _positions()
		await _frames(1)
		var now := _positions()
		for j in now.size():
			largest_step = maxf(largest_step, _gap(last[j], now[j]))
		sender_text = sender_text or _showing("Передаю отметку")
		var delivered_senders := _showing_ids("Отметка передана")
		var delivered_receivers := _showing_ids("Принято")
		ack_text = ack_text or not delivered_receivers.is_empty()
		if not delivered_senders.is_empty() and not delivered_receivers.is_empty():
			delivery_people = {"sender_ids": delivered_senders, "receiver_ids": delivered_receivers}
		var visible_holders := _showing_ids("У меня отметка")
		holding_peak = maxi(holding_peak, visible_holders.size())
		holding_frames += int(not visible_holders.is_empty())
		for person: int in visible_holders:
			holding_people[person] = true
		snapshot = _actors.crowd_status()
		if snapshot.counts.offered > 0 and offer.is_empty():
			offer = _relay_contact(source, i + 1)
		if snapshot.counts.accepted > 0 and ack.is_empty():
			ack = _relay_contact(source, i + 1)
			break
	_expect(not _actors.crowd_fact(origin), "relay invents a witness's evidence")
	await _frames(260)
	_expect(_members_busy() == 0, "relay did not clear after holding a reply")
	var choices: Array = snapshot.history.filter(func(row: Dictionary) -> bool: return row.stage == "choose" and row.event == "signal")
	return {"site": site, "cue_at_s": _seconds(before_ticks), "visible_receivers": count, "requested": requested,
		"sender_text": sender_text, "ack_text": ack_text, "delivery_label": not delivery_people.sender_ids.is_empty(),
		"delivery_people": delivery_people, "counts": snapshot.counts,
		"offer_contact": offer, "ack_contact": ack, "largest_step_m": snappedf(largest_step, 0.001),
		"holding_label_ids": holding_people.keys(), "holding_label_peak": holding_peak, "holding_label_frames": holding_frames,
		"before_signal": start, "choices": choices}


func _relay_contact(source: Dictionary, ticks_after_signal: int) -> Dictionary:
	if source.is_empty() or source.partner < 0:
		return {}
	var other: Dictionary = _actors.pedestrians[source.partner]
	var a: CharacterBody3D = source.body
	var b: CharacterBody3D = other.body
	var from := a.global_position
	var to := b.global_position
	var landed := _on_grade(a) and _on_grade(b)
	return {"sender": source.i, "receiver": other.i, "from_xyz": [from.x, from.y, from.z],
		"to_xyz": [to.x, to.y, to.z], "distance_m": snappedf(from.distance_to(to), 0.001),
		"los": _actors._clear(from, to, 1.35), "grounded": landed, "after_s": _seconds(ticks_after_signal),
		"sender_routine_m": snappedf(source.routine_metres, 0.01),
		"receiver_routine_m": snappedf(other.routine_metres, 0.01)}


func _relay_census() -> void:
	_actors.reset()
	var previous := 0
	var rows: Array[Dictionary] = []
	var rate := Engine.physics_ticks_per_second
	var checkpoints := [roundi(0.3 * rate)]
	for seconds in range(CENSUS_STEP_SECONDS, CENSUS_SECONDS + 1, CENSUS_STEP_SECONDS):
		checkpoints.append(seconds * rate)
	for ticks: int in checkpoints:
		await _frames(ticks - previous)
		previous = ticks
		for site in RELAY_SITES:
			rows.append(_relay_context(site, ticks, true))
	_report["relay_census"] = rows


func _relay_context(site: String, ticks: int, hints: bool = false) -> Dictionary:
	var pos: Vector3 = _district.layout.anchor(site)
	var ids: Array[int] = []
	var eligible: Array[Dictionary] = []
	for info: Dictionary in _actors.pedestrians:
		var feet: Vector3 = info.body.global_position
		if feet.distance_to(pos) <= 9.3 and _actors._clear(feet, pos, 1.35):
			ids.append(info.i)
			if _gap(feet, pos) <= 8.4:
				eligible.append(info)
	var pairs: Array[Dictionary] = []
	for lead: Dictionary in eligible:
		for other: Dictionary in _actors.pedestrians:
			if lead.i == other.i or other.kind == "busy" or lead.routine_metres <= 0.6 or other.routine_metres <= 0.6:
				continue
			var a: Vector3 = lead.body.global_position
			var b: Vector3 = other.body.global_position
			if a.distance_to(b) <= HANDOFF_REACH and _on_grade(lead.body) and _on_grade(other.body) and _actors._clear(a, b, 1.35):
				pairs.append({"lead": lead.i, "other": other.i, "gap_m": snappedf(a.distance_to(b), 0.001)})
	var context := {"site": site, "t_s": _seconds(ticks), "visible_ids": ids,
		"eligible_ids": eligible.map(func(info: Dictionary) -> int: return info.i), "physical_pairs": pairs}
	if hints:
		context["contact_hint"] = _post_hint(eligible, pos)
	return context


# Discovery aid only: rank physically available residents near the sender's likely
# hold position. None of these projected positions counts as an actual interaction.
func _post_hint(eligible: Array[Dictionary], focus: Vector3) -> Dictionary:
	if eligible.is_empty():
		return {}
	var sorted := eligible.duplicate()
	sorted.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
		return _actors._civic._preference(a, focus) < _actors._civic._preference(b, focus))
	var source: Dictionary = sorted[0].duplicate()
	source.focus = focus
	var feet: Vector3 = source.body.global_position
	var away := ((feet - focus) * Vector3(1.0, 0.0, 1.0)).normalized()
	var side := Vector3(-away.z, 0.0, away.x)
	if side.length_squared() < 0.01:
		side = Vector3.RIGHT
	if int(source.i) % 2 != 0:
		side = -side
	var positions: Array[Vector3] = [focus + away * 2.45 + side * 0.58, feet.lerp(focus, 0.31) + side * 0.42]
	var post: Vector3 = _actors._civic._safe_goal(source, positions)
	var result: Array[Dictionary] = []
	for other: Dictionary in _actors.pedestrians:
		var b: Vector3 = other.body.global_position
		if other.i != source.i and other.kind != "busy" and _on_grade(other.body) and b.distance_to(post) <= 3.35 \
				and _actors._clear(post, b, 1.35):
			var will_listen: bool = other not in sorted or _actors._civic._pick(["handoff", "queue", "listen"], other, "", false) == "listen"
			result.append({"id": other.i, "gap_m": snappedf(b.distance_to(post), 0.001), "likely_receptive": will_listen})
	return {"lead": source.i, "post_xyz": [post.x, post.y, post.z], "candidates": result}


func _on_grade(body: CharacterBody3D) -> bool:
	var at := body.global_position
	return body.is_on_floor() and _district.layout.contains(at) and absf(at.y - _district.layout.floor_y(at.x, at.z)) <= 0.24


func _seconds(ticks: int) -> float:
	return snappedf(float(ticks) / Engine.physics_ticks_per_second, 0.01)


func _passing() -> void:
	_actors.reset()
	await _frames(18)
	var origin: Vector3 = _district.layout.anchor("entry")
	var heading: Vector3 = _district.layout.anchor_facing("entry")
	var lateral := Vector3(-heading.z, 0.0, heading.x)
	var before := _positions()
	var count: int = _actors.crowd_event("record", "sprinting", origin)
	_expect(count > 0, "no resident responded to an audible local runner")
	await _frames(25)
	var changed: int = _actors.crowd_event("record", "sprinting", origin, "part")
	_expect(changed > 0, "a fresh legal side-step preference did not actually change any local choice")
	var peak := 0.0
	var clearers := 0
	await _frames(120)
	for info: Dictionary in _actors.pedestrians:
		if info.event != "sprinting":
			continue
		var lane_before := absf(lateral.dot(before[info.i] - origin))
		var lane_after := absf(lateral.dot(info.body.global_position - origin))
		var metres := lane_after - lane_before
		clearers += int(metres > 0.60)
		if info.gait_samples.has("part"):
			peak = maxf(peak, float(info.gait_samples.part.peak_mps))
	_expect(clearers >= 1 and peak > 2.15, "part must make actual space, not just set trace text")
	_report["passing"] = {"visible_receivers": count, "changed_preference": changed,
		"actual_moves_away": clearers, "peak_mps": snappedf(peak, 0.01)}
	await _frames(320)
	_expect(_members_busy() == 0, "residents didn't resume normal errands after making room")


func _shift_starts() -> void:
	var seen := {}
	for profile: String in ["cold", "irony", "proof"]:
		_actors.reset(profile)
		await _frames(2)
		var at: Vector3 = _actors.antagonist.global_position
		match profile:
			"cold":
				var gap := _gap(at, _district.layout.anchor("exit"))
				_expect((gap > 0.9 and gap <= 4.5) or _gap(at, _district.layout.anchor("yard")) < 0.2,
					"cold day did not start outside the dispatcher")
			"irony":
				_expect(_gap(at, _district.layout.anchor("ant_start")) < 0.2, "irony did not start at the market")
			"proof":
				_expect(_gap(at, _district.layout.anchor("workshop")) < 0.2 and
					_gap(at, _district.layout.anchor("cabinet")) > 0.8, "proof did not start at the workshop, away from the device")
		await _frames(47)
		_expect(_gap(at, _actors.antagonist.global_position) < 0.10 and _actors.strategy == "watch",
			"a fresh shift moved or credited itself without a plan")
		seen[profile] = str(at)
	_expect(seen.cold != seen.proof and seen.cold != seen.irony and seen.proof != seen.irony, "the shifts all start at one point")
	_report["shift_starts"] = seen


func _ant_movement() -> void:
	var speeds := {}
	for action: String in EXPECTED:
		speeds[action] = await _race_motion(action)
	_report["ant"] = speeds


func _race_motion(action: String) -> Dictionary:
	_actors.reset()
	await _frames(12)
	var body: CharacterBody3D = _actors.antagonist
	var before := body.global_position
	var target: Vector3 = _district.layout.anchor("workshop")
	var route: Array[Vector3] = _district.layout.route_between(before, target)
	_expect(route.size() > 2 and _gap(before, target) > 4.0, "B fixture needs a real multi-waypoint route")
	_expect(_actors.plan_ant(action, target), "B refused a reachable assigned physical stop")
	_actors.set_strategy("watch")
	_expect(_actors.strategy == action, "legacy set_strategy cancelled an explicit plan")
	var peak := 0.0
	var travel := 0.0
	var max_step := 0.0
	var arrived := false
	for i in range(2200):
		var last := body.global_position
		await _frames(1)
		var at := body.global_position
		var step := _gap(last, at)
		max_step = maxf(max_step, step)
		travel += step
		var v := body.get_real_velocity()
		peak = maxf(peak, Vector2(v.x, v.z).length())
		if _actors.ant_arrived(target, 0.70):
			arrived = true
			break
		if not _district.layout.contains(at):
			_expect(false, "B left physical city grade during travel")
			break
		if action != "collect" and travel > 2.0 and peak >= float(EXPECTED[action]) - 0.04:
			break
	if action == "collect":
		_expect(arrived and travel > 4.0, "B never walked its assigned graph route")
	_expect(absf(peak - float(EXPECTED[action])) < 0.10 and peak < Player.RUN and max_step < 0.09,
		"%s pace drifted, surpassed the player, or teleported" % action)
	return {"waypoints": route.size(), "arrived": arrived, "walked_m": snappedf(travel, 0.01),
		"peak_mps": snappedf(peak, 0.01), "largest_step_m": snappedf(max_step, 0.001),
		"left_to_goal_m": snappedf(_gap(body.global_position, target), 0.01)}


func _frames(count: int) -> void:
	for i in count:
		await physics_frame
		_actors.tick(1.0 / Engine.physics_ticks_per_second, Vector3.ZERO, false)


func _non_witnesses(origin: Vector3) -> Array[int]:
	var result: Array[int] = []
	for info: Dictionary in _actors.pedestrians:
		var at: Vector3 = info.body.global_position
		if at.distance_to(origin) > 9.3 or not _actors._clear(at, origin, 1.35):
			result.append(info.i)
	return result


func _positions() -> Array[Vector3]:
	var result: Array[Vector3] = []
	for info: Dictionary in _actors.pedestrians:
		result.append(info.body.global_position)
	return result


func _member(intent: String) -> Dictionary:
	for info: Dictionary in _actors.pedestrians:
		if info.intent == intent:
			return info
	return {}


func _members_busy() -> int:
	var count := 0
	for info: Dictionary in _actors.pedestrians:
		count += int(info.phase != "routine")
	return count


func _showing(text: String) -> bool:
	return not _showing_ids(text).is_empty()


func _showing_ids(text: String) -> Array[int]:
	var ids: Array[int] = []
	for info: Dictionary in _actors.pedestrians:
		if info.sign.is_visible_in_tree() and text in info.sign.text:
			ids.append(info.i)
	return ids


func _gap(a: Vector3, b: Vector3) -> float:
	return Vector2(a.x - b.x, a.z - b.z).length()


func _expect(result: bool, detail: String) -> void:
	if not result:
		_errors.append(detail)
		push_error(detail)
