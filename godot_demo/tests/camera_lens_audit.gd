extends RefCounted
## External observer: no camera-rig imports, debug-state reads or calls to its placement code.
## Checks the live active lens against physics AND rendered mesh faces, plus the animated skeleton.
const ORACLE := 1 << 20 # Test-only physics layer; no game body/ray sees it.
const ENV := 1 | 8 | ORACLE
const SHELL_PREFIXES := ["PanelFront_", "ResidentialPlinth", "ApartmentRecessBacking",
	"FireWallReturn", "ShopAwning", "EntryAwning", "StreetOverpass", "PassagePier",
	"PassageUpperBay", "PassageRoof", "AddressPlate", "ApartmentRoof", "PanelBack", "Eave",
	"RainPipe", "PassageDrain", "BeyondCorner", "UtilityVent", "CourtyardBench"]
var player
var space: PhysicsDirectSpaceState3D
var cam: Camera3D
var skeleton: Skeleton3D
var skin: Array[MeshInstance3D] = []
var tag: MeshInstance3D
var bone_ids: Array[int] = []
var point_shape := SphereShape3D.new()
var ball := PhysicsShapeQueryParameters3D.new()
var triangles := 0
var mesh_instances := 0
var chest_vertices: Array[Dictionary] = []


func setup(p) -> bool:
	player = p
	cam = p.camera
	space = p.get_world_3d().direct_space_state
	tag = p.get_node("CourierTag")
	var found: Array[Node] = p.visual.find_children("*","Skeleton3D",true,false)
	if found.size() != 1: return false
	skeleton = found[0]
	for bone: String in ["Chest","Head","Pelvis"]:
		var i := skeleton.find_bone(bone)
		if i < 0: return false
		bone_ids.append(i)
	for mi: MeshInstance3D in p.visual.find_children("*","MeshInstance3D",true,false):
		if mi.skin != null: skin.append(mi)
	point_shape.radius = 0.009
	ball.shape = point_shape
	ball.collision_mask = ENV
	_cache_chest_skin()
	return not skin.is_empty() and chest_vertices.size() >= 32


func hits(a: Vector3,b: Vector3,mask: int = ENV) -> Dictionary:
	if a.distance_squared_to(b) < 0.0000001: return {}
	var q := PhysicsRayQueryParameters3D.create(a,b,mask)
	q.hit_from_inside = true
	q.hit_back_faces = true
	return space.intersect_ray(q)


func ball_blocked(at: Vector3, radius: float, mask: int) -> bool:
	point_shape.radius = radius
	ball.transform = Transform3D(Basis.IDENTITY,at)
	ball.collision_mask = mask
	return not space.intersect_shape(ball,1).is_empty()


func add_render_oracle(game, fixtures: Array[Vector3]) -> void:
	# Bake actual imported/displayed faces, not AABBs, collider names or production collision math.
	# A single double-sided concave shape, world coordinates (nonuniform scale is baked).
	# Limit it to the streets travelled; doing this to an entire city per seed wastes memory.
	var parent: Node = game.district.get_node("PanelSectionsCity")
	var faces := PackedVector3Array()
	var face_cache := {}
	for anchor: Node3D in parent.get_children():
		var include := false
		for prefix: String in SHELL_PREFIXES:
			if str(anchor.name).begins_with(prefix):
				include = true
				break
		if not include: continue
		var close := false
		for x: Vector3 in fixtures:
			if anchor.global_position.distance_squared_to(x) < 7.3 * 7.3:
				close = true
				break
		if not close: continue
		var meshes := anchor.find_children("*","MeshInstance3D",true,false)
		if anchor is MeshInstance3D: meshes.append(anchor)
		for mi: MeshInstance3D in meshes:
			if not mi.is_visible_in_tree() or mi.mesh == null: continue
			var id := mi.mesh.get_instance_id()
			if not face_cache.has(id):
				face_cache[id] = mi.mesh.get_faces()
			var local: PackedVector3Array = face_cache[id]
			if local.is_empty(): continue
			faces.append_array(mi.global_transform * local)
			mesh_instances += 1
	if faces.is_empty(): return
	triangles = faces.size() / 3
	var mesh_shape := ConcavePolygonShape3D.new()
	mesh_shape.backface_collision = true
	mesh_shape.set_faces(faces)
	var body := StaticBody3D.new()
	body.name = "IndependentRenderedTriangles"
	body.collision_layer = ORACLE
	body.collision_mask = 0
	var collision := CollisionShape3D.new()
	collision.shape = mesh_shape
	body.add_child(collision)
	game.add_child(body)


