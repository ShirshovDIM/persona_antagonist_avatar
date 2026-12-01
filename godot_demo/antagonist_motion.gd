extends RefCounted
## Apply exact project .tres tracks by joint name to every native GAME21 rig.
## The gameplay actor alone translates/turns in world space.

const CLIP_FILES := ["b_walk.tres", "jog_04.tres", "run_05.tres"]
const Correctives := preload("res://fit_correctives.gd")
# Right-foot phase and stride from Panel V4's gait_samples, walk_support,
# and trajectory data. Align support-side phase before changing gait.
const RIGHT_CONTACT := [0.0, 0.4888888888888889, 0.0]
const STRIDES := [0.936, 2.5, 3.0]
const FADE := 0.19

var _rig: Skeleton3D
var _clips: Array[Animation] = []
var _tracks: Array = []
var _idle: Array[Transform3D] = []
var _pose: Array[Transform3D] = []
var _from: Array[Transform3D] = []
var _speed := 0.0
var _phase := 0.0
var _time := FADE
var _mode := -1
var _stride_scale := 1.0
var _correctives := Correctives.new()


func setup(rig: Skeleton3D, loader: Callable, start_phase: float = 0.0) -> bool:
	if rig == null or rig.get_bone_count() != 21:
		return false
	var indices := {}
	for index in rig.get_bone_count():
		indices[String(rig.get_bone_name(index))] = index
	if not _read_tracks(rig, loader, indices):
		return false
	_capture_rest(rig)
	_phase = start_phase
	# The fitted rest position faces +Z; only soften the native arm stance.
	for side in ["R", "L"]:
		var sign := -1.0 if side == "R" else 1.0
		_idle[rig.find_bone("UpperArm_" + side)].basis *= Basis.from_euler(Vector3(0.055, 0.0, -sign * 0.10))
		_idle[rig.find_bone("Forearm_" + side)].basis *= Basis.from_euler(Vector3(-0.22, 0.0, -sign * 0.02))
	_pose = _idle.duplicate()
	_apply()
	return true


func bind_correctives(model: Node3D, required: bool) -> bool:
	# Only its garment/finger weight tracks are read. The imported animation
	# player is disabled and never writes to the skeleton or to world position.
	return _correctives.bind_model(model, required)


func corrective_problem() -> String:
	return _correctives.problem


func _read_tracks(rig: Skeleton3D, loader: Callable, indices: Dictionary) -> bool:
	if indices.size() != 21:
		return false
	for file: String in CLIP_FILES:
		var clip := loader.call(file) as Animation
		if clip == null or clip.get_track_count() != 42 or clip.length <= 0.0:
			return false
		var mapping: Array[Vector2i] = []
		mapping.resize(rig.get_bone_count())
		mapping.fill(Vector2i(-1, -1))
		for track in clip.get_track_count():
			var path := clip.track_get_path(track)
			if path.get_subname_count() != 1:
				return false
			var index: int = indices.get(String(path.get_subname(0)), -1)
			if index < 0:
				return false
			if clip.track_get_type(track) == Animation.TYPE_POSITION_3D:
				mapping[index].x = track
			elif clip.track_get_type(track) == Animation.TYPE_ROTATION_3D:
				mapping[index].y = track
		for index: int in indices.values():
			var pair := mapping[index]
			if pair.x < 0 or pair.y < 0:
				return false
		_clips.append(clip)
		_tracks.append(mapping)
	return true


func _capture_rest(rig: Skeleton3D) -> void:
	_rig = rig
	for index in rig.get_bone_count():
		_idle.append(rig.get_bone_rest(index))


func set_speed(value: float) -> void:
	_speed = maxf(0.0, value) if is_finite(value) else 0.0
	var mode := -1
	if _speed >= 0.08:
		mode = 0 if _speed < 2.2 else (1 if _speed < 3.7 else 2)
	if mode != _mode:
		_from = _pose.duplicate()
		_correctives.begin_fade()
		_mode = mode
		_time = 0.0


func active_clip_name() -> String:
	return CLIP_FILES[_mode] if _mode >= 0 else "idle"


func apply_after_entering_tree() -> void:
	# Imported Skeleton3D assigns its starting pose as it enters the tree, after
	# this instance was prepared. Standing must work before the very first step.
	_apply()
	_rig.force_update_all_bone_transforms()
	_correctives.apply_weights(_mode, 0.0, 1.0)


func advance(delta: float) -> void:
	if _mode == -1 and _time == FADE:
		return
	_time = minf(_time + delta, FADE)
	var mix_weight := smoothstep(0.0, FADE, _time)
	var clip_time := 0.0
	if _mode >= 0:
		var stride: float = STRIDES[_mode] * _stride_scale
		_phase = fposmod(_phase + delta * minf(_speed / stride, 2.55), 1.0)
		clip_time = fposmod(_phase + RIGHT_CONTACT[_mode], 1.0) * _clips[_mode].length
	for index in _pose.size():
		var target := _idle[index]
		if _mode >= 0:
			target = _sample_pose(index, clip_time)
		_pose[index] = _from[index].interpolate_with(target, mix_weight) if mix_weight < 1.0 else target
	_apply()
	_correctives.apply_weights(_mode, clip_time, mix_weight)


func _sample_pose(index: int, time: float) -> Transform3D:
	var clip := _clips[_mode]
	var pair: Vector2i = _tracks[_mode][index]
	return Transform3D(
		Basis(clip.rotation_track_interpolate(pair.y, time)),
		clip.position_track_interpolate(pair.x, time)
	)


func _apply() -> void:
	for index in _pose.size():
		_rig.set_bone_pose_position(index, _pose[index].origin)
		_rig.set_bone_pose_rotation(index, _pose[index].basis.get_rotation_quaternion())
