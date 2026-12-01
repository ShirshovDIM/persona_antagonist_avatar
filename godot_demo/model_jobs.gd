extends Node
## One GPU slot. Queue public events; never put a plan in the queue.
signal reply(job: Dictionary, result: Dictionary)
const MAX_PENDING := 3
const CROWD_MAX_WAIT_MS := 5500

var _queue: Array[Dictionary] = []
var _thread: Thread
var _active := {}
var _counter := 0


func submit(packet: Dictionary, meta: Dictionary, priority: int) -> int:
	_counter += 1
	var job := {"id": _counter, "packet": packet.duplicate(true), "meta": meta.duplicate(true),
		"priority": priority, "queued": Time.get_ticks_msec()}
	for i in range(_queue.size() - 1, -1, -1):
		if _queue[i].packet.role == packet.role:
			if int(_queue[i].priority) > priority:
				return -1
			_queue.remove_at(i)
	_queue.append(job)
	if _queue.size() > MAX_PENDING:
		_queue.pop_front()
	return _counter


func reset() -> void:
	_queue.clear()


func _process(_delta: float) -> void:
	if _thread != null and not _thread.is_alive():
		var result: Dictionary = _thread.wait_to_finish()
		_thread = null
		result["queue_wait_ms"] = int(_active.started) - int(_active.queued)
		result["round_trip_ms"] = Time.get_ticks_msec() - int(_active.queued)
		reply.emit(_active, result)
		_active = {}
	if _thread != null or _queue.is_empty():
		return
	for i in range(_queue.size() - 1, -1, -1):
		var waiting := _queue[i]
		var age: int = Time.get_ticks_msec() - int(waiting.queued)
		if waiting.packet.role == "crowd" and age > CROWD_MAX_WAIT_MS:
			_queue.remove_at(i)
			reply.emit(waiting, {"error": "cue expired before inference", "queue_wait_ms": age})
	if _queue.is_empty():
		return
	_queue.sort_custom(_before)
	_active = _queue.pop_front()
	_active["started"] = Time.get_ticks_msec()
	_thread = Thread.new()
	var args := [ProjectSettings.globalize_path("res://tools/play_model.py"),
		Marshalls.utf8_to_base64(JSON.stringify(_active.packet))]
	if _thread.start(_infer.bind(args)) != OK:
		_thread = null
		reply.emit(_active, {"error": "worker start failed"})


static func _before(a: Dictionary, b: Dictionary) -> bool:
	if a.priority != b.priority:
		return a.priority > b.priority
	return a.queued < b.queued


static func _infer(args: Array) -> Dictionary:
	var output := []
	var python := OS.get_environment("FB_DECISION_PYTHON")
	var code := OS.execute(python if not python.is_empty() else "python",
		PackedStringArray(["-B", "-X", "utf8", args[0], args[1]]), output, false, false)
	if code != 0 or output.is_empty():
		return {"error": "Python worker exit %d" % code}
	var result: Variant = JSON.parse_string(str(output[0]))
	return result if result is Dictionary else {"error": "invalid worker JSON"}


func _exit_tree() -> void:
	if _thread != null:
		_thread.wait_to_finish()