func bone_world(which: int) -> Vector3:
	return skeleton.to_global(skeleton.get_bone_global_pose(bone_ids[which]).origin)



func _cache_chest_skin() -> void:
	# Regular cylindrical sample of the actual worn top: 16 sectors x 5 distinct
	# chest heights. Each occupied bin retains an ORIGINAL skin vertex including its
	# imported blend weights/normal. The exact same bins are used on every map.
	var best := {}
	for mi: MeshInstance3D in skin:
		if not mi.is_visible_in_tree() or not str(mi.name).begins_with("torso_"): continue
		for surf in mi.mesh.get_surface_count():
			var arrays := mi.mesh.surface_get_arrays(surf)
			var verts: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
			var norms: PackedVector3Array = arrays[Mesh.ARRAY_NORMAL]
			var indices: PackedInt32Array = arrays[Mesh.ARRAY_BONES]
			var weights: PackedFloat32Array = arrays[Mesh.ARRAY_WEIGHTS]
			if verts.is_empty() or weights.is_empty() or indices.is_empty() or norms.size()!=verts.size(): continue
			var stride := indices.size()/verts.size()
			var binds := {}
			for j in mi.skin.get_bind_count():
				var idx := mi.skin.get_bind_bone(j)
				if idx < 0: idx = skeleton.find_bone(mi.skin.get_bind_name(j))
				if idx >= 0: binds[j] = [idx,mi.skin.get_bind_pose(j)]
			for i in range(0,verts.size(),3):
				var blends := []
				for k in stride:
					var weight := weights[i*stride+k]
					var id := indices[i*stride+k]
					if weight > .001 and binds.has(id): blends.append([binds[id][0],binds[id][1],weight])
				if blends.is_empty(): continue
				var row := {"v":verts[i],"n":norms[i],"binds":blends}
				var delta: Vector3 = _shirt_point(row)[0] - bone_world(0)
				var flat := Vector2(delta.x,delta.z).length()
				if absf(delta.y)>.150 or flat<.06 or flat>.29: continue
				var theta := atan2(delta.x,delta.z)
				var sector := posmod(roundi(theta*16.0/TAU),16)
				var band := clampi(roundi(delta.y/.06),-2,2)
				var cell := (band+2)*16+sector
				var angle_error := angle_difference(theta,sector*TAU/16.0)/(PI/16.0)
				var height_error := (delta.y-float(band)*.06)/.03
				var cost := angle_error*angle_error + height_error*height_error
				if not best.has(cell) or cost < float(best[cell][0]): best[cell] = [cost,row]
	for key: int in best: chest_vertices.append(best[key][1])


func _shirt_point(row: Dictionary) -> Array:
	var here := Vector3.ZERO
	var normal := Vector3.ZERO
	for blend: Array in row.binds:
		var xf: Transform3D = skeleton.get_bone_global_pose(blend[0])*blend[1]
		here += (xf*row.v)*float(blend[2])
		normal += (xf.basis*row.n)*float(blend[2])
	return [skeleton.to_global(here),(skeleton.global_basis*normal).normalized()]


func _shirt_witnesses(lens: Vector3, rect: Rect2, mask: int = ENV) -> int:
	var seen: Array[Vector3] = []
	for row: Dictionary in chest_vertices:
		var data := _shirt_point(row)
		var pt: Vector3 = data[0]
		if data[1].dot((lens-pt).normalized()) < .09: continue
		if cam.is_position_behind(pt) or not rect.has_point(cam.unproject_position(pt)): continue
		if not hits(lens,pt,mask).is_empty(): continue
		var spaced := true
		for item: Vector3 in seen: spaced = spaced and item.distance_to(pt)>.055
		if spaced: seen.append(pt)
	return seen.size()


