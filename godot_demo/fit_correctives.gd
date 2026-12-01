extends RefCounted
## Read the artist's jacket/finger weights at the same phase as the .tres gait.
## Never play, seek or advance the GLB's second skeletal animation.

const ACTIONS := ["Walk_Loop", "Jog_Loop", "Run_Loop"]
var _clips: Array[Animation] = []
var _links: Array[Dictionary] = []
var problem := ""


func bind_model(model: Node3D, required: bool) -> bool:
	var players := model.find_children("*", "AnimationPlayer", true, false)
	if players.size() != 1:
		if not required and players.is_empty(): return true
		return _reject("expected one GLB animation library, found %d" % players.size())
	var library := players[0] as AnimationPlayer
	var scene_root := library.get_node_or_null(library.root_node)
	if scene_root == null:
		return _reject("GLB animation root is missing")
	var by_channel := {}
	for mode in ACTIONS.size():
		# Godot's scene importer consumes the artist's "_Loop" naming hint;
		# GLTFDocument and editor imports can expose different resource names.
		var name_in_import := String(ACTIONS[mode])
		if not library.has_animation(name_in_import):
			name_in_import = name_in_import.trim_suffix("_Loop")
		if not library.has_animation(name_in_import):
			return _reject("missing %s corrective clip (imported as %s)" % [ACTIONS[mode], name_in_import])
		var clip := library.get_animation(name_in_import)
		_clips.append(clip)
		for track in clip.get_track_count():
			if clip.track_get_type(track) != Animation.TYPE_BLEND_SHAPE:
				continue
			var path := clip.track_get_path(track)
			if path.get_subname_count() != 1:
				return _reject("invalid blend-shape track: %s" % path)
			var mesh := scene_root.get_node_or_null(NodePath(path.get_concatenated_names())) as MeshInstance3D
			if mesh == null or mesh.mesh == null:
				return _reject("missing skinned mesh at %s" % path)
			var slot := mesh.find_blend_shape_by_name(path.get_subname(0))
			if slot < 0:
				return _reject("missing blend shape at %s" % path)
			if not by_channel.has(path):
				by_channel[path] = _links.size()
				var idle := mesh.get_blend_shape_value(slot)
				_links.append({"mesh": mesh, "slot": slot, "idle": idle, "from": idle, "tracks": [-1, -1, -1]})
			var link: Dictionary = _links[by_channel[path]]
			link.tracks[mode] = track
	if required and _links.is_empty():
		return _reject("B's jacket/hand blend-shape tracks are missing")
	return true


func _reject(reason: String) -> bool:
	problem = reason
	return false


func begin_fade() -> void:
	for link in _links:
		var mesh: MeshInstance3D = link.mesh
		link.from = mesh.get_blend_shape_value(link.slot)


func apply_weights(mode: int, at: float, fade: float) -> void:
	for link in _links:
		var mesh: MeshInstance3D = link.mesh
		var value: float = link.idle
		if mode >= 0:
			var track: int = link.tracks[mode]
			if track >= 0:
				value = _clips[mode].blend_shape_track_interpolate(track, at)
		mesh.set_blend_shape_value(link.slot, lerpf(link.from, value, fade) if fade < 1.0 else value)
