extends SceneTree
## Physical replay of the two model-authored filing routes; independent of contest.gd.
const District := preload("res://district.gd")
const Actors := preload("res://actors.gd")
const Stations := preload("res://stations.gd")
const Mission := preload("res://mission.gd")
const SITES := {"dispatch": "exit", "market": "panel", "archive": "cabinet"}
const DT := 1.0 / 60.0

var errors: Array[String] = []


func _initialize() -> void:
	_run.call_deferred()


func _run() -> void:
	var input := ""
	var only := ""
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--plans="):
			input = arg.trim_prefix("--plans=")
		elif arg.begins_with("--only="):
			only = arg.trim_prefix("--only=")
	if input.is_empty() or not FileAccess.file_exists(input):
		push_error("Supply the model probe report with --plans=PATH")
		quit(2)
		return
	var report: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(input))
	var routes := {}
	for row: Dictionary in report.get("rows", []):
		if row.get("case") not in ["record_open", "record_objected"] or (not only.is_empty() and row.case != only):
			continue
		if not row.get("errors", []).is_empty() or not row.get("plan") is Dictionary:
			errors.append("%s: model did not produce an eligible route" % row.case)
			continue
		routes[row.case] = await _replay(row.plan.steps, row.case == "record_objected")
	if not only.is_empty():
		if not routes.has(only):
			errors.append("no eligible replay for requested case " + only)
	elif routes.size() != 2:
		errors.append("need independent successful plans for both variants")
	elif routes.record_open.filed == routes.record_objected.filed:
		errors.append("model replies did not change the physical filing address")
	print("DECISION_ROUTE_REPLAY ", JSON.stringify({"seed": 1703, "routes": routes, "errors": errors,
		"model": report.get("model", "manual_control"), "profile": report.get("profile", ""),
		"scope": "pair" if only.is_empty() else only}))
	quit(int(not errors.is_empty()))


func _replay(steps: Array, objected: bool) -> Dictionary:
	var district := District.new()
	district.logic_only = true
	district.configure(1703)
	root.add_child(district)
	var station_host := Node3D.new()
	district.add_child(station_host)
	for id: String in Mission.POINT_IDS:
		Stations.build(station_host, district.layout, id, district.layout.anchor(id), Mission.PLACE[id])
	var actors := Actors.new()
	district.add_child(actors)
	actors.build(district)
	var layout: RefCounted = district.layout
	actors._place_world(actors.antagonist, layout.anchor("entry"))
	await physics_frame
	var travel := 0.0
	var filed := ""
	var arrivals: Array[Dictionary] = []
	for step: Dictionary in steps:
		var verb: String = step.op
		var target: String = step.target
		if verb not in ["move", "use"] or target not in SITES or step.by != "B":
			errors.append("filing fixture cannot execute step: " + JSON.stringify(step))
			break
		var at: Vector3 = layout.anchor(SITES[target])
		if verb == "move":
			if not actors.plan_ant("file", at):
				errors.append("Godot found no route to " + target)
				break
			for frame in range(2700):
				if actors.ant_arrived(at, 1.20):
					break
				var before: Vector3 = actors.antagonist.global_position
				actors.tick(DT, Vector3.ZERO, false)
				travel += before.distance_to(actors.antagonist.global_position)
				await physics_frame
			if not actors.ant_arrived(at, 1.20):
				errors.append("B never physically arrived at " + target)
				break
			var feet: Vector3 = actors.antagonist.global_position
			arrivals.append({"target": target, "xyz": [feet.x, feet.y, feet.z]})
		else:
			if (objected and target == "dispatch") or not actors.ant_arrived(at, 1.20) or step.fact != "copy":
				errors.append("filing command lacks admissible address, physical arrival, or copy")
				break
			filed = target
	district.queue_free()
	await process_frame
	if filed.is_empty():
		errors.append("model output did not lead to a filing interaction")
	return {"travel_m": snappedf(travel, 0.01), "arrivals": arrivals, "filed": filed}
