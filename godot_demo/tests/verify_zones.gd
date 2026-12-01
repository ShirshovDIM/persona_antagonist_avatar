extends SceneTree
## Regression: semantic graph -> built neighbourhood -> real moving capsule.
## Offline. Invokes neither LLM nor a Telegram service.

const Layout = preload("res://district_layout.gd")
const District = preload("res://district.gd")
const Player = preload("res://player.gd")
const Stations = preload("res://stations.gd")
const Frontages = preload("res://town_service_block.gd")
const PHYSICAL := [17, 41, 113, 1703, 7, 91, 3917]
const DOCK_ZONES := {"cabinet": "workshop", "panel": "market", "bypass": "yard", "exit": "dispatch"}
const FRONTAGE_POINTS := {"workshop": "cabinet", "market": "panel", "dispatch": "exit", "yard": "bypass"}
const MISSIONS := {
	"workshop": ["entry", "cabinet", "panel", "exit"],
	"yard": ["entry", "cabinet", "bypass", "exit"],
}
var _errors: Array[String] = []
var _runs := []
var _layout
var _player: CharacterBody3D
var _solid: StaticBody3D
var _seed := 0
var _report := ""


func _initialize() -> void:
	call_deferred("_run")


func _need(ok: bool, description: String) -> void:
	if not ok:
		_errors.append(description)
		print("TOWN FAIL ", _seed, " — ", description)


func _run() -> void:
	var capture := ""
	var collision_only := false
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--report="):
			_report = arg.trim_prefix("--report=")
		elif arg.begins_with("--enclosure-report="):
			_report = arg.trim_prefix("--enclosure-report=")
		elif arg.begins_with("--enclosure-render-dir="):
			capture = arg.trim_prefix("--enclosure-render-dir=")
		elif arg == "--collision-only":
			collision_only = true
	if not capture.is_empty():
		await _render(capture)
		quit(0 if _errors.is_empty() else 1)
		return
	var topo := {}
	if not collision_only:
		topo = _many_graphs()
		for seed: int in PHYSICAL:
			await _walk_world(seed)
		var visited_origins := {}
		for run in _runs:
			visited_origins[run.civic_origin] = true
		for origin: String in topo.representative_core_sites:
			if not visited_origins.has(origin):
				# First arithmetic-sweep member of the missing category,
				# chosen before observing its physical outcome.
				await _walk_world(topo.representative_core_sites[origin])
	var mode := await _same_collisions()
	var record := {"topology": topo, "physical": _runs, "logic_mode": mode, "errors": _errors}
	if not _report.is_empty():
		var out := FileAccess.open(_report, FileAccess.WRITE)
		if out:
			out.store_string(JSON.stringify(record, "\t"))
	print("TOWN_ZONES ", JSON.stringify(record))
	quit(0 if _errors.is_empty() else 1)


