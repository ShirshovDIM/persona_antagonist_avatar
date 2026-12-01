extends SceneTree
## Offline native integration test. Use the actual Main (NOT logic/benchmark fixtures),
## hotkeys, CharacterBody3D, animated GAME21 cast and four procedural neighbourhoods (including a failing awning found during verification).
## --camera-seed=N selects one; --camera-report=<path> writes a machine trace.
const Audit := preload("res://tests/camera_lens_audit.gd")
const DIRECTION_KEYS := [KEY_1,KEY_2,KEY_3]
var fail_counts: Dictionary = {}
var examples: Array[Dictionary] = []
var runs: Array[Dictionary] = []
var game
var p
var a: RefCounted
var layout
var seed_id := 0
var stage := ""
var frames := 0
var count_checks := 0
var last_raw_tick := -1
var last_alternate_tick := -1
var expected_mode := 0
var eye_leg := false
var transition_tick := 0
var previous_blend_shot := {}
var previous_observed_tick := -1
var last_drawn := true
var report := {}
var viewport_initial := Vector2i(1280,720)
var all_seed_ids := [1703,1,17,2]
var report_path := ""


func _initialize() -> void: call_deferred("_run")


func _run() -> void:
	# Never connect to a director, including when this test is run in a live dev shell.
	OS.unset_environment("FB_DEMO_DIRECTOR_URL")
	OS.unset_environment("FB_DEMO_DIRECTOR_TOKEN")
	root.size = Vector2i(1280,720)
	for arg: String in OS.get_cmdline_user_args():
		if arg.begins_with("--camera-seed="): all_seed_ids = [arg.get_slice("=",1).to_int()]
		if arg.begins_with("--camera-report="): report_path = arg.trim_prefix("--camera-report=")
	for item: int in all_seed_ids:
		await _one(item)
	var out := {"engine":Engine.get_version_info().string,"seeds":all_seed_ids,"physics_hz":Engine.physics_ticks_per_second,
		"tick_observations":frames,"incl_immediate_observations":count_checks,
		"failure_counts":fail_counts,"first_examples":examples,"runs":runs,
		"source_sha256":{"player.gd":FileAccess.get_sha256("res://player.gd"),
			"follow_camera.gd":FileAccess.get_sha256("res://follow_camera.gd"),
			"camera_travel.gd":FileAccess.get_sha256("res://camera_travel.gd"),
			"district_camera_shell.gd":FileAccess.get_sha256("res://district_camera_shell.gd"),
			"verify_player_camera.gd":FileAccess.get_sha256("res://tests/verify_player_camera.gd"),
			"camera_lens_audit.gd":FileAccess.get_sha256("res://tests/camera_lens_audit.gd")},
		"scope":"Full offline Main; real native art and CharacterBody walking; static visual triangles near the routes; main camera frustum/LOS and skinned witnesses, not pixel-perfect or exhaustive over every seed.",
		"embedded_endpoint_rule":"Only a chest within 12mm of the actual GLB surface may use a fully clear endpoint <=12mm along its normal; two different camera-facing actual shirt vertices spaced >55mm must also be visible. Never applied to camera/near plane.",
		"shell_only_rule":"Track separately when ONLY an invisible envelope touches the chest: full actual mesh, world and NPC LOS must be clear; engaged near volume clear; positive local rendered geometry within 95mm and >=2 front-facing spaced visible native shirt vertices. No camera clearance exceptions."}
	var stats := {"ordered_pair_trials":0,"min_ticks":9999,"max_ticks":0,"min_nonendpoint_fov_ticks":9999,
		"peak_lens_step_m":0.0,"peak_step_fov_deg":0.0,"peak_step_turn_deg":0.0,
		"max_input_jump_m":0.0,"max_input_jump_fov_deg":0.0,"observations_during_blends":0}
	for run: Dictionary in runs:
		stats.observations_during_blends += run.blend_observations
		stats.max_input_jump_m = maxf(stats.max_input_jump_m,run.max_input_position_jump_m)
		stats.max_input_jump_fov_deg = maxf(stats.max_input_jump_fov_deg,run.max_input_fov_jump_deg)
		for zone: String in ["blend_in_open_street","blend_at_two_facades"]:
			for row: Dictionary in run.stages.get(zone,{}).get("pairs",[]):
				stats.ordered_pair_trials += 1
				stats.min_ticks = mini(stats.min_ticks,row.measured_ticks)
				stats.max_ticks = maxi(stats.max_ticks,row.measured_ticks)
				stats.min_nonendpoint_fov_ticks = mini(stats.min_nonendpoint_fov_ticks,row.interior_fov_frames)
				stats.peak_lens_step_m = maxf(stats.peak_lens_step_m,row.max_step_m)
				stats.peak_step_fov_deg = maxf(stats.peak_step_fov_deg,row.max_step_fov_deg)
				stats.peak_step_turn_deg = maxf(stats.peak_step_turn_deg,row.max_step_turn_deg)
	out.blend_measurements = stats
	if not report_path.is_empty():
		var f := FileAccess.open(report_path,FileAccess.WRITE)
		if f: f.store_line(JSON.stringify(out,"  "))
		else: fail("cannot_write_report")
	print("CAMERA_ACCEPTANCE ", JSON.stringify(out))
	quit(0 if fail_counts.is_empty() else 1)


