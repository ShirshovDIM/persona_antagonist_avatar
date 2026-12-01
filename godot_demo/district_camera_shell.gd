extends RefCounted
## Sight/camera-only compound solids for Panel Sections v4. Native metres,
## +Z toward street (before each placed module's actual yaw/nonuniform scale).
## Does not replace or change any of the gameplay collision/contact volumes.

const LAYER := 1 << 3
const TILE_M := 10.0
const PANEL := AABB(Vector3(-1.60, 0, -0.28), Vector3(3.20, 3.10, 0.28))
const FLOOR := AABB(Vector3(-0.5, -0.5, -0.5), Vector3.ONE)
var _profiles := {}
var _chunks := {}
var _shapes := {}


func add_part(part: String, at: Vector3, yaw: float, scale: Vector3, has_game_solid: bool) -> void:
	# Plinth/backing/passage piers are already solid on 1. Do not duplicate
	# them on 8. Actual entry landing and native architrave are on 1 too.
	if has_game_solid and part in ["blind", "closure"]:
		return
	if not _profiles.has(part):
		_profiles[part] = _native_profile(part)
	var basis := Basis(Vector3.UP, yaw)
	for box: AABB in _profiles[part]:
		add_box(at + basis * (box.get_center() * scale), box.size * scale, basis)
	if part == "entry":
		# The legacy stairs have the posts but not the sloping rails.
		for side: float in [-1.55, 1.55]:
			var a := at + basis * (Vector3(side, 1.025, 1.55) * scale)
			var b := at + basis * (Vector3(side, 0.48, 2.955) * scale)
			var direction := (b - a).normalized()
			add_box((a + b) * 0.5, Vector3(0.058 * scale.x, 0.058 * scale.y, a.distance_to(b)),
				Basis.looking_at(direction, Vector3.UP))


func add_box(center: Vector3, size: Vector3, basis: Basis) -> void:
	var tile := Vector2i(floori(center.x / TILE_M), floori(center.z / TILE_M))
	if not _chunks.has(tile):
		var body := StaticBody3D.new()
		body.name = "CameraArchitecture_%d_%d" % [tile.x, tile.y]
		body.position = Vector3(tile.x * TILE_M, 0, tile.y * TILE_M)
		body.collision_layer = LAYER
		body.collision_mask = 0
		body.input_ray_pickable = false
		_chunks[tile] = body
	if not _shapes.has(size):
		var box := BoxShape3D.new()
		box.size = size
		_shapes[size] = box
	var chunk: StaticBody3D = _chunks[tile]
	var owner_id := chunk.create_shape_owner(chunk)
	chunk.shape_owner_set_transform(owner_id, Transform3D(basis, center - chunk.position))
	chunk.shape_owner_add_shape(owner_id, _shapes[size])


func finish_build(host: Node3D) -> void:
	# Enter the physics world only once per populated tile; no collider scene
	# node per balcony rail. Shapes use metric dimensions, not scaled nodes.
	for chunk: StaticBody3D in _chunks.values():
		host.add_child(chunk)
	_chunks.clear()
	_shapes.clear()


func _native_profile(part: String) -> Array[AABB]:
	# Envelopes from rendered opaque surfaces in the GLBs. A closed, recessed
	# window is one thin wall at its frame, not the AABB of the room behind it.
	# Split the projecting geometry instead of filling streets or courtyards.
	match part:
		"blind", "closure":
			return [PANEL]
		"window", "window_alt":
			var sill_half := 0.775 if part == "window" else 0.925
			return [PANEL, _bounds(-sill_half, 0.767, -0.08, sill_half, 0.853, 0.29)]
		"balcony":
			return [PANEL, _bounds(-1.40, 0, -0.11, 1.40, 0.20, 1.49),
				_bounds(-1.325, 0.13, 1.38, 1.325, 1.066, 1.441), # rail/slats
				_bounds(-1.325, 0.13, 0.033, -1.275, 1.066, 1.425),
				_bounds(1.275, 0.13, 0.033, 1.325, 1.066, 1.425),
				_bounds(-1.12, 0.185, 1.095, -0.68, 0.672, 1.467), # pots & overhanging leaves
				_bounds(0.66, 0.185, 1.12, 1.125, 0.682, 1.509)]
		"stair":
			return [_bounds(-1.25, -0.007, 0.28, 1.25, 3.128, 0.40), # framed glazing
				_bounds(-1.58, 0, -0.205, -1.26, 3.1, 0.445),
				_bounds(1.26, 0, -0.205, 1.58, 3.1, 0.445),
				_bounds(-1.42, 0, -2.70, -1.32, 3.1, 0.30), # returns
				_bounds(1.32, 0, -2.70, 1.42, 3.1, 0.30)]
		"entry":
			return [_bounds(0.82, 0.83, 0.22, 1.27, 1.71, 0.433), # entry phone
				_bounds(-0.165, 2.778, 0.635, 0.165, 2.812, 0.965)] # under-landing light
		"canopy":
			return [_bounds(-1.45, 0.02, -0.18, 1.45, 0.30, 1.50)]
		"floor":
			return [FLOOR] # overpass/roof slab ONLY, not the open arch underneath
		"parapet":
			return [_bounds(-0.50, 0.07, -0.16, 0.50, 0.803, 0.16)]
		"pipe":
			return [_bounds(-0.091, 0, -0.091, 0.091, 3.1, 0.091)]
		"filters":
			return [_bounds(0.458, 0.10, -0.062, 0.942, 2.07, 0.422),
				_bounds(1.228, 0.10, -0.062, 1.712, 2.07, 0.422),
				_bounds(0.64, 2.07, 0.12, 0.76, 2.49, 0.24),
				_bounds(1.41, 2.07, 0.12, 1.53, 2.49, 0.24),
				_bounds(-0.060, 2.43, 0.00, 1.52, 2.55, 0.23)]
	return [] # Pure stains/chip decals have no thickness of their own.


func _bounds(x: float, y: float, z: float, x2: float, y2: float, z2: float) -> AABB:
	var lo := Vector3(x, y, z)
	return AABB(lo, Vector3(x2, y2, z2) - lo)
