extends Node
## Drive the real playable scene, not the mission setters. A loss is a legitimate episode.
const Controller := preload("res://tests/contest_trials.gd").ActivePlayer


func run(game: Node, live: bool = false) -> void:
	var args := OS.get_cmdline_user_args()
	var results: Array[Dictionary] = []
	var checked := true
	var model_roles := {}
	var takes := [["cold","record","direct"],["irony","witness","adaptive"],["proof","relay","careful"],["cold","capture","adaptive"],["irony","trail","direct"]]
	game.player.scripted_walk = true
	for spec: Array in takes:
		game.begin(spec[0],spec[1])
		var episode := await play_round(game,spec[2],false)
		results.append(episode)
		checked = checked and episode.valid
		for d: Dictionary in game.trace:
			if d.kind=="decision" and d.applied and str(d.source) in game.brains.MODELS.values():
				model_roles[d.role] = true
	if live: checked = checked and game.brains.enabled and model_roles.size() == 2
	else: checked = checked and not game.brains.enabled
	var report := {"seed":game.district.layout.seed_value, "episodes":results,"cloud_roles":model_roles.keys(),"ok":checked}
	print("SMOKE ",JSON.stringify(report))
	for arg in args:
		if arg.begins_with("--report="):
			var f := FileAccess.open(arg.trim_prefix("--report="),FileAccess.WRITE)
			if f: f.store_string(JSON.stringify(report,"  "))
	get_tree().quit(0 if checked else 1)


func play_round(game: Node, policy: String, camera: bool, still_dir := "") -> Dictionary:
	var driver := Controller.new(game,policy)
	var tree := get_tree()
	var frame := 0
	var goals: Array = []
	var show_atlas := false
	var last_tag := 0
	while game.playing and frame < 5400:
		driver.act(frame)
		var heading: Vector3 = game.player.test_direction
		if camera and heading.length_squared() > 0.06:
			game.player.rotation.y = lerp_angle(game.player.rotation.y, atan2(-heading.x,-heading.z),0.065)
		if camera and frame in [45,180]:
			game.hud.toggle_map()
			show_atlas = not show_atlas
		if not still_dir.is_empty() and frame in [40,100,320,660]:
			var img := tree.root.get_texture().get_image()
			if img != null: img.save_png(still_dir.path_join("game-%s-%04d.png" % [game.mission.id,frame]))
		await tree.physics_frame
		frame += 1
		while last_tag < game.trace.size():
			var e: Dictionary = game.trace[last_tag]
			last_tag += 1
			if e.kind in ["ant_work","mission","outcome"] or (e.kind=="pursuit" and e.get("event","") in ["numbered_tag_seen","tail_confirmed","lost","caught","imprint_seen","filed"]):
				goals.append({"sec":snappedf(float(e.get("time",e.get("t",0.0))),0.1),"who":e.kind,"action":e.get("event",e.get("action","")),"site":e.get("target",e.get("site",""))})
	driver.stop()
	if show_atlas and game.playing: game.hud.toggle_map()
	var win: String = game.mission.winner
	var valid: bool = game.mission.finished and win in ["player","antagonist"] and game.recoveries==0 and driver.attempted>10
	if win == "antagonist":
		if game.is_pursuit():
			var proof: Dictionary = game.pursuit.receipt()
			valid = valid and ((game.mission.end_reason=="player_caught" and not proof.capture.is_empty()) or (game.mission.end_reason=="trail_filed" and not proof.trail.is_empty()))
		else: valid = valid and game.contest.receipts.size()==2
	return {"case":game.mission.id,"profile":game.mission.profile,"policy":policy,"winner":win,
		"cause":game.mission.end_reason,"seconds":snappedf(frame/60.0,0.1), "timeline":goals, "valid":valid}
