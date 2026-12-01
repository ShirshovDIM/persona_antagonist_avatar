extends CharacterBody3D
## The capsule owns translation. A separate skinned body turns with the actual step.

signal interact_requested
signal camera_mode_changed(mode: int)

const FollowCamera := preload("res://follow_camera.gd")
# Isolate the runner on a rendering layer, not a physics layer. A witness/inset
# camera can still see the runner in first person; the carry-tag remains truthful.
const OWN_RENDER_LAYER := 1 << 19

const WALK := 1.72
const JOG := 2.95
const RUN := 4.85
const MOUSE := 0.0024

var controls := false
var sprinting := false
# Set only by the scripted walkthrough so it can walk instead of teleporting.
var test_direction := Vector3.ZERO
var scripted_walk := false
var eyes := Node3D.new()
var camera := Camera3D.new()
var camera_mode := FollowCamera.Chase
var _follow := FollowCamera.new()
var _camera_simulation := true
var _pending_mode := FollowCamera.Chase
var _camera_ready := false
var _physics_threaded := false
var third_person := true
var visual: Node3D
var _district: Node3D
# A mission prop on the carrier, not part of the modular character or its rig.
var courier_tag := "hidden"
var _tag_lens := MeshInstance3D.new()
var _tag_material := StandardMaterial3D.new()


func _ready() -> void:
	collision_layer = 2
	collision_mask = 5
	floor_snap_length = 0.38
	floor_constant_speed = true
	var hitbox := CollisionShape3D.new()
	hitbox.shape = CapsuleShape3D.new()
	hitbox.shape.radius = 0.31
	hitbox.shape.height = 1.77
	hitbox.position.y = 0.89
	add_child(hitbox)
	var lens := SphereMesh.new()
	lens.radius = 0.072
	lens.height = 0.144
	lens.radial_segments = 12
	lens.rings = 5
	_tag_lens.name = "CourierTag"
	_tag_lens.mesh = lens
	_tag_lens.material_override = _tag_material
	_tag_lens.layers = OWN_RENDER_LAYER
	_tag_material.emission_enabled = true
	_tag_material.emission_energy_multiplier = 2.1
	_tag_lens.position = Vector3(-0.21, 1.34, 0.14)
	add_child(_tag_lens)
	set_courier_tag("hidden")
	eyes.name = "LookIntent"
	eyes.rotation.x = -0.15
	add_child(eyes)
	camera.name = "PlayerLens"
	camera.top_level = true
	# Interpolating two collision-tested endpoints could slice the corner between.
	camera.physics_interpolation_mode = Node.PHYSICS_INTERPOLATION_MODE_OFF
	add_child(camera)
	camera.near = 0.045
	camera.current = true
	_follow.setup(self, eyes, camera)
	_physics_threaded = ProjectSettings.get_setting("physics/3d/run_on_separate_thread", false)
	_camera_ready = true
	if _pending_mode != camera_mode:
		_apply_pending_mode()
	_bind(&"fb_forward", [KEY_W, KEY_UP])
	_bind(&"fb_back", [KEY_S, KEY_DOWN])
	_bind(&"fb_left", [KEY_A, KEY_LEFT])
	_bind(&"fb_right", [KEY_D, KEY_RIGHT])
	_bind(&"fb_run", [KEY_SHIFT])
	_bind(&"fb_jog", [KEY_ALT])


func bind_district(source: Node3D) -> void:
	_district = source
	visual = source.call("make_actor", "player", 1)
	add_child(visual)
	set_meta("visual", visual)
	var rigs := visual.find_children("*", "Skeleton3D", true, false)
	if rigs.size() == 1:
		_follow.bind_skeleton(rigs[0] as Skeleton3D)
	for mesh: GeometryInstance3D in visual.find_children("*", "GeometryInstance3D", true, false):
		mesh.layers = OWN_RENDER_LAYER
	if source.get("logic_only") == true:
		set_camera_simulation_enabled(false)
	_district.call("set_actor_speed", visual, 0.0)


func set_courier_tag(value: String) -> void:
	courier_tag = value if value in ["blank", "numbered"] else "hidden"
	var color := Color("#5be7cc") if courier_tag == "numbered" else Color("#ffbd55")
	_tag_material.albedo_color = color
	_tag_material.emission = color
	_tag_lens.visible = courier_tag != "hidden"


func set_camera_mode(mode: int) -> void:
	if mode < FollowCamera.Chase or mode > FollowCamera.First:
		return
	_pending_mode = mode
	if _camera_ready and _pending_mode != camera_mode:
		_apply_pending_mode()


