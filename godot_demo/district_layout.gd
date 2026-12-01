extends RefCounted
## Physical plan carved from a seeded graph of actual urban rooms/streets.
## XZ is metric town space. Y in plan() is height above the common grade.

const Town = preload("res://town_graph.gd")
const Navigate = preload("res://town_navigation.gd")
const Docks = preload("res://town_station_sites.gd")
const ROOM_SIZE := {"entry": Vector2(7, 7), "workshop": Vector2(9, 7),
	"market": Vector2(12, 9), "yard": Vector2(8, 8), "dispatch": Vector2(8, 7),
	"junction": Vector2(5, 5)}
const DECK_FOR := {"entry": "walk", "workshop": "service", "market": "court",
	"yard": "court", "dispatch": "walk", "junction": "walk"}
const CARDINALS := [Vector2i.LEFT, Vector2i.RIGHT, Vector2i.UP, Vector2i.DOWN]
const ROOM_CROWD := ["entry", "entry", "market", "market", "workshop", "yard", "entry", "market"]
const STATION_WIDTH := {"cabinet": 0.94, "panel": 0.72, "bypass": 0.55, "exit": 0.94}
const STATION_DEPTH := 0.48

var seed_value: int
var cells: Dictionary[Vector2i, String] = {}
var _zones: Dictionary[Vector2i, String] = {}
var _places: Dictionary[Vector2i, String] = {}
var _interior: Dictionary[Vector2i, bool] = {}
var _sections: Array[Dictionary] = []
var _graph := Town.new()
var _nav := Navigate.new()
var _anchors := {}
var _facings := {}
var _portals: Array[Dictionary] = []
var _bench_sites: Array[Dictionary] = []
var _fixture_sites: Array[Dictionary] = []
var _bounds := Rect2i()
var _low_z := -24.0
var _high_z := 24.0
var _tilt := 2.3
var _market_grade := 0.30
var _holes := 0


func configure(value: int) -> void:
	seed_value = value
	cells.clear()
	_zones.clear()
	_places.clear()
	_interior.clear()
	_sections.clear()
	_holes = 0
	_anchors.clear()
	_facings.clear()
	_portals.clear()
	_bench_sites.clear()
	_fixture_sites.clear()
	_graph.generate(value)
	_tilt = 1.95 + 0.18 * posmod(value, 5)
	_market_grade = 0.24 + 0.04 * posmod(value, 4)
	_low_z = _graph.points[6].y - 3.0
	_high_z = _graph.points[0].y + 3.0
	for edge: Dictionary in _graph.roads:
		_carve_road(edge)
	for i in _graph.points.size():
		_carve_room(i)
	_remove_pinches()
	_prepare_bounds()
	_nav.prepare(cells, _bounds)
	_mark_islands()
	_prepare_boundary()
	_make_anchors()
	_nav.build_edges(_station_footprints())
	_make_portals()
	_make_street_sites()


func _tile(cell: Vector2i, deck: String, role: String) -> void:
	cells[cell] = deck
	_places[cell] = role
	_zones[cell] = Town.ZONES[role] if Town.ZONES.has(role) else "avenue"


func _carve_road(edge: Dictionary) -> void:
	var line: Array = edge.points
	var width: float = edge.width
	for i in range(line.size() - 1):
		var a: Vector2 = line[i]
		var b: Vector2 = line[i + 1]
		var min_x := floori(minf(a.x, b.x) - width)
		var max_x := ceili(maxf(a.x, b.x) + width)
		var min_z := floori(minf(a.y, b.y) - width)
		var max_z := ceili(maxf(a.y, b.y) + width)
		for z in range(min_z, max_z):
			for x in range(min_x, max_x):
				var p := Vector2(x + 0.5, z + 0.5)
				var near := Geometry2D.get_closest_point_to_segment(p, a, b)
				var d := p.distance_to(near)
				if d <= width * 0.5 + 0.07:
					var deck := ("spine" if d < width * 0.29 else "walk") if edge.kind == "street" else "service"
					_tile(Vector2i(x, z), deck, "street")