func fail(reason: String, data: Dictionary = {}) -> void:
	var label := str(seed_id)+"/"+stage+"/"+reason
	var prev: int = fail_counts.get(label,0)
	fail_counts[label] = prev+1
	if prev == 0 and examples.size() < 48:
		var ex := {"seed":seed_id,"stage":stage,"frame":frames,"error":reason}
		if is_instance_valid(p):
			ex["feet"] = str(p.global_position.snapped(Vector3.ONE*.001))
			ex["lens"] = str(p.camera.global_position.snapped(Vector3.ONE*.001))
			ex["pitch"] = p.eyes.rotation.x
			ex["mode_expected"] = expected_mode
		ex.merge(data)
		examples.append(ex)
		print("CAMERA_ISSUE ",JSON.stringify(ex))


func demand(value: bool, reason: String) -> void:
	if not value: fail(reason)


func press(code: Key, echo := false) -> void:
	var e := InputEventKey.new()
	e.physical_keycode = code
	e.pressed = true
	e.echo = echo
	root.push_input(e,true)
	e = e.duplicate()
	e.pressed = false
	e.echo = false
	root.push_input(e,true)


func sample() -> Dictionary:
	count_checks += 1
	var blending: bool = p.has_method("is_camera_transitioning") and p.is_camera_transitioning()
	var r: Dictionary = a.examine(expected_mode,blending,eye_leg)
	var physics_tick := Engine.get_physics_frames()
	var optical: Dictionary = a.shot()
	if r.own_drawn != last_drawn and (blending or not previous_blend_shot.is_empty()):
		report.body_handoffs.append({"stage":stage,"visible":r.own_drawn,"eye_gap_m":r.eye_gap,"head_gap_m":r.head_gap})
	last_drawn = r.own_drawn
	if blending:
		report.blend_observations += 1
		if physics_tick-transition_tick > 106: fail("transition_exceeded_1_77s")
		if not previous_blend_shot.is_empty() and previous_observed_tick != physics_tick:
			if a.crosses_geometry(previous_blend_shot,optical): fail("swept_lens_or_near_plane_crosses_scenery")
	elif not previous_blend_shot.is_empty() and previous_observed_tick != physics_tick:
		if a.crosses_geometry(previous_blend_shot,optical): fail("swept_lens_on_arrival_crosses_scenery")
	previous_blend_shot = optical if blending else {}
	previous_observed_tick = physics_tick
	r.blending = blending
	report.mode_observations[expected_mode] += 1
	if r.raw_chest_blocked:
		report.raw_chest_center_blocked_observations += 1
		if physics_tick != last_raw_tick:
			report.raw_chest_center_blocked_ticks += 1
			last_raw_tick = physics_tick
	if r.authored_center_blocked: report.authored_chest_center_blocked_observations += 1
	if r.shell_only: report.shell_only_visible_shirt_observations += 1
	if r.endpoint_m > 0:
		report.embedded_chest_alternatives += 1
		if physics_tick != last_alternate_tick:
			report.embedded_chest_alternate_ticks += 1
			last_alternate_tick = physics_tick
		report.max_endpoint_offset_mm = maxf(report.max_endpoint_offset_mm,1000.0*r.endpoint_m)
		report.min_separated_skin_witnesses = mini(report.min_separated_skin_witnesses,r.shirt_points)
	if int(p.camera_mode) != expected_mode: fail("input_mode_mismatch",{"actual":p.camera_mode})
	for s: String in r.errors: fail(s,r.detail)
	return r


func tick() -> Dictionary:
	await physics_frame
	frames += 1
	return sample()


