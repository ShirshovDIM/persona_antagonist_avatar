extends SceneTree
## Historical command name. V6 must NOT use the old 53-bone retargeter.
const DISTRICT := preload("res://district.gd")
const SKIN_PROBE := preload("res://tests/fit_v6_skin_probe.gd")
const MASTER := "Antagonist_Modular_GAME21_Fit_v6.glb"
const MASTER_SHA := "471fe157987df03efce35a0685fc680ee0becfb83dededa371504a5fe07300ec"
const FOLDER := "res://art_local/fit_v6/"
const ACTS := [[1.60, "b_walk.tres", 1.2083334, 0., "6bd723064ee827b0d125b438c3bb601df9c08e3fefb6c7b90ccf297cbb550faa"],
	[2.80, "jog_04.tres", 0.75, 0.488888888888889, "0c1f9d166a6603fb79f1d74c86b7838291a3a2449bd0e863b736fc2a68717804"],
	[4.15, "run_05.tres", 0.60, 0., "4000afd439646850ec176db6955f7930a979abc3926d9559e35149c96b9333d5"]]
var _errors: Array[String] = []
var _rows := []
var _samples := 0


func _initialize() -> void:
	call_deferred("_run")


func _require(ok: bool, message: String) -> void:
	if not ok and message not in _errors:
		_errors.append(message)
		push_error(message)


func _run() -> void:
	var district := DISTRICT.new()
	root.add_child(district)
	district.set_process(false)
	var roster: Array[Node3D] = [district.make_actor("antagonist")]
	for i in 8: roster.append(district.make_actor("citizen", i))
	roster.append(district.make_actor("player"))
	for i in roster.size():
		roster[i].position = Vector3(float(i), 0, 0)
		district.add_child(roster[i], true)
	await physics_frame
	if not district.has_local_art():
		_require("--expect-no-art" in OS.get_cmdline_user_args(), "V6 cast or authored clips absent; stage and import to pass acceptance")
		for actor in roster:
			_require(actor.get_meta("motion_source", "") == "blockout", "Expected explicit blockout without v6")
			district.set_actor_speed(actor, 4.15)
			_require(actor.get_meta("active_gait", "") == "blockout", "Fallback cannot claim to be a donor clip")
			_require(actor.find_children("*", "Skeleton3D", true, false).is_empty(), "Unexpected fallback rig")
			_require(actor.find_children("*", "MeshInstance3D", true, false).is_empty(), "Unexpected substitute body")
		print("FIT_V6_BLOCKOUT actors=", roster.size(), " errors=", _errors.size())
		quit(int(not _errors.is_empty()))
		return
	var rec: Variant = JSON.parse_string(FileAccess.get_file_as_string("res://modular_cast.json"))
	if not rec is Dictionary or rec.get("schema", 0) != 2 or rec.get("sha256", "") != MASTER_SHA:
		_require(false, "Expected exact Fit v6 master receipt")
		quit(1)
		return
	for spec: Dictionary in rec.looks:
		var path: String = FOLDER + str(spec.file)
		_require(spec.family == "GAME21" and FileAccess.get_sha256(path) == spec.sha256, "Wrong locally staged " + path)
	for action: Array in ACTS:
		_require(FileAccess.get_sha256("res://art_local/" + str(action[1])) == action[4], "Unexpected donor animation bytes: " + str(action[1]))
	for i in roster.size():
		var label := "B" if i == 0 else ("player" if i == 9 else "citizen_%d" % i)
		var preset := "look_b" if i == 0 else ("runner" if i == 9 else String(["local_crew", "local_henley", "local_field"][(i - 1) % 3]))
		_verify_actor(district, roster[i], label, preset)
	var report := {"bank":MASTER,"actors":roster.size(),"poses":_samples,"samples_per_clip":18,"clips":3,"actors_sheets":_rows,"errors":_errors}
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--report="):
			var f := FileAccess.open(arg.trim_prefix("--report="), FileAccess.WRITE)
			_require(f != null, "Cannot write requested output")
			if f: f.store_string(JSON.stringify(report, "  "))
	print("FIT_V6_", "PASS" if _errors.is_empty() else "FAIL", " actors=", roster.size(), " rigs=10x21 actions=3 samples=", _samples, " errors=", _errors.size())
	quit(int(not _errors.is_empty()))


