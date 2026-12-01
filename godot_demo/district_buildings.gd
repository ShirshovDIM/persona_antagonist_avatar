extends RefCounted
## Panel Sections v4 sections assembled into residential bays, actual street
## corners, a recessed court and an overhead passage. Never substitutes an
## old building or a procedural house-shaped cube.

const PARTS := ["blind", "balcony", "canopy", "closure", "entry", "filters", "floor",
	"parapet", "pipe", "stair", "terminal_weather", "window_alt", "window"]
const Frontage = preload("res://town_frontage.gd")
const Contacts = preload("res://district_contacts.gd")
const CameraShell = preload("res://district_camera_shell.gd")
const PANEL_M := 3.2
const STORY_M := 3.1
const TINTS := [
	Vector3(0.89, 0.89, 0.81), # warm sand concrete near the courtyard
	Vector3(0.74, 0.84, 0.88), # cool stair/tenement block
	Vector3(1.00, 0.88, 0.77), # sunlit entrance block
	Vector3(0.83, 0.89, 0.78), # muted green adjoining homes
	Vector3(0.82, 0.81, 0.81), # older workshop retrofit
]

var _layout
var _look
var _parent: Node3D
var _solid: StaticBody3D
var _parts := {}
var _loader: Callable
var _logic_only := false
var _frontage := {}
var _camera_shell: CameraShell


func ready_parts(loader: Callable) -> bool:
	_loader = loader
	for file: String in PARTS:
		if not (_part(file) is PackedScene):
			return false
	return true


func build(layout, parent: Node3D, collision: StaticBody3D, look, loader: Callable, logic_only: bool = false) -> void:
	_layout = layout
	_parent = parent
	_solid = collision
	_look = look
	_loader = loader
	_logic_only = logic_only or not ready_parts(loader)
	var sections: Array[Dictionary] = layout.boundary_samples()
	if not _logic_only:
		_camera_shell = CameraShell.new()
		_frontage = Frontage.select(layout, sections)
	for segment: Dictionary in sections:
		_house_bay(segment)
	for site: Dictionary in layout.portal_sites():
		_portal(site)
	if not _logic_only:
		_second_row()
	for seat in layout.bench_sites():
		var facing: Vector3 = seat.toward
		_bench(seat.at, atan2(facing.x, facing.z))
	if not _logic_only:
		_camera_shell.finish_build(_parent)


func _part(file: String) -> PackedScene:
	if not _parts.has(file):
		_parts[file] = _loader.call("panel_" + file + ".glb") as PackedScene
	return _parts[file]


func _variant(section: Dictionary) -> Vector3i:
	var p: Vector3 = section.canonical
	var block := floori(p.x / 7.5) * 11 + floori(p.z / 9.5)
	var style := posmod(block + _layout.seed_value, TINTS.size())
	match section.place:
		"entry": return Vector3i(3 + posmod(block, 2), 1, block)
		"market": return Vector3i(2 + posmod(block, 2), 0, block)
		"workshop": return Vector3i(2, 4, block)
		"yard": return Vector3i(2 + posmod(block, 2), 3, block)
		"dispatch": return Vector3i(3, 2, block)
	return Vector3i(2 + posmod(block, 3), style, block)