func hot(code: Key, mode: int) -> void:
	var previous_mode := expected_mode
	var before: Dictionary = a.shot()
	var active: bool = p.has_method("is_camera_transitioning") and p.is_camera_transitioning()
	if mode != previous_mode:
		eye_leg = previous_mode == 2 or mode == 2 or active and eye_leg
		transition_tick = Engine.get_physics_frames()
	press(code)
	expected_mode = mode
	var after: Dictionary = a.shot()
	var jump: float = before.pos.distance_to(after.pos)
	var fov_jump: float = absf(before.fov-after.fov)
	var turn: float = rad_to_deg(before.rot.angle_to(after.rot))
	report.max_input_position_jump_m = maxf(report.max_input_position_jump_m,jump)
	report.max_input_fov_jump_deg = maxf(report.max_input_fov_jump_deg,fov_jump)
	if jump>.003 or fov_jump>.03 or turn>.16:
		fail("input_caused_an_instant_camera_cut",{"jump_m":jump,"jump_fov_deg":fov_jump,"jump_view_deg":turn})
	sample() # checks requested mode and FULL optical exposure before the next physics tick


func direct(mode: int) -> void:
	hot(DIRECTION_KEYS[mode],mode)


func ground(at: Vector3) -> Vector3:
	at.y = layout.floor_y(at.x,at.z)+.045
	return at


func look(back: Vector3,pitch := -.15) -> void:
	# Deterministic headless look: same yaw and pitch transforms changed by mouse motion.
	# Movement still goes through the actual character integration and collider on every tick.
	p.rotation.y = atan2(back.x,back.z)
	p.eyes.rotation.x = pitch


func place(at: Vector3,back: Vector3,pitch := -.15) -> void:
	p.spawn_at(ground(at))
	previous_blend_shot = {} # discontinuous fixture relocation, never an authored view switch
	look(back,pitch)


func seeded_fixtures() -> Dictionary:
	var found := {}
	var corners: Array = layout.boundary_samples()
	for l: Dictionary in corners:
		if found.has("corner"): break
		for r: Dictionary in corners:
			var n: Vector3 = l.normal
			var m: Vector3 = r.normal
			if absf(n.dot(m)) > .05: continue
			var joint := Vector3.INF
			for e: Vector3 in [l.start,l.end]:
				for f: Vector3 in [r.start,r.end]:
					if e.distance_squared_to(f)<.045*.045: joint=e
			if not joint.is_finite(): continue
			var pos := ground(joint - (n+m)*.73)
			var approach := ground(joint-(n+m)*1.75)
			if not layout.contains(pos) or not layout.contains(approach): continue
			if not clear_stand(pos) or not clear_stand(approach): continue
			var h := pos + Vector3.UP * .34
			if a.hits(h,h+n*1.55,1).is_empty() or a.hits(h,h+m*1.55,1).is_empty(): continue
			var torso := pos+Vector3.UP*1.23
			if not a.hits(torso,torso-(n+m).normalized()*3.35,1|8).is_empty(): continue
			found.corner = {"joint":joint,"approach":approach,"n":n,"m":m,"district":l.place}
			break
	for id: String in ["entry","market","yard","workshop","dispatch","exit"]:
		var origin: Vector3 = ground(layout.anchor(id))
		if not clear_stand(origin): continue
		for i in 16:
			var back := Vector3(sin(TAU*i/16.0),0,cos(TAU*i/16.0))
			var clear := true
			for halfwidth: float in [-.55,0.0,.55]:
				var shoulder := Vector3(back.z,0,-back.x)*halfwidth
				var start := origin + Vector3.UP*1.28 + shoulder
				clear = clear and a.hits(start,start+back*3.75+Vector3.UP*.46,1|8).is_empty()
			if clear:
				found.open = {"at":origin,"back":back}
				break
		if found.has("open"): break
	for prefix: String in ["ShopAwning","EntryAwning"]:
		if found.has("awning"): break
		for obj: Node3D in game.district.get_node("PanelSectionsCity").get_children():
			if not str(obj.name).begins_with(prefix): continue
			var front := obj.global_basis.z.normalized()
			var hit_at := obj.to_global(Vector3(0,0,.85))
			var safe := ground(hit_at + front*.34)
			if not layout.contains(safe) or not clear_stand(safe): continue
			found.awning = {"at":safe,"front":front,"mesh_name":str(obj.name),"proof_at":hit_at}
			break
	for obj: Node3D in game.district.get_node("PanelSectionsCity").get_children():
		if not str(obj.name).begins_with("PanelFront_window"): continue
		var front := obj.global_basis.z.normalized()
		var hit_at := obj.to_global(Vector3(0,.81,.29))
		var safe := ground(hit_at + front*1.41)
		if absf(hit_at.y-safe.y-1.26) > .42 or not layout.contains(safe) or not clear_stand(safe): continue
		found.sill = {"at":safe,"front":front,"start":obj.to_global(Vector3(0,.81,.55)),
			"end":obj.to_global(Vector3(0,.81,.21)),"target":hit_at}
		break
	var porches: Array = layout.portal_sites()
	if not porches.is_empty():
		var porch: Dictionary = porches[0]
		var dir: Vector3 = porch.toward
		found.portal = {"at":ground(porch.at),"side":Vector3(dir.z,0,-dir.x),"toward":dir}
	return found


