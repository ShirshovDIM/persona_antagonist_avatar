extends SceneTree
## Evidence only: the five production outfit selections on a common metric floor.
## This viewer neither adds actors to a match nor alters their imported scale.
class CastOnly:
	extends "res://district.gd"
	func _ready() -> void:
		pass

const CASES := [
	["antagonist", 0, "АНТАГОНИСТ B", "стойка", 0.0],
	["player", 0, "ИГРОК", "трусца", 2.95],
	["citizen", 0, "ЖИТЕЛЬ · 01", "шаг", 1.72],
	["citizen", 1, "ЖИТЕЛЬ · 02", "бег", 4.85],
	["citizen", 2, "ЖИТЕЛЬ · 03", "шаг", 1.72],
]

func _initialize() -> void:
	call_deferred("_take")

func _take() -> void:
	var dest := ""
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--plate="): dest = arg.trim_prefix("--plate=")
	if dest.is_empty() or DisplayServer.get_name() == "headless":
		push_error("Use a rendered Godot window and -- --plate=NEW_FILE.png")
		quit(2)
		return
	var world := Node3D.new()
	root.add_child(world)
	var cast := CastOnly.new()
	world.add_child(cast)
	cast.set_process(false)
	var sky := Environment.new()
	sky.background_mode = Environment.BG_COLOR
	sky.background_color = Color("#243033")
	sky.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	sky.ambient_light_color = Color("#e0e7e5")
	sky.ambient_light_energy = 0.39
	sky.tonemap_mode = Environment.TONE_MAPPER_FILMIC
	var surroundings := WorldEnvironment.new()
	surroundings.environment = sky
	world.add_child(surroundings)
	var light := DirectionalLight3D.new()
	light.rotation_degrees = Vector3(-44, -29, 0)
	light.light_color = Color("#ffe7d0")
	light.light_energy = 0.48
	light.shadow_enabled = true
	world.add_child(light)
	var rim := DirectionalLight3D.new()
	rim.rotation_degrees = Vector3(-18, 148, 0)
	rim.light_color = Color("#c0d9e9")
	rim.light_energy = 0.23
	world.add_child(rim)
	var floor_plane := MeshInstance3D.new()
	var plane := PlaneMesh.new()
	plane.size = Vector2(14.0,6.0)
	floor_plane.mesh = plane
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color("#414d4c")
	mat.roughness = 1.0
	floor_plane.material_override = mat
	world.add_child(floor_plane)
	var camera := Camera3D.new()
	world.add_child(camera)
	camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	camera.size = 3.68
	camera.global_position = Vector3(0,1.36,7)
	camera.look_at(Vector3(0,1.06,0))
	camera.current = true
	var hud := CanvasLayer.new()
	world.add_child(hud)
	var res := Vector2(root.get_visible_rect().size)
	var gold := Color("#ffcf9e")
	var ink := Color("#f0ede4")
	var soft := Color("#cad6d3")
	_label(hud, "FALSE BOTTOM     /     СОСТАВ КВАРТАЛА", Vector2(34,22), 420, 16, gold, false)
	_label(hud, "Персонажи на GAME21", Vector2(34,47), 640, 34, ink, false)
	_label(hud, "FIT V6    /    GODOT", Vector2(res.x-255,28), 220, 16, soft, true)
	var visible := 0
	for i in CASES.size():
		var row: Array = CASES[i]
		var body := cast.make_actor(str(row[0]), int(row[1])) as Node3D
		world.add_child(body)
		if not body.get_meta("local_asset",false):
			push_error("Cannot render the bank outfit: "+str(row[0]))
			quit(2)
			return
		visible += 1
		var x := (i - 2.0) * 1.22
		body.position = Vector3(x,0,0)
		body.rotation.y = PI + [-0.13,0.31,-0.17,-0.31,0.14][i]
		cast.set_actor_speed(body,float(row[4]))
		var at := camera.unproject_position(Vector3(x,0,0)) + Vector2(-110,30)
		_label(hud,str(row[2]),at,220,18,ink,true)
		_label(hud,str(row[3]),at+Vector2(0,27),220,15,soft,true)
	# Drive the same visual factory for exactly 32 ticks; no test-only bone setters.
	for n in 32:
		cast._process(1.0/60.0)
	await process_frame
	await RenderingServer.frame_post_draw
	var shot := root.get_texture().get_image()
	var err := shot.save_png(dest)
	print("FIT_CAST_PLATE looks=",visible," size=",shot.get_size()," save=",error_string(err))
	world.queue_free()
	await process_frame
	quit(int(err != OK))

func _label(layer: CanvasLayer, words: String, pos: Vector2, width: float, font_size: int, color: Color, center: bool) -> void:
	var text := Label.new()
	text.text = words
	text.position = pos
	text.size.x = width
	if center: text.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	text.add_theme_font_size_override("font_size",font_size)
	text.add_theme_color_override("font_color",color)
	text.add_theme_constant_override("outline_size",3)
	text.add_theme_color_override("font_outline_color",Color("#263131"))
	layer.add_child(text)