func _endpoint_witness(lens: Vector3, chest: Vector3, surface: Dictionary) -> float:
	# This is not ray padding. ONLY a chest already intersecting a rendered GLB
	# at the destination can use a 4/8/12 mm exposed skin point. Nothing is
	# subtracted from camera/near-plane checks or intersections elsewhere.
	if surface.is_empty() or not ball_blocked(chest,.012,ORACLE): return 0.0
	var normal: Vector3 = surface.normal
	if normal.is_zero_approx(): return 0.0
	if normal.dot(lens-chest)<0: normal = -normal
	for epsilon: float in [.004,.008,.012]:
		var candidate := chest + normal*epsilon
		if hits(lens,candidate).is_empty(): return epsilon
	return 0.0


func presented(mi: MeshInstance3D) -> bool:
	return mi.is_visible_in_tree() and (cam.cull_mask & mi.layers) != 0


func shot() -> Dictionary:
	var ct := cam.get_camera_transform()
	var sz := cam.get_viewport().get_visible_rect().size
	var corners: Array[Vector3] = []
	for pt: Vector2 in [Vector2.ZERO,Vector2(sz.x,0),sz,Vector2(0,sz.y)]:
		corners.append(cam.project_position(pt,cam.near))
	return {"pos":ct.origin,"rot":ct.basis.get_rotation_quaternion(),"fov":cam.fov,"corners":corners}


func crosses_geometry(before: Dictionary, after: Dictionary) -> bool:
	# A good end point is not enough for a moving lens; include the four swept
	# near-plane corners. Compare against world, conservative shell AND authored triangles.
	if not hits(before.pos,after.pos).is_empty(): return true
	for i in 4:
		if not hits(before.corners[i],after.corners[i]).is_empty(): return true
	return false