func clear_stand(pos: Vector3) -> bool:
	return not a.ball_blocked(pos+Vector3.UP*.50,.32,1) and not a.ball_blocked(pos+Vector3.UP*1.18,.32,1)


func _one(ident: int) -> void:
	seed_id = ident
	stage = "load"
	expected_mode = 0
	eye_leg = false
	last_drawn = true
	previous_blend_shot = {}
	game = load("res://main.tscn").instantiate()
	game.seed_override = ident
	root.add_child(game)
	current_scene = game
	game.begin("irony","capture")
	p = game.player
	layout = game.district.layout
	await physics_frame
	await physics_frame
	if not ("camera_mode" in p):
		fail("three_mode_player_not_installed")
		await retire()
		return
	a = Audit.new()
	if not a.setup(p):
		fail("real_worn_rig_or_native_shirt_vertices_missing")
		await retire()
		return
	p.set_courier_tag("numbered") # an actual active prop, not just its hidden default
	var f := seeded_fixtures()
	var spots: Array[Vector3] = []
	for key: String in ["open","corner","awning","sill","portal"]:
		if f.has(key):
			var found: Dictionary = f[key]
			spots.append(found.approach if key == "corner" else found.at)
		else: fail("missing_real_city_fixture:"+key)
	a.add_render_oracle(game, spots)
	await physics_frame
	await physics_frame
	report = {"seed":ident,"triangle_instances":a.mesh_instances,"oracle_triangles":a.triangles,"shirt_vertex_samples":a.chest_vertices.size(),
		"mode_observations":[0,0,0],"body_handoffs":[],"blend_observations":0,"max_input_position_jump_m":0.0,"max_input_fov_jump_deg":0.0,"raw_chest_center_blocked_observations":0,"raw_chest_center_blocked_ticks":0,
		"authored_chest_center_blocked_observations":0,"shell_only_visible_shirt_observations":0,
		"embedded_chest_alternatives":0,"embedded_chest_alternate_ticks":0,"max_endpoint_offset_mm":0.0,
		"min_separated_skin_witnesses":a.chest_vertices.size(),"stages":{}}
	demand(a.triangles > 0,"no_visible_triangle_reference")
	if f.has("open"):
		await open_street(f.open)
		await blend_routes(f.open,false)
	if f.has("corner"):
		await urban_corner(f.corner)
		await blend_routes(f.corner,true)
	if f.has("awning"): await awning_case(f.awning)
	if f.has("portal"): await underpass(f.portal)
	if f.has("sill"):
		await projecting_sill(f.sill)
		await smooth_release(f.sill)
	if f.has("corner"): await wide_corner(f.corner)
	stage = "restart"
	await physics_frame
	direct(1)
	press(KEY_R)
	previous_blend_shot = {}
	sample()
	for i in 4: await tick()
	demand(game.playing and p.controls and p.courier_tag == "hidden","R_did_not_restart_mission")
	demand(p.global_position.distance_to(layout.anchor("entry")) < .23,"R_did_not_place_at_spawn")
	if report.embedded_chest_alternatives == 0: report.min_separated_skin_witnesses = null
	runs.append(report)
	print("CAMERA_SEED ",JSON.stringify(report))
	await retire()


func retire() -> void:
	current_scene = null
	game.queue_free()
	await process_frame
	await physics_frame


