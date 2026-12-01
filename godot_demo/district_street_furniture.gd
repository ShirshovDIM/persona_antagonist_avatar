extends RefCounted
## Adapt the slender forecourt lamp and native Kedra low plant from
## blender_panel_site_v1.py and blender_panel_modules_v1.py (used by Panel v4).


static func build(layout, host: Node3D, collision: StaticBody3D, look, logic_only: bool = false) -> void:
	var poles := Node3D.new()
	poles.name = "ResidentialStreetFurniture"
	host.add_child(poles)
	for fixture: Dictionary in layout.fixture_sites():
		var toward: Vector3 = fixture.toward
		if fixture.kind == "lamp":
			_lamp(poles, collision, fixture.at, atan2(-toward.z, toward.x), look, logic_only)
		else:
			var at: Vector3 = fixture.at
			_planter(poles, collision, at, atan2(toward.x, toward.z), 1.68,
				layout.seed_value + hash(at), look, logic_only)


static func _lamp(host: Node3D, collision: StaticBody3D, at: Vector3, yaw: float,
		look, logic_only: bool) -> void:
	_contact(collision, at + Vector3.UP * 1.60, Vector3(0.132, 3.2, 0.132), 0.0, "StreetLampPost")
	if logic_only:
		return
	var pole := Node3D.new()
	pole.name = "BentResidentialLamp"
	pole.position = at
	pole.rotation.y = yaw
	host.add_child(pole)
	var skeleton := [
		Vector3(0, 0, 0), Vector3(0, 3.18, 0),
		Vector3(0.02, 3.46, 0), Vector3(0.14, 3.64, 0),
		Vector3(0.42, 3.70, 0), Vector3(0.66, 3.58, 0),
	]
	var iron: Material = look.finish("metal")
	for i in range(skeleton.size() - 1):
		_tube(pole, skeleton[i], skeleton[i+1], 0.033, 0.033, iron)
	_tube(pole, Vector3.ZERO, Vector3.UP * 0.28, 0.080, 0.09, iron)
	var x := 0.66
	_tube(pole, Vector3(x, 3.49, 0), Vector3(x, 3.59, 0), 0.07, 0.20, iron)
	var warm := StandardMaterial3D.new()
	warm.albedo_color = Color("efd8ad")
	warm.emission_enabled = true
	warm.emission = Color("efbe83")
	warm.emission_energy_multiplier = 0.42
	_tube(pole, Vector3(x, 3.473, 0), Vector3(x, 3.49, 0), 0.16, 0.16, warm)
	var lamp := OmniLight3D.new()
	lamp.position = Vector3(x, 3.39, 0)
	lamp.light_energy = 0.58
	lamp.omni_range = 4.1
	lamp.light_color = Color("f1cfa0")
	pole.add_child(lamp)


static func _planter(host: Node3D, collision: StaticBody3D, at: Vector3, yaw: float,
		width: float, seed: int, look, logic_only: bool) -> void:
	_contact(collision, at + Vector3.UP * 0.18, Vector3(width, 0.36, 0.85), yaw, "LowPlanterContact")
	if logic_only:
		return
	var pot := Node3D.new()
	pot.name = "LowPanelCourtPlanter"
	pot.position = at
	pot.rotation.y = yaw
	host.add_child(pot)
	var edge: Material = look.finish("repair", Vector3(0.88, 0.86, 0.78))
	_block(pot, Vector3(0, 0.084, 0), Vector3(width, 0.21, 0.79), edge)
	_block(pot, Vector3(0, 0.202, 0), Vector3(width - 0.13, 0.15, 0.68),
		look.finish("ground", Vector3(0.58, 0.47, 0.39)))
	for side: float in [-1.0, 1.0]:
		_block(pot, Vector3(0, 0.29, side * 0.38), Vector3(width, 0.19, 0.10), edge)
		_block(pot, Vector3(side * (width / 2.0 - 0.048), 0.29, 0), Vector3(0.102, 0.19, 0.74), edge)
	var rng := RandomNumberGenerator.new()
	rng.seed = seed
	for i in floori(width / 0.39):
		var origin := Vector3(0.28 + 0.39 * i - width / 2.0, 0.279, rng.randf_range(-0.08, 0.08))
		_kedra_leaves(pot, origin, rng.randf_range(0.54, 0.75), rng)


static func _kedra_leaves(host: Node3D, origin: Vector3, size: float, rng: RandomNumberGenerator) -> void:
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color("745852").lerp(Color("8b6761"), rng.randf())
	mat.roughness = 0.94
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	var tool := SurfaceTool.new()
	tool.begin(Mesh.PRIMITIVE_TRIANGLES)
	tool.set_material(mat)
	for i in 8:
		var angle := i * TAU / 8.0 + rng.randf_range(-0.3, 0.3)
		var extent := rng.randf_range(0.48, 0.90) * size
		var ray := Vector3(cos(angle), 0, sin(angle))
		var lateral := Vector3(-ray.z, 0, ray.x) * 0.065 * size
		var mid := origin + ray * extent * 0.35 + Vector3.UP * extent * 0.40
		var tip := origin + ray * extent * 0.70 + Vector3.UP * extent * 0.64
		var rib := origin + ray * extent * 0.30 + Vector3.UP * extent * 0.46
		for p: Vector3 in [origin, mid + lateral, rib, mid + lateral, tip, rib,
				tip, mid - lateral, rib, mid - lateral, origin, rib]:
			tool.add_vertex(p)
	tool.generate_normals()
	var leaf := MeshInstance3D.new()
	leaf.name = "BurgundyKedraLeaf"
	leaf.mesh = tool.commit()
	host.add_child(leaf)


static func _tube(host: Node3D, a: Vector3, b: Vector3, top: float, bottom: float,
		mat: Material) -> void:
	var mesh := CylinderMesh.new()
	mesh.height = a.distance_to(b)
	mesh.top_radius = top
	mesh.bottom_radius = bottom
	mesh.radial_segments = 12
	var visual := MeshInstance3D.new()
	visual.mesh = mesh
	visual.material_override = mat
	visual.position = (a + b) * 0.5
	visual.basis = Basis(Quaternion(Vector3.UP, (b - a).normalized()))
	host.add_child(visual)


static func _block(host: Node3D, pos: Vector3, size: Vector3, mat: Material) -> void:
	var mesh := BoxMesh.new()
	mesh.size = size
	var visual := MeshInstance3D.new()
	visual.mesh = mesh
	visual.material_override = mat
	visual.position = pos
	host.add_child(visual)


static func _contact(host: StaticBody3D, at: Vector3, size: Vector3, yaw: float, label: String) -> void:
	var shape := BoxShape3D.new()
	shape.size = size
	var joint := CollisionShape3D.new()
	joint.name = label
	joint.shape = shape
	joint.position = at
	joint.rotation.y = yaw
	host.add_child(joint, true)
