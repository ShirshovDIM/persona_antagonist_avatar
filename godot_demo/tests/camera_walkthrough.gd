extends SceneTree
## One uncut take from normal spawn. Windowed recording uses actual mapped physical WASD
## keys, captured mouse input, and V/1/2/3 via the live player's event handler. No camera setters.
## Example: godot --path . --audio-driver Dummy --fixed-fps 30 --write-movie C:/Temp/views.avi
##   --script res://tests/camera_walkthrough.gd
const SEED := 1703
const CORNER := Vector3(-27, 0, 21)
const OUT := Vector3(-0.70710678, 0, 0.70710678)
const SIDE := Vector3(0.70710678, 0, 0.70710678)
var held := {}


func _initialize() -> void: call_deferred("_run")


func key_event(code: Key,down: bool) -> InputEventKey:
	var e := InputEventKey.new()
	e.physical_keycode = code
	e.keycode = code
	e.pressed = down
	return e


func mode_key(code: Key) -> void:
	root.push_input(key_event(code,true),true)
	root.push_input(key_event(code,false),true)


func movement_key(code: Key,down: bool) -> void:
	if bool(held.get(code,false))==down: return
	held[code] = down
	Input.parse_input_event(key_event(code,down))


func set_walk(p,direction: Vector3,headless: bool) -> void:
	var local: Vector3 = p.global_basis.inverse()*direction
	movement_key(KEY_D,local.x > .37)
	movement_key(KEY_A,local.x < -.37)
	movement_key(KEY_S,local.z > .37)
	movement_key(KEY_W,local.z < -.37)
	Input.flush_buffered_events()
	# The normal runner deliberately ignores keyboard movement when headless. This
	# branch is useful only to rehearse the shot without a renderer; not the movie.
	if headless: p.test_direction = direction


func face(p, target_yaw: float, initial: bool,headless: bool) -> void:
	var yaw := target_yaw if initial else lerp_angle(p.rotation.y,target_yaw,.08)
	if headless:
		p.rotation.y = yaw
	else:
		var m := InputEventMouseMotion.new()
		m.screen_relative = Vector2(-angle_difference(p.rotation.y,yaw)/.0024,0)
		m.relative = m.screen_relative
		root.push_input(m,true)


func _run() -> void:
	OS.unset_environment("FB_DEMO_DIRECTOR_URL")
	OS.unset_environment("FB_DEMO_DIRECTOR_TOKEN")
	var game: Node = load("res://main.tscn").instantiate()
	game.seed_override = SEED
	root.add_child(game)
	if game.brains.enabled or not game.district.has_city_art() or not game.district.has_local_art():
		push_error("Camera recording needs the offline local art banks")
		quit(2)
		return
	var p = game.player
	if not p.has_method("is_camera_transitioning"):
		push_error("This take requires the smooth camera build")
		quit(2)
		return
	p.scripted_walk = false
	game.begin("irony","capture")
	var headless := DisplayServer.get_name()=="headless"
	if not headless: Input.mouse_mode = Input.MOUSE_MODE_CAPTURED
	var heading := atan2(OUT.x,OUT.z)
	var walked := 0.0
	var previous: Vector3 = p.global_position
	var closest := INF
	var far_gap := 0.0
	var blocked := 0
	var movement_ticks := 0
	var blend_ticks := 0
	var accepted: Array = []
	var optically_settled := {}
	var hz := Engine.physics_ticks_per_second
	var schedule := [[2.20,KEY_V,1],[4.75,KEY_V,2],[7.10,KEY_1,0],[10.85,KEY_2,1],
		[12.15,KEY_3,2],[12.40,KEY_1,0],[16.90,KEY_3,2],[19.05,KEY_1,0]]
	var cursor := 0
	var input_failed := false
	for frame in 21*hz:
		var t := float(frame)/hz
		var target := CORNER - OUT*5.35 - SIDE*.75
		var angle := -.08
		if t>=2.20 and t<4.75:
			target = CORNER-OUT*4.90+SIDE*.85
			angle = .12
		elif t>=4.75 and t<7.10:
			target = CORNER-OUT*5.15-SIDE*.28
			angle = -.18*sin((t-4.75)*1.2)
		elif t>=7.10 and t<13.55:
			target = CORNER-OUT*.35
			angle = .17*sin((t-10.8)*1.25) if t>10.8 else 0.0
		elif t>=13.55:
			target = CORNER-OUT*5.45+SIDE*.42
			angle = .12
		face(p,heading+angle,frame==0,headless)
		if cursor < schedule.size() and t >= float(schedule[cursor][0]):
			var item: Array = schedule[cursor]
			var old: int = p.camera_mode
			var pre: Vector3 = p.camera.global_position
			var fov: float = p.camera.fov
			mode_key(item[1])
			var jump := pre.distance_to(p.camera.global_position)
			var fov_jump := absf(fov-p.camera.fov)
			input_failed = input_failed or p.camera_mode!=int(item[2]) or jump>.003 or fov_jump>.03
			accepted.append({"seconds":t,"key":OS.get_keycode_string(item[1]),"from":old,"requested":p.camera_mode,
				"delta_at_input_m":jump,"delta_at_input_fov":fov_jump})
			cursor += 1
		var feet: Vector3 = p.global_position
		var diff := Vector3(target.x-feet.x,0,target.z-feet.z)
		set_walk(p,diff.normalized() if diff.length()>.15 else Vector3.ZERO,headless)
		if Input.get_vector(&"fb_left",&"fb_right",&"fb_forward",&"fb_back").length()>.2: movement_ticks+=1
		await physics_frame
		var pos: Vector3 = p.global_position
		walked += Vector2(pos.x-previous.x,pos.z-previous.z).length()
		previous = pos
		if p.is_camera_transitioning(): blend_ticks += 1
		else: optically_settled[p.camera_mode] = true
		if t>=10.1 and t<13.55:
			closest = minf(closest,Vector2(pos.x-CORNER.x,pos.z-CORNER.z).length())
			var eye: Vector3 = pos+Vector3.UP*1.30
			var ray := PhysicsRayQueryParameters3D.create(eye,eye+p.global_basis.z*3.25,1|8)
			if not p.get_world_3d().direct_space_state.intersect_ray(ray).is_empty(): blocked += 1
		if t>20.2: far_gap=maxf(far_gap,p.camera.global_position.distance_to(p.eyes.global_position))
	set_walk(p,Vector3.ZERO,headless)
	var valid := not input_failed and cursor==schedule.size() and optically_settled.size()==3 and blend_ticks>=110
	valid = valid and walked>8.5 and closest<.99 and blocked>=hz and far_gap>3.10 and movement_ticks>4*hz
	print("CAMERA_SMOOTH_TAKE ",JSON.stringify({"valid":valid,"seed":SEED,"windowed_real_input":not headless,
		"walk_m":walked,"mapped_wasd_ticks":movement_ticks,"blocked_nominal_ticks":blocked,
		"closest_to_corner_m":closest,"last_chase_arm_m":far_gap,"blend_ticks":blend_ticks,"keys":accepted,
		"source_sha256":{"player":FileAccess.get_sha256("res://player.gd"),
			"follow":FileAccess.get_sha256("res://follow_camera.gd"),
			"travel":FileAccess.get_sha256("res://camera_travel.gd")}}))
	for voice: AudioStreamPlayer in game.find_children("*","AudioStreamPlayer",true,false):
		voice.stop()
		voice.stream=null
	game.queue_free()
	await process_frame
	await process_frame
	quit(0 if valid else 1)