func open_street(x: Dictionary) -> void:
	stage = "open"
	place(x.at,x.back)
	for i in 35: await tick()
	var far: Dictionary = sample()
	hot(KEY_V,1)
	for i in 46: await tick()
	var near: Dictionary = sample()
	var back: Vector3 = x.back
	var feet: Vector3 = p.global_position
	demand((far.lens-feet).slide(Vector3.UP).normalized().dot(back)>.96,"far_does_not_follow_selected_yaw")
	demand((near.lens-feet).slide(Vector3.UP).normalized().dot(back)>.92,"near_does_not_follow_selected_yaw")
	hot(KEY_V,2)
	for i in 46: await tick()
	var first: Dictionary = sample()
	hot(KEY_V,0)
	for i in 46: await tick()
	demand(far.chest_distance >= near.chest_distance + .52 and near.chest_distance > 1.25,"no_real_close_preset")
	demand(near.height_fraction > far.height_fraction*1.18 and far.height_fraction > .22 and near.height_fraction < 1.18,"near_not_tighter_composition")
	var still_lens: Vector3 = p.camera.global_position
	var rest_jitter := 0.0
	for i in 12:
		await tick()
		rest_jitter = maxf(rest_jitter,still_lens.distance_to(p.camera.global_position))
	demand(rest_jitter < .085,"jitter_at_rest")
	for mode: int in [2,0,0,1,2,1,0]: direct(mode)
	press(KEY_V,true) # held key event must not keep cycling
	sample()
	p.set_courier_tag("hidden")
	sample()
	p.set_courier_tag("blank")
	sample()
	var from: Vector3 = p.global_position
	# Physical strafing, backwards and diagonal walk in the open.
	for d: Vector3 in [x.back.rotated(Vector3.UP,PI/2),-x.back,(x.back+x.back.rotated(Vector3.UP,PI/2)).normalized()]:
		p.test_direction = d
		for i in 17: await tick()
	p.test_direction = Vector3.ZERO
	var travelled := from.distance_to(p.global_position)
	demand(travelled > .32,"no_physical_street_travel")
	report.stages[stage] = {"at":str(x.at),"camera_back":str(x.back),
		"far_m":far.chest_distance,"near_m":near.chest_distance,"far_frame_height":far.height_fraction,
		"near_frame_height":near.height_fraction,"first_height_m":first.eye_height,"rest_jitter_m":rest_jitter}



