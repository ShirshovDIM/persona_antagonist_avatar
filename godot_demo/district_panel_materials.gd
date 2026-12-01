extends RefCounted
## The old district assets are deliberately not a rendering fallback.
## Recipes adapt the authored project's panel_v4_materials.gd.

const SHADER = preload("res://district_panel_metric.gdshader")
const PREFIX := "FB Panel "
const RECIPES := {
	"concrete": ["concrete", 4.0, Vector3(1, 1, 1), 1.0, -1.0, 0.75],
	"repair": ["concrete", 4.0, Vector3(0.83, 0.82, 0.79), 1.04, -1.0, 0.58],
	"plinth": ["concrete", 4.0, Vector3(0.55, 0.54, 0.51), 1.08, -1.0, 0.65],
	"frame": ["metal", 2.0, Vector3(1.51, 1.58, 1.60), 0.94, -1.0, 0.5],
	"metal": ["metal", 2.0, Vector3(0.82, 0.88, 0.88), 1.0, -1.0, 0.65],
	"steel": ["metal", 2.0, Vector3(1.34, 1.38, 1.35), 0.81, 0.58, 0.55],
	"wood": ["metal", 2.0, Vector3(1.02, 1.15, 1.12), 1.12, 0.0, 0.35],
	"rust": ["metal", 2.0, Vector3(1.52, 0.65, 0.28), 1.18, 0.0, 0.68],
	"roof": ["concrete", 4.0, Vector3(0.26, 0.27, 0.26), 1.13, 0.0, 0.57],
	"curtain": ["concrete", 4.0, Vector3(0.54, 0.48, 0.37), 1.17, 0.0, 0.09],
	"interior": ["concrete", 4.0, Vector3(0.23, 0.22, 0.19), 1.15, 0.0, 0.09],
	"asphalt": ["concrete", 4.4, Vector3(0.36, 0.39, 0.41), 1.19, 0.0, 0.48],
	"pavers": ["concrete", 3.8, Vector3(0.73, 0.73, 0.70), 1.13, 0.0, 0.48],
	"service": ["concrete", 4.2, Vector3(0.56, 0.53, 0.47), 1.18, 0.0, 0.5],
	"court": ["concrete", 3.1, Vector3(0.71, 0.73, 0.66), 1.08, 0.0, 0.43],
	"ground": ["concrete", 7.0, Vector3(0.34, 0.32, 0.27), 1.15, 0.0, 0.78],
}

var _maps := {}
var _variants := {}


func ready_maps() -> bool:
	return _texture_set("concrete").size() == 3 and _texture_set("metal").size() == 3


func apply_to(node: Node, tint: Vector3) -> void:
	if node is MeshInstance3D and node.mesh != null:
		for i in node.mesh.get_surface_count():
			var source: Material = node.mesh.surface_get_material(i)
			if source and source.resource_name.begins_with(PREFIX):
				var role := source.resource_name.trim_prefix(PREFIX)
				if RECIPES.has(role):
					node.set_surface_override_material(i, finish(role, tint))
				elif role == "glass":
					node.set_surface_override_material(i, _glass())
	for child in node.get_children():
		apply_to(child, tint)


func finish(role: String, tint: Vector3 = Vector3.ONE) -> Material:
	var key := "%s/%s" % [role, tint]
	if _variants.has(key):
		return _variants[key]
	var recipe: Array = RECIPES[role]
	var maps := _texture_set(recipe[0])
	var color: Vector3 = tint * recipe[2]
	var material: Material
	if maps.size() == 3:
		var metric := ShaderMaterial.new()
		metric.shader = SHADER
		metric.set_shader_parameter("albedo_map", maps[0])
		metric.set_shader_parameter("normal_map", maps[1])
		metric.set_shader_parameter("orm_map", maps[2])
		metric.set_shader_parameter("tile_m", recipe[1])
		metric.set_shader_parameter("albedo_tint", color)
		metric.set_shader_parameter("roughness_gain", recipe[3])
		metric.set_shader_parameter("metallic_override", recipe[4])
		metric.set_shader_parameter("normal_gain", recipe[5])
		material = metric
	else:
		var plain := StandardMaterial3D.new()
		plain.albedo_color = Color(color.x, color.y, color.z) * Color("9d9e95")
		plain.roughness = 0.95
		material = plain
	_variants[key] = material
	return material


func _glass() -> Material:
	if not _variants.has("real_glazing"):
		# Compatibility lacks the exported Blender transmission response.
		# Preserve the authored panes and reveal the actual room behind them.
		var pane := StandardMaterial3D.new()
		pane.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		pane.cull_mode = BaseMaterial3D.CULL_DISABLED
		pane.albedo_color = Color(0.39, 0.53, 0.57, 0.38)
		pane.roughness = 0.27
		pane.metallic_specular = 0.25
		_variants["real_glazing"] = pane
	return _variants["real_glazing"]


func _texture_set(family: String) -> Array:
	if not _maps.has(family):
		var maps := []
		for kind: String in ["albedo", "normal", "orm"]:
			var path := "res://art_local/panel_%s_%s.png" % [family, kind]
			var imported := load(path) as Texture2D if ResourceLoader.exists(path) else null
			if imported == null:
				_maps[family] = []
				return []
			if DisplayServer.get_name() != "headless":
				var sample := imported.get_image()
				if sample and not sample.has_mipmaps() and (not sample.is_compressed() or sample.decompress() == OK):
					if sample.generate_mipmaps(kind == "normal") == OK:
						imported = ImageTexture.create_from_image(sample)
			maps.append(imported)
		_maps[family] = maps
	return _maps[family]
