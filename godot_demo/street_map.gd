extends Control
## Public street plan, fixed north. Only the posted address is shared, not B's position.
const IDS := ["cabinet","panel","bypass","exit"]
const KEYS := ["М","П","Д","С"]
const LABELS := ["Мастерская","Площадь","Двор","Диспетчерская"]
const PAPER := Color("#192524")
const INK := Color("#eaddca")
const WARM := Color("#ffc875")
const COLD := Color("#de9982")
const MINT := Color("#9fe3cb")
var _layout
var _lo := Vector2.ZERO
var _span := Vector2.ONE
var _step := 1.0
var _pos := Vector3.ZERO
var _yaw := 0.0
var _goals: Array = []
var _notice := ""
var _objection := false


func configure(layout) -> void:
	_layout = layout
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	var rect := Rect2i()
	var first := true
	for cell: Vector2i in layout.cells:
		if first:
			rect = Rect2i(cell,Vector2i.ONE)
			first = false
		else: rect = rect.merge(Rect2i(cell,Vector2i.ONE))
	_lo = Vector2(rect.position)
	_span = Vector2(rect.size)
	_step = minf(485.0 / _span.x, 353.0 / _span.y)


func update_state(at: Vector3, yaw: float, goals: Array, posted: String, objection: bool) -> void:
	_pos = at
	_yaw = yaw
	_goals = goals
	_notice = posted
	_objection = objection
	if visible: queue_redraw()


func _paper(p: Vector2) -> Vector2:
	return Vector2(270,224) + (p - _lo - _span * 0.5) * _step


func _draw() -> void:
	if not _layout: return
	var font := ThemeDB.fallback_font
	draw_rect(Rect2(Vector2.ZERO,size),PAPER)
	draw_rect(Rect2(Vector2.ONE,size-Vector2.ONE*2),Color("#8b7354"),false,2.0)
	draw_string(font,Vector2(22,32),"НИЖНЯЯ  /  ПЛАН № %d" % _layout.seed_value,HORIZONTAL_ALIGNMENT_LEFT,-1,20,INK)
	draw_string(font,Vector2(455,32),"СЕВЕР ↑",HORIZONTAL_ALIGNMENT_LEFT,-1,13,INK)
	for cell: Vector2i in _layout.cells:
		var fill: Color = {"spine":Color("#81918c"),"court":Color("#918878"),"service":Color("#746f64")}.get(_layout.cells[cell],Color("#79837a"))
		draw_rect(Rect2(_paper(Vector2(cell)),Vector2.ONE*(_step+0.45)),fill)
	for i in IDS.size():
		var key: String = IDS[i]
		var at: Vector3 = _layout.anchor(key)
		var mark := _paper(Vector2(at.x,at.z))
		if key == _notice: draw_arc(mark,13,0,TAU,32,COLD,3,true)
		draw_circle(mark,8.5,WARM if key in _goals else INK,true,-1,true)
		draw_string(font,mark+Vector2(-5,5),KEYS[i],HORIZONTAL_ALIGNMENT_LEFT,-1,13,PAPER)
		draw_string(font,Vector2(22+(i%2)*237,424+floori(i/2.0)*23),"%s · %s" % [KEYS[i],LABELS[i]],HORIZONTAL_ALIGNMENT_LEFT,-1,16,WARM if key in _goals else INK)
	var here := _paper(Vector2(_pos.x,_pos.z))
	var nose := Vector2(-sin(_yaw),-cos(_yaw))
	var side := Vector2(-nose.y,nose.x)
	draw_colored_polygon(PackedVector2Array([here+nose*10,here-nose*6+side*5,here-nose*6-side*5]),MINT)
	draw_string(font,Vector2(22,480),"▲ Вы     ● Адрес дела     ○ Публичная заявка соперника",HORIZONTAL_ALIGNMENT_LEFT,-1,15,MINT)
	draw_string(font,Vector2(22,501),("F у адреса заявки — оспорить его один раз.     Tab — закрыть" if _objection else "E у прибора — действие.     Tab — закрыть"),HORIZONTAL_ALIGNMENT_LEFT,-1,13,INK)