func blend_routes(x: Dictionary, tight: bool) -> void:
	stage = "blend_at_two_facades" if tight else "blend_in_open_street"
	var back: Vector3 = (x.n+x.m).normalized() if tight else x.back
	var base: Vector3 = x.joint-(x.n+x.m)*.59 if tight else x.at
	place(base,back)
	direct(0)
	p.test_direction = back if tight else Vector3.ZERO
	for i in 30: await tick()
	p.test_direction = Vector3.ZERO
	for i in 28: await tick()
	var rows := []
	for target: int in [1,2,0,2,1,0]:
		var source := expected_mode
		var f0: float = p.camera.fov
		var f1: float = [68.0,62.0,81.0][target]
		var prior: Dictionary = a.shot()
		direct(target) # all six ordered pairs, including direct 1 <-> 3
		var positions := 0
		var partial_fovs := 0
		var active_frames := 0
		var step_m := 0.0
		var step_angle := 0.0
		var step_fov := 0.0
		var elapsed := 0
		for j in 101:
			var r: Dictionary = await tick()
			var now: Dictionary = a.shot()
			elapsed += 1
			if r.blending: active_frames += 1
			if absf(now.fov-f0)>.05 and absf(now.fov-f1)>.05 and (now.fov-f0)*(now.fov-f1)<0: partial_fovs+=1
			var distance: float = prior.pos.distance_to(now.pos)
			if distance>.003: positions += 1
			step_m = maxf(step_m,distance)
			step_angle = maxf(step_angle,rad_to_deg(prior.rot.angle_to(now.rot)))
			step_fov = maxf(step_fov,absf(prior.fov-now.fov))
			if a.crosses_geometry(prior,now): fail("dedicated_blend_cut_through_wall")
			demand((now.fov-prior.fov)*signf(f1-f0) >= -.055,"fov_reversed_in_uninterrupted_blend")
			prior = now
			if not r.blending and absf(now.fov-f1)<.2: break
		var row := {"from":source,"to":target,"measured_ticks":elapsed,"dynamic_ticks":active_frames,
			"interior_fov_frames":partial_fovs,"moving_lens_frames":positions,"max_step_m":step_m,
			"max_step_fov_deg":step_fov,"max_step_turn_deg":step_angle}
		rows.append(row)
		if active_frames<8 or partial_fovs<8 or positions<7: fail("too_few_real_transition_frames",row)
		if elapsed>(100 if tight else 61) or absf(prior.fov-f1)>.21: fail("transition_did_not_reach_preset",row)
		if step_m>(.50 if tight else .34) or step_angle>(19.0 if tight else 11.0) or step_fov>2.4:
			fail("uncomfortable_per_frame_cut",row)
	# Interrupt while the lens is already moving; two V events in one presentation frame
	# must cycle the MOST RECENT requested view, retain the sampled transform/FOV, then finish.
	var origin: Vector3 = p.global_position
	var traveled := 0.0
	var last: Vector3 = origin
	var last_lens: Dictionary = a.shot()
	var rapid_step_m := 0.0
	var rapid_step_fov := 0.0
	var rapid_step_angle := 0.0
	var whole_walk_step_m := 0.0
	var largest_at := -1
	var was_blending := false
	for j in 75:
		if j == 0: hot(KEY_3,2)
		if j == 7:
			demand(absf(p.camera.fov-68.0)>.12 and absf(p.camera.fov-81.0)>.12,"retarget_not_actually_mid_flight")
			hot(KEY_2,1)
		if j == 12:
			hot(KEY_V,2)
			hot(KEY_V,0)
			hot(KEY_1,0) # idempotent, cannot restart the flight
		var direction: Vector3 = back.rotated(Vector3.UP,PI*.5)
		p.test_direction = direction if j<35 else -direction
		var result: Dictionary = await tick()
		var current: Dictionary = a.shot()
		# A retarget must continue from the presented frame, not quietly jump to
		# the previous preset on the first physics tick after the input handler.
		var moved: float = last_lens.pos.distance_to(current.pos)
		whole_walk_step_m = maxf(whole_walk_step_m,moved)
		# After the presentation is settled the character continues walking for a
		# separate follow/geometry stress. Do not attribute a later change of wall
		# side to its earlier key; the final frame of the blend IS measured.
		if was_blending or result.blending or j in [0,7,12]:
			if moved>rapid_step_m:
				rapid_step_m = moved
				largest_at = j
			rapid_step_fov = maxf(rapid_step_fov,absf(last_lens.fov-current.fov))
			rapid_step_angle = maxf(rapid_step_angle,rad_to_deg(last_lens.rot.angle_to(current.rot)))
		was_blending = result.blending
		if a.crosses_geometry(last_lens,current): fail("retarget_dolly_crosses_wall")
		last_lens = current
		traveled += p.global_position.distance_to(last)
		last = p.global_position
	p.test_direction = Vector3.ZERO
	if not tight: demand(traveled>.7,"interrupted_transition_did_not_include_walking")
	demand(rapid_step_m < (.52 if tight else .37) and rapid_step_fov<2.5 and rapid_step_angle<19.5,
		"retarget_restarted_from_a_stale_pose")
	demand(not (p.has_method("is_camera_transitioning") and p.is_camera_transitioning()) and absf(p.camera.fov-68.0)<.2,"retarget_chain_wrong_final_view")
	report.stages[stage] = {"pairs":rows,"retarget_walk_m":traveled,"same_frame_keys":["V","V","1"],"retarget_max_step_m":rapid_step_m,
		"retarget_max_fov_step_deg":rapid_step_fov,"retarget_max_turn_deg":rapid_step_angle,
		"peak_transition_at_tick":largest_at,"whole_walk_including_post_blend_max_step_m":whole_walk_step_m}


func urban_corner(x: Dictionary) -> void:
	stage = "real_right_angle"
	var diag: Vector3 = (x.n+x.m).normalized()
	place(x.approach,diag)
	direct(0)
	var minimum := INF
	var blocked_frames := 0
	var from: Vector3 = p.global_position
	var previous: Vector3 = p.global_position
	var walked := 0.0
	p.test_direction = diag
	for i in 72:
		var obs: Dictionary = await tick()
		minimum = minf(minimum,obs.chest_distance)
		blocked_frames += int(nominal_blocked())
		walked += p.global_position.distance_to(previous)
		previous = p.global_position
	# Into a two-sided facade, then slide/rotate from one wing to the other.
	for i in 90:
		var t := float(i)/89
		var v: Vector3 = x.n.lerp(x.m,t).normalized()
		look(v,-.15 + sin(t*TAU)*.28)
		p.test_direction = x.n if i < 39 else x.m
		if i == 27: direct(1)
		if i == 52: hot(KEY_V,2)
		if i == 55: hot(KEY_V,0)
		var obs: Dictionary = await tick()
		walked += p.global_position.distance_to(previous)
		previous = p.global_position
		if expected_mode != 2:
			minimum = minf(minimum,obs.chest_distance)
			blocked_frames += int(nominal_blocked())
	# Same corner, repeated instant changes with zero physics time between inputs.
	for mode: int in [2,1,0,2,0]: direct(mode)
	demand(walked > .8 and p.global_position.distance_to(from) > .6,"did_not_walk_into_real_corner")
	demand(blocked_frames > 45,"too_few_genuinely_obstructed_corner_frames")
	# Rotating away must restore chase distance, not leave the camera at the compressed wall pose.
	look(-diag)
	p.test_direction = -diag
	for i in 90: await tick()
	p.test_direction = Vector3.ZERO
	for i in 24: await tick()
	var recovered: float = sample().chest_distance
	demand(recovered > 2.68,"boom_not_restored_after_clearing_corner")
	report.stages[stage] = {"joint":str(x.joint),"approach":str(x.approach),"out1":str(x.n),"out2":str(x.m),
		"district":x.district,"walked_m":walked,"blocked_nominal_frames":blocked_frames,
		"min_chest_m":minimum,"recovered_chest_m":recovered}


