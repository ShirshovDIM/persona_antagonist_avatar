extends SceneTree
## Native offline probe: real rendered/staged district, not synthetic walls or
## District.logic_only. Coordinates are measured in metres in the Panel v4 GLBs.
## Different masks on the same ray demonstrate the legacy gameplay gap and the fix.

const District = preload("res://district.gd")
const CAMERA := 8
const SEEDS := [1, 1703]
# [anchor label, outside point, inside point] in original GLB coordinates.
const CASES := {
	"front": ["PanelFront_window", Vector3(1.17, 1.99, 0.32), Vector3(1.17, 1.99, -0.035)],
	"sill": ["PanelFront_window", Vector3(0, 0.81, 0.55), Vector3(0, 0.81, 0.21)],
	"corner_return": ["FireWallReturn", Vector3(0.98, 2.02, 0.32), Vector3(0.98, 2.02, -0.04)],
	"entry_canopy": ["EntryAwning", Vector3(0.52, -0.20, 0.84), Vector3(0.52, 0.16, 0.84)],
	"shop_canopy": ["ShopAwning", Vector3(0.52, -0.20, 0.84), Vector3(0.52, 0.16, 0.84)],
	"balcony_edge": ["PanelFront_balcony", Vector3(0.40, 0.08, 1.74), Vector3(0.40, 0.08, 1.44)],
	"overpass": ["StreetOverpass", Vector3(0, -1.8, 0.21), Vector3(0, 0.10, 0.21)],
	"shop_sign": ["AddressPlate", Vector3(0.45, 0, 0.16), Vector3(0.45, 0, -0.007)],
}
var errors: Array[String] = []
var report := {}
var before := false
var mesh_intervals := {}


func _initialize() -> void:
	call_deferred("_run")


func _ray(space: PhysicsDirectSpaceState3D, a: Vector3, b: Vector3, mask: int) -> Dictionary:
	var ray := PhysicsRayQueryParameters3D.create(a, b, mask)
	ray.hit_from_inside = true
	return space.intersect_ray(ray)


func _need(ok: bool, detail: String) -> void:
	if not ok:
		errors.append(detail)
		printerr("CAMERA SHELL FAIL: ", detail)


func _visible_fraction(anchor: Node3D, a: Vector3, b: Vector3) -> float:
	# Independent of production camera profiles: intersect the native/imported
	# triangles themselves. Cache in unscaled mesh units across repeated bays.
	var nearest := INF
	for visual: MeshInstance3D in anchor.find_children("*", "MeshInstance3D", true, false):
		if not visual.is_visible_in_tree() or not visual.mesh:
			continue
		var start := visual.to_local(a)
		var end := visual.to_local(b)
		var mm := Vector3.ONE * 0.001
		var id := [visual.mesh.get_instance_id(), start.snapped(mm), end.snapped(mm)]
		if not mesh_intervals.has(id):
			var faces := visual.mesh.get_faces()
			var ratio := INF
			for i in range(0, faces.size(), 3):
				var point = Geometry3D.segment_intersects_triangle(start, end, faces[i], faces[i+1], faces[i+2])
				if point != null:
					ratio = minf(ratio, start.distance_to(point) / start.distance_to(end))
			mesh_intervals[id] = ratio
		nearest = minf(nearest, mesh_intervals[id])
	return nearest


func _run() -> void:
	var path := ""
	for arg: String in OS.get_cmdline_user_args():
		if arg == "--before":
			before = true
		if arg.begins_with("--report="):
			path = arg.trim_prefix("--report=")
	var presets_seen := {}
	for seed_value: int in SEEDS:
		var district := District.new()
		district.configure(seed_value)
		root.add_child(district)
		if not district.has_city_art():
			push_error("This audit requires the real staged Panel Sections v4 bank; no fallback.")
			quit(2)
			return
		for i in 3:
			await physics_frame
		var space := district.get_world_3d().direct_space_state
		var anchors: Array[Node] = district._models.get_children()
		var run := {}
		for key: String in CASES:
			var row: Array = CASES[key]
			var measured := 0
			var newly_protected := 0
			var real_surface := 0
			var max_behind_m := 0.0
			var first := {}
			for variant: Node in anchors:
				var anchor := variant as Node3D
				if not String(anchor.name).begins_with(row[0]):
					continue
				var a := anchor.to_global(row[1])
				var b := anchor.to_global(row[2])
				# Some seeded storefronts sit against another module. Measure only
				# cases with no existing body in the entire reference interval.
				if not _ray(space, a, b, 1).is_empty():
					continue
				measured += 1
				var frac := _visible_fraction(anchor, a, b)
				if is_finite(frac):
					real_surface += 1
				var hit := _ray(space, a, b, CAMERA)
				if hit:
					newly_protected += 1
					var body := hit.collider as StaticBody3D
					_need(body != null and body.collision_layer == CAMERA and body.collision_mask == 0, "%s isolation" % key)
					if is_finite(frac):
						max_behind_m = maxf(max_behind_m, a.distance_to(hit.position) - frac * a.distance_to(b))
				if first.is_empty():
					first = {"anchor": String(anchor.name), "from_xyz": [a.x, a.y, a.z], "to_xyz": [b.x, b.y, b.z]}
			if measured > 0:
				presets_seen[key] = true
				_need(real_surface == measured, "%s %s lacks original visible triangles (%d/%d)" % [seed_value, key, real_surface, measured])
				_need(max_behind_m < 0.022, "%s shell behind native %s by %s m" % [seed_value, key, max_behind_m])
				_need(newly_protected == (0 if before else measured), "%s %s: %d/%d layer8 hits" % [seed_value, key, newly_protected, measured])
			run[key] = {"missed_by_gameplay": measured, "native_mesh_hits": real_surface, "camera_hits": newly_protected,
				"max_behind_native_m": snappedf(max_behind_m, 0.0001), "example": first}
		var open_passes := 0
		for variant: Node in anchors:
			var portal := variant as Node3D
			if not String(portal.name).begins_with("StreetOverpass"):
				continue
			var center := portal.global_position
			center.y = district.layout.floor_y(center.x, center.z) + 1.58
			var forward := portal.global_basis.z.normalized()
			_need(_ray(space, center - forward * 1.18, center + forward * 1.18, CAMERA | 1).is_empty(), "%s filled portal" % seed_value)
			open_passes += 1
		_need(open_passes > 0, "no portal checked")
		run["open_passages"] = open_passes
		report[str(seed_value)] = run
		district.queue_free()
		await process_frame
	for key: String in CASES:
		_need(presets_seen.has(key), "did not observe a real unprotected sample: " + key)
	if not path.is_empty():
		var out := FileAccess.open(path, FileAccess.WRITE)
		if out:
			out.store_string(JSON.stringify({"before": before, "errors": errors, "seeds": report}, "  ") + "\n")
		else:
			_need(false, "could not open report: " + path)
	print("CAMERA_ARCHITECTURE ", "PASS" if errors.is_empty() else "FAIL", " seeds=", SEEDS, " cases=", presets_seen.keys(), " before=", before)
	quit(0 if errors.is_empty() else 1)
