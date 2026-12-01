extends Node
## Two nonblocking decision channels. Only a checked action ID reaches the game.

signal decided(packet: Dictionary, action: String, source: String)
signal updated

const ACTIONS := {
	"antagonist": ["watch", "shadow", "challenge", "inspect", "yield"],
	"crowd": ["flow", "pause", "part", "cluster", "disperse"],
}
const MODELS := {"antagonist": "aliceai-llm-flash", "crowd": "deepseek-v4.1-flash"}
var offline_only := false
var enabled := false
var status: Dictionary = {}
var _url := ""
var _token := ""
var _requests: Dictionary = {}
var _pending: Dictionary = {}
var _queued: Dictionary = {}


func _ready() -> void:
	_url = OS.get_environment("FB_DEMO_DIRECTOR_URL")
	_token = OS.get_environment("FB_DEMO_DIRECTOR_TOKEN")
	var url_pattern := RegEx.create_from_string("^http://127\\.0\\.0\\.1:[0-9]{1,5}/decide$")
	var token_pattern := RegEx.create_from_string("^[a-zA-Z0-9_-]{24,64}$")
	enabled = not offline_only and url_pattern.search(_url) != null and token_pattern.search(_token) != null \
		and "--smoke" not in OS.get_cmdline_user_args()
	for role: String in ACTIONS:
		var request := HTTPRequest.new()
		request.timeout = 10.0
		request.max_redirects = 0
		request.body_size_limit = 2048
		add_child(request)
		request.request_completed.connect(_completed.bind(role))
		_requests[role] = request
	reset()


func reset() -> void:
	for role: String in _requests:
		_requests[role].cancel_request()
		status[role] = "готово" if enabled else "локальные правила"
	_pending.clear()
	_queued.clear()
	updated.emit()


func submit(packet: Dictionary) -> void:
	var role: String = packet["role"]
	if not enabled:
		_apply(packet, local_action(packet), "offline")
		return
	if _pending.has(role):
		# Coalesce, don't pay for every footstep. A mission beat outranks proximity.
		if not _queued.has(role) or _weight(packet) >= _weight(_queued[role]):
			_queued[role] = packet
		return
	_pending[role] = packet
	status[role] = "считает…"
	updated.emit()
	var headers := PackedStringArray(["Content-Type: application/json", "Authorization: Bearer " + _token])
	var request: HTTPRequest = _requests[role]
	var wire := packet.duplicate()
	for field: String in packet:
		if field.begins_with("_"): wire.erase(field) # No positions, clocks or internal epoch on the wire.
	var err := request.request(_url, headers, HTTPClient.METHOD_POST, JSON.stringify(wire))
	if err != OK:
		_pending.erase(role)
		_apply(packet, local_action(packet), "reserve")


func _completed(result: int, code: int, _headers: PackedStringArray, bytes: PackedByteArray, role: String) -> void:
	if not _pending.has(role):
		return
	var packet: Dictionary = _pending[role]
	_pending.erase(role)
	var newer: Dictionary = _queued.get(role, {})
	_queued.erase(role)
	if newer.is_empty() or _weight(newer) < _weight(packet):
		var selected := ""
		if result == HTTPRequest.RESULT_SUCCESS and code == 200:
			var reply: Variant = JSON.parse_string(bytes.get_string_from_utf8())
			if reply is Dictionary and reply.get("model") == MODELS[role] and reply.get("action") in packet.get("choices", ACTIONS[role]):
				selected = reply["action"]
		if selected.is_empty():
			_apply(packet, local_action(packet), "reserve")
		else:
			_apply(packet, selected, MODELS[role])
	if not newer.is_empty():
		submit(newer)


func _apply(packet: Dictionary, action: String, source: String) -> void:
	var role: String = packet["role"]
	status[role] = ("локальные правила" if source == "offline" else (
		"резерв (нет пригодного ответа)" if source == "reserve" else source))
	decided.emit(packet, action, source)
	updated.emit()


func _weight(packet: Dictionary) -> int:
	var event: String = packet["event"]
	if event in ["stage_done", "objection", "no_audience", "signal"]: return 4
	if event in ["clue", "panel", "bypass"]:
		return 3
	if event == "sprinting":
		return 2
	if event in ["spotted", "near_crowd"]:
		return 1
	return 0


static func local_action(packet: Dictionary) -> String:
	if int(packet.get("version", 1)) >= 2: return packet.preferred
	var event: String = packet["event"]
	if packet["role"] == "crowd":
		if event == "sprinting": return "part"
		if event == "panel": return "cluster"
		if event == "bypass": return "disperse"
		if event == "near_crowd": return "pause"
		return "flow"
	var profile: String = packet["profile"]
	if event in ["panel", "bypass"] and bool(packet["has_clue"]):
		return "yield" if profile != "irony" else "watch"
	if event == "clue":
		if profile == "proof": return "inspect"
		if profile == "irony": return "challenge"
		return "shadow"
	if event == "spotted":
		return "challenge" if profile == "irony" else "shadow"
	return "watch"