func _carve_room(index: int) -> void:
	var center: Vector2 = _graph.points[index]
	var role: String = _graph.role_of(index)
	var shape: Vector2 = ROOM_SIZE[role]
	var mode := posmod(seed_value + index * 17, 5)
	if mode % 2 == 0:
		shape += Vector2(1, 0)
	if role in ["market", "workshop"]:
		shape += Vector2(0, float(mode % 3))
	for z in range(floori(center.y - shape.y * 0.5), ceili(center.y + shape.y * 0.5)):
		for x in range(floori(center.x - shape.x * 0.5), ceili(center.x + shape.x * 0.5)):
			var delta := Vector2(x + 0.5, z + 0.5) - center
			# Occupy one or two corners with the profile of a real house,
			# rather than widening every intersection to a rectangular apron.
			var cut := absf(delta.x) > shape.x * 0.5 - 1.44 and absf(delta.y) > shape.y * 0.5 - 1.28
			if cut and ((delta.x > 0.0) == (mode in [0, 3, 4])):
				continue
			_tile(Vector2i(x, z), DECK_FOR[role], role)
	if role == "market":
		var side := -1 if mode % 2 == 0 else 1
		for z in range(floori(center.y - 2.0), floori(center.y + 1.0)):
			var edge_x := floori(center.x + side * (shape.x / 2.0 + 0.5))
			for x in [edge_x, edge_x + side]:
				_tile(Vector2i(x, z), "court", "market")


func _remove_pinches() -> void:
	# No four-way contact between unrelated corner vertices. Close a single
	# 1 m seam when rasterization left only the diagonal cells of a bend.
	for iteration in 4:
		var fixes := {}
		for a: Vector2i in cells:
			var b := a + Vector2i.ONE
			var e := a + Vector2i.RIGHT
			var s := a + Vector2i.DOWN
			if cells.has(b) and not cells.has(e) and not cells.has(s):
				fixes[e] = a
			var bl := a + Vector2i(-1, 1)
			var w := a + Vector2i.LEFT
			if cells.has(bl) and not cells.has(w) and not cells.has(s):
				fixes[w] = a
		if fixes.is_empty():
			return
		for k in fixes:
			var origin: Vector2i = fixes[k]
			_tile(k, cells[origin], _places[origin])


func _prepare_bounds() -> void:
	var first: Vector2i = cells.keys()[0]
	_bounds = Rect2i(first, Vector2i.ONE)
	for c: Vector2i in cells:
		_bounds = _bounds.expand(c)
	_bounds = _bounds.grow(3)


func _make_anchors() -> void:
	for role: String in Town.SEMANTICS:
		var node: int = _graph.roles[role]
		var center: Vector2 = _graph.points[node]
		var next: Vector2 = _graph.points[_graph.adjacency[node][0]]
		var heading := (next - center).normalized()
		# Face down the first street, not diagonally through a facade corner.
		heading = Vector2(signf(heading.x), 0) if absf(heading.x) > absf(heading.y) else Vector2(0, signf(heading.y))
		var side := Vector2(-heading.y, heading.x)
		_anchor(role, center, heading)
		match role:
			"entry":
				_anchor("entry", center - heading * 1.7, heading)
			"workshop":
				_station_anchor("cabinet", role, center - side * 2.04 + heading * 0.45, -side)
			"yard":
				_station_anchor("bypass", role, center - side * 1.98, -side)
			"market":
				_anchor("ant_start", center + side * 1.66 - heading * 0.87, -heading)
				_station_anchor("panel", role, center - side * 3.05 + heading * 0.72, -side)
			"dispatch":
				_station_anchor("exit", role, center - heading * 1.86 + side * 1.20, -heading)


func _station_anchor(id: String, role: String, preferred: Vector2, direction: Vector2) -> void:
	var dock := Docks.find(self, _sections, role, preferred, direction, id == "panel")
	if not dock.is_empty():
		_anchor(id, dock.point, dock.normal)
	else:
		_anchor(id, preferred, direction)


func _anchor(name: String, p: Vector2, direction: Vector2) -> void:
	_anchors[name] = walkable_point(world(Vector3(p.x, 0.0, p.y)))
	_facings[name] = Vector3(direction.x, 0.0, direction.y)


func _make_portals() -> void:
	for place: String in ["yard", "workshop"]:
		var current: int = _graph.roles[place]
		for road: Dictionary in _graph.roads:
			if current not in [road.a, road.b]:
				continue
			var line: Array = road.points
			var a: Vector2 = line[0]
			var b: Vector2 = line[1]
			if current == road.b:
				a = line[-1]
				b = line[-2]
			if a.distance_to(b) < 5.0:
				continue
			var direction := (b - a).normalized()
			var at := a.lerp(b, 0.7)
			var clear := Vector2(-direction.y, direction.x)
			var distance := 0.25
			while distance < 5.0:
				var left := at - clear * distance
				var right := at + clear * distance
				if not contains(Vector3(left.x, 0, left.y)) or not contains(Vector3(right.x, 0, right.y)):
					break
				distance += 0.10
			if distance > 1.35:
				_portals.append({"at": world(Vector3(at.x, 0, at.y)),
					"toward": Vector3(direction.x, 0, direction.y), "width": distance * 2.0,
					"label": "ДВОР" if place == "yard" else "МАСТЕРСКАЯ"})
				break


