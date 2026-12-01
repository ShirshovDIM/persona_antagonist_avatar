extends RefCounted
## Only this object can settle a round. Profile goals never share a player win.

const POINT_IDS := ["cabinet", "panel", "bypass", "exit"]
# Old fixtures referenced these symbols. Game placement ALWAYS uses layout.anchor.
const ENTRY := Vector3(0, 0.05, 18)
const POINTS := {"cabinet":Vector3(-8,0,9), "panel":Vector3(9,0,-5), "bypass":Vector3(-9,0,-12), "exit":Vector3(0,0,-25)}
const PLACE := {"entry":"вход в квартал", "cabinet":"шкаф мастерской", "panel":"торговая площадь",
	"bypass":"проходной двор", "exit":"диспетчерская"}
const PROFILES := {
	"cold":["Холодный наблюдатель", "Изымет копию и опечатает её до вас."],
	"irony":["Саркастик", "Найдёт слушателя и первым огласит свою версию."],
	"proof":["Протоколист", "Сверит два независимых источника и заверит акт."],
}
const CASES := {
	"record":["Чужая запись", "Забрать подлинник, сверить время на площади или во дворе. Подать диспетчеру или заверить второй независимой подписью."],
	"witness":["Два голоса", "Записать рассказ во дворе или на площади, не уходя во время разговора. Сверить его на другом адресе."],
	"relay":["Окно связи", "Открыть одну из двух линий и успеть к её парному приёмнику. Мастерская → двор; диспетчерская → площадь."],
	"capture":["Перехват","Забрать световую метку, пройти через площадь или двор и добежать до диспетчера. Антагонист может поймать вас лично."],
	"trail":["Чужой маршрут","Забрать закрытый конверт, выбрать один из двух пунктов, нанести штамп и сдать конверт. Антагонисту нужен адрес выбранного вами пункта."],
}
const RELAY_WINDOW := 29.0
var id := "record"
var profile := "cold"
var phase := "approach"
var route := "none"
var signal_seen := false
var winner := ""
var end_reason := ""
var finished := false
var witness_site := ""
var heard := 0.0
var relay_site := ""
var imprint_site := ""
var stamped_site := ""
var imprint_time := 0.0
const IMPRINT_WINDOW := 3.2
var remaining := 0.0
var completed_points: Array[String] = []
# Compatibility for archived diagnostic scripts; no delay can grant an outcome.
var scrutiny := 0.0
var check_started := false


func reset(value: String, case_id: String = "record") -> void:
	profile = value if value in PROFILES else "cold"
	id = case_id if case_id in CASES else "record"
	phase = "approach"
	winner = ""
	end_reason = ""
	finished = false
	route = "none"
	signal_seen = false
	witness_site = ""
	heard = 0.0
	relay_site = ""
	imprint_site = ""
	stamped_site = ""
	imprint_time = 0.0
	remaining = 0.0
	completed_points.clear()
	check_started = false
	scrutiny = 0.0


func finish(side: String, reason: String) -> bool:
	if finished or side not in ["player", "antagonist", ""] or reason.is_empty():
		return false
	winner = side
	end_reason = reason
	finished = true
	phase = "complete" if side == "player" else ("lost" if side == "antagonist" else "draw")
	return true


func next_points() -> Array[String]:
	var out: Array[String] = []
	if finished: return out
	match id:
		"record":
			if phase == "approach": out.assign(["cabinet"])
			elif phase == "evidence": out.assign(["panel", "bypass"])
			else: out.assign(["exit", "bypass" if route == "court" else "panel"])
		"witness":
			if witness_site.is_empty(): out.assign(["panel", "bypass"])
			elif witness_in_progress(): out.append(witness_site)
			else: out.append("bypass" if witness_site == "panel" else "panel")
		"relay":
			if relay_site.is_empty(): out.assign(["cabinet", "exit"])
			else: out.append("bypass" if relay_site == "cabinet" else "panel")
		"capture":
			if phase=="approach": out.assign(["cabinet"])
			elif phase=="marked": out.assign(["panel","bypass"])
			else: out.assign(["exit"])
		"trail":
			if phase=="approach": out.assign(["cabinet"])
			elif phase=="carrying": out.assign(["panel","bypass"])
			elif phase=="imprint": out.append(imprint_site)
			else: out.assign(["exit"])
	return out


func witness_in_progress() -> bool:
	return not finished and id == "witness" and phase == "interview"


func holding_at_station() -> bool:
	return not finished and (witness_in_progress() or (id=="trail" and phase=="imprint"))


func hold_site() -> String:
	return imprint_site if id=="trail" else witness_site


