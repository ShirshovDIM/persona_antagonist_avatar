extends RefCounted
## Shared walkable grade, rendered and physical from the same triangles.

const DECKS := ["spine", "walk", "service", "court"]


static func floor_mesh(layout, parent: Node3D, collision: StaticBody3D, mats: Dictionary,
		rendered: bool = true) -> void:
	var tools := {}
	if rendered:
		for deck in DECKS:
			var tool := SurfaceTool.new()
			tool.begin(Mesh.PRIMITIVE_TRIANGLES)
			tool.set_material(mats[deck])
			tools[deck] = tool
	var faces := PackedVector3Array()
	var vertices := {}
	for cell: Vector2i in layout.cells:
		var tool: SurfaceTool = tools[layout.cells[cell]] if rendered else null
		var corners := [cell, cell + Vector2i.RIGHT, cell + Vector2i.ONE, cell + Vector2i.DOWN]
		for index: int in [0, 1, 2, 0, 2, 3]:
			var v: Vector2i = corners[index]
			if not vertices.has(v):
				var at: Vector3 = layout.world(Vector3(v.x, 0.0, v.y))
				var n := Vector3.UP
				if rendered:
					var dx: float = layout.floor_y(at.x + 0.12, at.z) - layout.floor_y(at.x - 0.12, at.z)
					var dz: float = layout.floor_y(at.x, at.z + 0.12) - layout.floor_y(at.x, at.z - 0.12)
					n = Vector3(-dx / 0.24, 1.0, -dz / 0.24).normalized()
				vertices[v] = [at, n]
			if tool:
				tool.set_normal(vertices[v][1])
				tool.set_uv(Vector2(v.x, v.y) * 0.26)
				tool.add_vertex(vertices[v][0])
			faces.append(vertices[v][0])
	if rendered:
		for deck in DECKS:
			var tool: SurfaceTool = tools[deck]
			tool.generate_tangents()
			tool.index()
			var display := MeshInstance3D.new()
			display.name = "Grade_" + deck
			display.mesh = tool.commit()
			parent.add_child(display)
	var floor_shape := ConcavePolygonShape3D.new()
	floor_shape.set_faces(faces)
	var surface := CollisionShape3D.new()
	surface.name = "GradedFloor"
	surface.shape = floor_shape
	collision.add_child(surface)


static func strip(layout, parent: Node3D, a: Vector3, b: Vector3, width: float, mat: Material) -> void:
	var axis := (b - a).normalized()
	var wing := Vector3(-axis.z, 0, axis.x) * width * 0.5
	var tool := SurfaceTool.new()
	tool.begin(Mesh.PRIMITIVE_TRIANGLES)
	tool.set_material(mat)
	for canonical in [a + wing, a - wing, b - wing, a + wing, b - wing, b + wing]:
		tool.set_normal(Vector3.UP)
		tool.add_vertex(layout.world(canonical) + Vector3.UP * 0.014)
	var mark := MeshInstance3D.new()
	mark.name = "PaintOnGrade"
	mark.mesh = tool.commit()
	parent.add_child(mark)
