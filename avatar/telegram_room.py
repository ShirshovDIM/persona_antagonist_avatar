"""Bind to the unmodified v3 message handler. No polling on import or in rehearsals."""
import os
from contextvars import ContextVar
from dataclasses import replace
from types import SimpleNamespace

from .director import Choice, decide
from . import dialogue_v2
from .lore_catalog import load_catalog
from .workplace import MODES
from .qwen_lines import delivery, hint_for
from .qwen_voice import VoiceUnavailable


class Binding:
    def __init__(self, workplace, stage, *, offline=False, override="auto", catalog=None, scene_id=None, actor=None):
        self.room=workplace.rooms["telegram"]
        self.room.require("reply","circle","voice")
        if override not in (*MODES,"auto"): raise ValueError("Invalid Telegram acting style")
        self.stage,self.override,self.offline=stage,override,offline
        self.actor=actor
        self.catalog=catalog or load_catalog()
        # Only a host (e.g. a local rehearsal) may select this. No Telegram
        # command, prompt or flag from the participant ever sets it.
        self.scene_id=scene_id
        self.fallback=override if override!="auto" else self.room.default_style
        initial=Choice(self.fallback,"вход в сцену")
        self.current=ContextVar("current_acting_"+self.room.id,default=initial)
        self.engines=stage.dialogue_engines(workplace)
        app=self.app=stage.new_bot()
        app.persona=SimpleNamespace(reply=self.reply,PersonaError=stage.rules.PersonaError)
        app.OPENING=stage.lines[self.fallback]["text"]
        adapter=self
        base=app.Pilot

        class WorkspacePilot(base):
            def handle(self, message):
                token=adapter.current.set(initial)
                try: return super().handle(message)
                finally: adapter.current.reset(token)

            def _respond(self, fmt, answer, dest, work):
                choice=adapter.current.get()
                if fmt=="text" or choice.guard:
                    # Text is explicit in an approved group. A boundary
                    # rejection cannot be forced through a media command.
                    return self.api.call("sendMessage",{**dest,"text":answer})
                if adapter.actor is not None:
                    state=delivery(answer,choice.voice_hint,choice.mode)
                    try:
                        raw=work/"actor.wav"
                        adapter.actor.synthesize(answer,raw,state=state)
                        if fmt=="circle":
                            # The waveform drives both the mouth and the soundtrack.
                            # Release the actor's VRAM for Blender on small GPUs.
                            adapter.actor.close()
                            path=work/"actor.mp4"
                            app.video_note(raw,path)
                            upload=("sendVideoNote","video_note",path,"video/mp4",dest)
                        else:
                            path=work/"actor.ogg"
                            app.voice_message(raw,path)
                            upload=("sendVoice","voice",path,"audio/ogg",dest)
                    except (VoiceUnavailable,app.MediaError,OSError):
                        return self.api.call("sendMessage",{**dest,"text":answer})
                    return self.api.upload(*upload)  # ambiguous send is never retried
                if (fmt=="circle" and self.config.role=="strict"
                        and (os.getenv("SPEECHKIT_VOICE","").strip() or "kirill")=="kirill"
                        and answer==stage.lines[choice.mode]["text"]):
                    return self.api.upload("sendVideoNote","video_note",stage.stocks[choice.mode],"video/mp4",dest)
                return super()._respond(fmt,answer,dest,work)

        def render(audio, output):
            try:
                stage.picture.video_note(audio,output,mode=adapter.current.get().mode)
            except stage.picture.PerformanceError:
                raise app.MediaError("Staged avatar unavailable.") from None

        app.Pilot=WorkspacePilot
        app.video_note=render

    def reply(self, text, history, *, flash=None):
        # Keep persona boundaries, but don't treat requests for an event or an
        # old observation as requests for the character's secret identity.
        guard=dialogue_v2.classify_guard(self.stage.rules,text)
        choice=decide(text,history,self.stage.rules,self.room.default_style,self.override,
                      checked_guard=guard)
        if self.actor is not None and not choice.guard:
            hint=hint_for(text)
            if choice.beat:
                if choice.beat.kind in {"plain","explain","admit","yield"}: hint="straight"
                elif choice.beat.playful: hint="dry-play"
            choice=replace(choice,voice_hint=hint)
        self.current.set(choice)
        options = {"flash": flash} if flash is not None else {}
        return dialogue_v2.reply(self.engines[choice.mode],text,history,choice,offline=self.offline,
                                 catalog=self.catalog,scene_id=self.scene_id,**options)
