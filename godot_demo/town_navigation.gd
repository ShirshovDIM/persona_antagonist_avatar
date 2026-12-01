extends RefCounted
## Connect actual streets on their metre grid. Edges as well as tile centres
## must be clear: a diagonal running past a cabinet is not a safe connection.

const SIDES := [Vector2i.LEFT, Vector2i.RIGHT, Vector2i.UP, Vector2i.DOWN]
const EDGES := [Vector2i.RIGHT, Vector2i.DOWN, Vector2i(1, 1), Vector2i(-1, 1)]
const WALKER_CLEARANCE := 0.57

var _rect: Rect2i
var _surface: Dictionary[Vector2i, bool] = {}
var _open: Dictionary[Vector2i, bool] = {}
var _props: Array[Rect2] = []
var _astar := AStar2D.new()


func prepare(cells: Dictionary[Vector2i, String], outside: Rect2i) -> void:
	_rect = outside
	_surface.clear()
	_open.clear()
	_props.clear()
	_astar.clear()
	for c: Vector2i in cells:
		var safe := true
		for side: Vector2i in SIDES:
			if not cells.has(c + side):
				safe = false
				break
		if safe:
			_surface[c] = true
			_open[c] = true


func build_edges(furniture: Array[Rect2]) -> void:
	for p: Rect2 in furniture:
		_props.append(p.grow(WALKER_CLEARANCE))
	# Keep the region key in metre cells; remove all occupied centres before
	# considering edges so diagonal connections cannot cut around a blocker.
	for c: Vector2i in _open.keys():
		if point_clear(center(c)):
			_astar.add_point(_id(c), center(c))
		else:
			_open.erase(c)
	for c: Vector2i in _open:
		for delta: Vector2i in EDGES:
			var d := c + delta
			if not _open.has(d):
				continue
			if delta.x != 0 and delta.y != 0 and (not _surface.has(c + Vector2i(delta.x, 0))
					or not _surface.has(c + Vector2i(0, delta.y))):
				continue
			if _segment_clear(center(c), center(d)):
				_astar.connect_points(_id(c), _id(d))


func nearest(p: Vector2) -> Vector2i:
	var original := Vector2i(floori(p.x), floori(p.y))
	if _open.has(original) and _segment_clear(p, center(original)):
		return original
	# A point inside an expanded prop margin can still step back out. A
	# point outside must not choose a nearest centre on the far side of it.
	var require_visible := point_clear(p)
	var best := INF
	var chosen := Vector2i.ZERO
	for radius in [2, 5, 9, 24]:
		for z in range(original.y - radius, original.y + radius + 1):
			for x in range(original.x - radius, original.x + radius + 1):
				var c := Vector2i(x, z)
				var at := center(c)
				var distance := p.distance_squared_to(at)
				if distance < best and _open.has(c) and (not require_visible or _segment_clear(p, at)):
					best = distance
					chosen = c
		if best < INF:
			return chosen
	for c: Vector2i in _open:
		var distance := p.distance_squared_to(center(c))
		if distance < best:
			best = distance
			chosen = c
	return chosen


func walkable(p: Vector2) -> Vector2:
	var cell := nearest(p)
	if _surface.has(Vector2i(floori(p.x), floori(p.y))) and point_clear(p) and p.distance_to(center(cell)) < 1.67:
		return p
	return center(cell)


func route(a: Vector2, b: Vector2) -> PackedVector2Array:
	var first := nearest(a)
	var last := nearest(b)
	return _astar.get_point_path(_id(first), _id(last))


func point_clear(p: Vector2) -> bool:
	for box: Rect2 in _props:
		if box.has_point(p):
			return false
	return true


func _segment_clear(a: Vector2, b: Vector2) -> bool:
	var start_bound := a.min(b)
	var end_bound := a.max(b)
	for box: Rect2 in _props:
		if start_bound.x > box.end.x or end_bound.x < box.position.x \
				or start_bound.y > box.end.y or end_bound.y < box.position.y:
			continue
		var near := 0.0
		var far := 1.0
		var direction := b - a
		for axis in 2:
			if absf(direction[axis]) < 0.00001:
				continue
			var start := (box.position[axis] - a[axis]) / direction[axis]
			var stop := (box.end[axis] - a[axis]) / direction[axis]
			near = maxf(near, minf(start, stop))
			far = minf(far, maxf(start, stop))
		if near <= far:
			return false
	return true


func _id(c: Vector2i) -> int:
	return c.x - _rect.position.x + (c.y - _rect.position.y) * _rect.size.x


func center(c: Vector2i) -> Vector2:
	return Vector2(c) + Vector2.ONE * 0.5
