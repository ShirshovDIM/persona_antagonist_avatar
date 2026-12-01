"""Telegram DM. Only launch/serve start polling. Owner provisioning and checks are local."""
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

from avatar.private_service import BASE, BOT_FILE, VOICE_FILE, OWNER_FILE, exclusive, read_key, run_service, status
from avatar.owner_access import OwnerAccess, AccessError
from avatar.v3 import DEFAULT_V3
from avatar.yandex_flash import FlashConfig, FlashError
from avatar.voice_samples import VoiceSamples
from avatar.qwen_voice import select_config, VoiceUnavailable

HERE=Path(__file__).resolve()
EXPECTED=os.getenv("ANTAGONIST_BOT_USERNAME","").strip().lstrip("@")


def flash_settings(parser, args):
    enabled = args.action == "flash-probe" or args.private_llm == "alice-flash"
    if not enabled:
        if args.flash_folder_id or args.flash_key_file:
            parser.error("Flash settings require flash-probe or --private-llm alice-flash.")
        return None
    if args.action not in {"launch", "serve", "worker", "flash-probe"}:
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
    p.add_argument("action",choices=("check","launch","serve","status","stop","flash-probe","worker",
                                    "owner-link","owner-renew","owner-revoke","show-on","show-off"))
    p.add_argument("--access",choices=("auto","owner","session"),default="auto",
                   help="Use the provisioned owner grant if present; owner never issues a ticket on startup")
    p.add_argument("--confirm",action="store_true",help="Explicit local confirmation of owner-renew or owner-revoke")
    p.add_argument("--v3",type=Path,default=DEFAULT_V3)
    p.add_argument("--stock-dir",type=Path,help="Operator-local directory with the approved video media")
    p.add_argument("--bot-file",type=Path,default=BOT_FILE)
    p.add_argument("--voice-file",type=Path,default=VOICE_FILE)
    p.add_argument("--voice-provider",choices=("auto","qwen","speechkit"),default="auto",
                   help="Auto uses the locally installed Qwen actor if configured, otherwise SpeechKit")
    p.add_argument("--qwen-config",type=Path,help="Trusted operator-local JSON: Base weights and original actor references")
    p.add_argument("--voice-samples",type=Path,help="Optional local Ogg/Opus listening pack; enables /voices in the paired DM without calling a TTS")
    p.add_argument("--username",default=EXPECTED,help="Username of your bot, or ANTAGONIST_BOT_USERNAME")
    p.add_argument("--llm-url",help="Existing loopback-only OpenAI-compatible endpoint")
    p.add_argument("--llm-model",help="Exact local chat model ID")
    p.add_argument("--private-llm",choices=("local","alice-flash"),default="local",
                   help="Opt-in paid Flash mode for the paired private session only")
    p.add_argument("--flash-folder-id",help="Yandex Cloud folder ID")
    p.add_argument("--flash-key-file",type=Path,help="Absolute path to a separate AI Studio key file")
    a=p.parse_args()
    if a.action in {"show-on","show-off"}:
        from avatar.presentation import ShowStore
        bot_id=int(read_key(a.bot_file,bot=True).split(":",1)[0])
        show=ShowStore(OwnerAccess.open(OWNER_FILE,bot_id))
        if a.action=="show-on":
            show.arm()
            print("Presentation authorised until stopped. Only the bound owner can attach one group with /group.")
        else:
            show.end()
            print("Presentation disabled. Owner DM unchanged.")
        return 0
    if a.action in {"owner-link","owner-renew","owner-revoke"}:
        if not re.fullmatch(r"[A-Za-z0-9_]{5,32}",a.username):p.error("Provide your bot's username without @.")
        if a.action!="owner-link" and not a.confirm:p.error("This changes private access; supply --confirm.")
        bot_id=int(read_key(a.bot_file,bot=True).split(":",1)[0])
        if a.action=="owner-link":
            grant=OwnerAccess.initialize(OWNER_FILE,bot_id)
        else:
            grant=OwnerAccess.open(OWNER_FILE,bot_id)
            if a.action=="owner-revoke":
                grant.revoke();print("Owner access revoked. No invitation is active.");return 0
            grant.renew()
        if grant.phase()=="locked":
            print("Owner access is revoked. No invitation. Use owner-renew to enrol again.");return 1
        ticket=grant.invitation()
        print("One-time private owner confirmation (do not forward):" if ticket else "Already bound; ordinary DM:")
        print("https://t.me/"+a.username+("?start="+ticket if ticket else ""));return 0
    if a.confirm:p.error("--confirm only applies to owner-renew or owner-revoke.")
    if a.stock_dir:
        if not a.stock_dir.is_dir():p.error("Stock directory not found.")
        os.environ["ANTAGONIST_STOCK_DIR"]=str(a.stock_dir.resolve())
    managing=a.action in {"launch","serve","worker","check"}
    # A provisioned installation must not silently reopen time-limited/group access
    # if someone removes/damages just the grant. Owner startup itself never enrols.
    permanent=a.access=="owner" or (a.access=="auto" and OWNER_FILE.parent.exists())
    if managing and a.access=="session" and OWNER_FILE.parent.exists():
        p.error("This state directory is reserved for the owner. Use a separate state directory for a pilot.")
    if a.action=="serve" and not permanent:p.error("Foreground serve requires provisioned owner access.")
    if managing and permanent:
        bot_id=int(read_key(a.bot_file,bot=True).split(":",1)[0])
        OwnerAccess.open(OWNER_FILE,bot_id)
    if a.qwen_config and a.voice_provider=="speechkit":p.error("--qwen-config conflicts with --voice-provider speechkit.")
    actor_config=None
    if managing:
        try:actor_config=select_config(a.voice_provider,a.qwen_config)
        except VoiceUnavailable as exc:p.error(str(exc))
    samples=None
    if a.voice_samples is not None:
        if not managing:
            p.error("--voice-samples is a private-pilot option.")
        try: samples=VoiceSamples(a.voice_samples)
        except (ValueError,OSError): p.error("The voice sample pack is missing or invalid.")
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
        print("Private DM ready locally. Access:", "owner" if permanent else "session", "Voice:",
              f"qwen-local ({actor_config.actor_id}; six performances)" if actor_config else "speechkit",
              ". No Telegram calls or paid requests.");return 0
    if a.action=="status":
        st=status();print(json.dumps(st if st else {"phase":"not-started"}));return 0
    if a.action=="stop":
        st=status()
        if st.get("phase") not in {"starting","ready","paired","reconnecting"}:
            print("Private pilot is not marked active.");return 0
        (BASE/"stop.request").write_text(st["run"],encoding="ascii")
        print("Shutdown requested.");return 0
    if not re.fullmatch(r"[A-Za-z0-9_]{5,32}",a.username):p.error("Provide your bot's username without @.")
    if a.action in {"worker","serve"}:
        if a.action=="serve":
            run=secrets.token_hex(12);secret=None
            if a.llm_url:
                os.environ["ANTAGONIST_LLM_BASE_URL"]=a.llm_url;os.environ["ANTAGONIST_LLM_MODEL"]=a.llm_model
        else:
            run=os.environ.pop("FB_DM_RUN",""); secret=os.environ.pop("FB_DM_INVITE_HASH","")
            if not re.fullmatch(r"[0-9a-f]{24}",run) or (bool(secret) if permanent else not re.fullmatch(r"[0-9a-f]{64}",secret)):
                p.error("Use launch, not worker.")
        return run_service(run,secret or None,a.v3,a.bot_file,a.voice_file,a.username,flash_config=flash,
                           voice_samples=samples,actor_config=actor_config,owner_file=OWNER_FILE if permanent else None)
    try:
        with exclusive():pass
    except OSError:p.error("Another private pilot is already running; not replacing it.")
    code=None if permanent else secrets.token_urlsafe(24);run=secrets.token_hex(12)
    env=dict(os.environ,FB_DM_RUN=run,PYTHONIOENCODING="utf-8",PYTHONDONTWRITEBYTECODE="1")
    env.pop("FB_DM_INVITE_HASH",None)
    if code is not None:env["FB_DM_INVITE_HASH"]=hashlib.sha256(code.encode("ascii")).hexdigest()
    for key in ("TELEGRAM_BOT_TOKEN","SPEECHKIT_API_KEY"):env.pop(key,None)
    if a.llm_url:
        env["ANTAGONIST_LLM_BASE_URL"]=a.llm_url;env["ANTAGONIST_LLM_MODEL"]=a.llm_model
    kwargs={}
    if os.name=="nt":
        si=subprocess.STARTUPINFO();si.dwFlags|=subprocess.STARTF_USESHOWWINDOW;si.wShowWindow=subprocess.SW_HIDE
        kwargs={"startupinfo":si,"creationflags":subprocess.CREATE_NO_WINDOW|subprocess.CREATE_NEW_PROCESS_GROUP}
    else:kwargs={"start_new_session":True}
    args=[sys.executable,"-B","-X","utf8",str(HERE),"worker","--v3",str(a.v3.resolve()),
          "--bot-file",str(a.bot_file.resolve()),"--voice-file",str(a.voice_file.resolve()),"--username",a.username,
          "--access","owner" if permanent else "session"]
    args+=(["--voice-provider","qwen","--qwen-config",str(actor_config.file)] if actor_config else ["--voice-provider","speechkit"])
    if samples is not None:
        args+=["--voice-samples",str(samples.directory)]
    if flash is not None:
        args+=["--private-llm","alice-flash","--flash-folder-id",flash.folder_id,"--flash-key-file",str(flash.key_file)]
    with open(os.devnull,"rb") as inp, open(os.devnull,"wb") as sink:
        child=subprocess.Popen(args,
              cwd=HERE.parent,env=env,stdin=inp,stdout=sink,stderr=sink,close_fds=True,**kwargs)
    # Do not release a link until the API identity and the first real poll have succeeded.
    deadline=time.monotonic()+40
    while time.monotonic()<deadline:
        state=status()
        if state.get("run")==run and state.get("phase") in {"ready","paired"}:
            if permanent:
                print("Online. Persistent owner-only DM verified:", "https://t.me/"+state["username"]);return 0
            print("Online. Single-use private invitation (30 minutes; do not forward):",flush=True)
            print("https://t.me/"+state["username"]+"?start="+code,flush=True)
            return 0
        if child.poll() is not None:
            reason=state.get("reason","another-instance-or-startup-failed") if state.get("run")==run else "startup-failed"
            print("Not started:",reason);return 1
        time.sleep(.25)
    if permanent:
        print("Not yet confirmed online; owner service left reconnecting. Check status.");return 1
    (BASE/"stop.request").write_text(run,encoding="ascii")
    print("Timed out without a confirmed Telegram poll; requested shutdown.");return 1

if __name__=="__main__":
    try:raise SystemExit(main())
    except FlashError as exc:
        print("Flash:",str(exc));raise SystemExit(1)
    except AccessError as exc:
        print("Private access:",str(exc));raise SystemExit(1)
    except (OSError,ValueError,RuntimeError) as exc:
        print("Private pilot failed:",type(exc).__name__);raise SystemExit(1)
