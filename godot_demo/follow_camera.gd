extends RefCounted
## A world-space camera: input changes the requested orbit, never the solved lens.
## Collision is evaluated after the runner's move_and_slide (not in a render tween).

const Travel := preload("res://camera_travel.gd")
const OWN_LAYER := 20
const Chase := 0
const Near := 1
const First := 2
const ARM := [3.25, 2.05]
const PIVOT_Y := [1.23, 1.31, 1.60]
const FOV := [68.0, 62.0, 81.0]
const WORLD_MASK := 1 | 8 # district physics + the camera-only architectural shell
const SKIN := 0.055
# Angles in degrees (yaw, raised pitch). The open-street orbit is always tried first.
# A raised diagonal, then a side-on view, works even where two backs meet at 90°.
const OPTIONS := [Vector2.ZERO, Vector2(-32,0), Vector2(32,0),
		Vector2(-58,0), Vector2(58,0), Vector2(-86,0), Vector2(86,0),
		Vector2(0,60), Vector2(-55,57), Vector2(55,57),
		Vector2(-113,0), Vector2(113,0), Vector2(0,78),
		Vector2(-150,0), Vector2(150,0)]
const NAMES := ["center", "left32", "right32", "left58", "right58", "left86", "right86",
		"raised", "raised_left", "raised_right", "left113", "right113", "high", "left150", "right150"]

var _body: CharacterBody3D
var _eyes: Node3D
var _lens: Camera3D
var _sphere := SphereShape3D.new()
var _sweep := PhysicsShapeQueryParameters3D.new()
var _sight := PhysicsRayQueryParameters3D.new()
var _space: PhysicsDirectSpaceState3D
var _mode := Chase
var _travel := Travel.new()
var _desired_pose := Transform3D.IDENTITY
var _reset := true
var _valid := false
var _family := 0
var _bias := Vector2.ZERO
var _distance := 0.0
var _pivot := Vector3.ZERO
var _feet := Vector3.ZERO
var _aim := Vector3.ZERO
var _rig: Skeleton3D
var _chest_id := -1
var _head_id := -1
var _pelvis_id := -1
var _chest := Vector3.ZERO
var _head := Vector3.ZERO
var _pelvis := Vector3.ZERO
var _fov_slopes := Vector2.ONE
var _back := Vector3.BACK
var _pitch := 0.0
var _primary := 0.0
var _queries := 0
var _near_radius := 0.0
var _name := "pending"


func setup(body: CharacterBody3D, eyes: Node3D, lens: Camera3D) -> void:
	_body = body
	_eyes = eyes
	_lens = lens
	_sweep.shape = _sphere
	_sweep.collision_mask = WORLD_MASK
	_sweep.margin = 0.004
	_sweep.collide_with_areas = false
	_sweep.exclude = [body.get_rid()]
	_sight.collision_mask = WORLD_MASK
	_sight.collide_with_areas = false
	_sight.hit_from_inside = true
	_sight.exclude = [body.get_rid()]
	preset(Chase)
	on_spawn()


func preset(mode: int, animate: bool = false) -> void:
	var previous := _mode
	if animate and _valid:
		_travel.begin(previous, mode, _lens, _body.global_position, _aim.y - _feet.y)
	else:
		_travel.cut()
	_mode = mode
	_eyes.position = Vector3.UP * PIVOT_Y[mode]
	if not _travel.active:
		_lens.fov = FOV[mode]
		_lens.set_cull_mask_value(OWN_LAYER, mode != First)
	if previous == First or mode == First:
		_family = 0
		_bias = Vector2.ZERO
	_reset = true


func is_transitioning() -> bool:
	return _travel.active


func on_spawn() -> void:
	_travel.cut()
	_reset = true
	_family = 0
	_bias = Vector2.ZERO
	# Never carry a full-length offset into the destination. If actually locked,
	# hold the previously validated WORLD-space shot until the physics sync.
	if not _valid:
		_lens.global_transform = _eyes.global_transform
	_lens.reset_physics_interpolation()


func diagnostics() -> Dictionary:
	return {"mode": _mode, "family": _name, "distance": _distance, "pivot": _pivot,
			"primary_clearance": _primary, "probe_radius": _sphere.radius, "queries": _queries,
			"transitioning": _travel.active, "transition_fraction": _travel.fraction,
			"travel_detour_ticks": _travel.detours, "rendered_lens": _lens.global_position}


func bind_skeleton(rig: Skeleton3D) -> void:
	_rig = rig
	_chest_id = rig.find_bone("Chest")
	_head_id = rig.find_bone("Head")
	_pelvis_id = rig.find_bone("Pelvis")