func _house_bay(section: Dictionary) -> void:
	var left: Vector3 = section.start
	var right: Vector3 = section.end
	var point: Vector3 = section.point
	var out: Vector3 = section.normal
	var inwards := -out
	var size := (right - left).length()
	var width := size + 0.055
	var yaw := atan2(inwards.x, inwards.z)
	var style := _variant(section)
	var tint: Vector3 = TINTS[style.y]
	var canonical: Vector3 = section.canonical
	var rhythm := posmod(roundi(canonical.x * 2.0 + canonical.z * 3.4) + _layout.seed_value, 13)
	var depth := 5.0 + float(style.y) * 0.64
	depth = minf(depth, _layout.backlot_depth(section))
	var at := point
	at.y = minf(left.y, right.y) - 0.12
	# A visible cast native plinth is also the actual contact surface; upper
	# glass and shutters never masquerade as doorways.
	var base_h := 0.58 + absf(right.y - left.y)
	_part_at("closure", at + out * 0.017, yaw, Vector3(width / PANEL_M, base_h / STORY_M, 1.08),
		tint * 0.71, "ResidentialPlinth", true)
	# Authored cast closure is the back of the shallow real window/entry
	# recess, not a separate unrendered perimeter. Its outside is solid too.
	_part_at("closure", at + out * 0.285, yaw + PI, Vector3(width / PANEL_M, 0.51, 0.44),
		tint * 0.62, "ApartmentRecessBacking", true)
	for level in style.x:
		var foot := at + Vector3.UP * (base_h + level * STORY_M)
		var face := "window_alt" if rhythm % 4 == 1 else "window"
		var z_scale := minf(0.95, depth / 1.4)
		var offset := 0.028
		if width < 1.72:
			face = "blind"
		elif level == 0:
			if (rhythm in [2, 5, 8] or section.place == "market" and rhythm % 2 == 0 or section.place == "dispatch" and rhythm % 3 == 0) and width > 2.44:
				face = "entry"
				z_scale = 0.21
				offset = 0.36
			elif rhythm == 7 and width > 2.6:
				face = "stair"
				z_scale = minf(0.64, depth / 3.0)
				offset = 0.17
		elif rhythm % 3 == 0:
			face = "balcony"
			z_scale = minf(0.81, depth / 1.6)
		elif rhythm == 7:
			face = "stair"
			z_scale = minf(0.73, depth / 3.0)
		var facade_y := 0.80 if level == 0 and face == "entry" else (0.8 if face == "stair" else 1.0)
		if level == 0 and face == "entry":
			# The native landing has a negative local Y threshold.
			foot.y = at.y + 0.41
		var scale := Vector3(width / (3.65 if face == "entry" else PANEL_M), facade_y, z_scale)
		_part_at(face, foot + out * offset, yaw, scale, tint, "PanelFront_" + face, level == 0 and face == "entry")
		if level == 0 and face == "entry":
			var top := at + out * 0.57 + Vector3.UP * (base_h + STORY_M * 0.58)
			_part_at("canopy", top, yaw, Vector3(width / 3.3, 0.85, 0.66), tint, "EntryAwning")
			if rhythm % 2 == 0:
				_landing_lamp(at + Vector3.UP * 2.56 - out * 0.35)
		if level > 0 and rhythm == 4 and width > 2.1:
			_part_at("pipe", foot - inwards * 0.04, yaw, Vector3.ONE, tint, "RainPipe")
		if level == 0 and _frontage.has(point):
			_mark_frontage(section.place, _frontage[point], at, inwards, yaw, width, tint, face)
		# Real inward/rear elevation rather than a filled geometric box.
		_part_at("window_alt" if level > 0 and rhythm % 4 == 0 else "blind",
			at + Vector3.UP * (base_h + level * STORY_M) + out * depth, yaw + PI,
			Vector3(width / PANEL_M, 1, 0.7), tint * 0.86, "PanelBack")
	var roof_y := base_h + style.x * STORY_M
	_part_at("floor", at + Vector3.UP * (roof_y - 0.19) + out * depth * 0.5, yaw,
		Vector3(width, 0.38, depth), tint, "ApartmentRoof")
	_part_at("parapet", at + Vector3.UP * (roof_y - 0.13) + out * 0.03, yaw,
		Vector3(width, 0.82, 1.0), tint, "Eave")
	if rhythm % 3 == 0 or absf(canonical.z) > 24.0:
		var tangent := Vector3(inwards.z, 0, -inwards.x)
		var corner := at + tangent * (width * 0.475) + out * depth * 0.5
		for level in style.x:
			_part_at("closure" if level == 0 else "window",
				corner + Vector3.UP * (base_h + level * STORY_M), yaw + PI / 2.0,
				Vector3(depth / PANEL_M, 1.0, 0.9), tint * 0.88, "FireWallReturn")
	if rhythm == 9 and canonical.x < -7.0 and width > 2.2:
		_part_at("filters", at + out * 0.02, yaw, Vector3(0.8, 0.82, 0.58), tint, "UtilityVent")
	if rhythm == 10:
		_part_at("terminal_weather", at + out * 0.025 + Vector3.UP * base_h, yaw,
			Vector3(width / PANEL_M, 1.0, 1.0), tint, "WaterStains")