func _rotation_error(left: Quaternion, right: Quaternion) -> float:
	var a := left.normalized()
	var b := right.normalized()
	if a.dot(b) < 0.0: b = -b
	return 4.0 * asin(clampf((a - b).length() * 0.5, 0.0, 1.0))


func _tracks(clip: Animation, type: int) -> Dictionary:
	var out := {}
	for i in clip.get_track_count():
		if clip.track_get_type(i) == type:
			out[String(clip.track_get_path(i).get_subname(0))] = i
	return out


func _weight_links(actor: Node3D, action: String) -> Array:
	# Find each authored shape on the actual visible mesh by independent mesh
	# name lookup, not the driver's cached binding or copied motion metadata.
	var links := []
	var animators := actor.find_children("*", "AnimationPlayer", true, false)
	if animators.size() != 1: return links
	var ap := animators[0] as AnimationPlayer
	var name := action if ap.has_animation(action) else action + "_Loop"
	if not ap.has_animation(name): return links
	var embedded := ap.get_animation(name)
	for i in embedded.get_track_count():
		if embedded.track_get_type(i) != Animation.TYPE_BLEND_SHAPE: continue
		var path := embedded.track_get_path(i)
		var mesh_name := String(path.get_name(path.get_name_count() - 1))
		var meshes := actor.find_children(mesh_name, "MeshInstance3D", true, false)
		if meshes.size() != 1 or path.get_subname_count() != 1: continue
		var mi := meshes[0] as MeshInstance3D
		var id := mi.find_blend_shape_by_name(path.get_subname(0))
		if id < 0 or not mi.is_visible_in_tree(): continue
		var group := "jacket" if "jacket" in mesh_name else mesh_name
		links.append([mi, id, embedded, i, group])
	return links