func examine(mode: int, blending := false, eye_leg := false) -> Dictionary:
	var errors: Array[String] = []
	var lens := cam.get_camera_transform().origin
	var feet: Vector3 = player.global_position
	var view := cam.get_viewport()
	if not cam.current or view.get_camera_3d() != cam: errors.append("not_active_lens")
	if not cam.global_transform.is_finite(): errors.append("nonfinite_pose")
	var worn := 0
	var own_seen := 0
	for mi: MeshInstance3D in skin:
		if mi.is_visible_in_tree(): worn += 1
		if presented(mi): own_seen += 1
	var own_drawn := own_seen > 0
	var eye_gap := lens.distance_to(feet+Vector3.UP*1.60)
	var head_gap := lens.distance_to(bone_world(1))
	if worn == 0: errors.append("own_skin_hidden_from_world")
	if not blending:
		if own_drawn != (mode != 2): errors.append("wrong_body_visibility")
		if absf(cam.fov - [68.0,62.0,81.0][mode])>.2: errors.append("settled_fov_wrong")
	elif not eye_leg and not own_drawn:
		errors.append("third_to_third_hid_character")
	elif not own_drawn and minf(eye_gap,head_gap)>.79:
		errors.append("skin_vanished_before_approaching_head")
	if own_drawn and minf(eye_gap,head_gap)<.295: errors.append("rendering_from_inside_own_head")
	if presented(tag) != (own_drawn and player.courier_tag != "hidden"):
		errors.append("wrong_tag_visibility")
	if tag.is_visible_in_tree() != (player.courier_tag != "hidden"): errors.append("world_lost_active_courier_tag")
	var visible_rect := view.get_visible_rect()
	var s := visible_rect.size
	var near_points: Array[Vector3] = []
	# Godot's actual viewport projection incl. aspect and clipping distance. A ray down
	# just the centre would miss the corners of a wide near plane sliding across a wall.
	for at: Vector2 in [Vector2.ZERO,Vector2(s.x,0),s,Vector2(0,s.y),s*.5]:
		near_points.append(cam.project_position(at,cam.near))
	var lens_collision := ball_blocked(lens,.009,ENV)
	for pt: Vector3 in near_points:
		lens_collision = lens_collision or ball_blocked(pt,.009,ENV) or not hits(lens,pt).is_empty()
	for i in 4:
		lens_collision = lens_collision or not hits(near_points[i],near_points[(i+1)%4]).is_empty()
		lens_collision = lens_collision or not hits(near_points[i],near_points[(i+2)%4]).is_empty()
	if lens_collision: errors.append("lens_or_near_plane_in_scenery")
	var chest := bone_world(0)
	var head := bone_world(1)
	var pelvis := bone_world(2)
	var visible_bones := 0
	var projected_chest := false
	var projected_bones := 0
	var clear_chest := false
	var raw_chest := false
	var endpoint_m := 0.0
	var candidate_offset := 0.0
	var authored_center_blocked := false
	var shell_only := false
	var shirt_points := 0
	var region := visible_rect.grow(-2.0)
	for point: Vector3 in [chest,head,pelvis]:
		var obstruction := hits(lens,point)
		var clear := obstruction.is_empty()
		if point == chest:
			raw_chest = clear
			if not clear and own_drawn:
				var authored := hits(lens,point,ORACLE)
				authored_center_blocked = not authored.is_empty()
				# The camera may never occupy a conservative shell. The shell itself
				# is not painted, though. Disambiguate a shell touching the chest
				# ONLY with positive local source-geometry coverage and visible skin.
				if not lens_collision and authored.is_empty() and obstruction.collider.collision_layer == 8 \
						and ball_blocked(point,.012,8) and ball_blocked(point,.095,ORACLE) \
						and hits(lens,point,1|4|ORACLE).is_empty():
					shirt_points = _shirt_witnesses(lens,region,1|4|ORACLE)
					if shirt_points >= 2:
						clear = true
						shell_only = true
				var offset := _endpoint_witness(lens,point,authored)
				candidate_offset = offset
				if not clear and offset > 0:
					shirt_points = _shirt_witnesses(lens,region)
					if shirt_points >= 2:
						clear = true
						endpoint_m = offset
		var projected := not cam.is_position_behind(point) and region.has_point(cam.unproject_position(point))
		if projected: projected_bones += 1
		if clear and projected: visible_bones += 1
		if point == chest:
			projected_chest = projected
			clear_chest = clear
	if own_drawn:
		if not clear_chest: errors.append("architecture_between_lens_and_chest")
		# During the last arm's length into/out of the eyes, a tight crop of
		# the head/shoulder is natural. Still require a genuine live visible
		# anatomical point and no scene between the lens and the torso.
		if blending and eye_leg and minf(eye_gap,head_gap)<.86:
			if visible_bones == 0: errors.append("no_visible_character_before_skin_handoff")
		else:
			if not projected_chest or projected_bones < 2: errors.append("character_out_of_frame")
			elif visible_bones < 2: errors.append("fewer_than_two_visible_core_bones")
	elif not blending:
		if cam.get_camera_transform().basis.z.dot(player.eyes.global_basis.z) < .998:
			errors.append("first_not_facing_look_direction")
		if absf(lens.y - feet.y - 1.60) > .12 or Vector2(lens.x-feet.x,lens.z-feet.z).length() > .16:
			errors.append("first_not_at_eyes")
	var size_fraction := absf(cam.unproject_position(head).y - cam.unproject_position(feet).y)/s.y if own_drawn else 0.0
	var detail := {}
	if not errors.is_empty():
		detail = {"lens_m_to_chest":lens.distance_to(chest),"projected_bones":projected_bones,"visible_bones":visible_bones,
			"projected_chest":projected_chest, "chest":str(chest),"viewport":str(s),
			"actual_worn_shirt_visible_samples":shirt_points,"exposed_chest_candidate_mm":candidate_offset*1000.0}
		if not clear_chest:
			var blockers := []
			for layer: int in [1,8,ORACLE]:
				var hit := hits(lens,chest,layer)
				if not hit.is_empty():
					blockers.append({"layer":layer,"part":str(hit.collider.name),"surface_xyz":str(hit.position)})
			detail.chest_blockers = blockers
	return {"errors":errors,"detail":detail,"chest_distance":lens.distance_to(chest),
		"height_fraction":size_fraction,"bones":visible_bones,"lens":lens,"eye_height":lens.y-feet.y,
		"own_drawn":own_drawn,"eye_gap":eye_gap,"head_gap":head_gap,"raw_chest_blocked":own_drawn and not raw_chest,"authored_center_blocked":authored_center_blocked,
		"shell_only":shell_only,"endpoint_m":endpoint_m,"shirt_points":shirt_points}
