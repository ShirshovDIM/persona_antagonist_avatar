"""Personal Telegram pilot. Only launch enables polling; flash-probe is a paid synthetic check."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time

from avatar.private_service import BASE, BOT_FILE, VOICE_FILE, exclusive, read_key, run_service, status
from avatar.v3 import DEFAULT_V3
from avatar.yandex_flash import FlashConfig, FlashError

HERE=Path(__file__).resolve()
EXPECTED=os.getenv("ANTAGONIST_BOT_USERNAME","").strip().lstrip("@")


def flash_settings(parser, args):
    enabled = args.action == "flash-probe" or args.private_llm == "alice-flash"
    if not enabled:
        if args.flash_folder_id or args.flash_key_file:
            parser.error("Flash settings require flash-probe or --private-llm alice-flash.")
        return None
    if args.action not in {"launch", "worker", "flash-probe"}:
        parser.error("Use flash-probe to test Flash without Telegram.")
    if not (args.flash_folder_id and args.flash_key_file):
        parser.error("Supply --flash-folder-id and --flash-key-file.")
    config = FlashConfig(args.flash_folder_id,args.flash_key_file,3 if args.action=="flash-probe" else 40)
    key = config.key_file.resolve()
    if key in {p.resolve() for p in (BOT_FILE,VOICE_FILE,args.bot_file,args.voice_file)}:
        parser.error("Use a separate AI Studio key file, not the Telegram or SpeechKit key.")
    if not key.is_file():
        parser.error("AI Studio key file not found.")
    return FlashConfig(config.folder_id,key,config.request_limit)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("check","launch","status","stop","flash-probe","worker"))
    p.add_argument("--v3",type=Path,default=DEFAULT_V3)
    p.add_argument("--bot-file",type=Path,default=BOT_FILE)
    p.add_argument("--voice-file",type=Path,default=VOICE_FILE)
    p.add_argument("--username",default=EXPECTED,help="Username of your bot, or ANTAGONIST_BOT_USERNAME")
    p.add_argument("--llm-url",help="Existing loopback-only OpenAI-compatible endpoint")
    p.add_argument("--llm-model",help="Exact local chat model ID")
    p.add_argument("--private-llm",choices=("local","alice-flash"),default="local",
                   help="Opt-in paid Flash mode for the paired private session only")
    p.add_argument("--flash-folder-id",help="Yandex Cloud folder ID")
    p.add_argument("--flash-key-file",type=Path,help="Absolute path to a separate AI Studio key file")
    a=p.parse_args()
    flash=flash_settings(p,a)
    if bool(a.llm_url)!=bool(a.llm_model):p.error("Supply both local LLM options or neither.")
    if a.action=="flash-probe":
        from avatar.flash_probe import run_probe
        if a.llm_url:
            os.environ["ANTAGONIST_LLM_BASE_URL"]=a.llm_url
            os.environ["ANTAGONIST_LLM_MODEL"]=a.llm_model
        return run_probe(a.v3,flash,compare_local=bool(a.llm_url))
    if a.action=="check":
        from avatar.workplace import Workplace
        from avatar.v3 import Stage
        from avatar.lore_catalog import load_catalog
        Stage(a.v3); Workplace.load();load_catalog();read_key(a.bot_file,bot=True)
        print("Private pilot ready locally. No Telegram calls or paid requests.");return 0
    if a.action=="status":
        st=status();print(json.dumps(st if st else {"phase":"not-started"}));return 0
    if a.action=="stop":
        st=status()
        if st.get("phase") not in {"starting","ready","paired"}:
            print("Private pilot is not marked active.");return 0
        (BASE/"stop.request").write_text(st["run"],encoding="ascii")
        print("Shutdown requested.");return 0
    if a.action=="worker":
        run=os.environ.pop("FB_DM_RUN",""); secret=os.environ.pop("FB_DM_INVITE_HASH","")
        if not re.fullmatch(r"[0-9a-f]{24}",run) or not re.fullmatch(r"[0-9a-f]{64}",secret):p.error("Use launch, not worker.")
        return run_service(run,secret,a.v3,a.bot_file,a.voice_file,a.username,flash_config=flash)
    if not re.fullmatch(r"[A-Za-z0-9_]{5,32}",a.username):p.error("Provide your bot's username without @.")
    try:
        with exclusive():pass
    except OSError:p.error("Another private pilot is already running; not replacing it.")
    code=secrets.token_urlsafe(24);run=secrets.token_hex(12)
    env=dict(os.environ,FB_DM_RUN=run,FB_DM_INVITE_HASH=hashlib.sha256(code.encode("ascii")).hexdigest(),
             PYTHONIOENCODING="utf-8",PYTHONDONTWRITEBYTECODE="1")
    for key in ("TELEGRAM_BOT_TOKEN","SPEECHKIT_API_KEY"):env.pop(key,None)
    if a.llm_url:
        env["ANTAGONIST_LLM_BASE_URL"]=a.llm_url;env["ANTAGONIST_LLM_MODEL"]=a.llm_model
    kwargs={}
    if os.name=="nt":
        si=subprocess.STARTUPINFO();si.dwFlags|=subprocess.STARTF_USESHOWWINDOW;si.wShowWindow=subprocess.SW_HIDE
        kwargs={"startupinfo":si,"creationflags":subprocess.CREATE_NO_WINDOW|subprocess.CREATE_NEW_PROCESS_GROUP}
    else:kwargs={"start_new_session":True}
    args=[sys.executable,"-B","-X","utf8",str(HERE),"worker","--v3",str(a.v3.resolve()),
          "--bot-file",str(a.bot_file.resolve()),"--voice-file",str(a.voice_file.resolve()),"--username",a.username]
    if flash is not None:
        args+=["--private-llm","alice-flash","--flash-folder-id",flash.folder_id,"--flash-key-file",str(flash.key_file)]
    with open(os.devnull,"rb") as inp, open(os.devnull,"wb") as sink:
        child=subprocess.Popen(args,
              cwd=HERE.parent,env=env,stdin=inp,stdout=sink,stderr=sink,close_fds=True,**kwargs)
    # Do not release a link until the API identity and the first real poll have succeeded.
    deadline=time.monotonic()+40
    while time.monotonic()<deadline:
        state=status()
        if state.get("run")==run and state.get("phase")=="ready":
            print("Online. Single-use private invitation (30 minutes; do not forward):",flush=True)
            print("https://t.me/"+state["username"]+"?start="+code,flush=True)
            return 0
        if child.poll() is not None:
            reason=state.get("reason","another-instance-or-startup-failed") if state.get("run")==run else "startup-failed"
            print("Not started:",reason);return 1
        time.sleep(.25)
    (BASE/"stop.request").write_text(run,encoding="ascii")
    print("Timed out without a confirmed Telegram poll; requested shutdown.");return 1

if __name__=="__main__":
    try:raise SystemExit(main())
    except FlashError as exc:
        print("Flash:",str(exc));raise SystemExit(1)
    except (OSError,ValueError,RuntimeError) as exc:
        print("Private pilot failed:",type(exc).__name__);raise SystemExit(1)