func _update_landmarks() -> void:
	# Read the actual moving character where available: the GAME21 chest is not
	# centred on the capsule during a turn or stride. Only the *aim* stays unbobbed.
	if _rig and mini(_chest_id, mini(_head_id, _pelvis_id)) >= 0:
		_chest = _rig.to_global(_rig.get_bone_global_pose(_chest_id).origin)
		_head = _rig.to_global(_rig.get_bone_global_pose(_head_id).origin)
		_pelvis = _rig.to_global(_rig.get_bone_global_pose(_pelvis_id).origin)
	else:
		_chest = _feet + Vector3.UP * 1.34
		_head = _feet + Vector3.UP * 1.55
		_pelvis = _feet + Vector3.UP * 0.93


func _update_probe() -> void:
	# A centre ray misses wall edges at the near plane. Bound all four corners by
	# a sphere even for an ultrawide or portrait viewport (either keep-aspect mode).
	var sz := _lens.get_viewport().get_visible_rect().size
	var aspect := maxf(sz.x, 1.0) / maxf(sz.y, 1.0)
	var slope := tan(deg_to_rad(_lens.fov * 0.5))
	_fov_slopes = Vector2(slope * aspect, slope) if _lens.keep_aspect == Camera3D.KEEP_HEIGHT else Vector2(slope, slope / aspect)
	_near_radius = Vector3(_fov_slopes.x, _fov_slopes.y, 1.0).length() * _lens.near + 0.025
	var radius := maxf(0.18, _near_radius)
	if not is_equal_approx(_sphere.radius, radius):
		_sphere.radius = radius


func _free(point: Vector3) -> bool:
	_sweep.transform = Transform3D(Basis.IDENTITY, point)
	_sweep.motion = Vector3.ZERO
	_queries += 1
	return _space.intersect_shape(_sweep, 1).is_empty()


func _arm(dir: Vector3, length: float) -> float:
	_sweep.transform = Transform3D(Basis.IDENTITY, _pivot)
	_sweep.motion = dir * length
	_queries += 1
	var fractions := _space.cast_motion(_sweep)
	if fractions.is_empty():
		return 0.0
	if fractions[0] >= 1.0:
		return length
	return maxf(0.0, length * fractions[0] - SKIN)


func _hit(a: Vector3, b: Vector3) -> Dictionary:
	_sight.from = a
	_sight.to = b
	_queries += 1
	return _space.intersect_ray(_sight)


func _on_screen(at: Vector3, facing: Vector3, right: Vector3, up: Vector3, bone: Vector3) -> bool:
	var to_bone := bone - at
	var depth := to_bone.dot(facing)
	return depth > _lens.near and absf(to_bone.dot(right)) < depth * _fov_slopes.x * 0.96 and absf(to_bone.dot(up)) < depth * _fov_slopes.y * 0.96


func _visible_bone(at: Vector3, bone: Vector3) -> bool:
	var obstacle := _hit(at, bone)
	# A stride may press the anatomical joint a few mm into the lip of a sill.
	# Only forgive a hit on the final 15 mm of the body anchor, never on the lens,
	# near plane, or the sweep. Grazing along the back of a wall is still blocked.
	return obstacle.is_empty() or bone.distance_squared_to(obstacle.position) < 0.015 * 0.015


func _framed_from(at: Vector3) -> bool:
	var facing := at.direction_to(_aim)
	var right := facing.cross(Vector3.UP).normalized()
	var up := right.cross(facing)
	if not _on_screen(at, facing, right, up, _chest) or not _visible_bone(at, _chest):
		return false
	if _on_screen(at, facing, right, up, _head) and _visible_bone(at, _head):
		return true
	return _on_screen(at, facing, right, up, _pelvis) and _visible_bone(at, _pelvis)


func _escape_options() -> Array:
	# A two-wall pocket can leave only a narrow diagonally upward path. Find the
	# free bisector from actual architecture, rather than relying on fixed yaw samples.
	var away := Vector3.ZERO
	for wall_dir: Vector3 in [Vector3.RIGHT, Vector3.LEFT, Vector3.FORWARD, Vector3.BACK]:
		var hit := _hit(_pivot, _pivot + wall_dir * 1.45)
		if not hit.is_empty():
			var normal: Vector3 = hit.normal
			away += normal.slide(Vector3.UP) * (1.0 - _pivot.distance_to(hit.position) / 1.45)
	if away.length_squared() < 0.0025:
		away = -_back
	var yaw := rad_to_deg(_back.signed_angle_to(away.normalized(), Vector3.UP) - (0.12 if _mode == Near else 0.0))
	# If the *eye* is pitched down the nominal boom already points upward.
	# Under a canopy free space can be entirely BELOW that cone. Try a level
	# and a low view in the requested heading as well as along the free wall side.
	var extras := [Vector2(0, -47), Vector2(-55, -47), Vector2(55, -47)]
	for swing: float in [0.0, -17.0, 17.0]:
		for lift: float in [0.0, 39.0, 68.0, 78.0, -47.0, -78.0]:
			extras.append(Vector2(wrapf(yaw + swing, -180.0, 180.0), lift))
	return extras