func nominal_blocked() -> bool:
	var chest: Vector3 = a.bone_world(0)
	var back: Vector3 = p.global_basis.z
	var pitch: float = p.eyes.rotation.x
	var delta := (back*cos(pitch) - Vector3.UP*sin(pitch))*(3.2 if expected_mode == 0 else 2.0)
	# Independent counterfactual: the preset without avoidance would hit the VISIBLE faces.
	return not a.hits(chest,chest+delta,Audit.ORACLE).is_empty()


func awning_case(x: Dictionary) -> void:
	stage = "rendered_awning"
	var proof: Vector3 = x.proof_at
	var under: Dictionary = a.hits(proof-Vector3.UP*.40,proof+Vector3.UP*.54,Audit.ORACLE)
	demand(not under.is_empty(),"no_actual_visible_canopy_over_path")
	var back: Vector3 = -x.front
	place(x.at,back,-.75)
	direct(0)
	var evidence_frames := 0
	var from: Vector3 = p.global_position
	for i in 85:
		var t := float(i)/84
		var tangent := back.rotated(Vector3.UP,PI/2)
		look(back.rotated(Vector3.UP,.29*sin(t*TAU)),-.70+.13*sin(t*TAU))
		p.test_direction = tangent if i < 42 else -tangent
		if i == 25: direct(1)
		if i == 61: direct(0)
		await tick()
		evidence_frames += int(nominal_blocked())
		if i == 41: demand(from.distance_to(p.global_position) > .28,"did_not_move_along_awning")
	p.test_direction = Vector3.ZERO
	demand(evidence_frames >= 12,"visible_canopy_facade_not_challenged")
	report.stages[stage] = {"asset":x.mesh_name,"feet":str(x.at),"out_to_street":str(x.front),"nominal_hits":evidence_frames}


func underpass(x: Dictionary) -> void:
	stage = "inhabited_overpass"
	var side: Vector3 = x.side
	var forward: Vector3 = x.toward
	var at: Vector3 = x.at
	demand(not a.hits(at+Vector3.UP*1.7,at+Vector3.UP*3.9,Audit.ORACLE).is_empty(),"no_roof_over_playable_street")
	place(at-side*.7,side,-.76)
	direct(0)
	p.test_direction = side
	var blocked := 0
	var start: Vector3 = p.global_position
	for i in 68:
		look(side.rotated(Vector3.UP,sin(i*.10)*.21),-.77+sin(i*.07)*.09)
		if i == 29: direct(1)
		if i == 49: direct(0)
		await tick()
		blocked += int(nominal_blocked())
	p.test_direction = forward
	for i in 26: await tick()
	p.test_direction = Vector3.ZERO
	demand(start.distance_to(p.global_position) > .68 and blocked > 8,"low_roof_course_not_exercised")
	report.stages[stage] = {"at":str(at),"travel_m":start.distance_to(p.global_position),"nominal_hits":blocked}

func projecting_sill(x: Dictionary) -> void:
	stage = "projecting_window_sill"
	demand(not a.hits(x.start,x.end,Audit.ORACLE).is_empty(),"authored_sill_reference_not_hit")
	var back: Vector3 = -x.front
	var tangent := back.rotated(Vector3.UP,PI/2)
	place(x.at-tangent*.56,back,0)
	direct(0)
	var count := 0
	var start: Vector3 = p.global_position
	p.test_direction = tangent
	for i in 47:
		var delta: Vector3 = x.target - (p.global_position + Vector3.UP*1.26)
		look(delta.slide(Vector3.UP).normalized(),-atan2(delta.y,maxf(.1,delta.slide(Vector3.UP).length())))
		if i == 17: direct(1)
		if i == 34: direct(0)
		await tick()
		count += int(nominal_blocked())
	p.test_direction = Vector3.ZERO
	demand(p.global_position.distance_to(start)>.65 and count>=20,"did_not_cross_sill_front")
	report.stages[stage] = {"at":str(x.at),"lip_world":str(x.target),"ticks_direct_boom_hits_visible_skin":count}


