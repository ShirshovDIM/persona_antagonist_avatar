extends RefCounted
## Put furniture off the centre line near an actual building face, rather
## than occupying the junction on which the street graph happens to land.

const APPROACH_SETBACK := 1.63


static func find(layout, sections: Array[Dictionary], place: String, preferred: Vector2,
		heading: Vector2, away_from_b: bool) -> Dictionary:
	var chosen := {}
	var best := INF
	for section in sections:
		var start: Vector3 = section.start
		var end: Vector3 = section.end
		var out: Vector3 = section.normal
		if section.place != place or start.distance_to(end) < 2.07:
			continue
		var tangent := ((end - start) * Vector3(1, 0, 1)).normalized()
		var normal := Vector2(out.x, out.z)
		for shift: float in [0.0, -0.29, 0.29]:
			var at: Vector3 = section.point - out * APPROACH_SETBACK + tangent * shift
			at = layout.world(Vector3(at.x, 0, at.z))
			if layout.place_at(at) != place or layout.walkable_point(at).distance_to(at) > 0.1:
				continue
			if not layout.contains(at - out * 0.85 + tangent * 0.81) or not layout.contains(at - out * 0.85 - tangent * 0.81):
				continue
			var point := Vector2(at.x, at.z)
			var cost := preferred.distance_to(point) + (1.0 - normal.dot(heading)) * 0.72
			if away_from_b:
				var distance: float = at.distance_to(layout.anchor("ant_start"))
				cost += maxf(0.0, 5.1 - distance) * 3.0
			if cost < best:
				best = cost
				chosen = {"point": point, "normal": normal}
	return chosen