func _direction(bias: Vector2) -> Vector3:
	var shoulder := 0.12 if _mode == Near else 0.0
	var yaw := deg_to_rad(bias.x) + shoulder
	var pitch := lerpf(_pitch, -1.37 if bias.y >= 0.0 else 0.64, absf(bias.y) / 78.0)
	return _back.rotated(Vector3.UP, yaw) * cos(pitch) - Vector3.UP * sin(pitch)


func _select_origin() -> bool:
	# cast_motion ignores objects ALREADY intersecting its starting shape. Do not
	# cast from inside an overhanging ornament; move the pivot within the capsule.
	var center := _eyes.global_position
	_pivot = center
	if _free(center):
		return true
	if _mode == First:
		# Keep the actual eye height; only a slight lean is appropriate if the
		# geometric eye meets a projecting trim piece the capsule cannot feel.
		for delta: Vector3 in [Vector3.DOWN * 0.085, Vector3.UP * 0.085,
				Vector3.FORWARD * 0.12, Vector3.BACK * 0.12, Vector3.LEFT * 0.12, Vector3.RIGHT * 0.12]:
			var eye := center + _body.global_basis * delta
			if _free(eye):
				_pivot = eye
				return true
		return false
	for shift in [-0.16, -0.34, 0.17, -0.51]:
		var test := center + Vector3.UP * float(shift)
		if _free(test):
			_pivot = test
			return true
	for side in [-0.095, 0.095]:
		var test := center + _body.global_basis.x * float(side) - Vector3.UP * 0.08
		if _free(test):
			_pivot = test
			return true
	return false


func travel_can_see_actor(at: Vector3) -> bool:
	var hit := _hit(at, _chest)
	# A shallow contact at the moving shirt is not an occluder *between* camera
	# and person; still require one other exposed landmark. This cannot excuse a
	# collision with the radius/near plane checked separately by the chord sweep.
	if not hit.is_empty() and _chest.distance_squared_to(hit.position) > 0.065 * 0.065:
		return false
	return _visible_bone(at, _head) or _visible_bone(at, _pelvis)


func travel_frames_body(at: Vector3, orientation: Basis) -> bool:
	return _on_screen(at, -orientation.z, orientation.x, orientation.y, _chest) and (
			_on_screen(at, -orientation.z, orientation.x, orientation.y, _head)
			or _on_screen(at, -orientation.z, orientation.x, orientation.y, _pelvis))


func travel_segment_clear(a: Vector3, b: Vector3) -> bool:
	# This sweeps the *travelled segment*, distinct from the radial sweep that
	# validates a target orbit. The bound covers the actual near quad at this FOV.
	_sphere.radius = _near_radius
	if not _free(a) or not _free(b):
		return false
	var route := b - a
	if route.length_squared() < 0.000001:
		return true
	_sweep.transform = Transform3D(Basis.IDENTITY, a)
	_sweep.motion = route
	_queries += 1
	var hits := _space.cast_motion(_sweep)
	return not hits.is_empty() and hits[0] >= 0.99999


func solve(dt: float) -> bool:
	var old_fov := _lens.fov
	if _travel.active:
		_lens.fov = move_toward(old_fov, _travel.advance(dt, FOV[_mode]), maxf(dt, 0.0) * 70.0)
	else:
		_lens.fov = FOV[_mode]
	if not _solve_target(dt):
		_lens.fov = old_fov
		return false
	if _travel.active:
		# A wider FOV must not invalidate a frame still at its former position.
		# Keep the old near quad until there is room and catch up (bounded slew).
		if _lens.fov > old_fov:
			_sphere.radius = _near_radius
			if not _free(_lens.global_position):
				_lens.fov = old_fov
				_update_probe()
		_travel.present(self, dt, _lens, _desired_pose, _mode, _feet,
				_eyes.global_basis, PIVOT_Y[_mode], _head, OWN_LAYER, FOV[_mode])
	else:
		_lens.global_transform = _desired_pose
		_lens.set_cull_mask_value(OWN_LAYER, _mode != First)
	return true


