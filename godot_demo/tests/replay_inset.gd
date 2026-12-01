extends CanvasLayer
## Optional read-only picture-in-picture for a recorded round, never attached in play or trials.
const STATE := {"patrol":"обходит квартал", "tail":"наблюдает", "pursuit":"догоняет носителя метки",
	"lost":"потерял из виду", "search":"проверяет последний адрес", "file":"несёт увиденный адрес в журнал"}
var game: Node
var screen := SubViewport.new()
var lens := Camera3D.new()
var label := Label.new()
var previous := ""

func attach(host: Node) -> void:
	game = host
	host.add_child(self)
	layer = 12
	process_physics_priority = 32
	screen.size = Vector2i(336, 189)
	screen.world_3d = host.get_world_3d()
	screen.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	add_child(screen)
	screen.add_child(lens)
	lens.fov = 64
	lens.near = 0.09
	lens.current = true
	var mat := ColorRect.new()
	mat.mouse_filter = Control.MOUSE_FILTER_IGNORE
	mat.color = Color("#18211e")
	add_child(mat)
	mat.anchor_left = 1.0
	mat.anchor_right = 1.0
	mat.offset_left = -368
	mat.offset_right = -22
	mat.offset_top = 22
	mat.offset_bottom = 258
	var window := TextureRect.new()
	mat.add_child(window)
	window.mouse_filter = Control.MOUSE_FILTER_IGNORE
	window.position = Vector2(5, 5)
	window.size = Vector2(336,189)
	window.texture = screen.get_texture()
	window.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	mat.add_child(label)
	label.position = Vector2(9,196)
	label.add_theme_font_size_override("font_size",14)
	label.add_theme_color_override("font_color", Color("#e2c89e"))
	_pose()

func _physics_process(_dt: float) -> void:
	if is_instance_valid(game): _pose()

func _pose() -> void:
	var actor: CharacterBody3D = game.actors.antagonist
	var feet := actor.global_position
	var front := -actor.global_basis.z.normalized()
	var eye := feet + Vector3.UP * 1.3
	var desired := eye - front * 2.85 + actor.global_basis.x.normalized() * 0.52 + Vector3.UP * 1.10
	var block := PhysicsRayQueryParameters3D.create(eye, desired, 1)
	var hit: Dictionary = game.get_world_3d().direct_space_state.intersect_ray(block)
	if not hit.is_empty(): desired = hit.position + (eye - hit.position).normalized() * 0.18
	if eye.distance_to(desired) < 0.20: desired = eye + Vector3.UP * 0.28
	lens.global_position = desired
	lens.look_at(eye + front * 1.45)
	var state: String = game.pursuit.state
	var caption := str(STATE.get(state, "в квартале"))
	if game.mission.finished:
		caption = {"player_caught":"догнал игрока", "trail_filed":"первым сдал адрес", "trail_delivered":"не успел к подаче", "player_escaped":"игрок ушёл с меткой"}.get(game.mission.end_reason, "дело закрыто")
	if caption != previous:
		previous = caption
		label.text = "КАМЕРА ЗАПИСИ  /  АНТАГОНИСТ\n" + caption
