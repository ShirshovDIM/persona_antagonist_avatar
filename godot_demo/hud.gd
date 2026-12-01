extends CanvasLayer

signal play(profile: String, scenario: String)
signal restart
signal new_map(seed_value: int)

const INK := Color("#eaded0")
const MUTE := Color("#b6bebc")
const OCHRE := Color("#ffca83")
const SIGNAL := Color("#9dd5c0")
const VIEWS := ["За спиной", "Ближний вид", "От первого лица"]

const Plan := preload("res://street_map.gd")
var _map := Plan.new()
var _briefing_header: Label
var _ticker: Label
var _complete_title: Label
var _choices := {}
var _choose_case := OptionButton.new()
var _choose_profile := OptionButton.new()
var _case_help: Label
var _profile_help: Label
var _layer := Control.new()
var _menu: ColorRect
var _objective: Label
var _mode: Label
var _ant: Label
var _crowd: Label
var _hint: Label
var _log: Label
var _cross: Label
var _complete: VBoxContainer
var _complete_summary: Label
var _start_panel: VBoxContainer
var _start_title: Label
var _start_intro: Label
var _seed_edit: LineEdit
var _seed_help: Label
var _profiles: Array[Button] = []
var _debug_panels: Array[Control] = []
var _diagnostics := false
var _note_timer := 0.0


func _ready() -> void:
	add_child(_layer)
	_layer.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_layer.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var briefing := _panel(_layer, Vector4(22, 22, 592, 170))
	_briefing_header = _label(briefing, "", 15, OCHRE)
	show_camera_mode(0)
	_objective = _label(briefing, "", 21, INK)
	_objective.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_ticker = _label(briefing, "", 15, SIGNAL)
	_ticker.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	var status_panel := _panel(_layer, Vector4(-382, 22, -22, 176), Vector2(1, 0))
	_mode = _label(status_panel, "", 17, OCHRE)
	_ant = _label(status_panel, "", 15, INK)
	_crowd = _label(status_panel, "", 15, SIGNAL)
	_ant.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_crowd.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	var feedback := _panel(_layer, Vector4(22, -93, 553, -22), Vector2(0, 1))
	_log = _label(feedback, "", 17, INK)
	_log.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	var controls := _panel(_layer, Vector4(-435, -95, -22, -22), Vector2(1, 1))
	_label(controls, "WASD — шаг   ·   Alt — трусца   ·   Shift — бег", 15, MUTE)
	_label(controls, "E — действие · F — возражение · R — повтор · N — меню", 14, INK)
	_debug_panels.assign([status_panel.get_parent(), controls.get_parent()])
	for panel in _debug_panels: panel.hide()
	_hint = _label(_layer, "", 22, OCHRE)
	_hint.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_hint.add_theme_constant_override("outline_size", 6)
	_hint.add_theme_color_override("font_outline_color", Color("#111717"))
	_geo(_hint, Vector4(-335, -154, 335, -111), Vector2(0.5, 1.0))
	_cross = _label(_layer, "+", 21, Color(0.96, 0.95, 0.88, 0.78))
	_cross.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_cross.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_geo(_cross, Vector4(-12, -12, 12, 12), Vector2(0.5, 0.5))
	_layer.add_child(_map)
	_map.hide()
	_geo(_map, Vector4(-270,-257,270,257), Vector2(0.5,0.5))
	_menu = ColorRect.new()
	_menu.color = Color(0.032, 0.044, 0.041, 0.73)
	_layer.add_child(_menu)
	_menu.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	_start_panel = _panel(_menu, Vector4(-355, -303, 355, 303), Vector2(0.5, 0.5))
	_start_panel.add_theme_constant_override("separation", 7)
	_label(_start_panel, "ЛОЖНОЕ ДНО   /   НИЖНЯЯ УЛИЦА", 16, OCHRE)
	_start_title = _label(_start_panel, "До закрытия журнала", 35, INK)
	_start_intro = _label(_start_panel, "Фонари на Нижней погасли. Вы и Антагонист можете зафиксировать разные версии. Район примет только первую.", 18, MUTE)
	_start_intro.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	var seeds := HBoxContainer.new()
	_start_panel.add_child(seeds)
	_label(seeds, "Квартал №  ", 16, INK)
	_seed_edit = LineEdit.new()
	_seed_edit.custom_minimum_size.x = 124
	_seed_edit.max_length = 10
	_seed_edit.tooltip_text = "Номер воспроизводит тот же квартал"
	seeds.add_child(_seed_edit)
	var apply := Button.new()
	apply.text = "Собрать по номеру"
	seeds.add_child(apply)
	apply.pressed.connect(_apply_seed)
	_seed_edit.text_submitted.connect(func(_v: String) -> void: _apply_seed())
	var fresh := Button.new()
	fresh.text = "Другой квартал"
	seeds.add_child(fresh)
	fresh.pressed.connect(func() -> void: new_map.emit(-1))
	_seed_help = _label(_start_panel, "", 15, SIGNAL)
	_complete = _panel(_menu, Vector4(-300, -165, 300, 164), Vector2(0.5, 0.5))
	_complete.add_theme_constant_override("separation", 15)
	_label(_complete, "FALSE BOTTOM   /   ИСХОД", 17, OCHRE)
	_complete_title = _label(_complete, "Исход", 34, INK)
	_complete_summary = _label(_complete, "", 20, MUTE)
	_complete_summary.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_button(_complete, "Выбрать дело и соперника").pressed.connect(func() -> void: restart.emit())
	_complete.get_parent().hide()


