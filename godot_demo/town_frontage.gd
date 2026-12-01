extends RefCounted
## Ordinary addresses above already built fronts. Only the camera treats the
## face of the physical board as solid; labels and gameplay contacts stay as-is.

const CameraShell = preload("res://district_camera_shell.gd")
const BOARDS := {"market": [
	["ХЛЕБ\n08:00–18:00", "653c30"], ["ОВОЩИ\n09:00–17:00", "3e5a42"],
	["КЛЮЧИ\n10:00–16:00", "42616d"]],
	"workshop": [["РЕМОНТ СВЕТА\nПРИЁМНАЯ", "61473b"]],
	"yard": [["14 · ПОДЪЕЗД 1", "34465b"], ["14 · ПОДЪЕЗД 2", "34465b"]],
	"dispatch": [["ДИСПЕТЧЕРСКАЯ", "334e49"]]}


static func select(layout, sections: Array[Dictionary]) -> Dictionary:
	var spots := {}
	for place: String in BOARDS:
		var count := 0
		var chosen: Array[Vector3] = []
		var faces: Array[Dictionary] = []
		for sample in sections:
			var width: float = sample.start.distance_to(sample.end)
			if sample.place == place and width > 2.25:
				faces.append(sample)
		var center: Vector3 = layout.anchor(place)
		faces.sort_custom(func(a: Dictionary, b: Dictionary) -> bool:
			return _merit(a, center, layout.seed_value) < _merit(b, center, layout.seed_value))
		for sample in faces:
			var near := false
			for prior in chosen:
				if prior.distance_to(sample.point) < 2.45:
					near = true
			if near:
				continue
			chosen.append(sample.point)
			spots[sample.point] = BOARDS[place][count]
			count += 1
			if count == BOARDS[place].size():
				break
	return spots


static func _merit(site: Dictionary, center: Vector3, seed: int) -> float:
	var p: Vector3 = site.point
	var rhythm := posmod(roundi(p.x * 2.0 + p.z * 3.4) + seed, 13)
	var existing_entry: bool = rhythm in [2, 5, 8] or site.place == "market" and rhythm % 2 == 0
	return p.distance_to(center) * 0.37 + (0.0 if existing_entry else 2.25)


static func fix_plate(host: Node3D, at: Vector3, yaw: float, text: String, paint: Color,
		camera_shell: CameraShell = null) -> void:
	var post := Node3D.new()
	post.name = "AddressPlate"
	post.position = at
	post.rotation.y = yaw
	host.add_child(post, true)
	var body := MeshInstance3D.new()
	var piece := BoxMesh.new()
	piece.size = Vector3(1.49, 0.42 if "\n" in text else 0.27, 0.04)
	if camera_shell:
		camera_shell.add_box(at, piece.size, Basis(Vector3.UP, yaw))
	var finish := StandardMaterial3D.new()
	finish.albedo_color = paint
	finish.roughness = 0.69
	body.mesh = piece
	body.material_override = finish
	post.add_child(body)
	var label := Label3D.new()
	label.text = text
	label.font_size = 36
	label.pixel_size = 0.0038
	label.outline_size = 0
	label.modulate = Color("f8ead6")
	label.position.z = 0.027
	post.add_child(label)