func _many_graphs() -> Dictionary:
	var signatures := {}
	var road_sets := {}
	var footprints := {}
	var min_islands := 99
	var shortest_rise := INF
	var shortest_approach := INF
	var longest_approach := 0.0
	var longest_frontage := 0.0
	var origins := {}
	var windings := {}
	var rotations := {}
	for i in range(129):
		_seed = i if i < 128 else 1703
		var grid := Layout.new()
		grid.configure(_seed)
		var signature := grid.graph_signature()
		signatures[signature] = true
		road_sets[signature.split(" | ")[0]] = true
		var footprint := PackedStringArray()
		for cell: Vector2i in grid.cells:
			footprint.append("%d,%d" % [cell.x, cell.y])
		footprint.sort()
		footprints[";".join(footprint).sha256_text()] = true
		min_islands = mini(min_islands, grid.interior_block_count())
		var grade := _node_grades(grid)
		shortest_rise = minf(shortest_rise, float(grade.high.y - grade.low.y))
		var block := _civic_audit(grid)
		if not origins.has(str(block.origin)):
			origins[str(block.origin)] = _seed
		windings[block.winding] = true
		rotations[block.rotation] = true
		shortest_approach = minf(shortest_approach, block.approach_m)
		longest_approach = maxf(longest_approach, block.approach_m)
		longest_frontage = maxf(longest_frontage, block.longest_frontage_m)
		_need(grid.interior_block_count() > 0 and not grid.portal_sites().is_empty(), "missing building island or covered passage")
		for id: String in ["entry", "cabinet", "panel", "bypass", "exit", "ant_start", "market", "workshop", "yard"]:
			var at := grid.anchor(id)
			_need(grid.contains(at) and absf(grid.plan(at).y) < 0.001, "off-floor anchor " + id)
			_need(is_equal_approx(grid.anchor_facing(id).length(), 1.0), "missing facing " + id)
		_need(grid.zone_at(grid.anchor("entry")) == "entry", "entry role generated outside residential lane")
		_need(grid.zone_at(grid.anchor("market")) == "court", "market cannot be addressed as a place")
		for id: String in DOCK_ZONES:
			_need(grid.place_at(grid.anchor(id)) == DOCK_ZONES[id], "incorrect address for " + id)
			_need(grid.station_fixture(id).distance_to(grid.anchor(id)) < 1.08, "disconnected fixture " + id)
		_need(grid.anchor("panel").distance_to(grid.anchor("ant_start")) > 3.8, "panel shares B's spawning side")
		for route in MISSIONS.values():
			for at in range(route.size() - 1):
				var goal := grid.anchor(route[at + 1])
				var way := grid.route_between(grid.anchor(route[at]), goal)
				_need(way.size() > 1 and way[-1].distance_to(goal) < 0.04,
					"specific graph approach unreachable: %s -> %s" % [route[at], route[at + 1]])
		for resident in 8:
			var spawn := grid.crowd_spawn(resident)
			var stops := grid.crowd_stops(resident)
			_need(stops.size() >= 2 and grid.contains(spawn) and
				grid.route_between(spawn, stops[1]).size() > 1, "pedestrian has no genuine commute")
	_need(road_sets.size() > 25 and footprints.size() == 129, "seed changed façades but not the street adjacency")
	_need(origins.size() == 4 and windings.size() == 2 and rotations.size() == 4, "not all origins, mirrors and turns occur")
	_need(shortest_rise > 1.65, "no actual upper district rise")
	var a := Layout.new()
	var b := Layout.new()
	a.configure(1703)
	b.configure(1703)
	_need(a.graph_signature() == b.graph_signature() and a.cells == b.cells and a.boundary_samples() == b.boundary_samples(),
		"same seed did not replay the same district")
	return {"sample": 129, "distinct_full_graphs": signatures.size(), "distinct_road_sets": road_sets.size(),
		"distinct_footprints": footprints.size(), "min_islands": min_islands, "min_rise": snappedf(shortest_rise, 0.01),
		"core_origins": origins.size(), "mirror_directions": windings.size(), "core_turns": rotations.size(),
		"representative_core_sites": origins,
		"entry_to_workshop_m": [snappedf(shortest_approach, 0.01), snappedf(longest_approach, 0.01)],
		"longest_civic_leg_m": snappedf(longest_frontage, 0.01)}


func _civic_audit(grid) -> Dictionary:
	var graph = grid._graph
	var block: Dictionary = graph.service_block
	var roles: Dictionary = graph.roles
	var names := Frontages.FRONTAGES
	var longest := 0.0
	var footprint_center := Vector2.ZERO
	for i in names.size():
		var role: String = names[i]
		var next: String = names[(i + 1) % names.size()]
		var a: int = roles[role]
		var b: int = roles[next]
		_need(block.cycle[i] == a and b in graph.adjacency[a], "civic addresses do not form a real perimeter")
		_need(_slot(a).distance_to(_slot(b)) == 1.0, "civic street skipped a parcel")
		var way: Array[Vector3] = grid.route_between(grid.anchor(FRONTAGE_POINTS[role]), grid.anchor(FRONTAGE_POINTS[next]))
		var metres := _metres(way)
		_need(metres > 6.0 and metres < 33.0, "a civic street is missing or not a single-block walk: " + role + " -> " + next)
		longest = maxf(longest, metres)
		footprint_center += graph.points[a] * 0.25
	_need(roles.entry not in block.cycle and roles.workshop in graph.adjacency[roles.entry],
		"entrance is not a separate street directly connected to the workshop")
	var entry: Array[Vector3] = grid.route_between(grid.anchor("entry"), grid.anchor("cabinet"))
	var approach := _metres(entry)
	_need(approach > 8 and approach < 33.0, "residential approach is not a normal single street")
	_need(is_equal_approx(_slot(roles.market).distance_to(_slot(roles.yard)), sqrt(2.0)),
		"market and yard are not independent diagonal addresses")
	for d: Vector2 in [Vector2.ZERO, Vector2(1.45, 1.45), Vector2(-1.45, 1.45), Vector2(1.45, -1.45), Vector2(-1.45, -1.45)]:
		var at := footprint_center + d
		_need(grid._interior.has(Vector2i(floori(at.x), floori(at.y))),
			"civic loop encloses no real building land (or opens through the middle)")
	return {"origin": block.origin, "winding": block.winding, "rotation": block.start,
		"approach_m": approach, "longest_frontage_m": longest}