func describe_experiment(title: String, intro: String) -> void:
	_start_title.text = title
	_start_intro.text = intro


func offer(profiles: Dictionary, cases: Dictionary) -> void:
	_choices = {"profiles":profiles, "cases":cases}
	_case_help = _selector("ДЕЛО", _choose_case, cases)
	_profile_help = _selector("СОПЕРНИК", _choose_profile, profiles)
	_choose_case.item_selected.connect(func(_i: int) -> void: _describe())
	_choose_profile.item_selected.connect(func(_i: int) -> void: _describe())
	var button := _button(_start_panel, "Войти в квартал  →")
	button.pressed.connect(func() -> void:
		play.emit(str(_choose_profile.get_selected_metadata()), str(_choose_case.get_selected_metadata())))
	_profiles.append(button)
	_describe()


func _selector(title: String, picker: OptionButton, options: Dictionary) -> Label:
	var row := HBoxContainer.new()
	_start_panel.add_child(row)
	var caption := _label(row, title, 15, OCHRE)
	caption.custom_minimum_size.x = 116
	row.add_child(picker)
	picker.custom_minimum_size.x = 340
	for id: String in options:
		picker.add_item(options[id][0])
		picker.set_item_metadata(picker.item_count - 1, id)
	var help := _label(_start_panel, "", 16, MUTE)
	help.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	return help


func _describe() -> void:
	_case_help.text = _choices.cases[_choose_case.get_selected_metadata()][1]
	var chosen: String = str(_choose_case.get_selected_metadata())
	var profile: String = str(_choose_profile.get_selected_metadata())
	_profile_help.text = _choices.profiles[profile][1]
	if chosen == "capture":
		_profile_help.text = "Победа соперника — догнать вас с активной меткой. Профиль меняет, где он начнёт искать."
		if str(_choose_profile.get_selected_metadata()) == "irony":
			_profile_help.text = "Саркастику нужна метка с номером. До КПП он следит. Увидит зелёный огонёк на вас — начнёт догонять."
	elif chosen == "trail":
		_profile_help.text = "Сопернику нужно увидеть ваш оттиск и первым зарегистрировать пункт. Одного сближения с вами недостаточно."


func attach_city(layout) -> void:
	_map.configure(layout)


func street_state(pos: Vector3, yaw: float, goals: Array, rival: String, objection: bool) -> void:
	_map.update_state(pos,yaw,goals,rival,objection)


func show_camera_mode(mode: int) -> void:
	if mode >= 0 and mode < VIEWS.size():
		_briefing_header.text = "НИЖНЯЯ УЛИЦА    /    Tab · карта    /    V · %s" % VIEWS[mode]


func toggle_map() -> void:
	_map.visible = not _map.visible
	_map.queue_redraw()