func _verify_actor(district: Node3D, actor: Node3D, label: String, preset: String) -> void:
	var file := FOLDER + preset + ".glb"
	_require(actor.get_meta("cast_source", "") == MASTER and actor.get_meta("cast_preset", "") == preset and actor.get_meta("cast_resource", "") == file,
		label + ": unexpected character origin or role")
	var instances := actor.get_children().filter(func(n: Node): return n.scene_file_path == file)
	_require(instances.size() == 1, label + ": actual instantiated PackedScene is not the declared V6 assembly")
	var skeletons := actor.find_children("*", "Skeleton3D", true, false)
	_require(skeletons.size() == 1, label + ": one imported skeleton required")
	if skeletons.size() != 1: return
	var sk := skeletons[0] as Skeleton3D
	_require(sk.get_bone_count() == 21 and actor.get_meta("motion_source", "") == "project_tres", label + ": require a direct native GAME21 driver")
	if sk.get_bone_count() != 21: return
	var pelvis := sk.find_bone("Pelvis")
	_require(pelvis >= 0 and sk.find_bone("Foot_L") >= 0 and sk.find_bone("Hand_R") >= 0, label + ": invalid GAME21 names")
	if pelvis < 0: return
	var scale_b := sk.global_transform.basis.get_scale().abs()
	_require(scale_b.distance_to(Vector3.ONE) < 0.0002, label + ": runtime rescaled the metre-baked skeleton")
	_require(absf(sk.get_bone_global_rest(pelvis).origin.y - 0.927) < 0.0005, label + ": native rig proportions changed")
	var forward := actor.to_local(sk.to_global(Vector3.BACK)) - actor.to_local(sk.global_position)
	_require(forward.normalized().dot(Vector3.FORWARD) > 0.99, label + ": visual facing gameplay backwards")
	var imported := SKIN_PROBE.new()
	imported.setup(actor, sk)
	for issue: String in imported.issues: _require(false, label + ": " + issue)
	_require(imported.meshes >= 4, label + ": rig has no complete worn outfit")
	_require(imported.height > 1.77 and imported.height < 1.89 and absf(imported.bottom_at_rest) < 0.012, label + ": non-metre cast or incorrect floor at rest")
	for animator in actor.find_children("*", "AnimationPlayer", true, false):
		_require(not animator.active and not animator.is_playing(), label + ": embedded GLB clip is overwriting the gait")
	for tree in actor.find_children("*", "AnimationTree", true, false):
		_require(not tree.active, label + ": extra active animation tree")
	if not district._actors[actor.get_instance_id()].has("motion"):
		_require(false, label + ": no runtime motion")
		return
	var motion: RefCounted = district._actors[actor.get_instance_id()]["motion"]
	var anchor := actor.global_transform
	var start_wrist := sk.get_bone_global_pose(sk.find_bone("Hand_R")).origin
	var idle_y := imported.moving_sole_height()
	_require(absf(idle_y) <= 0.012, label + ": idle sole hovers or sinks")
	var max_angle := 0.0
	var max_pos := 0.0
	var min_hand_span := INF
	var min_knee_span := INF
	var toe_matches := 0
	var measured_toes := 0
	var sole_bounds := {}
	var correctives := {}
	var morph_error := 0.0
	for entry: Array in ACTS:
		var clip := load("res://art_local/" + str(entry[1])) as Animation
		_require(clip != null and is_equal_approx(clip.length, entry[2]), label + ": wrong source clip duration")
		if not clip: continue
		var rt := _tracks(clip, Animation.TYPE_ROTATION_3D)
		var pt := _tracks(clip, Animation.TYPE_POSITION_3D)
		if rt.size() != 21 or pt.size() != 21:
			_require(false, "Donor needs 21 position and 21 rotation tracks")
			continue
		district.set_actor_speed(actor, entry[0])
		motion.advance(0.21)
		_require(actor.get_meta("active_gait", "") == entry[1], label + ": wrong speed switch")
		var first_knee := sk.get_bone_pose_rotation(sk.find_bone("Shin_R"))
		var first_hand := sk.get_bone_global_pose(sk.find_bone("Hand_R")).origin
		var knee_change := 0.0
		var hand_change := 0.0
		var low := INF
		var high := -INF
		var peaks := {"jacket":0.0, "anatomy_hand_l":0.0, "anatomy_hand_r":0.0}
		var glb_mode: String = {"b_walk.tres":"Walk","jog_04.tres":"Jog","run_05.tres":"Run"}[entry[1]]
		var shape_links := _weight_links(actor, glb_mode) if preset == "look_b" else []
		if preset == "look_b":
			_require(shape_links.size() == 23, "B: require 21 jacket + 2 finger shape bindings for " + glb_mode)
		for _tick in 18:
			motion.advance(0.037)
			sk.force_update_all_bone_transforms()
			_samples += 1
			var phase: float = motion._phase
			var time: float = fposmod(phase + float(entry[3]), 1.0) * clip.length
			for b in sk.get_bone_count():
				var n := String(sk.get_bone_name(b))
				if not rt.has(n) or not pt.has(n):
					_require(false, label + ": source does not address " + n)
					continue
				max_angle = maxf(max_angle, _rotation_error(sk.get_bone_pose_rotation(b), clip.rotation_track_interpolate(rt[n], time)))
				max_pos = maxf(max_pos, sk.get_bone_pose_position(b).distance_to(clip.position_track_interpolate(pt[n], time)))
			var sole := imported.moving_sole_height()
			low = minf(low, sole)
			high = maxf(high, sole)
			var knee := sk.get_bone_global_pose(sk.find_bone("Shin_R")).origin
			var hand := sk.get_bone_global_pose(sk.find_bone("Hand_R")).origin
			knee_change = maxf(knee_change, first_knee.angle_to(sk.get_bone_pose_rotation(sk.find_bone("Shin_R"))))
			hand_change = maxf(hand_change, first_hand.distance_to(hand))
			min_knee_span = minf(min_knee_span, sk.get_bone_global_pose(sk.find_bone("Shin_L")).origin.x - knee.x)
			min_hand_span = minf(min_hand_span, sk.get_bone_global_pose(sk.find_bone("Hand_L")).origin.x - hand.x)
			for side in ["_R", "_L"]:
				var foot := sk.get_bone_global_pose(sk.find_bone("Foot" + side)).origin
				var toe := sk.get_bone_global_pose(sk.find_bone("Toe" + side)).origin
				var chain := Quaternion.IDENTITY
				for name: String in ["Pelvis", "Thigh"+side, "Shin"+side, "Foot"+side]:
					chain *= clip.rotation_track_interpolate(rt[name], time).normalized()
				var expected_z := (chain * clip.position_track_interpolate(pt["Toe"+side], time)).z
				if absf(expected_z) > 0.026:
					measured_toes += 1
					toe_matches += int(signf(toe.z-foot.z) == signf(expected_z))
			for link: Array in shape_links:
				var actual: float = link[0].get_blend_shape_value(link[1])
				var expected: float = link[2].blend_shape_track_interpolate(link[3], time)
				morph_error = maxf(morph_error, absf(actual - expected))
				peaks[link[4]] = maxf(float(peaks.get(link[4], 0.0)), absf(actual))
			_require(actor.global_transform == anchor, label + ": gait moved the gameplay anchor")
		sole_bounds[entry[1]] = [low, high]
		if preset == "look_b": correctives[entry[1]] = peaks
		_require(knee_change > 0.08 and hand_change > 0.022, label + ": knee and hand did not move in " + str(entry[1]))
		_require(low > -0.015, label + ": shoe sinks below street at " + str(entry[1]))
		if entry[1] == "b_walk.tres":
			_require(high < 0.012, label + ": both boots float in grounded walk")
		else:
			# Actual Fit v6 boots: running/jogging have a genuine flight phase; do not force a constant pin.
			_require(low < 0.012 and high > 0.024 and high < 0.10, label + ": flight/support phases lost in " + str(entry[1]))
	_require(max_angle < 0.003 and max_pos < 0.0005, label + ": source rotations or authored metre translations changed")
	_require(min_hand_span > 0.16 and min_knee_span > 0.065, label + ": lateral hand/knee inversion")
	_require(measured_toes > 75 and float(toe_matches) >= 0.93 * measured_toes, label + ": toes oppose the actual donor trajectory")
	if preset == "look_b":
		_require(morph_error < 0.0005, "B: imported corrective weights diverge from embedded source")
		for mode in ["jog_04.tres", "run_05.tres"]:
			for group in ["jacket", "anatomy_hand_l", "anatomy_hand_r"]:
				_require(float(correctives[mode][group]) > 0.05, "B: missing dynamic %s corrective in %s" % [group,mode])
	district.set_actor_speed(actor, 0.0)
	motion.advance(0.21)
	sk.force_update_all_bone_transforms()
	_require(actor.get_meta("active_gait", "") == "idle" and absf(imported.moving_sole_height()) < 0.012, label + ": stop did not return boots to idle")
	_require(sk.get_bone_global_pose(sk.find_bone("Hand_R")).origin.distance_to(start_wrist) < 0.005, label + ": startup and return-to-idle differ")
	var row := {"actor":label,"preset":preset,"bones":sk.get_bone_count(),"meshes":imported.meshes,"height_m":imported.height,
		"scale":[scale_b.x,scale_b.y,scale_b.z],"max_bind_error":imported.max_bind_error,"idle_sole_m":idle_y,
		"sole_min_max_m":sole_bounds,"max_source_rotation_error_rad":max_angle,"max_source_position_error_m":max_pos,"corrective_peak":correctives,"max_corrective_error":morph_error}
	_rows.append(row)
	print("FIT_V6_ACTOR ", JSON.stringify(row))