func _slot(id: int) -> Vector2:
	return Vector2(id % 3, floori(float(id) / 3.0))


func _metres(path: Array[Vector3]) -> float:
	var total := 0.0
	for i in range(1, path.size()):
		total += path[i].distance_to(path[i - 1])
	return total


func _node_grades(grid) -> Dictionary:
	var low := Vector3.INF
	var high := -Vector3.INF
	for p: Vector2 in grid._graph.points:
		var at: Vector3 = grid.walkable_point(Vector3(p.x, 0, p.y))
		if at.y < low.y:
			low = at
		if at.y > high.y:
			high = at
	return {"low": low, "high": high}


func _walk_world(seed: int) -> void:
	_seed = seed
	var session := Node3D.new()
	root.add_child(session)
	var district := District.new()
	district.logic_only = true
	district.configure(seed)
	session.add_child(district)
	_need(district.has_city_art(), "missing Panel v4 bank: cannot test actual building collision")
	_layout = district.layout
	_solid = district.get_node("WalkableDistrictCollision")
	_player = Player.new()
	session.add_child(_player)
	_player.scripted_walk = true
	_player.controls = true
	for role: String in ["cabinet", "panel", "bypass", "exit"]:
		Stations.build(session, _layout, role, _layout.anchor(role), role)
	Input.action_press(&"fb_jog")
	var walked := {}
	for branch: String in MISSIONS:
		var route: Array = MISSIONS[branch]
		_player.spawn_at(_layout.anchor("entry") + Vector3.UP * 0.035)
		await physics_frame
		var total := 0.0
		var corners := 0
		for i in range(route.size() - 1):
			var total_route: Array[Vector3] = _layout.route_between(_player.global_position, _layout.anchor(route[i + 1]))
			var leg := await _walk_road(total_route)
			corners += int(leg.corners)
			total += leg.metres
			if not leg.arrived:
				_need(false, "%s leg to %s blocked at actual player %s going %s" %
					[branch, route[i + 1], _player.global_position, leg.end])
				break
		walked[branch] = {"metres": snappedf(total, 0.01), "turns": corners}
	var circuits := await _walk_both_circuits()
	Input.action_release(&"fb_jog")
	_player.spawn_at(_layout.anchor("entry") + Vector3.UP * 0.05)
	await physics_frame
	var outside := _try_boundary()
	var feet := _measure_floors()
	_runs.append({"seed": seed, "islands": _layout.interior_block_count(), "signature": _layout.graph_signature(),
		"city_assets": district.has_city_art(), "walk": walked, "two_circuits": circuits,
		"civic_origin": str(_layout._graph.service_block.origin), "boundary": outside, "measured_elevations": feet})
	session.queue_free()
	await process_frame


func _walk_both_circuits() -> Dictionary:
	var cycles := {}
	var graph = _layout._graph
	for winding: int in [1, -1]:
		_player.spawn_at(_layout.anchor("cabinet") + Vector3.UP * 0.035)
		await physics_frame
		var total := 0.0
		var markers := 0
		for i in 4:
			var from: String = Frontages.FRONTAGES[posmod(i * winding, 4)]
			var to: String = Frontages.FRONTAGES[posmod((i + 1) * winding, 4)]
			var edge := Frontages.edge(graph.roles[from], graph.roles[to])
			# Witness both the middle of the actual named street and its far
			# frontage; a shortcut via some neighbouring edge is not a pass.
			var street_mid: Vector3
			for road: Dictionary in graph.roads:
				if road.a == edge.x and road.b == edge.y:
					var p: Vector2 = Vector2(road.points[1]).lerp(road.points[2], 0.5)
					street_mid = _layout.walkable_point(Vector3(p.x, 0, p.y))
					break
			for goal: Vector3 in [street_mid, _layout.anchor(FRONTAGE_POINTS[to])]:
				var path: Array[Vector3] = _layout.route_between(_player.global_position, goal)
				var leg := await _walk_road(path)
				_need(leg.arrived, "physical civic route blocked at %s while heading to %s" %
					[_player.global_position, goal])
				total += float(leg.metres)
				markers += int(leg.arrived)
		cycles["forward" if winding == 1 else "reverse"] = {"metres": snappedf(total, 0.01), "markers": markers}
	return cycles


