extends SceneTree
## Paired wall-press positions on the original problem seed, both external views.
## Lens results and anatomical occlusion diagnostics use the same independent mesh observer as the route suite.
const Audit := preload("res://tests/camera_lens_audit.gd")

func _initialize() -> void:
	call_deferred("_run")


func _run() -> void:
	OS.unset_environment("FB_DEMO_DIRECTOR_URL")
	OS.unset_environment("FB_DEMO_DIRECTOR_TOKEN")
	var game: Node = load("res://main.tscn").instantiate()
	game.seed_override = 1703
	root.add_child(game)
	game.player.scripted_walk = true
	game.begin("irony","capture")
	var p = game.player
	var a := Audit.new()
	if not (game.district.has_city_art() and a.setup(p)):
		push_error("Paired wall test requires the staged city and visible skinned player")
		quit(2)
		return
	var walls: Array = game.district.layout.boundary_samples().slice(0,48)
	var points: Array[Vector3] = []
	for w: Dictionary in walls: points.append(w.point)
	a.add_render_oracle(game,points)
	for i in 6: await physics_frame
	var samples := 0
	var wall_flags := {}
	var first_examples := {}
	var rows := {}
	for mode: int in [0,1]:
		p.set_camera_mode(mode)
		var hidden := 0
		var worst := INF
		var raw_chest_blocked := 0
		var garment_substitutions := 0
		var shell_only := 0
		var authored_center_blocked := 0
		var max_endpoint_m := 0.0
		for w: Dictionary in walls:
			var at: Vector3 = w.point - w.normal * 0.38
			at.y = game.district.layout.floor_y(at.x,at.z)+0.045
			p.spawn_at(at,atan2(w.normal.x,w.normal.z))
			p.test_direction = w.normal
			await physics_frame
			for j in 14:
				await physics_frame
				samples += 1
				var result := a.examine(mode)
				if not p.visual.is_visible_in_tree(): hidden += 1
				worst = minf(worst, result.chest_distance)
				if result.raw_chest_blocked: raw_chest_blocked += 1
				if result.shell_only: shell_only += 1
				if result.authored_center_blocked: authored_center_blocked += 1
				if result.endpoint_m > 0 and result.shirt_points >= 2:
					garment_substitutions += 1
					max_endpoint_m = maxf(max_endpoint_m,result.endpoint_m)
				for kind: String in result.errors:
					wall_flags[kind] = 1+wall_flags.get(kind,0)
					if not first_examples.has(kind):
						first_examples[kind] = {"mode":mode,"feet":str(p.global_position),"normal":str(w.normal),"detail":result.detail}
		rows[mode] = {"frames":walls.size()*14,"globally_hidden_frames":hidden,"min_chest_distance_m":worst,
			"raw_chest_blocked":raw_chest_blocked,"authored_center_blocked":authored_center_blocked,
			"garment_substitutions":garment_substitutions,"shell_only":shell_only,"max_endpoint_m":max_endpoint_m}
	var report := {"seed":1703,"sections":walls.size(),"frames":samples,"by_view":rows,"flags":wall_flags,
		"first_examples":first_examples,"authored_triangles":a.triangles}
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--report="):
			var f := FileAccess.open(arg.trim_prefix("--report="),FileAccess.WRITE)
			if not f:
				push_error("Cannot write report")
				quit(2)
				return
			f.store_line(JSON.stringify(report,"  "))
	print("CAMERA_FACADES ",JSON.stringify(report))
	quit(0 if wall_flags.is_empty() else 1)
