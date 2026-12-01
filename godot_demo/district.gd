extends Node3D
## A walkable residential district in the actual Panel Sections v4 bank.

const ART := "res://art_local/"
const BMotion = preload("res://antagonist_motion.gd")
const DistrictPlan = preload("res://district_layout.gd")
const Geometry = preload("res://district_geometry.gd")
const Buildings = preload("res://district_buildings.gd")
const Materials = preload("res://district_panel_materials.gd")
const StreetFixtures = preload("res://district_street_furniture.gd")

var layout := DistrictPlan.new()
var logic_only := false
var _configured := false
var _models: Node3D
var _collision: StaticBody3D
var _look := Materials.new()
var _city := Buildings.new()
var _resources: Dictionary = {}
var _actors: Dictionary = {}
var _warned_cast := {}


func configure(seed_value: int) -> void:
	layout.configure(seed_value)
	_configured = true


func _ready() -> void:
	if not _configured:
		configure(17)
	_models = Node3D.new()
	_models.name = "PanelSectionsCity"
	add_child(_models)
	_collision = StaticBody3D.new()
	_collision.name = "WalkableDistrictCollision"
	_collision.collision_layer = 1
	_collision.collision_mask = 0
	add_child(_collision)
	if not logic_only:
		_make_light()
	_make_ground()
	var show_city := not logic_only and has_city_art()
	_city.build(layout, _models, _collision, _look, _asset, not show_city)
	StreetFixtures.build(layout, _models, _collision, _look, not show_city)
	if show_city:
		_addresses()


func has_local_art() -> bool:
	if logic_only:
		for file: String in BMotion.CLIP_FILES:
			if not ResourceLoader.exists(ART + file, "Animation"):
				return false
		for preset: String in ["look_b", "runner", "local_crew", "local_henley", "local_field"]:
			if not ResourceLoader.exists(ART + MODULAR_CAST_PATH + preset + ".glb"):
				return false
		return true
	for file: String in BMotion.CLIP_FILES:
		if not (_asset(file) is Animation):
			return false
	for preset: String in ["look_b", "runner", "local_crew", "local_henley", "local_field"]:
		if not (_asset(MODULAR_CAST_PATH + preset + ".glb") is PackedScene):
			return false
	return true


func has_city_art() -> bool:
	if logic_only:
		for part: String in Buildings.PARTS:
			if not ResourceLoader.exists(ART + "panel_" + part + ".glb"):
				return false
		for family: String in ["concrete", "metal"]:
			for map: String in ["albedo", "normal", "orm"]:
				if not ResourceLoader.exists(ART + "panel_%s_%s.png" % [family, map], "Texture2D"):
					return false
		return true
	return _city.ready_parts(_asset) and _look.ready_maps()


func _asset(file: String) -> Resource:
	if not _resources.has(file):
		var path := ART + file
		_resources[file] = ResourceLoader.load(path) if ResourceLoader.exists(path) else null
	return _resources[file]


func _make_light() -> void:
	var world := WorldEnvironment.new()
	var env := Environment.new()
	var sky := Sky.new()
	var atmosphere := ProceduralSkyMaterial.new()
	atmosphere.sky_top_color = Color("66809b")
	atmosphere.sky_horizon_color = Color("c1c9c8")
	atmosphere.sky_curve = 0.17
	atmosphere.ground_horizon_color = Color("c1c9c8")
	atmosphere.ground_bottom_color = Color("838986")
	sky.sky_material = atmosphere
	env.background_mode = Environment.BG_SKY
	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color("c7d3db")
	env.ambient_light_energy = 0.57
	env.ambient_light_sky_contribution = 0.0
	env.fog_enabled = true
	env.fog_light_color = Color("a7b1b4")
	env.fog_density = 0.0043
	env.fog_sky_affect = 0.0
	env.tonemap_mode = Environment.TONE_MAPPER_FILMIC
	world.environment = env
	add_child(world)
	var sun := DirectionalLight3D.new()
	sun.name = "LateAfternoon"
	sun.rotation_degrees = Vector3(-36, -31.0, 0.0)
	sun.light_color = Color("ffe2bd")
	sun.light_energy = 0.48
	sun.shadow_enabled = true
	sun.directional_shadow_max_distance = 55.0
	add_child(sun)


func _make_ground() -> void:
	if logic_only:
		Geometry.floor_mesh(layout, _models, _collision, {}, false)
		return
	var bed := MeshInstance3D.new()
	var sheet := PlaneMesh.new()
	var bounds := layout.street_bounds()
	sheet.size = bounds.size + Vector2.ONE * 76.0
	bed.mesh = sheet
	bed.position = Vector3(bounds.get_center().x, -0.12, bounds.get_center().y)
	bed.material_override = _look.finish("ground")
	_models.add_child(bed)
	Geometry.floor_mesh(layout, _models, _collision, {
		"spine": _look.finish("asphalt"), "walk": _look.finish("pavers"),
		"service": _look.finish("service"), "court": _look.finish("court"),
	})
	var paint := StandardMaterial3D.new()
	paint.albedo_color = Color("b1afa1")
	paint.roughness = 0.88
	var forward := layout.anchor_facing("market")
	var center := layout.anchor("market") + forward * 3.45
	var tangent := Vector3(-forward.z, 0, forward.x)
	for offset: float in [-1.28, -0.64, 0.0, 0.64, 1.28]:
		var start := center + tangent * offset - forward * 0.67
		var finish := start + forward * 1.34
		if layout.contains(start) and layout.contains(finish):
			Geometry.strip(layout, _models, layout.plan(Vector3(start.x, layout.floor_y(start.x, start.z), start.z)),
				layout.plan(Vector3(finish.x, layout.floor_y(finish.x, finish.z), finish.z)), 0.29, paint)


