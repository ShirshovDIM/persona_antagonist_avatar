"""One local v3 installation. No copying source assets, no network during import."""
import importlib
import importlib.util
import json
import sys
from pathlib import Path
from uuid import uuid4

from .workplace import MODES, ROOT

DEFAULT_V3 = ROOT.parent/"antagonist-b-performance-v3"


def isolated(name, path):
    """Under its own module name: immutable prompts per style, never swapped per message."""
    key = "_fb_avatar_"+name+"_"+uuid4().hex
    spec = importlib.util.spec_from_file_location(key,path)
    if not spec or not spec.loader: raise ValueError("Could not load v3 module")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[key] = mod
    try: spec.loader.exec_module(mod)
    except BaseException:
        sys.modules.pop(key,None)
        raise
    return mod


class Stage:
    def __init__(self, root=DEFAULT_V3):
        self.root=Path(root).resolve()
        self.pilot=self.root/"pilot"
        source=self.root/"src"
        for f in (self.pilot/"bot.py",self.pilot/"persona.py",source/"render_reply.py",
                  self.root/"directions.json",self.root/"source"/"Antagonist_B.blend"):
            if not f.is_file(): raise ValueError(f"Incomplete v3, missing {f.name}; set --v3")
        # v3 uses flat module imports. Reuse its actual modules and reject a cached
        # module of the same name coming from another installation.
        for name,base in (("persona",self.pilot),("media_tools",self.pilot),("tts",self.pilot),
                          ("telegram_api",self.pilot),("render_reply",source),("export_video",source)):
            if name in sys.modules and Path(getattr(sys.modules[name],"__file__","") or ".").resolve() != (base/(name+".py")).resolve():
                raise ValueError(f"Module name already in use: {name}; launch in a clean process")
        for folder in (str(source),str(self.pilot)):
            if folder in sys.path: sys.path.remove(folder)
            sys.path.insert(0,folder)
        # v3 is the read-only source. Both the studio and the live path use the
        # same subdued lower-face rig, not old video with a new audio track.
        from performance_rev2.overlay import make_renderer, stock_paths
        self.picture=make_renderer(self.root)
        self.rules=importlib.import_module("persona")
        self.lines=json.loads((self.root/"directions.json").read_text(encoding="utf-8"))
        if set(self.lines)!=set(MODES): raise ValueError("Unknown v3 acting modes")
        self.stocks=stock_paths(self.root)
        if any(not p.is_file() or p.stat().st_size < 9000 for p in self.stocks.values()):
            raise ValueError("A stock video note is missing; set ANTAGONIST_STOCK_DIR")

    def dialogue_engines(self, workplace):
        out={}
        for mode in MODES:
            eng=isolated("persona_"+mode,self.pilot/"persona.py")
            # v3 handles this exception in its original bot.handle.
            eng.PersonaError=self.rules.PersonaError
            eng.SYSTEM=workplace.core+"\n\nМанера этого ответа: "+workplace.styles[mode]
            out[mode]=eng
        return out

    def new_bot(self): return isolated("bot",self.pilot/"bot.py")

    def studio(self, room, mode, audio=None, output=None, *, size=384, samples=6):
        if mode not in MODES: raise ValueError("Unknown v3 acting mode")
        if audio is None and output is None:
            room.require("stock")
            return self.stocks[mode]
        room.require("render")
        if audio is None or output is None: raise ValueError("Supply both --audio and --out")
        out=Path(output).resolve()
        if out.suffix.lower()!=".mp4" or out.is_relative_to(self.root) or out.is_relative_to(ROOT/"personas") or out.is_relative_to(ROOT/"workspaces"):
            raise ValueError("Use a new .mp4 outside v3 and outside the persona/workspace cards")
        self.picture.video_note(Path(audio),out,mode=mode,resolution=size,samples=samples)
        return out
