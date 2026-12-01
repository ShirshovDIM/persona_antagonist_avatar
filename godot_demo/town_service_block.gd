extends RefCounted
## Reserve the four streets fronting one residential block before planning
## other streets. Its four civic addresses are on separate intersections.

const FRONTAGES := ["workshop", "market", "dispatch", "yard"]
const CARDINAL := [Vector2i.LEFT, Vector2i.RIGHT, Vector2i.UP, Vector2i.DOWN]


static func reserve(rng: RandomNumberGenerator, row: int) -> Dictionary:
	var origin := Vector2i(rng.randi_range(0, row - 2), rng.randi_range(0, row - 2))
	var corners := [origin, origin + Vector2i.RIGHT, origin + Vector2i.ONE, origin + Vector2i.DOWN]
	var outward := {}
	var viable: Array[int] = []
	for corner in corners.size():
		var exits: Array[Vector2i] = []
		for delta: Vector2i in CARDINAL:
			var neighbour: Vector2i = corners[corner] + delta
			if neighbour.x >= 0 and neighbour.x < row and neighbour.y >= 0 and neighbour.y < row and neighbour not in corners:
				exits.append(neighbour)
		if not exits.is_empty():
			viable.append(corner)
			outward[corner] = exits
	# Rotate the four frontages, but never put the workshop at a corner
	# where the only adjoining streets already belong to the inner block.
	var start := viable[rng.randi_range(0, viable.size() - 1)]
	var winding := -1 if rng.randi_range(0, 1) == 0 else 1
	var entry_choices: Array[Vector2i] = outward[start]
	var entrance := _id(entry_choices[rng.randi_range(0, entry_choices.size() - 1)], row)
	var ordered: Array[int] = []
	var roles := {"entry": entrance}
	for k in FRONTAGES.size():
		var site := _id(corners[posmod(start + winding * k, corners.size())], row)
		ordered.append(site)
		roles[FRONTAGES[k]] = site
	var loop: Array[Vector2i] = []
	for k in ordered.size():
		loop.append(edge(ordered[k], ordered[(k + 1) % ordered.size()]))
	return {"origin": origin, "start": start, "winding": winding,
		"cycle": ordered, "loop": loop, "approach": edge(entrance, roles.workshop), "roles": roles}


static func axis_streets(rng: RandomNumberGenerator, core_axis: int) -> Vector2:
	# Keep the civic perimeter compact, with a wider spacing for the outer
	# neighbourhood where extensions leave the square.
	var block := rng.randf_range(15.8, 19.4)
	var suburb := rng.randf_range(18.4, 23.1)
	return Vector2(block, suburb) if core_axis == 0 else Vector2(suburb, block)


static func edge(a: int, b: int) -> Vector2i:
	return Vector2i(mini(a, b), maxi(a, b))


static func _id(p: Vector2i, row: int) -> int:
	return p.y * row + p.x
