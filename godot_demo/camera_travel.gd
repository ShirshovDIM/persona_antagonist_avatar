extends RefCounted
## Inter-preset dolly for one real lens. It never animates the actor or a screen overlay.
## All positions, including the segment actually travelled, are cleared by the follow rig.

const EYE_MODE := 2
const HIDE_HEAD := 0.44
const SHOW_HEAD := 0.55
const MAX_SPEED := 11.0 # metres/sec, including a reroute around a corner
const MAX_TURN := 6.3 # rad/sec: a blocked shoulder can be on the opposite side

var active := false
var fraction := 1.0
var detours := 0
var _clock := 0.0
var _period := 0.50
var _curve := 0.0
var _step := 0.0
var _start_fov := 68.0
var _from_height := 1.23
var _uses_eye := false
var _previous_body := Vector3.ZERO
var _route: Array[Vector3] = []
var _route_target := Vector3.ZERO
var _planned := false


func begin(_previous: int, goal: int, lens: Camera3D, feet: Vector3, aim_height: float) -> void:
	# Retargeting before the camera actually reached the eyes is not an exit
	# from first person. Keep framing the exterior shot the spectator still sees.
	_uses_eye = goal == EYE_MODE or not lens.get_cull_mask_value(20)
	_previous_body = feet
	_period = 0.53 if _uses_eye else 0.45
	_start_fov = lens.fov
	_from_height = clampf(aim_height, 1.12, 1.60)
	_clock = 0.0
	_curve = 0.0
	fraction = 0.0
	_route.clear()
	_planned = false
	detours = 0
	active = true


func cut() -> void:
	active = false
	fraction = 1.0
	_route.clear()


func advance(dt: float, target_fov: float) -> float:
	_clock += maxf(dt, 0.0)
	fraction = minf(_clock / _period, 1.0)
	var next_curve := smoothstep(0.0, 1.0, fraction)
	# Incremental form of the same smoothstep; targets may move between ticks.
	_step = clampf((next_curve - _curve) / maxf(1.0 - _curve, 0.00001), 0.0, 1.0)
	if fraction >= 1.0:
		_step = 1.0
	_curve = next_curve
	return lerpf(_start_fov, target_fov, _curve)


func _edge(rig, a: Vector3, b: Vector3, hub: Vector3, exterior: bool) -> bool:
	if a.distance_squared_to(b) < 0.000001:
		return true
	if exterior:
		# Two external presets must not take a shortcut through the runner's neck.
		var closest := Geometry3D.get_closest_point_to_segment(hub, a, b)
		if closest.distance_squared_to(hub) < 0.58 * 0.58:
			return false
	if not rig.travel_segment_clear(a, b):
		return false
	if exterior:
		# Geometric clearance of the lens is not visibility of the actor. Sample the
		# swept view cone to the *real chest* as well so a plinth cannot slide across
		# the running figure midway through an otherwise unobstructed traversal.
		var n := clampi(ceili(a.distance_to(b) / 0.32), 1, 16)
		for j in range(1, n+1):
			if not rig.travel_can_see_actor(a.lerp(b, float(j) / n)):
				return false
	return true


func _plan(rig, start: Vector3, end: Vector3, hub: Vector3, exterior: bool) -> void:
	_route.clear()
	_route_target = end
	_planned = true
	# Both ends are safe already, but their chord may cut through an awning or
	# facade. Search local bridge points towards the runner and around the shoulders.
	var a := hub.direction_to(start)
	var b := hub.direction_to(end)
	var mid := a + b
	if mid.length_squared() < 0.02:
		mid = a.cross(Vector3.UP)
	mid = mid.normalized()
	var dirs := [mid, a, b, (mid + Vector3.UP).normalized(), (a + Vector3.UP).normalized(),
			(b + Vector3.UP).normalized(), Vector3.UP, (mid - Vector3.UP * 0.42).normalized()]
	for i in 8:
		var flat := Vector3.BACK.rotated(Vector3.UP, TAU * float(i) / 8.0)
		dirs.append(flat)
		dirs.append((flat + Vector3.UP * 0.7).normalized())
	var best := INF
	for radius: float in [0.88, 1.35, 1.85, 0.45]:
		if exterior and radius < 0.65:
			continue
		for dir: Vector3 in dirs:
			var via := hub + dir * radius
			var length := start.distance_to(via) + via.distance_to(end)
			if length + 0.02 >= best or not _edge(rig, start, via, hub, exterior):
				continue
			if _edge(rig, via, end, hub, exterior):
				best = length
				_route.assign([via])
		if best < INF:
			return
	# A street corner can need two bends: retract along already observable arms
	# before crossing, then expand. Never accept an unchecked last segment.
	for radius: float in [1.0, 0.75, 1.5, 0.49]:
		var v0 := hub + a * radius
		var v1 := hub + b * radius
		if _edge(rig, start, v0, hub, exterior) and _edge(rig, v0, v1, hub, exterior) and _edge(rig, v1, end, hub, exterior):
			_route.assign([v0, v1])
			return


func _aim_basis(at: Vector3, focus: Vector3, fallback: Basis) -> Basis:
	var forward := at.direction_to(focus)
	if forward.length_squared() < 0.5 or absf(forward.dot(Vector3.UP)) > 0.999:
		return fallback
	return Basis.looking_at(forward, Vector3.UP)