func _mark_islands() -> void:
	var seen := {}
	for z in range(_bounds.position.y, _bounds.end.y):
		for x in range(_bounds.position.x, _bounds.end.x):
			var origin := Vector2i(x, z)
			if cells.has(origin) or seen.has(origin):
				continue
			var queue: Array[Vector2i] = [origin]
			var region: Array[Vector2i] = []
			seen[origin] = true
			var outside := false
			while not queue.is_empty():
				var p: Vector2i = queue.pop_back()
				region.append(p)
				for d: Vector2i in CARDINALS:
					var q := p + d
					if not _bounds.has_point(q):
						outside = true
					elif not cells.has(q) and not seen.has(q):
						seen[q] = true
						queue.append(q)
			if not outside:
				_holes += 1
				for cell: Vector2i in region:
					_interior[cell] = true


func anchor(id: String) -> Vector3:
	return _anchors.get(id, _anchors.get("entry", Vector3.ZERO))


func anchor_facing(id: String) -> Vector3:
	return _facings.get(id, Vector3.FORWARD)


func station_fixture(id: String) -> Vector3:
	var at := anchor(id) + anchor_facing(id) * 1.05
	return world(Vector3(at.x, 0.0, at.z))


func station_size(id: String) -> Vector2:
	return Vector2(float(STATION_WIDTH[id]), STATION_DEPTH)


func _station_footprints() -> Array[Rect2]:
	var footprints: Array[Rect2] = []
	for id: String in STATION_WIDTH:
		var at := station_fixture(id)
		var facing := anchor_facing(id)
		var size := station_size(id)
		if absf(facing.x) > 0.5:
			size = Vector2(size.y, size.x)
		footprints.append(Rect2(Vector2(at.x, at.z) - size * 0.5, size))
	return footprints


func graph_signature() -> String:
	return _graph.signature()


func zone_at(pos: Vector3) -> String:
	return _zones.get(_cell_at(pos), "avenue")


func place_at(pos: Vector3) -> String:
	return _places.get(_cell_at(pos), "street")


func contains(pos: Vector3) -> bool:
	return cells.has(_cell_at(pos))


func portal_sites() -> Array[Dictionary]:
	return _portals.duplicate(true)


func bench_sites() -> Array[Dictionary]:
	return _bench_sites.duplicate(true)


func fixture_sites() -> Array[Dictionary]:
	return _fixture_sites.duplicate(true)


func _make_street_sites() -> void:
	var occupied: Array[Vector3] = [anchor("entry"), anchor("cabinet"), anchor("panel"),
		anchor("bypass"), anchor("exit")]
	for row: Array in [["bench", "entry", 0.38], ["bench", "yard", 0.38],
			["lamp", "entry", 0.51], ["lamp", "market", 0.52], ["lamp", "dispatch", 0.52],
			["planter", "market", 0.28], ["planter", "yard", 0.29]]:
		var target := anchor(row[1])
		var found := {}
		var best := INF
		for face in _sections:
			var p: Vector3 = face.point
			if face.place != row[1] or (Vector3(face.start) - Vector3(face.end)).length() < 2.16:
				continue
			var acceptable := true
			for object in occupied:
				if object.distance_to(p) < 1.77:
					acceptable = false
					break
			var distance := p.distance_to(target)
			if acceptable and distance < best:
				best = distance
				found = face
		if not found.is_empty():
			var toward := -Vector3(found.normal)
			var at := Vector3(found.point) + toward * float(row[2])
			at.y = floor_y(at.x, at.z)
			occupied.append(at)
			var site := {"kind": row[0], "at": at, "toward": toward}
			if row[0] == "bench":
				_bench_sites.append(site)
			else:
				_fixture_sites.append(site)


func street_bounds() -> Rect2:
	return Rect2(_bounds)


func interior_block_count() -> int:
	return _holes


func world(p: Vector3) -> Vector3:
	return Vector3(p.x, floor_y(p.x, p.z) + p.y, p.z)


func plan(p: Vector3) -> Vector3:
	return Vector3(p.x, p.y - floor_y(p.x, p.z), p.z)


func floor_y(x: float, z: float) -> float:
	var rise := _tilt * smoothstep(0.0, 1.0, (_high_z - z) / (_high_z - _low_z))
	if not _graph.roles.has("market"):
		return rise
	var center: Vector2 = _graph.points[_graph.roles.market]
	return rise + _market_grade * (1.0 - smoothstep(2.5, 9.0, Vector2(x, z).distance_to(center)))


func _cell_at(pos: Vector3) -> Vector2i:
	return Vector2i(floori(pos.x), floori(pos.z))


func walkable_point(pos: Vector3) -> Vector3:
	var p := _nav.walkable(Vector2(pos.x, pos.z))
	return world(Vector3(p.x, 0.0, p.y))