func _can_query_now() -> bool:
	# Input dispatch and respawn run on the main thread. If the world is stepped
	# separately it is only readable at physics sync: retain the whole old shot
	# (projection, skin mask AND transform), then commit once it can be solved.
	return Engine.is_in_physics_frame() or not _physics_threaded


func _apply_pending_mode() -> void:
	# The HUD and V cycle use the requested mode. The actual lens, FOV and body
	# mask stay where the user saw them and travel only during verified physics ticks.
	_follow.preset(_pending_mode, _camera_simulation)
	camera_mode = _pending_mode
	third_person = camera_mode != FollowCamera.First
	camera_mode_changed.emit(camera_mode)


func is_camera_transitioning() -> bool:
	return _follow.is_transitioning()


func set_third_person(enabled: bool) -> void:
	set_camera_mode(FollowCamera.Chase if enabled else FollowCamera.First)


func set_camera_simulation_enabled(enabled: bool) -> void:
	_camera_simulation = enabled


func camera_debug_state() -> Dictionary:
	return _follow.diagnostics()


func _bind(action: StringName, keys: Array[int]) -> void:
	if InputMap.has_action(action):
		return
	InputMap.add_action(action)
	for code in keys:
		var key := InputEventKey.new()
		key.physical_keycode = code as Key
		InputMap.action_add_event(action, key)


func spawn_at(point: Vector3, yaw: float = 0.0) -> void:
	global_position = point
	rotation = Vector3(0.0, yaw, 0.0)
	if visual:
		visual.rotation = Vector3.ZERO
		_district.call("set_actor_speed", visual, 0.0)
	velocity = Vector3.ZERO
	test_direction = Vector3.ZERO
	reset_physics_interpolation()
	if _camera_simulation:
		_follow.on_spawn()
		if _can_query_now():
			_follow.solve(0.0)


func engage() -> void:
	controls = true
	if not scripted_walk and DisplayServer.get_name() != "headless":
		Input.mouse_mode = Input.MOUSE_MODE_CAPTURED


func _unhandled_input(event: InputEvent) -> void:
	if not controls or scripted_walk:
		return
	if event is InputEventMouseMotion and Input.mouse_mode == Input.MOUSE_MODE_CAPTURED:
		rotate_y(-event.screen_relative.x * MOUSE)
		eyes.rotation.x = clampf(eyes.rotation.x - event.screen_relative.y * MOUSE, -1.4, 1.4)
	elif event is InputEventMouseButton and event.pressed and event.button_index == MOUSE_BUTTON_LEFT:
		Input.mouse_mode = Input.MOUSE_MODE_CAPTURED
	elif event is InputEventKey and event.pressed and not event.echo:
		match event.physical_keycode:
			KEY_ESCAPE: Input.mouse_mode = Input.MOUSE_MODE_VISIBLE
			KEY_E: interact_requested.emit()
			KEY_V: set_camera_mode((_pending_mode + 1) % 3)
			KEY_1, KEY_KP_1: set_camera_mode(FollowCamera.Chase)
			KEY_2, KEY_KP_2: set_camera_mode(FollowCamera.Near)
			KEY_3, KEY_KP_3: set_camera_mode(FollowCamera.First)


func _physics_process(delta: float) -> void:
	var direction := test_direction
	if controls and not scripted_walk and DisplayServer.get_name() != "headless" and Input.mouse_mode == Input.MOUSE_MODE_CAPTURED:
		var stick := Input.get_vector(&"fb_left", &"fb_right", &"fb_forward", &"fb_back")
		direction = global_basis * Vector3(stick.x, 0.0, stick.y)
	if not controls:
		direction = Vector3.ZERO
	direction = direction.limit_length(1.0)
	sprinting = controls and Input.is_action_pressed(&"fb_run") and direction.length_squared() > 0.01
	var speed := RUN if sprinting else (JOG if Input.is_action_pressed(&"fb_jog") else WALK)
	var flat := Vector2(velocity.x, velocity.z).move_toward(Vector2(direction.x, direction.z) * speed, 18.0 * delta)
	velocity.x = flat.x
	velocity.z = flat.y
	if not is_on_floor():
		velocity.y -= 18.0 * delta
	else:
		velocity.y = 0.0
	move_and_slide()
	if visual:
		var actual := Vector2(get_real_velocity().x, get_real_velocity().z)
		_district.call("set_actor_speed", visual, actual.length())
		if actual.length_squared() > 0.035:
			visual.rotation.y = lerp_angle(visual.rotation.y, atan2(-actual.x, -actual.y) - global_rotation.y,
					minf(delta * 13.0, 1.0))
	if _pending_mode != camera_mode:
		_apply_pending_mode()
	if _camera_simulation:
		_follow.solve(delta)
