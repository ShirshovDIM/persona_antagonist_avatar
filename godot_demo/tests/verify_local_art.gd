extends SceneTree

const District = preload("res://district.gd")
const ROUTES := [["entry","cabinet"],["cabinet","panel"],["panel","exit"],["bypass","exit"]]

var errors: Array[String] = []

func _initialize() -> void:
	call_deferred("_run")

func _require(condition: bool, issue: String) -> void:
	if not condition:
		errors.append(issue)
		push_error(issue)

func _run() -> void:
	var district := District.new()
	district.configure(1703)
	root.add_child(district)
	if not district.has_local_art():
		_require(false, "Local art missing; stage the manifest then import the Godot project")
		quit(2)
		return
	var b := district.make_actor("antagonist")
	var one := district.make_actor("citizen", 0)
	var two := district.make_actor("citizen", 1)
	var three := district.make_actor("citizen", 2)
	var player := district.make_actor("player")
	var cast := [b, one, two, three, player]
	var expected_presets := ["look_b", "local_crew", "local_henley", "local_field", "runner"]
	for index in cast.size():
		var actor: Node3D = cast[index]
		district.add_child(actor)
		_require(actor.get_meta("local_asset") == true, "Library character unavailable: %s" % expected_presets[index])
		_require(actor.get_meta("cast_source") == "Antagonist_Modular_GAME21_Fit_v6.glb" and
			actor.get_meta("cast_resource") == "res://art_local/fit_v6/" + str(expected_presets[index]) + ".glb" and
			actor.get_meta("cast_preset") == expected_presets[index],
			"Wrong library preset: %s" % expected_presets[index])
	var foes := b.find_children("*", "AnimationPlayer", true, false)
	var b_rigs := b.find_children("*", "Skeleton3D", true, false)
	_require(b.has_meta("motion_source") and b.get_meta("motion_source") == "project_tres", "Original Godot motion missing")
	if b_rigs.size() != 1:
		_require(false, "Expected one B Skeleton3D")
		quit(1)
		return
	var b_rig := b_rigs[0] as Skeleton3D
	_require(b_rig.get_bone_count() == 21, "21-bone B rig missing")
	for avatar: Node3D in [one, two, three, player]:
		var civilian_rigs := avatar.find_children("*", "Skeleton3D", true, false)
		_require(civilian_rigs.size() == 1 and civilian_rigs[0].get_bone_count() == 21
			and avatar.get_meta("motion_source", "") == "project_tres", "Each civilian/player needs a native 21-bone rig")
	var looks: Array[String] = []
	for actor in [one, two, three, player]:
		var visible: Array[String] = []
		for mesh in actor.find_children("*", "MeshInstance3D", true, false):
			if mesh.visible:
				visible.append(String(mesh.name))
		var outfit := ", ".join(visible).to_lower()
		var shoes := 0
		for part in visible:
			if part.to_lower().contains("footwear_"):
				shoes += 1
		_require(outfit.contains("anatomy_head") and outfit.contains("torso_")
			and outfit.contains("lower_") and shoes == 2, "Incomplete modular outfit: " + outfit)
		for absent in ["buyer_", "worker_", "helmet", "headset", "mask_", "plate_", "guard_", "pouch_"]:
			_require(not outfit.contains(absent), "Unintended outfit part: " + absent)
		looks.append(outfit)
	_require(looks[0] != looks[1] and looks[1] != looks[2] and looks[0] != looks[2],
		"Three local presets must differ in their worn meshes")
	print("MODULAR_OUTFITS ", looks)
	district.set_actor_moving(one, true)
	var thigh := b_rig.find_bone("Thigh_R")
	var pelvis := b_rig.find_bone("Pelvis")
	var local_pose := b.transform
	for clip: Array in [[1.4, "b_walk.tres"], [2.8, "jog_04.tres"], [4.2, "run_05.tres"]]:
		var data := load("res://art_local/" + String(clip[1])) as Animation
		var old := b_rig.get_bone_pose_rotation(thigh)
		district.set_actor_speed(b, clip[0])
		for tick in 14:
			await physics_frame
		_require(b.get_meta("active_gait") == clip[1], "Wrong speed -> gait selection")
		_require(old.angle_to(b_rig.get_bone_pose_rotation(thigh)) > 0.02, "Source clip did not change a thigh pose")
		_require(b.transform == local_pose and absf(b_rig.get_bone_pose_position(pelvis).z) < 0.12, "Double world root motion")
		var motion = district._actors[b.get_instance_id()]["motion"]
		var before := b_rig.get_bone_pose_rotation(thigh)
		motion.advance(0.033)
		var sample_time := fposmod(motion._phase + motion.RIGHT_CONTACT[motion._mode], 1.0) * data.length
		var expected := data.rotation_track_interpolate(11, sample_time)
		var delta := expected.angle_to(b_rig.get_bone_pose_rotation(thigh))
		_require(delta < 0.002, "Bone does not match exact source key interpolation")
		print("B_GAIT ",clip[1]," length=",data.length," tracks=",data.get_track_count()," pose_match=",delta,
			" advanced=", before.angle_to(b_rig.get_bone_pose_rotation(thigh)))
	district.set_actor_speed(b, 0.0)
	for tick in 14:
		await physics_frame
	_require(b.get_meta("active_gait") == "idle", "No idle after slowing")
	for animator in foes:
		_require(not animator.active and not animator.is_playing(), "Detached GLB animation ran alongside the original clips")
	var space := district.get_world_3d().direct_space_state
	var capsule := CapsuleShape3D.new()
	capsule.height = 1.76
	capsule.radius = 0.30
	var probe := PhysicsShapeQueryParameters3D.new()
	probe.shape = capsule
	probe.collision_mask = 1
	var n := 0
	for pair in ROUTES:
		var origin: Vector3 = district.layout.anchor(pair[0])
		var route: Array = [origin]
		route.append_array(district.layout.route_between(origin,district.layout.anchor(pair[1])))
		_require(route.size() > 1,"No route between "+str(pair))
		for idx in range(route.size() - 1):
			var a: Vector3 = route[idx]
			var z: Vector3 = route[idx + 1]
			var step := maxi(1,ceili(a.distance_to(z) / 0.4))
			for i in range(step + 1):
				var here: Vector3 = a.lerp(z, float(i) / float(step))
				here.y = district.layout.floor_y(here.x,here.z)
				probe.transform.origin = here + Vector3.UP * 1.02
				_require(space.intersect_shape(probe, 1).is_empty(), "Foot route blocked at %s" % here)
				var down := PhysicsRayQueryParameters3D.create(here + Vector3.UP * 0.5, here + Vector3.DOWN * 0.5, 1)
				var hit := space.intersect_ray(down)
				_require(not hit.is_empty() and absf(hit.position.y - here.y) < 0.10 and hit.normal.y > 0.72,
					"No matching walkable physical ground at %s" % here)
				n += 1
	print("DISTRICT_ART_TEST sampled=", n, " foot routes=", ROUTES.size(), " errors=", errors.size())
	quit(1 if errors.size() > 0 else 0)