func smooth_release(x: Dictionary) -> void:
	stage = "outward_recovery"
	var position: Vector3 = ground(x.at+x.front*.85)
	var wall: Vector3 = -x.front
	place(position,wall)
	direct(0)
	for i in 32: await tick()
	var initial: float = sample().chest_distance
	var source: Vector3 = p.global_position + Vector3.UP*1.23
	var free: Vector3 = Vector3.ZERO
	# Hard gates: if no obstacle and clear alternative were actually present, the
	# test is invalid. Pick by read-only physical observation, never solver/branch state.
	for i in 16:
		var d: Vector3 = x.front.rotated(Vector3.UP,TAU*i/16.0)
		if a.hits(source,source+d*3.65+Vector3.UP*.54).is_empty():
			free = d
			break
	demand(free != Vector3.ZERO and initial>1.46 and initial<2.92,"release_did_not_start_from_compressed_view")
	look(free)
	var previous := initial
	var biggest_step := 0.0
	var backwards := 0.0
	for i in 65:
		var r: Dictionary = await tick()
		var radial: float = r.chest_distance
		biggest_step = maxf(biggest_step,radial-previous)
		backwards = maxf(backwards,previous-radial)
		previous = radial
	demand(previous >= initial+.28 and previous>3.00,"outward_release_stayed_short")
	demand(biggest_step < .31 and backwards < .15,"teleport_or_bounce_on_release")
	report.stages[stage] = {"start_m":initial,"end_m":previous,"max_out_step_m":biggest_step,"max_backstep_m":backwards}


func idle_key(code: Key,want: int) -> void:
	# Real input can fall after physics and before rendering. A deferred implementation may
	# show one OLD complete validated shot, but never new culling/FOV with the old eye.
	await process_frame
	demand(not Engine.is_in_physics_frame(),"between_ticks_test_not_between_ticks")
	hot(code,want)
	demand(int(p.camera_mode)==want,"requested_view_delayed_between_ticks")
	await physics_frame
	# physics_frame fires BEFORE node integration; wait for the first node tick to finish.
	await physics_frame
	frames += 1
	expected_mode = want
	sample()


func wide_corner(x: Dictionary) -> void:
	stage = "ultrawide_corner"
	root.content_scale_aspect = Window.CONTENT_SCALE_ASPECT_EXPAND
	root.content_scale_size = Vector2i(2520,900)
	root.size = Vector2i(2520,900)
	await process_frame
	var s: Vector2 = p.camera.get_viewport().get_visible_rect().size
	demand(s.x/s.y > 2.6,"ultrawide_viewport_not_actually_set")
	var diag: Vector3 = (x.n+x.m).normalized()
	place(x.joint-(x.n+x.m)*.61,diag)
	direct(0)
	var fov_min := INF
	var fov_max := -INF
	var blocked := 0
	p.test_direction = diag
	# Both pitches approach the actual mouse clamp: skyward sweep (boom into the
	# pavement) AND looking down (boom into upper urban architecture). Turn along both walls.
	for i in 110:
		var t := float(i)/109.0
		var pitch := -.14 + 1.15 * sin(t*TAU)
		look(diag.rotated(Vector3.UP,sin(t*TAU)*.81),pitch)
		fov_min = minf(fov_min,pitch)
		fov_max = maxf(fov_max,pitch)
		if i in [31,87]: direct(1)
		if i == 65: direct(0)
		await tick()
		blocked += int(nominal_blocked())
	p.test_direction = Vector3.ZERO
	await idle_key(KEY_3,2)
	await idle_key(KEY_V,0)
	await idle_key(KEY_2,1)
	await idle_key(KEY_1,0)
	demand(blocked >= 32,"no_blocked_aims_in_ultrawide_corner")
	stage = "intertick_restart"
	await process_frame
	demand(not Engine.is_in_physics_frame(),"R_not_between_ticks")
	press(KEY_R)
	previous_blend_shot = {}
	sample()
	for i in 3: await tick()
	demand(p.courier_tag == "hidden" and p.global_position.distance_to(layout.anchor("entry")) < .23,"R_from_corner_failed")
	report.stages["ultrawide_corner"] = {"actual_viewport":str(s),"pitch_min_deg":rad_to_deg(fov_min),
		"pitch_max_deg":rad_to_deg(fov_max),"nominal_hits":blocked,"between_tick_keys":5}
	root.content_scale_size = viewport_initial
	root.size = viewport_initial
	await process_frame
