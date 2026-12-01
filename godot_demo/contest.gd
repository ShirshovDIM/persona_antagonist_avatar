extends RefCounted
## Persistent task, observation, bounded choice, physical execution, receipt.
## Never reads a player policy, benchmark seed, score quota or hidden player position.

const MAPS = preload("res://profile_maps.json")
const Mission := preload("res://mission.gd")
const THINK := 3.0
const RANGE := 1.32
var game: Node
var card: Dictionary
var profile := "cold"
var case_id := "record"
var target := ""
var action := ""
var stage := 0
var epoch := 0
var elapsed := 0.0
var work := 0.0
var operation_part := -1
var objected := false
var excluded := ""
var done := false
var receipts: Array[Dictionary] = []
var _think := 0.0
var seen_filing := "none"
var trip := {}
var _sight_zone := ""
var _sight_age := 99.0
var _absence := {}
var _audience := false
var _poll := 0.0
var _at_empty := 0.0
var _leg_cost := {}
var _check_pos := Vector3.ZERO
var _stalled := 0.0
var _stage_key := ""
var _offered: Array[String] = []


func reset(host: Node, who: String, case_name: String) -> void:
	game = host
	profile = who
	case_id = case_name
	card = MAPS.data.profiles[profile]
	target = ""
	action = ""
	stage = 0
	epoch += 1
	elapsed = 0.0
	work = 0.0
	objected = false
	excluded = ""
	done = false
	receipts.clear()
	_absence.clear()
	_leg_cost.clear()
	_stalled = 0
	_check_pos = game.actors.antagonist.global_position
	seen_filing = "none"
	trip.clear()
	_sight_zone = ""
	_sight_age = 99
	_audience = false
	_poll = 0.0
	_at_empty = 0.0
	decide("initiative")


func observe(zone_name: String) -> void:
	# Called only on an actual unobstructed observation.
	_sight_zone = zone_name
	_sight_age = 0.0


func noticed_filing(site: String) -> void:
	# One seen use, not global knowledge of progress or the user's intended route.
	seen_filing = site
	if work <= 0.0: decide("witnessed_use")


func tick(delta: float) -> void:
	if done or game.mission.finished: return
	elapsed += delta
	_sight_age += delta
	_think -= delta
	_poll -= delta
	if _think <= 0 and work <= 0.0: decide("cycle")
	if target == "" or action.is_empty(): return
	var at: Vector3 = game.district.layout.anchor(target)
	if not game.actors.ant_arrived(at, RANGE):
		var feet: Vector3 = game.actors.antagonist.global_position
		if feet.distance_to(_check_pos) > 0.65:
			_stalled = 0.0
			_check_pos = feet
		else:
			_stalled += delta
			if _stalled >= 2.8:
				_absence[target] = elapsed + 12.0
				_stalled = 0
				decide("route_blocked")
		work = 0.0
		_at_empty = 0.0
		return
	_stalled = 0.0
	_check_pos = game.actors.antagonist.global_position
	var need: String = card.stages[stage].needs
	if need == "audience":
		if _poll <= 0.0:
			_poll = 0.38
			_audience = game.actors.near(at) > 0
			if _at_empty == 0 or not _audience:
				game.actors.crowd_event(case_id, "ant_present", at)
		if not _audience:
			work = 0.0
			_at_empty += delta
			if _at_empty >= 2.4:
				_absence[target] = elapsed + 9
				_at_empty = 0.0
				decide("no_audience")
			return
	var credential: String = card.stages[stage].get("requires","")
	var source_receipt := ""
	if not credential.is_empty():
		if receipts.size()!=1: return
		source_receipt = str(receipts[0].get(credential,""))
		if source_receipt.is_empty() or source_receipt!=str(receipts[0].target) or target==source_receipt: return
	var spec: Dictionary = MAPS.data.actions[action]
	var part := 0 if work < float(spec.work[0].sec) else 1
	if operation_part != part:
		operation_part = part
		game.trace.append({"kind":"ant_operation","stage":stage,"action":action,"target":target,
			"part":part, "activity":spec.work[part].label, "time":elapsed})
	work += delta
	if work < float(MAPS.data.actions[action].hold): return
	var pos: Vector3 = game.actors.antagonist.global_position
	var receipt := {"kind":"ant_work", "stage":stage, "action":action, "target":target,
		"goal":card.reason, "time":elapsed, "at":pos, "distance":pos.distance_to(at),
		"dwell":work, "audience":_audience if need=="audience" else false}
	if profile == "cold":
		# Control receipt is created by physically verifying the number, never at spawn.
		# Its source survives a filing-desk objection; an unused desk grants nothing.
		receipt["numbered_stub"] = target if stage == 0 else source_receipt
	if profile == "proof":
		# First timestamp and source are written once. The second mark must be at another actual instrument.
		receipt["source_mark"] = target if stage == 0 else source_receipt
	game.trace.append(receipt)
	receipts.append(receipt)
	game.on_ant_work(target, str(card.stages[stage].name))
	if stage == card.stages.size()-1:
		if receipts.size() != 2 or receipts[0].target == target: return
		done = true
		if game.mission.finish("antagonist", card.reason):
			game.resolve_round()
		return
	stage += 1
	# An objection concerns only this venue, for the current operation.
	excluded = ""
	action = ""
	target = ""
	work = 0.0
	_at_empty = 0.0
	_absence.clear()
	decide("stage_done")