func route_between(a: Vector3, b: Vector3) -> Array[Vector3]:
	var lane := _nav.route(Vector2(a.x, a.z), Vector2(b.x, b.z))
	var points: Array[Vector3] = []
	if lane.is_empty():
		return points
	points.append(walkable_point(a))
	for i in lane.size():
		if i > 0 and i + 1 < lane.size() and lane[i] - lane[i - 1] == lane[i + 1] - lane[i]:
			continue
		var point := world(Vector3(lane[i].x, 0.0, lane[i].y))
		if point.distance_to(points[-1]) > 0.05:
			points.append(point)
	var goal := walkable_point(b)
	if points[-1].distance_to(goal) > 0.05:
		points.append(goal)
	return points


func crowd_spawn(index: int) -> Vector3:
	var role: String = ROOM_CROWD[posmod(index, ROOM_CROWD.size())]
	var center: Vector2 = _graph.points[_graph.roles[role]]
	var spread := Vector2(1.7 + 0.34 * posmod(index, 3), -1.04 + 1.11 * posmod(index, 3))
	if role == "entry":
		var direction := anchor_facing("entry")
		spread = Vector2(direction.z, -direction.x) * (-1.56 if index % 2 == 0 else 1.64) + Vector2(direction.x, direction.z) * (1.22 + index * 0.38)
	elif index % 2 == 0:
		spread.x *= -1.0
	return walkable_point(world(Vector3(center.x + spread.x, 0, center.y + spread.y)))


func crowd_stops(index: int) -> Array[Vector3]:
	var home: int = _graph.roles[ROOM_CROWD[posmod(index, ROOM_CROWD.size())]]
	var friends: Array = _graph.adjacency[home]
	var first: int = friends[posmod(index, friends.size())]
	var options: Array = _graph.adjacency[first]
	var second: int = options[posmod(index + 1, options.size())]
	var crowd_route: Array[Vector3] = [crowd_spawn(index)]
	for node: int in [first, second]:
		var p: Vector2 = _graph.points[node]
		var step := walkable_point(world(Vector3(p.x + (1.07 if index % 2 == 0 else -1.01), 0, p.y + 0.52)))
		if step.distance_to(crowd_route[-1]) > 0.7:
			crowd_route.append(step)
	return crowd_route


func backlot_depth(segment: Dictionary) -> float:
	var center: Vector3 = segment.point
	var normal: Vector3 = segment.normal
	var edge: Vector3 = segment.end - segment.start
	var limit := 8.0
	for along: float in [-0.42, 0.0, 0.42]:
		for i in range(1, 14):
			var depth := i * 0.58
			if contains(center + edge * along + normal * depth):
				limit = minf(limit, depth - 0.50)
				break
	return maxf(0.38, limit)


func boundary_samples() -> Array[Dictionary]:
	return _sections.duplicate(true)


func _prepare_boundary() -> void:
	var edges: Dictionary[Vector3i, Array] = {}
	for c: Vector2i in cells:
		for direction: Vector2i in CARDINALS:
			if cells.has(c + direction):
				continue
			var along_x := direction.y != 0
			var normal := direction.y if along_x else direction.x
			var fixed := (c.y if along_x else c.x) + (1 if normal > 0 else 0)
			var key := Vector3i(0 if along_x else 1, fixed, normal)
			if not edges.has(key):
				edges[key] = []
			edges[key].append(c.x if along_x else c.y)
	for key: Vector3i in edges:
		var indices: Array = edges[key]
		indices.sort()
		var start: int = indices[0]
		var prev := start
		for i in range(1, indices.size()):
			var at: int = indices[i]
			if at != prev + 1:
				_add_run(key, start, prev + 1)
				start = at
			prev = at
		_add_run(key, start, prev + 1)


func _boundary_point(key: Vector3i, along: float) -> Vector3:
	return Vector3(along, 0.0, key.y) if key.x == 0 else Vector3(key.y, 0.0, along)


func _add_run(key: Vector3i, start: int, end: int) -> void:
	var count := maxi(1, ceili((end - start) / 3.20))
	var normal := Vector3(0.0, 0.0, key.z) if key.x == 0 else Vector3(key.z, 0.0, 0.0)
	for i in count:
		var p := _boundary_point(key, lerpf(start, end, float(i) / count))
		var q := _boundary_point(key, lerpf(start, end, float(i + 1) / count))
		var mid := p.lerp(q, 0.5)
		var at := world(mid)
		var edge := ("north" if normal.z < 0.0 else "south") if key.x == 0 else ("west" if normal.x < 0.0 else "east")
		var inside := at - normal * 0.35
		_sections.append({"point": at, "normal": normal, "canonical": mid, "edge": edge,
			"start": world(p), "end": world(q), "gate": false, "side_axis": key.x,
			"place": place_at(inside), "block_side": _interior.has(_cell_at(at + normal * 0.25))})