func tick(delta: float, in_earshot: bool = false, local_witness: bool = false) -> String:
	if finished: return ""
	if witness_in_progress():
		if not in_earshot:
			heard = 0.0
			witness_site = ""
			phase = "approach"
			return "interrupted"
		heard += delta * (1.35 if local_witness else 1.0)
		if heard >= 2.2:
			signal_seen = true
			completed_points.append(witness_site)
			phase = "evidence"
			return "testimony"
	elif id=="trail" and phase=="imprint":
		if not in_earshot:
			phase="carrying"
			imprint_site=""
			imprint_time=0.0
			return "imprint_interrupted"
		imprint_time += delta
		if imprint_time >= IMPRINT_WINDOW:
			stamped_site=imprint_site
			completed_points.append(stamped_site)
			phase="delivery"
			return "imprint_done"
	elif id == "relay" and not relay_site.is_empty():
		remaining = maxf(0.0, remaining - delta)
		if remaining <= 0.0:
			relay_site = ""
			signal_seen = false
			phase = "approach"
			return "expired"
	return ""


func interact(point: String, _legacy: bool = false) -> Dictionary:
	if finished or point not in next_points(): return {}
	match id:
		"record":
			completed_points.append(point)
			if point == "cabinet":
				phase = "evidence"
				signal_seen = true
				return _result("clue", "Подлинник у вас. Время есть в домовом журнале и у фонаря.")
			if phase == "evidence" and point in ["panel", "bypass"]:
				route = "court" if point == "panel" else "service"
				phase = "crossing"
				return _result(point, "Время совпало. Последний штамп: у диспетчера или в другом домовом журнале.")
			finish("player", "original_delivered" if point == "exit" else "original_countersigned")
		"witness":
			if witness_site.is_empty():
				witness_site = point
				phase = "interview"
				heard = 0.0
				return _result("signal", "По домовому переговорнику вам отвечают. Дослушайте.")
			if witness_in_progress(): return _result("", "Запись ещё идёт.")
			completed_points.append(point)
			finish("player", "accounts_matched")
		"relay":
			if relay_site.is_empty():
				relay_site = point
				phase = "evidence"
				signal_seen = true
				remaining = RELAY_WINDOW
				completed_points.append(point)
				return _result("signal", "Линия открыта. На приёмнике есть 29 секунд.")
			completed_points.append(point)
			finish("player", "signal_received")
		"capture":
			completed_points.append(point)
			if phase=="approach":
				phase="marked"
				if profile == "irony":
					return _result("tagged","Метка пока янтарная. Саркастику нужна заверенная: выберите, где получить номер.")
				return _result("tagged","Метка активна. Один из проходов → диспетчерская. Теперь B может вас перехватить.")
			if phase=="marked":
				phase="escape"
				route=point
				if profile == "irony":
					return _result("checkpoint","Метка загорелась зелёным. Не попадитесь ему на глаза до диспетчерской.")
				return _result("checkpoint","Проход подтверждён. Диспетчерская примет метку.")
			finish("player","player_escaped")
		"trail":
			if phase=="approach":
				completed_points.append(point)
				phase="carrying"
				return _result("tagged","Конверт закрыт. Какой штамп поставить, решаете вы: площадь или двор.")
			if phase=="carrying":
				phase="imprint"
				imprint_site=point
				imprint_time=0.0
				return _result("imprint","Оттиск проявляется. Оставайтесь у прибора до сигнала.")
			if phase=="imprint": return _result("","Штамп ещё не готов.")
			completed_points.append(point)
			finish("player","trail_delivered")
	return _result("complete", "Дело закончено.")


func objective() -> String:
	if finished:
		if winner == "antagonist": return "Антагонист выполнил свой замысел первым."
		if winner == "player": return "Вы опередили Антагониста."
		return "Ни одна сторона не закончила дело."
	if id=="capture":
		if phase=="approach": return "Заберите метку из шкафа мастерской."
		if phase=="marked": return "Не отдайте метку: отметьтесь во дворе или на площади."
		return "Доберитесь до диспетчера. Перехват возможен до передачи метки."
	if id=="trail":
		if phase=="approach": return "Заберите закрытый конверт в мастерской."
		if phase=="carrying": return "Выберите, где поставить штамп: двор или площадь."
		if phase=="imprint": return "До готовности штампа %.1f с. Не отходите." % maxf(0.0,IMPRINT_WINDOW-imprint_time)
		return "Сдайте конверт диспетчеру, пока чужая отметка не зарегистрирована."
	if id == "witness":
		if witness_in_progress(): return "Дослушайте рассказ — %.1f с. Не отходите." % maxf(0.0, 2.2 - heard)
		if witness_site.is_empty(): return "Вызовите первого жильца: площадь или проходной двор."
		return "Подтвердите показание по второму адресу: " + PLACE[next_points()[0]] + "."
	if id == "relay":
		if relay_site.is_empty(): return "Откройте линию связи в мастерской или диспетчерской."
		return "Приёмник: %s. До разрыва связи %.0f с." % [PLACE[next_points()[0]], ceilf(remaining)]
	if phase == "approach": return "Заберите подлинник из шкафа мастерской."
	if phase == "evidence": return "Сверьте время на площади или в проходном дворе."
	return "Подайте оригинал: диспетчерская или %s." % PLACE[next_points()[1]]


func _result(event: String, line: String) -> Dictionary:
	return {"event": event, "line": line}
