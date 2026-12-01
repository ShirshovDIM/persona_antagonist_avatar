extends RefCounted
## Independent of imports. Native solid volumes from Panel v4
## export_receipt.json and blender_panel_modules_v1.py:entrance().
## Units are metres in the exported GLB pivot (Y up, faces towards +Z).
## Decorative bevels, lamp fixtures and drip overlays are deliberately not solid.

const PANEL := AABB(Vector3(-1.60, 0.0, -0.28), Vector3(3.20, 3.10, 0.28))


static func for_part(part: String) -> Array[AABB]:
	if part in ["blind", "closure"]:
		return [PANEL]
	if part != "entry":
		return []
	var blocks: Array[AABB] = [
		_at(Vector3(0, 1.38, 0.03), Vector3(2.61, 2.76, 0.20)),
		_at(Vector3(0, -0.04, 0.82), Vector3(3.55, 0.12, 2.18)),
		_at(Vector3(0, 2.97, 0.77), Vector3(3.65, 0.30, 2.24)),
	]
	for x: float in [-1.47, 1.47]:
		blocks.append(_at(Vector3(x, 1.45, 0.58), Vector3(0.33, 2.90, 1.45)))
	for x: float in [-0.42, 0.42]:
		blocks.append(_at(Vector3(x, 1.20, 0.18), Vector3(0.80, 2.36, 0.11)))
	for step in 4:
		blocks.append(_at(Vector3(0, -0.075 - step * 0.15, 1.97 + step * 0.31), Vector3(3.55, 0.15, 0.34)))
	for x: float in [-1.55, 1.55]:
		blocks.append(_at(Vector3(x, 0.52, 1.55), Vector3(0.050, 1.00, 0.050)))
		blocks.append(_at(Vector3(x, 0.025, 2.96), Vector3(0.050, 0.95, 0.050)))
	return blocks


static func _at(center: Vector3, size: Vector3) -> AABB:
	return AABB(center - size * 0.5, size)
