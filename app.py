"""Antagonist persona/workspace adapter. Default paths are resolved relative to this file."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

from avatar.workplace import Workplace, MODES, ROOT
from avatar.v3 import Stage, DEFAULT_V3


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--v3",type=Path,default=DEFAULT_V3,help="Trusted path to the performance-v3 release")
    subs=p.add_subparsers(dest="command",required=True)
    subs.add_parser("check",help="Validate cards, occupancy and v3 assets without the network")
    subs.add_parser("demo",help="Synthetic conversation through the real v3 message handler; never sends")
    mem=subs.add_parser("memory",help="Inspect the public catalog; no asset dependencies, accounts or network")
    mem.add_argument("--query",default="");mem.add_argument("--scene",default=None,help="Optional trusted local stage for inspection")
    s=subs.add_parser("rehearse",help="Try a single addressed line offline, without TTS")
    s.add_argument("line"); s.add_argument("--style",choices=("auto",*MODES),default="auto")
    s.add_argument("--scene",default=None,help="Local preview selection, never writable from chat")
    s=subs.add_parser("studio",help="Select an existing take or animate a LOCAL recording")
    s.add_argument("--style",choices=MODES)
    s.add_argument("--audio",type=Path); s.add_argument("--out",type=Path)
    s.add_argument("--size",type=int,default=384); s.add_argument("--samples",type=int,default=6)
    s=subs.add_parser("telegram",help="Use v3's original guarded Telegram pilot")
    g=s.add_mutually_exclusive_group(required=True); g.add_argument("--check",action="store_true")
    g.add_argument("--live",action="store_true",help="Explicit operator action: poll Telegram; generated lines can incur TTS cost")
    s.add_argument("--style",choices=("auto",*MODES),default="auto")
    a=p.parse_args(argv)
    from avatar.lore_catalog import load_catalog
    if a.command=="memory":
        catalog=load_catalog()
        records=(*catalog.match_world(a.query),*catalog.match_public(a.query))
        for record in records:
            print(f"[{record.segment} / {record.id}] {record.text}\n  Источник: {record.source}")
        if not records: print("По этому вопросу нет записи в доступном лоре.")
        scene=catalog.scene_lines(a.scene)
        if scene:
            for note in scene: print(f"[локальная сцена] {note}")
        print(f"Актёрские правила: {len(catalog.acting_lines())}; сценические записи: {len(scene)}. Закрытое досье не загружается.")
        return 0
    workplace=Workplace.load()
    stage=Stage(a.v3)
    if a.command=="check":
        load_catalog()
        subprocess.run([sys.executable,"-B",str(ROOT/"tools/occupancy.py")],check=True)
        print("OK: Антагонист / telegram + studio; каталог памяти и три кружка на месте. Сеть не вызывается.")
    elif a.command=="studio":
        r=workplace.rooms["studio"]
        print(stage.studio(r,a.style or r.default_style,a.audio,a.out,size=a.size,samples=a.samples))
    elif a.command=="demo":
        from avatar.rehearsal import demo
        demo(workplace,stage)
    elif a.command=="rehearse":
        from avatar.rehearsal import Rehearsal
        if not a.line.strip() or len(a.line)>600: p.error("Use 1–600 characters for rehearsal")
        if a.scene is not None and not load_catalog().scene_lines(a.scene):
            p.error("No such local rehearsal scene.")
        run=Rehearsal(workplace,stage,a.style,scene_id=a.scene)
        _,event=run.input("/say@avatar_test "+a.line)
        print(f"[{event['mode']}; {event['reason']}] {event['text']}")
    else:
        from avatar.telegram_room import Binding
        if a.live and ((os.getenv("SPEECHKIT_VOICE","").strip() or "kirill")!=workplace.voice["name"] or
                       os.getenv("ANTAGONIST_VOICE_ROLE","strict")!=workplace.voice["role"]):
            p.error("This edition is configured for kirill/strict; check the voice environment first.")
        app=Binding(workplace,stage,offline=False,override=a.style).app
        old_argv=sys.argv
        try:
            sys.argv=["v3-bot","--live" if a.live else "--check"]
            app.main()
        finally:
            sys.argv=old_argv
    return 0


if __name__=="__main__":
    try: raise SystemExit(main())
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        raise SystemExit(str(exc)) from None
