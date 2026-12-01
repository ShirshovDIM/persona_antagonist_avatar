extends "res://antagonist_motion.gd"
## The shipped civilian bank uses a 53-joint rig with different bone axes.
## Move rotation deltas between the two neutral bases; never copy B's joint
## translations, proportions or skin binding onto the civilian.

const DONOR_PELVIS := Vector3(0.0, 0.927, 0.052)
const DONOR_LEG := 0.829454
# The B authoring neutral upper arm drops 26.1 cm and opens 10.2 cm.
const DONOR_ARM_SPREAD := 0.37258509
const STANDING_ARM_SPREAD := 0.23
const TARGETS := {
	"Pelvis": "pelvis", "Spine": "spine_01", "Chest": "spine_03",
	"Neck": "neck_01", "Head": "head",
	"Thigh_R": "thigh_r", "Shin_R": "calf_r", "Foot_R": "foot_r", "Toe_R": "ball_r",
	"Thigh_L": "thigh_l", "Shin_L": "calf_l", "Foot_L": "foot_l", "Toe_L": "ball_l",
	"Clavicle_R": "clavicle_r", "UpperArm_R": "upperarm_r", "Forearm_R": "lowerarm_r", "Hand_R": "hand_r",
	"Clavicle_L": "clavicle_l", "UpperArm_L": "upperarm_l", "Forearm_L": "lowerarm_l", "Hand_L": "hand_l",
}

var _axes: Array[Quaternion] = []
var _motion_rest: Array[Transform3D] = []
var _pelvis := -1
var _pelvis_parent_inverse := Basis.IDENTITY
var _support: Array[Dictionary] = []
var _sole_y := 0.0


func setup_civilian(rig: Skeleton3D, loader: Callable, seed: int, boots: AABB) -> bool:
	if rig == null or rig.get_bone_count() != 53 or not boots.has_surface():
		return false
	var mapping := {}
	for donor: String in TARGETS:
		var target := rig.find_bone(TARGETS[donor])
		if target == -1:
			return false
		mapping[donor] = target
	if not _read_tracks(rig, loader, mapping):
		return false
	_capture_rest(rig)
	_motion_rest = _idle.duplicate()
	_pelvis = mapping["Pelvis"]
	var parent := rig.get_bone_parent(_pelvis)
	if parent < 0:
		return false
	_pelvis_parent_inverse = rig.get_bone_global_rest(parent).basis.inverse()
	_sole_y = boots.position.y
	var leg_sum := 0.0
	for side: String in ["l", "r"]:
		var thigh := rig.find_bone("thigh_" + side)
		var calf := rig.find_bone("calf_" + side)
		var ankle := rig.find_bone("foot_" + side)
		var ball := rig.find_bone("ball_" + side)
		var ankle_rest := rig.get_bone_global_rest(ankle)
		var ball_rest := rig.get_bone_global_rest(ball)
		leg_sum += rig.get_bone_global_rest(thigh).origin.distance_to(rig.get_bone_global_rest(calf).origin)
		leg_sum += rig.get_bone_global_rest(calf).origin.distance_to(ankle_rest.origin)
		# Heel and toe use different joints in the actual boot. These ground
		# markers are rig-local and taken from the displayed pair's mesh extents.
		var heel_z := minf(ankle_rest.origin.z, boots.position.z + 0.028)
		var toe_z := maxf(ball_rest.origin.z, boots.end.z - 0.035)
		_support.append({"bone": ankle, "point": ankle_rest.affine_inverse() *
			Vector3(ankle_rest.origin.x, _sole_y, heel_z)})
		_support.append({"bone": ball, "point": ball_rest.affine_inverse() *
			Vector3(ball_rest.origin.x, _sole_y, toe_z)})
		_calibrate_arm(rig, side)
	# Retarget directions relative to the corrected, relaxed neutral frame,
	# including the changed global axes of forearms and hands below it.
	var global_axes: Array[Basis] = []
	for index in rig.get_bone_count():
		var parent_index := rig.get_bone_parent(index)
		var local: Basis = _motion_rest[index].basis
		var global_basis := local if parent_index < 0 else global_axes[parent_index] * local
		global_axes.append(global_basis)
		_axes.append(global_basis.orthonormalized().get_rotation_quaternion())
	_stride_scale = clampf(leg_sum / (2.0 * DONOR_LEG), 0.75, 1.15)
	_phase = fposmod(float(seed) * 0.381966, 1.0)
	_pose = _idle.duplicate()
	_apply()
	return true


func _calibrate_arm(rig: Skeleton3D, side: String) -> void:
	var upper := rig.find_bone("upperarm_" + side)
	var forearm := rig.find_bone("lowerarm_" + side)
	var shoulder := rig.get_bone_global_rest(upper)
	var segment := rig.get_bone_global_rest(forearm).origin - shoulder.origin
	var turn_sign := 1.0 if side == "r" else -1.0
	var bind_spread := atan2(absf(segment.x), maxf(0.001, -segment.y))
	var bind_axes := shoulder.basis.orthonormalized().get_rotation_quaternion()
	var moving_drop := Quaternion(Vector3.BACK, (bind_spread - DONOR_ARM_SPREAD) * turn_sign)
	var idle_drop := Quaternion(Vector3.BACK, (bind_spread - STANDING_ARM_SPREAD) * turn_sign)
	_motion_rest[upper].basis *= Basis(bind_axes.inverse() * moving_drop * bind_axes)
	_idle[upper].basis *= Basis(bind_axes.inverse() * idle_drop * bind_axes)


func _sample_pose(index: int, time: float) -> Transform3D:
	var target := _motion_rest[index]
	var pair: Vector2i = _tracks[_mode][index]
	if pair.y < 0:
		# Keep the native fingers, root and extra back joints at their rest pose.
		return target
	var clip := _clips[_mode]
	var donor := clip.rotation_track_interpolate(pair.y, time)
	var joint_axes := _axes[index]
	target.basis *= Basis((joint_axes.inverse() * donor * joint_axes).normalized())
	if index == _pelvis:
		var pelvis_delta := (clip.position_track_interpolate(pair.x, time) - DONOR_PELVIS) * _stride_scale
		target.origin += _pelvis_parent_inverse * pelvis_delta
	return target


func _apply() -> void:
	super._apply()
	if _mode < 0 or _support.is_empty():
		return
	_rig.force_update_all_bone_transforms()
	# Changing proportions can put the transplanted support foot below the
	# floor. Compensate its penetration in the pelvis only; a run's flight
	# interval remains airborne and the gameplay capsule is never moved here.
	var lift := clampf(_sole_y - support_height(), 0.0, 0.16)
	if lift > 0.0005:
		_rig.set_bone_pose_position(_pelvis, _pose[_pelvis].origin + _pelvis_parent_inverse * Vector3(0.0, lift, 0.0))


func support_height() -> float:
	var lowest := INF
	for marker in _support:
		var pose := _rig.get_bone_global_pose(marker.bone)
		var point: Vector3 = marker.point
		lowest = minf(lowest, (pose * point).y)
	return lowest