func _site(move: String) -> String:
	var i: int = card.stages[stage].choices.find(move)
	return card.sites[case_id][stage][i] if i >= 0 else ""


func _distance(start: Vector3, dest: Vector3) -> float:
	var path: Array = game.district.layout.route_between(start, dest)
	if path.is_empty() and start.distance_to(dest) > RANGE: return 350.0
	var last := start
	var length := 0.0
	for corner: Vector3 in path:
		length += last.distance_to(corner)
		last = corner
	return length + last.distance_to(dest)


func _second_leg(first_site: String) -> float:
	if _leg_cost.has(first_site): return _leg_cost[first_site]
	var best := INF
	var start: Vector3 = game.district.layout.anchor(first_site)
	for i in card.stages[1].choices.size():
		var second_site: String = card.sites[case_id][1][i]
		if second_site == first_site: continue
		var verb: String = card.stages[1].choices[i]
		var spec: Dictionary = MAPS.data.actions[verb]
		var speed: float = game.actors.ANT_SPEED[spec.motion]
		best = minf(best, _distance(start,game.district.layout.anchor(second_site)) / speed + float(spec.hold))
	_leg_cost[first_site] = best
	return best


func decide(trigger: String) -> void:
	if done or game.mission.finished: return
	_think = THINK
	var at: Vector3 = game.actors.antagonist.global_position
	var scores := {}
	_offered.clear()
	trip.clear()
	for move: String in card.stages[stage].choices:
		var site := _site(move)
		if site == excluded or (not receipts.is_empty() and site == receipts[0].target): continue
		_offered.append(move)
		var dest: Vector3 = game.district.layout.anchor(site)
		var distance := _distance(at, dest)
		trip[move] = "here" if distance < 3.0 else ("short" if distance < 21.0 else "long")
		var spec: Dictionary = MAPS.data.actions[move]
		var speed: float = game.actors.ANT_SPEED[spec.motion]
		var cost := distance / speed + float(spec.hold)
		if stage == 0:
			cost += _second_leg(site)
			if profile == "irony":
				# Local line of sight or knowledge of the usual market, never a remote NPC lookup.
				if at.distance_to(dest) <= 11.0 and game.actors._clear(at,dest,1.35):
					cost += -2.0 if game.actors.near(at) > 0 else 2.5
				elif site == "panel": cost -= 2.8
		if site == target: cost -= 1.4
		if _sight_age < 5.0 and _sight_zone == game.district.layout.zone_at(dest):
			cost += (4.0 if stage == 0 else 0.0) if profile == "cold" else (-1.3 if profile == "irony" else 0.0)
		if site == seen_filing:
			if profile == "cold": cost += 5.0 if stage == 0 else 0.8
			elif profile == "irony": cost -= 2.0
			else: cost += -4.0 if stage == 0 else 3.0 # verify the same reading first; seek independent corroboration next.
		if float(_absence.get(site, 0.0)) > elapsed: cost += 30.0
		scores[move] = cost
	if _offered.is_empty(): return
	var best := _offered[0]
	for move: String in _offered:
		if scores[move] < scores[best]: best = move
	var key := "%d:%s:%s" % [stage, excluded, best]
	var important := trigger != "cycle" or key != _stage_key
	if important:
		epoch += 1
		_stage_key = key
	# A pending cloud decision must not freeze a body. The local plan is immediately usable.
	if important or action.is_empty() or action not in _offered:
		apply_choice(best, "local", trigger)
	else:
		game.trace.append({"kind":"ant_review", "event":trigger, "stage":stage,
			"time":elapsed, "target":target, "action":action})
	if important: game.request_plan(_offered.duplicate(), best, epoch, trigger)


func apply_choice(move: String, source: String, trigger: String) -> bool:
	if done or game.mission.finished or move not in _offered: return false
	var site := _site(move)
	if move != action:
		var dest: Vector3 = game.district.layout.anchor(site)
		if not game.actors.plan_ant(MAPS.data.actions[move].motion, dest): return false
		_stalled = 0.0
		_check_pos = game.actors.antagonist.global_position
		action = move
		target = site
		operation_part = -1
		work = 0.0
		_poll = 0.0
		_at_empty = 0.0
	game.trace.append({"kind":"ant_plan","profile":profile,"goal":card.reason,"event":trigger,
		"stage":stage,"target":target,"action":action,"source":source,"time":elapsed,"epoch":epoch})
	return true


func can_object() -> bool:
	return not (done or objected or target.is_empty() or game.mission.finished)


func object_here(point: String) -> bool:
	if not can_object() or point != target: return false
	excluded = target
	objected = true
	work = 0.0
	game.trace.append({"kind":"objection","target":target,"stage":stage,"time":elapsed})
	decide("objection")
	return true


func public_line() -> String:
	if card.is_empty() or action.is_empty(): return ""
	var spec: Dictionary = MAPS.data.actions[action]
	var place: String = Mission.PLACE.get(target,target)
	if work <= 0.1:
		return "Заявка соперника: %s · %s" % [spec.label,place]
	var part := 0 if work < float(spec.work[0].sec) else 1
	return "Антагонист %s · %s (%.0f%%)" % [spec.work[part].label,place,100.0*work/float(spec.hold)]