func set_map(number: int, people: bool, city: bool) -> void:
	_seed_edit.text = str(number)
	if people and city:
		_seed_help.text = "WASD · Shift — бег · E — действие · F — возражение · Tab — карта\nV — сменить вид: 1 — за спиной, 2 — ближе, 3 — от первого лица."
	else:
		_seed_help.text = "Не установлено: %s. Запустите play.cmd из рабочей папки игры." % (
				"банк персонажей" if not people else "секции домов Panel v4")
	_seed_help.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	for button in _profiles: button.disabled = not (people and city)


func _apply_seed() -> void:
	var raw := _seed_edit.text.strip_edges()
	if not raw.is_valid_int() or raw.to_int() < 0 or raw.to_int() > 2147483647:
		_seed_help.text = "Номер квартала — целое число от 0 до 2147483647."
		return
	new_map.emit(raw.to_int())


func show_start() -> void:
	_map.hide()
	_menu.show()
	_start_panel.get_parent().show()
	_complete.get_parent().hide()
	_cross.hide()
	for panel in _debug_panels: panel.hide()
	_diagnostics = false
	Input.mouse_mode = Input.MOUSE_MODE_VISIBLE


func show_game() -> void:
	_map.hide()
	_menu.hide()
	_cross.hide()


func toggle_diagnostics() -> void:
	_diagnostics = not _diagnostics
	for panel in _debug_panels: panel.visible = _diagnostics


func show_end(line: String, title: String = "Итог дела") -> void:
	_map.hide()
	_complete_title.text = title
	_menu.show()
	_start_panel.get_parent().hide()
	_complete.get_parent().show()
	_complete_summary.text = line
	_cross.hide()
	for panel in _debug_panels: panel.hide()
	_diagnostics = false
	Input.mouse_mode = Input.MOUSE_MODE_VISIBLE


func display(state: String, mode: String, ant: String, crowd: String) -> void:
	_objective.text = state
	_ticker.text = ant
	_mode.text = mode
	_ant.text = ant
	_crowd.text = crowd


func feedback(line: String) -> void:
	if _log.text != line:
		_log.text = line
		_note_timer = 6.2 if not line.is_empty() else 0.0
	_log.get_parent().get_parent().visible = not _menu.visible and _note_timer > 0.0


func _process(delta: float) -> void:
	if _note_timer > 0.0:
		_note_timer = maxf(0.0, _note_timer - delta)
		if _note_timer == 0.0:
			_log.get_parent().get_parent().hide()


func hint(line: String) -> void:
	_hint.text = line


func _geo(widget: Control, rect: Vector4, corner: Vector2) -> void:
	widget.anchor_left = corner.x
	widget.anchor_right = corner.x
	widget.anchor_top = corner.y
	widget.anchor_bottom = corner.y
	widget.offset_left = rect.x
	widget.offset_top = rect.y
	widget.offset_right = rect.z
	widget.offset_bottom = rect.w


func _panel(parent: Control, rect: Vector4, corner := Vector2.ZERO) -> VBoxContainer:
	var panel := PanelContainer.new()
	panel.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var style := StyleBoxFlat.new()
	style.bg_color = Color(0.055, 0.079, 0.076, 0.93)
	style.border_color = Color(0.57, 0.48, 0.35, 0.58)
	style.set_border_width_all(1)
	style.set_corner_radius_all(6)
	style.set_content_margin_all(12.0)
	panel.add_theme_stylebox_override("panel", style)
	parent.add_child(panel)
	_geo(panel, rect, corner)
	var body := VBoxContainer.new()
	body.mouse_filter = Control.MOUSE_FILTER_IGNORE
	body.add_theme_constant_override("separation", 6)
	panel.add_child(body)
	return body


func _label(parent: Control, text: String, size: int, color: Color) -> Label:
	var label := Label.new()
	label.text = text
	label.add_theme_font_size_override("font_size", size)
	label.add_theme_color_override("font_color", color)
	label.mouse_filter = Control.MOUSE_FILTER_IGNORE
	parent.add_child(label)
	return label


func _button(parent: Control, line: String) -> Button:
	var button := Button.new()
	button.text = line
	button.alignment = HORIZONTAL_ALIGNMENT_LEFT
	button.custom_minimum_size.y = 61
	button.add_theme_font_size_override("font_size", 18)
	button.add_theme_color_override("font_color", INK)
	button.add_theme_color_override("font_hover_color", OCHRE)
	parent.add_child(button)
	return button
