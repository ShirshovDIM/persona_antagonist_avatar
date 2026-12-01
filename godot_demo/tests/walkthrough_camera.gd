extends SceneTree
## Record one real match, from the runner's camera; never set either side's position or score.
const Walk := preload("res://tests/smoke.gd")

func _initialize() -> void:
	call_deferred("_run")


func _run() -> void:
	var game: Node = load("res://main.tscn").instantiate()
	root.add_child(game)
	if game.brains.enabled:
		push_error("Recording is offline only")
		quit(2)
		return
	game.player.scripted_walk = true
	var which := "record"
	var who := "irony"
	var policy := "adaptive"
	var stills := ""
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--case="): which = arg.trim_prefix("--case=")
		elif arg.begins_with("--profile="): who = arg.trim_prefix("--profile=")
		elif arg.begins_with("--policy="): policy = arg.trim_prefix("--policy=")
		elif arg.begins_with("--still-dir="): stills = arg.trim_prefix("--still-dir=")
	var walk := Walk.new()
	game.add_child(walk)
	game.begin(who,which)
	if "--two-views" in OS.get_cmdline_user_args():
		var inset := preload("res://tests/replay_inset.gd").new()
		inset.attach(game)
	var result := await walk.play_round(game,policy,true,stills)
	print("STREET_TAKE ",JSON.stringify(result))
	for i in 100: await physics_frame
	for voice: AudioStreamPlayer in game.find_children("*","AudioStreamPlayer",true,false):
		voice.stop()
		voice.stream = null
	game.queue_free()
	await process_frame
	await process_frame
	quit(0 if result.valid else 1)