func _turn(old: Basis, wanted: Basis, dt: float) -> Basis:
	# Parallel-transport the horizon while aiming. A single full quaternion slerp
	# through an overhead pole spends its turn budget rolling ~180°, leaving the
	# character outside the lens. Prioritise the optical axis, then level the roll.
	var initial := old.orthonormalized()
	var final := wanted.orthonormalized()
	var from := -initial.z
	var to := -final.z
	var tilt := from.angle_to(to)
	var budget := MAX_TURN * dt
	var used := minf(tilt, budget)
	var posed := initial
	if used > 0.00001:
		var axis := from.cross(to)
		if axis.length_squared() < 0.0000001:
			axis = initial.y
		posed = Basis(axis.normalized(), used) * initial
	var facing := -posed.z
	var up := final.y.slide(facing)
	if up.length_squared() > 0.000001:
		var roll := posed.y.signed_angle_to(up.normalized(), facing)
		var left := sqrt(maxf(0.0, budget*budget - used*used))
		posed = Basis(facing, clampf(roll, -left, left)) * posed
	return posed.orthonormalized()


func present(rig, dt: float, lens: Camera3D, target: Transform3D, mode: int, feet: Vector3,
		eye_basis: Basis, goal_height: float, actual_head: Vector3, own_layer: int, goal_fov: float) -> void:
	if dt <= 0.0:
		return
	var old := lens.global_transform
	var hub := feet + Vector3.UP * 1.32
	var eye := feet + Vector3.UP * 1.60
	var body_delta := feet - _previous_body
	_previous_body = feet
	var external := not _uses_eye
	var goal := target.origin
	var next := goal
	if not _edge(rig, old.origin, goal, hub, external):
		if not _route.is_empty() and old.origin.distance_to(_route[0]) < 0.065:
			_route.pop_front()
		if not _planned or _route.is_empty() or goal.distance_to(_route_target) > 0.45 or not _edge(rig, old.origin, _route[0], hub, external):
			_plan(rig, old.origin, goal, hub, external)
		if _route.is_empty():
			# A trapped lens is preferable to a frame flying through a solid wall.
			next = old.origin
		else:
			next = _route[0]
			detours += 1
	else:
		_route.clear()
		_planned = false

	var path_len := old.origin.distance_to(next)
	if not _route.is_empty():
		path_len += next.distance_to(goal)
	# Translate with a walking runner without changing player input/heading.
	var step_len := minf(MAX_SPEED * dt + body_delta.length(), path_len * _step)
	var candidate := old.origin.move_toward(next, step_len)
	if _route.is_empty():
		candidate += body_delta * (1.0 - _step)
		if old.origin.distance_to(candidate) > MAX_SPEED * dt + body_delta.length():
			candidate = old.origin.move_toward(candidate, MAX_SPEED * dt + body_delta.length())
	if not _edge(rig, old.origin, candidate, hub, external):
		# Body tracking is an optional part of the displacement. Try the verified
		# route without it; do not interpolate between two unrelated wall faces.
		candidate = old.origin.move_toward(next, step_len)
		if not _edge(rig, old.origin, candidate, hub, external):
			candidate = old.origin

	var distance_eye := minf(eye.distance_to(candidate), actual_head.distance_to(candidate))
	var shown := lens.get_cull_mask_value(own_layer)
	var focus := feet + Vector3.UP * lerpf(_from_height, goal_height, _curve)
	var aimed := _aim_basis(candidate, focus, target.basis)
	# In a corner the old eye may point 150° away from the free shoulder. Start
	# the turn INSIDE the near-head corridor; do not swing an already visible
	# away-facing runner out of the frame while the dolly is still a metre out.
	if _uses_eye:
		var eye_mix := 1.0 - smoothstep(0.035, 0.41, distance_eye)
		aimed = Basis(aimed.get_rotation_quaternion().slerp(eye_basis.get_rotation_quaternion(), eye_mix)).orthonormalized()
	if candidate.distance_squared_to(goal) < 0.000016:
		aimed = target.basis
	var turned := _turn(old.basis, aimed, dt)
	if shown and distance_eye > SHOW_HEAD and not rig.travel_frames_body(candidate, turned) and rig.travel_frames_body(old.origin, turned):
		# If the target crosses the zenith faster than the lens can turn, let the
		# gaze catch up on this same proven segment instead of losing the torso.
		var lo := 0.0
		var hi := 1.0
		for unused in 7:
			var t := (lo + hi) * 0.5
			if rig.travel_frames_body(old.origin.lerp(candidate, t), turned):
				lo = t
			else:
				hi = t
		candidate = old.origin.lerp(candidate, lo)
		distance_eye = minf(eye.distance_to(candidate), actual_head.distance_to(candidate))
	if not shown and mode != EYE_MODE and distance_eye > 0.47 and not rig.travel_frames_body(candidate, turned):
		# Let the view turn while staying on the safe part of THIS tick's chord.
		# The mask stays physical: no hiding a figure far from the actual lens.
		var lo := 0.0
		var hi := 1.0
		for unused in 7:
			var t := (lo + hi) * 0.5
			var q := old.origin.lerp(candidate, t)
			if minf(eye.distance_to(q), actual_head.distance_to(q)) < 0.47:
				lo = t
			else:
				hi = t
		candidate = old.origin.lerp(candidate, lo)
		distance_eye = minf(eye.distance_to(candidate), actual_head.distance_to(candidate))
	if _uses_eye and distance_eye <= HIDE_HEAD:
		shown = false
	elif not _uses_eye or distance_eye >= SHOW_HEAD:
		shown = true
	lens.global_transform = Transform3D(turned, candidate)
	lens.set_cull_mask_value(own_layer, shown)
	if fraction >= 1.0 and absf(lens.fov - goal_fov) < 0.01 and candidate.distance_squared_to(goal) < 0.000016 and turned.get_rotation_quaternion().angle_to(target.basis.get_rotation_quaternion()) < 0.004:
		lens.global_transform = target
		lens.set_cull_mask_value(own_layer, mode != EYE_MODE)
		cut()
