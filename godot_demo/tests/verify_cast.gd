extends SceneTree
## Exercise the actual playable characters and camera, not ten isolated animator objects.

var failures: Array[String] = []


func expect(ok: bool, reason: String) -> void:
	if not ok:
		failures.append(reason)
		push_error(reason)


func _initialize() -> void:
	call_deferred("_run")


func _run() -> void:
	var game = load("res://main.tscn").instantiate()
	root.add_child(game)
	current_scene = game
	game.begin("proof")
	await physics_frame
	var cast: Array = [game.player, game.actors.antagonist]
	for info in game.actors.pedestrians:
		cast.append(info.body)
	expect(cast.size() == 10, "Expected player, B and eight pedestrians")
	for actor: Node in cast:
		var visual: Node3D = actor.get_meta("visual", null) if actor.has_meta("visual") else null
		expect(visual != null, "%s has no playable visual" % actor.name)
		if visual != null:
			var rigs := visual.find_children("*", "Skeleton3D", true, false)
			expect(visual.get_meta("motion_source", "") == "project_tres" and rigs.size() == 1
				and rigs[0].get_bone_count() == 21, "%s not natively bound to the 3 authored actions" % actor.name)
			var path: String = visual.get_meta("cast_resource", "")
			var scene_found: bool = visual.get_children().any(func(child: Node): return child.scene_file_path == path)
			expect(visual.get_meta("cast_source", "") == "Antagonist_Modular_GAME21_Fit_v6.glb"
				and path.begins_with("res://art_local/fit_v6/") and scene_found, "%s not actually wearing v6" % actor.name)
	if not failures.is_empty():
		quit(1)
		return
	var player = game.player
	var player_mesh: Node3D = player.get_meta("visual")
	expect(player_mesh.is_visible_in_tree() and player.third_person, "Player is not visible in the initial chase view")
	player.set_third_person(false)
	expect(player.camera_mode==2, "First-person request was not accepted")
	for tick in 72:
		await physics_frame
		if not player.is_camera_transitioning(): break
	expect(not player.is_camera_transitioning(),"Camera did not finish entering first person")
	var self_meshes := player_mesh.find_children("*", "MeshInstance3D", true, false)
	var worn: Array[MeshInstance3D] = []
	for mesh: MeshInstance3D in self_meshes:
		if mesh.is_visible_in_tree() and mesh.skin != null:
			worn.append(mesh)
	expect(player_mesh.is_visible_in_tree() and not worn.is_empty() and player.camera.current,
		"First person hid the actor from the whole world rather than just its own camera")
	for mesh in worn:
		expect((mesh.layers & player.camera.cull_mask) == 0, "First-person lens renders own skin: " + str(mesh.name))
	player.set_third_person(true)
	expect(player.camera_mode==0,"Chase request was not accepted")
	for tick in 72:
		await physics_frame
		if not player.is_camera_transitioning(): break
	expect(not player.is_camera_transitioning(),"Camera did not leave first person")
	expect(player_mesh.is_visible_in_tree(), "Returning to follow camera lost the body")
	for mesh in worn:
		expect((mesh.layers & player.camera.cull_mask) != 0, "Returning to follow view culled " + str(mesh.name))
	var travel: Dictionary = {}
	for mode: Array in [["", "b_walk.tres"], ["fb_jog", "jog_04.tres"], ["fb_run", "run_05.tres"]]:
		var key := StringName(mode[0])
		if not key.is_empty():
			Input.action_press(key)
		var start: Vector3 = player.global_position
		var road: Array = game.district.layout.route_between(start,game.district.layout.anchor("market"))
		if road.size()<2: road = game.district.layout.route_between(start,game.district.layout.anchor("exit"))
		var i := 0
		var played := false
		for tick in 42:
			while i < road.size() and player.global_position.distance_to(road[i]) < 0.52: i += 1
			if i < road.size():
				player.test_direction = ((road[i] - player.global_position) * Vector3(1,0,1)).normalized()
			await physics_frame
			played = played or player_mesh.get_meta("active_gait","")==mode[1]
		var distance := start.distance_to(player.global_position)
		expect(distance > 0.48 and played,"Input did not animate real movement: "+mode[1])
		travel[mode[1]] = snappedf(distance, 0.01)
		if not key.is_empty():
			Input.action_release(key)
	player.test_direction = Vector3.ZERO
	for i in 30:
		await physics_frame
	expect(player_mesh.get_meta("active_gait", "") == "idle", "Standing player kept a movement clip")
	# Pedestrians have legitimate dwell/notice phases. Sample actual moving bodies
	# over an interval, not "six walking at this instant" regardless of the scene.
	var walking := {}
	var had_steps := {}
	for tick in 120:
		for row: Dictionary in game.actors.pedestrians:
			var v: Vector3 = row.body.get_real_velocity()
			if Vector2(v.x,v.z).length() > 0.65 and Vector2(v.x,v.z).length() < 2.0:
				had_steps[row.i] = true
				if row.body.get_meta("visual").get_meta("active_gait","") == "b_walk.tres":
					walking[row.i] = true
		await physics_frame
	var walked := walking.size()
	expect(walked >= 4 and had_steps.size()==walked,"Moving pedestrians lack their authored walk: %s, %s" % [had_steps,walking])
	# Trigger the public crowd executor on a nearby group, not the visual test API.
	var saw_fast := {}
	var scene_pos: Vector3 = game.actors.pedestrians[0].body.global_position
	game.actors.react("disperse", scene_pos)
	for frame in 42:
		await physics_frame
		for row: Dictionary in game.actors.pedestrians:
			var clip: String = row.body.get_meta("visual").get_meta("active_gait", "")
			if clip in ["jog_04.tres", "run_05.tres"]:
				saw_fast[clip] = true
	expect(saw_fast.has("jog_04.tres") and saw_fast.has("run_05.tres"), "Dispersing group never physically reached jog/run")
	# In otherwise identical reach, the back of a solid fixture cannot be used.
	var front: Vector3 = game.district.layout.anchor("bypass")
	var outward: Vector3 = game.district.layout.anchor_facing("bypass")
	player.spawn_at(front + Vector3.UP * 0.04)
	expect(game.closest() == "bypass","Front of the public station is not usable")
	player.spawn_at(front + outward*1.85 + Vector3.UP*0.04)
	expect(game.closest() != "bypass","Cannot use the physical device through the metal case")
	var old := int(game.get_instance_id())
	var next_seed := 41 if int(game.district.layout.seed_value) != 41 else 17
	game.select_profile()
	game.hud._seed_edit.text = str(next_seed)
	game.hud._seed_edit.text_submitted.emit(str(next_seed))
	for i in 25:
		await physics_frame
		if current_scene != null and current_scene.get_instance_id() != old:
			break
	expect(current_scene != null and current_scene.get_instance_id() != old
			and current_scene.district.layout.seed_value == next_seed, "Menu did not rebuild the requested seed")
	print("CAST ", JSON.stringify({"people": cast.size(), "real_player_motion_m": travel, "walkers": walked,
			"dispersing_gaits": saw_fast.keys(), "menu_seed": next_seed, "failures": failures}))
	quit(int(not failures.is_empty()))