func _addresses() -> void:
	for row: Array in [["market", "ЛАВКИ"], ["dispatch", "ДИСПЕТЧЕРСКАЯ"], ["entry", "ПОДЪЕЗД 07"]]:
		var target: Vector3 = layout.anchor("exit" if row[0] == "dispatch" else row[0])
		var closest := {}
		var best := INF
		for face in layout.boundary_samples():
			if face.place == row[0] and face.point.distance_to(target) < best:
				best = face.point.distance_to(target)
				closest = face
		if not closest.is_empty():
			var inward := -Vector3(closest.normal)
			_sign(row[1], Vector3(closest.point) + inward * 0.14 + Vector3.UP * 2.88,
				atan2(inward.x, inward.z), "d1d5c4")


func _sign(label: String, at: Vector3, yaw: float, color: String) -> void:
	var board := Label3D.new()
	board.position = at
	board.rotation.y = yaw
	board.text = label
	board.font_size = 34
	board.pixel_size = 0.005
	board.outline_size = 9
	board.modulate = Color(color)
	board.outline_modulate = Color("222a2a")
	_models.add_child(board)


const MODULAR_CAST_PATH := "fit_v6/"
const MODULAR_CAST_SOURCE := "Antagonist_Modular_GAME21_Fit_v6.glb"
const MODULAR_LOCALS := ["local_crew", "local_henley", "local_field"]
const ALTERNATE_HAIR := [
	"layer02_hair_short_helmet", "scout_cap_layer02_hair_scalp", "scout_cap_layer02_hair_short",
]


func make_actor(role: String, variant: int = 0) -> Node3D:
	var actor := Node3D.new()
	actor.name = "AntagonistVisual" if role == "antagonist" else ("PlayerVisual" if role == "player" else "CitizenVisual")
	if logic_only:
		actor.set_meta("visual_source", "logic_only")
		actor.set_meta("motion_source", "logic_only")
		actor.set_meta("local_asset", false)
		return actor
	var preset := "look_b" if role == "antagonist" else ("runner" if role == "player" else String(MODULAR_LOCALS[posmod(variant, MODULAR_LOCALS.size())]))
	var file := MODULAR_CAST_PATH + preset + ".glb"
	actor.set_meta("cast_source", MODULAR_CAST_SOURCE)
	actor.set_meta("cast_preset", preset)
	actor.set_meta("cast_resource", ART + file)
	actor.set_meta("local_asset", false)
	actor.set_meta("visual_source", "unavailable")
	actor.set_meta("motion_source", "blockout")
	actor.set_meta("active_gait", "blockout")
	var asset := _asset(file) as PackedScene
	var state := {"visual": weakref(actor)}
	if asset:
		var model := asset.instantiate() as Node3D
		# The entire Fit v6 cast is already bound in metres, +Z forward. The
		# capsule faces -Z. No role/variant scale, boot offset or retargeting.
		model.rotation.y = PI
		actor.add_child(model)
		for animator in model.find_children("*", "AnimationPlayer", true, false):
			animator.stop()
			animator.active = false
		for tree in model.find_children("*", "AnimationTree", true, false):
			tree.active = false
		# Alternative under-hat hairstyles are included in the bare-head module.
		if preset in ["runner", "local_henley"]:
			for mesh in model.find_children("*", "MeshInstance3D", true, false):
				if String(mesh.name) in ALTERNATE_HAIR:
					mesh.hide()
		var rigs := model.find_children("*", "Skeleton3D", true, false)
		var rig := rigs[0] as Skeleton3D if rigs.size() == 1 else null
		var motion := BMotion.new()
		var start_phase := fposmod(float(variant) * 0.381966, 1.0) if role == "citizen" else 0.0
		var native_rig := motion.setup(rig, _asset, start_phase)
		if native_rig and motion.bind_correctives(model, role == "antagonist"):
			state["motion"] = motion
			state["model"] = model
			actor.set_meta("motion_source", "project_tres")
			actor.set_meta("local_asset", true)
			actor.set_meta("visual_source", "modular_library")
			actor.set_meta("active_gait", "idle")
			actor.ready.connect(Callable(state["motion"], "apply_after_entering_tree"), CONNECT_ONE_SHOT)
		else:
			if not _warned_cast.has(preset):
				_warned_cast[preset] = true
				var detail := motion.corrective_problem() if native_rig else "expected one 21-joint GAME21 and all three project .tres"
				push_warning("Fit v6 cast rejected %s (%s). Check modular_cast.json and reimport the staged assembly." % [file, detail])
			model.free()
	# Without the selected library preset keep only the gameplay capsule. An
	# unavailable humanoid may not be silently swapped for unrelated artwork.
	_actors[actor.get_instance_id()] = state
	return actor


func set_actor_moving(visual: Node3D, active: bool) -> void:
	set_actor_speed(visual, 1.2 if active else 0.0)


func set_actor_speed(visual: Node3D, speed: float) -> void:
	if not is_instance_valid(visual):
		return
	var state: Dictionary = _actors.get(visual.get_instance_id(), {})
	if state.has("motion"):
		state["motion"].set_speed(speed)
		visual.set_meta("active_gait", state["motion"].active_clip_name())


func _process(delta: float) -> void:
	for id in _actors.keys():
		var state: Dictionary = _actors[id]
		if not (state["visual"] as WeakRef).get_ref():
			_actors.erase(id)
			continue
		if state.has("motion"):
			state["motion"].advance(delta)