func _solve_target(dt: float) -> bool:
	_space = _body.get_world_3d().direct_space_state
	_queries = 0
	_feet = _body.global_position
	_back = _body.global_basis.z.slide(Vector3.UP).normalized()
	_pitch = clampf(_eyes.rotation.x, -1.37, 1.37)
	_update_probe()
	if _mode == First:
		_sphere.radius = _near_radius
	if not _select_origin():
		# Only the extra comfort margin is negotiable. An ornament may squeeze
		# inside the gameplay capsule: still reserve every actual near-plane corner.
		_sphere.radius = _near_radius
		if not _select_origin():
			# No legal starting sphere. Keep the last proven world-space lens.
			_name = "no_clear_origin"
			return false
	if _mode == First:
		if _travel.active:
			_update_landmarks()
		_aim = _eyes.global_position
		_desired_pose = Transform3D(_eyes.global_basis, _pivot)
		_distance = 0.0
		_primary = 0.0
		_name = "eyes"
		_valid = true
		_reset = false
		return true
	_aim = _eyes.global_position
	_update_landmarks()
	var desired: float = ARM[_mode]
	var comfortable := 1.47 if _mode == Chase else 1.22
	var main_dir := _direction(Vector2.ZERO)
	_primary = _arm(main_dir, desired)
	var chosen := 0
	var limit := _primary
	var direction := main_dir
	# Extra room is required to return from a side view, not to leave the centre.
	# Inside this band a previous choice wins ties; small movements cannot alternate shoulders.
	var release := comfortable + (0.32 if _family != 0 else 0.0)
	var wanted := Vector2.ZERO
	if _primary < release or not _framed_from(_pivot + main_dir * _primary):
		var best := -INF
		var family_pool: Array = OPTIONS
		for round_index in 2:
			if round_index == 1:
				if limit >= comfortable and best >= 0.0:
					break
				family_pool = _escape_options()
			for item in family_pool.size():
				var i := item if round_index == 0 else OPTIONS.size() + item
				var option: Vector2 = family_pool[item]
				var d := main_dir if i == 0 else _direction(option)
				var safe := _primary if i == 0 else _arm(d, desired)
				# Prioritize readable working distance over the regular over-shoulder yaw.
				var score := minf(safe, comfortable + 0.49) - maxf(1.0 - safe, 0.0) * 2.7
				score -= absf(option.x) * 0.0045 + absf(option.y) * 0.007
				if i == _family:
					score += 0.18
				if score <= best:
					continue
				if not _framed_from(_pivot + d * safe):
					score -= 5.0
				if score > best:
					best = score
					chosen = i
					direction = d
					limit = safe
					wanted = option

	if not _reset and not _bias.is_equal_approx(wanted):
		var blend := 1.0 - exp(-13.0 * dt)
		var next := Vector2(rad_to_deg(lerp_angle(deg_to_rad(_bias.x), deg_to_rad(wanted.x), blend)),
				lerpf(_bias.y, wanted.y, blend))
		if next.distance_to(wanted) < 0.32:
			next = wanted
		var between := _direction(next)
		var intermediate := _arm(between, desired)
		# Don't interpolate across the wall between two good branches. An instant
		# reframe here is preferable to a shot from inside the back of the head.
		if intermediate >= minf(comfortable * 0.96, limit - 0.10) and _framed_from(_pivot + between * intermediate):
			_bias = next
			direction = between
			limit = intermediate
		else:
			_bias = wanted
	else:
		_bias = wanted
	_family = chosen
	_name = NAMES[chosen] if chosen < NAMES.size() else ("under_cover" if wanted.y < 0.0 else "wall_bisector")
	if _reset or not _valid or limit <= _distance:
		_distance = limit
	else:
		_distance = lerpf(_distance, limit, 1.0 - exp(-5.5 * dt))
		if limit - _distance < 0.002:
			_distance = limit
	var pos := _pivot + direction * _distance
	if limit - _distance > 0.035 and not _framed_from(pos) and _framed_from(_pivot + direction * limit):
		# Rare sill: the previous zoom hides the head but the resolved zoom can
		# see it. Do not prolong that occlusion just to finish a release tween.
		_distance = limit
		pos = _pivot + direction * limit
	if pos.distance_squared_to(_aim) > 0.000025:
		_desired_pose = Transform3D(Basis.looking_at(pos.direction_to(_aim), Vector3.UP), pos)
	else:
		_desired_pose = Transform3D(_eyes.global_basis, pos)
	_valid = true
	_reset = false
	return true
