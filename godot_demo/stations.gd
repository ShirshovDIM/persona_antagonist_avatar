extends RefCounted
## The interaction points are approach positions, not the insides of props.
## In each local frame the usable face points along +Z toward the path.

static func build(host: Node3D, layout, key: String, approach: Vector3, title: String) -> Dictionary:
	var station := StaticBody3D.new()
	station.name = key
	station.collision_layer = 1
	station.collision_mask = 0
	host.add_child(station)
	station.position = layout.station_fixture(key)
	var inward: Vector3 = approach - station.position
	station.rotation.y = atan2(inward.x, inward.z)
	var steel := Color("#424f4d")
	var dark := Color("#283436")
	var brass := Color("#aa7846")
	var height := 1.36
	var width := 0.72
	match key:
		"cabinet":
			width = 0.94
			height = 1.49
			_box(station, Vector3(width, height, 0.48), Vector3.UP * height * 0.5, steel)
			for row in 3:
				_box(station, Vector3(0.78, 0.31, 0.06), Vector3(0, 0.35 + row * 0.39, 0.25), dark)
				_box(station, Vector3(0.28, 0.045, 0.10), Vector3(0, 0.39 + row * 0.39, 0.31), brass)
		"panel":
			height = 1.42
			_box(station, Vector3(0.35, 0.98, 0.30), Vector3.UP * 0.49, steel)
			_box(station, Vector3(width, 0.56, 0.49), Vector3(0, 1.14, 0), dark)
			_box(station, Vector3(0.38, 0.19, 0.04), Vector3(-0.075, 1.23, 0.25), Color("#8aab98"))
			_box(station, Vector3(0.082, 0.082, 0.06), Vector3(0.24, 1.15, 0.26), brass)
		"bypass":
			height = 1.48
			width = 0.55
			_box(station, Vector3(0.20, height, 0.19), Vector3.UP * height * 0.5, steel)
			_box(station, Vector3(width, 0.41, 0.31), Vector3(0, 1.16, 0.02), brass)
			_box(station, Vector3(0.32, 0.065, 0.07), Vector3(0, 1.16, 0.19), dark)
		"exit":
			height = 1.64
			width = 0.94
			_box(station, Vector3(width, height, 0.48), Vector3.UP * height * 0.5, dark)
			for row in 5:
				_box(station, Vector3(0.59, 0.03, 0.035), Vector3(0.06, 0.42 + row * 0.09, 0.25), steel)
			_box(station, Vector3(0.49, 0.24, 0.04), Vector3(0.03, 1.30, 0.25), Color("#708e89"))
			_box(station, Vector3(0.035, 1.32, 0.035), Vector3(-0.36, 2.3, -0.17), steel)
	var shape := BoxShape3D.new()
	var footprint: Vector2 = layout.station_size(key)
	shape.size = Vector3(footprint.x, height, footprint.y)
	var hit := CollisionShape3D.new()
	hit.shape = shape
	hit.position = Vector3.UP * (height * 0.5)
	station.add_child(hit)
	var pip := _box(station, Vector3(0.17, 0.054, 0.075), Vector3(-width * 0.25, height - 0.07, 0.26), brass)
	pip.material_override.emission_enabled = true
	pip.material_override.emission = Color("#f49b55")
	var label := Label3D.new()
	label.text = title
	# A physical enamel plate on the equipment; not a floating target across the city.
	var plate_y := height - 0.22 if key != "panel" else 0.99
	_box(station, Vector3(0.53, 0.135, 0.026), Vector3(0.0, plate_y, 0.279), dark)
	label.font_size = 32
	label.outline_size = 1
	label.pixel_size = 0.00165
	label.position = Vector3(0.0, plate_y, 0.296)
	station.add_child(label)
	return {"label": label, "pip": pip, "use": station.to_global(Vector3(0, 1.0, 0.37))}


static func _box(parent: Node3D, size: Vector3, offset: Vector3, color: Color) -> MeshInstance3D:
	var geometry := BoxMesh.new()
	geometry.size = size
	var mat := StandardMaterial3D.new()
	mat.albedo_color = color
	mat.roughness = 0.82
	var mesh := MeshInstance3D.new()
	mesh.mesh = geometry
	mesh.material_override = mat
	parent.add_child(mesh)
	mesh.position = offset
	return mesh