func _mark_frontage(place: String, board: Array, at: Vector3, inwards: Vector3,
		yaw: float, width: float, tint: Vector3, face: String) -> void:
	var address := at + inwards * 0.47 + Vector3.UP * (2.09 if place == "market" else 1.91)
	Frontage.fix_plate(_parent, address, yaw, board[0], Color(board[1]), _camera_shell)
	if place == "market" and face != "entry":
		_part_at("canopy", at - inwards * 0.37 + Vector3.UP * 2.54, yaw,
			Vector3(width / 3.3, 0.82, 0.75), tint * 0.89, "ShopAwning")


func _portal(site: Dictionary) -> void:
	var at: Vector3 = site.at
	var direction: Vector3 = site.toward
	var width: float = site.width
	var side := Vector3(direction.z, 0.0, -direction.x)
	var yaw := atan2(direction.x, direction.z)
	var title: String = site.label
	for sign_side: float in [-1.0, 1.0]:
		var foot := at + side * sign_side * (width * 0.49 - 0.08)
		foot.y = _layout.floor_y(foot.x, foot.z) - 0.04
		_part_at("blind", foot, yaw, Vector3(0.29, 0.99, 2.2), TINTS[0], "PassagePier", true)
		_part_at("pipe", foot - side * 0.11, yaw, Vector3(0.7, 0.83, 0.65), TINTS[3], "PassageDrain")
	if _logic_only:
		return
	var soffit := at + Vector3.UP * 3.11
	_part_at("floor", soffit, yaw, Vector3(width + 0.86, 0.24, 2.24), TINTS[0], "StreetOverpass")
	for side_z: float in [-1.0, 1.0]:
		for split: float in [-1.0, 1.0]:
			_part_at("window_alt" if split < 0.0 else "stair",
				soffit + side * width * split * 0.25 + direction * side_z * 1.05,
				yaw + (PI if side_z < 0.0 else 0.0), Vector3(width / 2.0 / PANEL_M, 0.73, 0.40),
				TINTS[3], "PassageUpperBay")
	_part_at("floor", soffit + Vector3.UP * 2.45, yaw,
		Vector3(width + 0.96, 0.25, 2.4), TINTS[0], "PassageRoof")
	_landing_lamp(soffit - Vector3.UP * 0.26)
	Frontage.fix_plate(_parent, soffit - Vector3.UP * 0.03 - direction * 1.42,
		yaw + PI, title, Color("414d4d"), _camera_shell)


func _second_row() -> void:
	# Short perpendicular streets show ordinary houses in the next block,
	# with visible upper walls continuing behind the reachable corners.
	var size: Rect2 = _layout.street_bounds()
	var middle := size.get_center()
	for row: Array in [
		[Vector3(middle.x - 7.0, -0.75, size.position.y - 6.6), 5, 0.0, 2, 3],
		[Vector3(middle.x + 8.2, -0.70, size.end.y + 4.7), 4, PI, 1, 3],
		[Vector3(size.end.x + 7.2, -0.80, middle.y + 7.4), 5, -PI / 2, 3, 2],
		[Vector3(size.position.x - 6.5, -0.55, middle.y - 6.6), 4, PI / 2, 4, 3],
	]:
		var center: Vector3 = _layout.world(row[0])
		var yaw: float = row[2]
		var along := Basis(Vector3.UP, yaw).x
		var outside := -Basis(Vector3.UP, yaw).z
		var tint: Vector3 = TINTS[row[3]] * 0.91
		for bay in row[4]:
			var at: Vector3 = center + along * PANEL_M * (float(bay) - (row[4] - 1) / 2.0)
			for level in row[1]:
				var y: Vector3 = Vector3.UP * level * STORY_M
				_part_at("window_alt" if level % 2 == 0 else "window", at + y, yaw, Vector3.ONE, tint, "BeyondCornerFront")
				_part_at("blind", at + y + outside * 5.8, yaw + PI, Vector3.ONE, tint, "BeyondCornerRear")
				if bay == 0 or bay == row[4] - 1:
					var sign_side := -1.0 if bay == 0 else 1.0
					_part_at("window", at + y + along * PANEL_M * 0.5 * sign_side + outside * 2.9,
						yaw + sign_side * PI / 2, Vector3(5.8 / PANEL_M, 1.0, 0.75), tint, "BeyondCornerReturn")
			_part_at("floor", at + outside * 2.9 + Vector3.UP * (row[1] * STORY_M - 0.1),
				yaw, Vector3(PANEL_M, 0.20, 5.85), tint, "BeyondCornerRoof")


