extends RefCounted
## A planar graph of street parcels. The seed selects actual connections:
## undeveloped edges remain building land, never a hidden connection.

const ROW := 3
const TOTAL := ROW * ROW
const Service := preload("res://town_service_block.gd")
const SEMANTICS := ["entry", "workshop", "market", "yard", "dispatch"]
const ZONES := {"entry": "entry", "workshop": "service", "market": "court",
	"yard": "service", "dispatch": "exit", "junction": "avenue"}

var points: Array[Vector2] = []
var roads: Array[Dictionary] = []
var adjacency: Array[Array] = []
var roles := {}
var service_block := {}
var _rng := RandomNumberGenerator.new()


func generate(seed_value: int) -> void:
	points.clear()
	roads.clear()
	adjacency.clear()
	_rng.seed = seed_value ^ 9317943
	service_block = Service.reserve(_rng, ROW)
	roles = service_block.roles.duplicate()
	var base: Vector2i = service_block.origin
	var column_spacing := Service.axis_streets(_rng, base.x)
	var row_spacing := Service.axis_streets(_rng, base.y)
	var across := [-column_spacing.x, 0.0, column_spacing.y]
	var down := [row_spacing.x, 0.0, -row_spacing.y]
	for z in ROW:
		for x in ROW:
			points.append(Vector2(across[x] + _rng.randi_range(-2, 2), down[z] + _rng.randi_range(-2, 2)))
			adjacency.append([])
	_align_civic_fronts(across, down)
	# The residential block remains solid land: only its four front streets
	# connect the civic places. The entrance is a normal road outside it.
	for edge: Vector2i in service_block.loop:
		_link(edge)
	_link(service_block.approach)
	_grow_neighbourhood()
	_size_streets()


func _align_civic_fronts(across: Array, down: Array) -> void:
	# The four inhabited façades follow common building lines, not offset
	# chicanes that narrow a footway at each turn. The surrounding streets
	# retain independent setback, bends and narrower local lanes.
	var columns := Vector2(_rng.randf_range(-1.2, 1.2), _rng.randf_range(-1.2, 1.2))
	var rows := Vector2(_rng.randf_range(-1.2, 1.2), _rng.randf_range(-1.2, 1.2))
	var origin: Vector2i = service_block.origin
	for parcel: int in service_block.cycle:
		var x := parcel % ROW
		var z := floori(float(parcel) / ROW)
		points[parcel] = Vector2(float(across[x]) + columns[x - origin.x], float(down[z]) + rows[z - origin.y])
	var entrance: int = roles.entry
	var workshop: int = roles.workshop
	if entrance % ROW == workshop % ROW:
		points[entrance].x = points[workshop].x
	else:
		points[entrance].y = points[workshop].y


func _grow_neighbourhood() -> void:
	var pool: Array[Vector2i] = []
	for i in TOTAL:
		if i % ROW != ROW - 1:
			pool.append(Vector2i(i, i + 1))
		if i + ROW < TOTAL:
			pool.append(Vector2i(i, i + ROW))
	for i in range(pool.size() - 1, 0, -1):
		var j := _rng.randi_range(0, i)
		var saved := pool[i]
		pool[i] = pool[j]
		pool[j] = saved
	# Attach the remaining four parcels; some of their side roads form
	# additional circuits, which need not resemble the civic square.
	var rings: Array[Vector2i] = []
	for pair in pool:
		if pair.y in adjacency[pair.x]:
			continue
		if _reachable(pair.x, pair.y):
			rings.append(pair)
		else:
			_link(pair)
	for i in mini(_rng.randi_range(0, 2), rings.size()):
		_link(rings[i])


func _size_streets() -> void:
	for road in roads:
		var a: int = road.a
		var b: int = road.b
		var edge := Vector2i(a, b)
		var civic: bool = edge in service_block.loop or edge == service_block.approach
		var broad: bool = a == roles.market or b == roles.market or edge == service_block.approach
		if not civic and _rng.randi_range(0, 3) == 0:
			broad = true
		var limits := Vector2(4.15, 4.85) if civic else Vector2(3.15, 4.25)
		road.width = _rng.randf_range(4.15, 5.20) if broad else _rng.randf_range(limits.x, limits.y)
		road.points = _polyline(a, b)
		road.kind = "street" if broad else "alley"


func role_of(index: int) -> String:
	for name: String in SEMANTICS:
		if roles[name] == index:
			return name
	return "junction"


func zone_of(index: int) -> String:
	return ZONES[role_of(index)]


func signature() -> String:
	var keys: Array[String] = []
	for road in roads:
		keys.append("%d-%d" % [road.a, road.b])
	keys.sort()
	var order: Array[String] = []
	for name: String in SEMANTICS:
		order.append("%s:%d" % [name, roles[name]])
	return "%s | %s" % [",".join(keys), ",".join(order)]


func _link(edge: Vector2i) -> void:
	adjacency[edge.x].append(edge.y)
	adjacency[edge.y].append(edge.x)
	roads.append({"a": edge.x, "b": edge.y})


func _reachable(from: int, to: int) -> bool:
	var queue: Array[int] = [from]
	var seen := {}
	seen[from] = true
	while not queue.is_empty():
		var id: int = queue.pop_front()
		if id == to:
			return true
		for next: int in adjacency[id]:
			if not seen.has(next):
				seen[next] = true
				queue.append(next)
	return false


func _polyline(a: int, b: int) -> Array[Vector2]:
	var first := points[a]
	var last := points[b]
	var lane := _rng.randi_range(-3, 3)
	if floori(float(a) / ROW) == floori(float(b) / ROW):
		var divider := roundf((first.x + last.x) * 0.5) + lane
		return [first, Vector2(divider, first.y), Vector2(divider, last.y), last]
	var divider := roundf((first.y + last.y) * 0.5) + lane
	return [first, Vector2(first.x, divider), Vector2(last.x, divider), last]