func _walk_road(route: Array[Vector3]) -> Dictionary:
	var length := 0.0
	var visited := 0
	var end := _player.global_position
	var arrived := not route.is_empty()
	for goal in route:
		end = goal
		var dxz := Vector2(goal.x - _player.global_position.x, goal.z - _player.global_position.z)
		var frame_limit := ceili(dxz.length() / 2.7 * 60.0) + 65
		var reached := false
		for tick in frame_limit:
			var previous := _player.global_position
			var offset := (goal - previous) * Vector3(1, 0, 1)
			if offset.length() < 0.22:
				reached = true
				break
			# Ease the last metre so a valid 90° footpath remains valid
			# while the real character is still braking.
			_player.test_direction = offset.normalized() * minf(1.0, offset.length() * 1.65)
			await physics_frame
			length += _player.global_position.distance_to(previous)
			if not _layout.contains(_player.global_position):
				break
		_player.test_direction = Vector3.ZERO
		if not reached:
			arrived = false
			break
		visited += 1
	return {"metres": length, "corners": visited, "arrived": arrived, "end": end}


func _try_boundary() -> Dictionary:
	var space: PhysicsDirectSpaceState3D = _solid.get_world_3d().direct_space_state
	var tested := 0
	var touched := 0
	var corner_tested := 0
	var corner_contacts := 0
	var joins := {}
	var cap := CapsuleShape3D.new()
	cap.radius = 0.31
	cap.height = 1.77
	for edge: Dictionary in _layout.boundary_samples():
		var normal: Vector3 = edge.normal
		var where: Vector3 = edge.point
		var a: Vector3 = edge.start
		var b: Vector3 = edge.end
		var tangent := ((b - a) * Vector3(1, 0, 1)).normalized()
		var result := -1
		for offset: float in [0.0, 0.32, -0.32]:
			result = _cast_out(space, cap, where + tangent * offset, normal)
			if result >= 0:
				break
		if result != -1:
			tested += 1
			touched += result
			_need(result == 1, "walkable launch escaped actual house footprint at %s" % where)
		for p in [a, b]:
			var key: Vector3 = p.snapped(Vector3.ONE * 0.0001)
			if not joins.has(key):
				joins[key] = []
			joins[key].append(normal)
	for p: Vector3 in joins:
		var arms: Array = joins[p]
		_need(arms.size() == 2, "unpaired boundary joint at %s" % p)
		var out: Vector3 = (arms[0] + arms[1]).normalized() if arms.size() == 2 else Vector3.ZERO
		if out.length_squared() < 0.9:
			continue
		var result := _cast_out(space, cap, p, out)
		if result != -1:
			corner_tested += 1
			corner_contacts += result
			_need(result == 1, "capsule escaped at facade joint %s" % p)
	_need(tested > 50, "not enough actual boundary contacts")
	_need(corner_tested > 50, "not enough actual boundary corners")
	return {"capsule_contacts": touched, "sampled": tested,
		"occluded_launches": _layout.boundary_samples().size() - tested,
		"joint_contacts": corner_contacts, "joint_sampled": corner_tested, "joint_count": joins.size()}


func _cast_out(space: PhysicsDirectSpaceState3D, cap: CapsuleShape3D, where: Vector3, normal: Vector3) -> int:
	if not _layout.contains(where - normal * 0.29) or _layout.contains(where + normal * 0.29):
		return -1
	for inward: float in [1.15, 0.94, 1.40, 1.67, 0.72, 1.90, 2.30]:
		var start := where - normal * inward
		start.y = _layout.floor_y(start.x, start.z) + 0.10
		if not _layout.contains(start):
			continue
		var query := PhysicsShapeQueryParameters3D.new()
		query.shape = cap
		query.transform.origin = start + Vector3.UP * 0.89
		query.collision_mask = 1
		if not space.intersect_shape(query, 1).is_empty():
			continue
		query.motion = normal * (inward + 0.9)
		var hit := space.cast_motion(query)
		return int(hit.size() == 2 and hit[0] < 0.99 and _layout.contains(start + query.motion * hit[0]))
	return -1


