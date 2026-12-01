extends RefCounted
## Independent of the gameplay motion driver. Measure actual bound vertices rather
## than treating the ankle joint or the importer's static AABB as a moving sole.
var issues: Array[String] = []
var meshes := 0
var max_bind_error := 0.0
var height := 0.0
var bottom_at_rest := INF
var boot_sites := []
var rig: Skeleton3D
var actor: Node3D


func setup(body: Node3D, skeleton: Skeleton3D) -> void:
	actor = body
	rig = skeleton
	var highest := -INF
	var feet_sides := {}
	for entry in body.find_children("*", "MeshInstance3D", true, false):
		var mi := entry as MeshInstance3D
		if not mi.is_visible_in_tree(): continue
		if mi.mesh == null or mi.skin == null or mi.get_node_or_null(mi.skeleton) != rig:
			issues.append("%s is visible but not bound to the one GAME21 rig" % mi.name)
			continue
		meshes += 1
		var skin := mi.skin
		var map: Array[int] = []
		for idx in skin.get_bind_count():
			var named := skin.get_bind_name(idx)
			var bone := rig.find_bone(named) if not String(named).is_empty() else skin.get_bind_bone(idx)
			if bone < 0 or bone >= rig.get_bone_count():
				issues.append("%s invalid inverse bind %d" % [mi.name, idx])
				return
			map.append(bone)
			var neutral := rig.get_bone_global_rest(bone) * skin.get_bind_pose(idx)
			# V6 exports use an identity mesh transform against the canonical GAME21 skin.
			max_bind_error = maxf(max_bind_error, neutral.origin.length())
			for axis in 3:
				max_bind_error = maxf(max_bind_error, (neutral.basis[axis] - Basis.IDENTITY[axis]).length())
		var to_local := actor.global_transform.affine_inverse() * mi.global_transform
		var rest_box: AABB = to_local * mi.mesh.get_aabb()
		highest = maxf(highest, rest_box.end.y)
		bottom_at_rest = minf(bottom_at_rest, rest_box.position.y)
		if String(mi.name).to_lower().contains("footwear_"):
			feet_sides[String(mi.name).right(1).to_lower()] = true
			_build_sole(mi, map)
	height = highest - bottom_at_rest
	if max_bind_error > 0.00035: issues.append("inverse binds do not match the artist's common rest")
	if not feet_sides.has("l") or not feet_sides.has("r") or boot_sites.size() < 2:
		issues.append("visible, weighted sole geometry required for both shoes")


func _build_sole(mi: MeshInstance3D, map: Array[int]) -> void:
	for s in mi.mesh.get_surface_count():
		var arrays := mi.mesh.surface_get_arrays(s)
		if arrays.size() != Mesh.ARRAY_MAX or arrays[Mesh.ARRAY_BONES] == null or arrays[Mesh.ARRAY_WEIGHTS] == null:
			issues.append("%s missing vertex bone weights" % mi.name)
			continue
		var vertices: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
		var joints: PackedInt32Array = arrays[Mesh.ARRAY_BONES]
		var weights: PackedFloat32Array = arrays[Mesh.ARRAY_WEIGHTS]
		var stride := 8 if joints.size() == vertices.size() * 8 else 4
		if vertices.is_empty() or vertices.size() * stride != joints.size() or joints.size() != weights.size():
			issues.append("%s inconsistent skin vertex arrays" % mi.name)
			continue
		# Lowest original vertex per 18mm horizontal square: includes toes,
		# heels and edges instead of inventing one support marker.
		var cells := {}
		for v in vertices.size():
			var p := vertices[v]
			var key := Vector2i(floori(p.x / 0.018), floori(p.z / 0.018))
			if not cells.has(key) or p.y < vertices[cells[key]].y:
				cells[key] = v
		var sites := []
		for v: int in cells.values():
			var positions := PackedVector3Array()
			var wts := PackedFloat32Array()
			var ids := PackedInt32Array()
			var weight_sum := 0.0
			for n in stride:
				var w := weights[v * stride + n]
				if w <= 0.0: continue
				var bind := joints[v * stride + n]
				if bind < 0 or bind >= map.size():
					issues.append("sole vertex bound to unused/out-of-range bone")
					return
				ids.append(map[bind])
				wts.append(w)
				positions.append(mi.skin.get_bind_pose(bind) * vertices[v])
				weight_sum += w
			if absf(weight_sum - 1.0) > 0.002:
				issues.append("sole vertex weights do not sum to one")
				return
			sites.append([ids, wts, positions])
		if not sites.is_empty(): boot_sites.append(sites)


func moving_sole_height() -> float:
	# CPU linear blend skinning from the real inverse binds and displayed poses.
	var to_actor := actor.global_transform.affine_inverse() * rig.global_transform
	var matrix: Array[Transform3D] = []
	for j in rig.get_bone_count():
		matrix.append(to_actor * rig.get_bone_global_pose(j))
	var low := INF
	for surface: Array in boot_sites:
		for row: Array in surface:
			var y := 0.0
			var ids: PackedInt32Array = row[0]
			for n in ids.size():
				var bone: int = ids[n]
				var pos: Vector3 = row[2][n]
				y += (matrix[bone] * pos).y * float(row[1][n])
			low = minf(low, y)
	return low