func _bench(at: Vector3, yaw: float) -> void:
	# The furniture recipe comes from the original building-factory bench,
	# not the rejected old city props. Keep the solid seat below the player's eye.
	_box_collider(at + Vector3.UP * 0.23, Vector3(1.74, 0.46, 0.49), yaw, "CourtyardBench")
	if _logic_only:
		return
	var bench := Node3D.new()
	bench.name = "CourtyardBench"
	bench.position = at
	bench.rotation.y = yaw
	_parent.add_child(bench)
	for slat in range(4):
		_furniture_box(bench, Vector3(0, 0.43, (slat - 1.5) * 0.111), Vector3(1.72, 0.060, 0.094), "wood")
	for slat in range(3):
		var center := Vector3(0, 0.69 + slat * 0.109, 0.241)
		var size := Vector3(1.72, 0.089, 0.056)
		_furniture_box(bench, center, size, "wood")
		_camera_shell.add_box(at + bench.basis * center, size, bench.basis)
	for side: float in [-1.0, 1.0]:
		for end: float in [-1.0, 1.0]:
			_furniture_box(bench, Vector3(side * 0.63, 0.23, end * 0.176), Vector3(0.065, 0.46, 0.068), "steel")
		_furniture_box(bench, Vector3(side * 0.63, 0.64, 0.232), Vector3(0.054, 0.43, 0.061), "steel")


func _furniture_box(host: Node3D, at: Vector3, size: Vector3, role: String) -> void:
	var piece := MeshInstance3D.new()
	var mesh := BoxMesh.new()
	mesh.size = size
	piece.mesh = mesh
	piece.position = at
	piece.material_override = _look.finish(role, Vector3(0.76, 0.68, 0.52))
	host.add_child(piece)


func _landing_lamp(at: Vector3) -> void:
	if _logic_only:
		return
	var lamp := OmniLight3D.new()
	lamp.position = at
	lamp.light_color = Color("fdd4a6")
	lamp.light_energy = 1.05
	lamp.omni_range = 4.0
	_parent.add_child(lamp)


func _part_at(file: String, at: Vector3, yaw: float, scale: Vector3, tint: Vector3,
		label: String, collides: bool = false) -> void:
	if collides:
		var rotation := Basis(Vector3.UP, yaw)
		for box: AABB in Contacts.for_part(file):
			_box_collider(at + rotation * (box.get_center() * scale), box.size * scale, yaw, label)
	if _logic_only:
		return
	var resource := _part(file)
	var anchor := Node3D.new()
	anchor.name = label
	anchor.position = at
	anchor.rotation.y = yaw
	anchor.scale = scale
	var model := resource.instantiate() as Node3D
	anchor.add_child(model)
	_parent.add_child(anchor, true)
	_look.apply_to(model, tint)
	_camera_shell.add_part(file, at, yaw, scale, collides)

func _box_collider(at: Vector3, size: Vector3, yaw: float, label: String) -> void:
	var collision := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = size
	collision.shape = box
	collision.position = at
	collision.rotation.y = yaw
	collision.name = label
	_solid.add_child(collision, true)