func _measure_floors() -> Dictionary:
	var hits := {}
	var space := _solid.get_world_3d().direct_space_state
	var grades := _node_grades(_layout)
	var points := {"town_low": grades.low, "town_high": grades.high}
	for id: String in ["entry", "cabinet", "panel", "bypass", "exit"]:
		points[id] = _layout.anchor(id)
	for id: String in points:
		var at: Vector3 = points[id]
		var ray := PhysicsRayQueryParameters3D.create(at + Vector3.UP * 0.441, at - Vector3.UP * 0.33, 1)
		var hit := space.intersect_ray(ray)
		var height: float = hit.position.y if not hit.is_empty() else -100.0
		_need(absf(at.y - height) < 0.10, "physical floor does not match slope at " + id)
		hits[id] = snappedf(height, 0.001)
	_need(hits.town_high - hits.town_low > 1.65, "actual accessible floors do not rise")
	var slope_route: Array[Vector3] = _layout.route_between(grades.low, grades.high)
	_need(slope_route.size() > 2, "physical heights are not part of the same connected neighbourhood")
	return hits


func _same_collisions() -> Dictionary:
	_seed = 1703
	var fingerprints: Array[String] = []
	var counts: Array[int] = []
	var bank_present: Array[bool] = []
	for fast: bool in [false, true]:
		var district := District.new()
		district.logic_only = fast
		district.configure(1703)
		root.add_child(district)
		bank_present.append(district.has_city_art())
		await physics_frame
		var physics := PackedStringArray()
		for shape: CollisionShape3D in district.get_node("WalkableDistrictCollision").get_children():
			var details := ""
			if shape.shape is BoxShape3D:
				details = str(shape.shape.size)
			elif shape.shape is ConcavePolygonShape3D:
				details = str(shape.shape.get_faces()).sha256_text()
			physics.append("%s %s %s" % [shape.shape.get_class(), shape.transform, details])
		physics.sort()
		counts.append(physics.size())
		fingerprints.append(";".join(physics).sha256_text())
		district.queue_free()
		await process_frame
	var equal := fingerprints[0] == fingerprints[1] and counts[0] > 100
	_need(equal, "benchmark mode is not using render-mode collision geometry")
	return {"shape_fingerprint_equal": equal, "shape_counts": counts, "normal_and_logic": fingerprints,
		"bank_present": bank_present}


func _render(to: String) -> void:
	if DisplayServer.get_name() == "headless" or not to.is_absolute_path() or not DirAccess.dir_exists_absolute(to):
		_need(false, "render audit needs a renderer and an existing absolute output directory")
		return
	_seed = 1703
	var town := District.new()
	town.configure(_seed)
	root.add_child(town)
	_need(town.has_city_art(), "missing staged city art")
	var layout = town.layout
	var camera := Camera3D.new()
	root.add_child(camera)
	camera.current = true
	camera.fov = 72
	for id: String in ["entry", "workshop", "market", "yard", "dispatch", "overhead"]:
		var focus: Vector3 = layout.anchor(id)
		var angle: Vector3 = layout.anchor_facing(id)
		if id in ["workshop", "market", "yard", "dispatch"]:
			var signs := town.find_children("AddressPlate*", "Node3D", true, false)
			for sign_node: Node3D in signs:
				if layout.place_at(sign_node.position) != id:
					continue
				focus = sign_node.position + sign_node.basis.z * 5.0
				focus = layout.walkable_point(focus)
				angle = -sign_node.basis.z
				break
		if id == "overhead":
			camera.position = Vector3(15, 57, 24)
			camera.look_at(Vector3(-4, 0, -2))
		else:
			camera.position = focus + Vector3.UP * 1.59
			camera.look_at(camera.position + angle * 6.0 - Vector3.UP * 0.18)
		await process_frame
		await RenderingServer.frame_post_draw
		var out := to.path_join("seed-1703-" + id + ".png")
		_need(root.get_texture().get_image().save_png(out) == OK, "could not save " + out)
	print("TOWN_RENDER ", to)
	camera.queue_free()
	town.queue_free()
	await process_frame
