"""Check public sources and the single reviewed intro. Does not inspect Git history or print matches."""
import ast
import hashlib
from pathlib import Path
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
ROOT_FILES={".env.example",".gitignore",".gitattributes","AGENTS.md","README.md","SECURITY.md",
            "app.py","preview.py","private_chat.py","requirements.txt"}
DIRECTORIES={".github","avatar","docs","editorial","godot_demo","performance_rev2","personas",
             "tests","tests_runtime","third_party","tools","workspaces"}
SUFFIXES={".md",".py",".json",".txt",".yaml",".yml"}
GODOT_SUFFIXES={".godot",".tscn",".gd",".gdshader",".uid",".cmd"}
GODOT_LOCAL={f"godot_demo/{name}" for name in (".godot","art_local","build","evidence")}
INTRO="docs/media/antagonist-intro.mp4"
INTRO_HASH="f2202dc63221699fc1a476923286b6b00a0fe76ade844a6383ed1493533b7c1f"
TESTER_CAPTION="docs/testers/message.ru.txt"
CONTACT_PAGES={TESTER_CAPTION,"docs/testers/README.md","README.md"}
PUBLIC_HANDLE="Antagonist" "FBBot"
SKIP_DIRS={".git",".venv","venv","__pycache__",".pytest_cache",".mypy_cache"}
NEVER={".secrets","author-only","thoughts","stock","assets","work","logs",
       "captures","recordings","status.json","stop.request"}
PRIVATE_TEXT = (
    ("likely Telegram token", re.compile(r"(?<!\w)\d{6,14}:[A-Za-z0-9_-]{30,}(?!\w)")),
    ("private Telegram link", re.compile(r"(?i)https?://t\.me/[a-z0-9_]+\?start=[a-z0-9_-]{12,}")),
    ("likely API token", re.compile(r"(?i)(?:gh[pousr]_|github_pat_|sk-[a-z]+-|AQVN)[a-z0-9_-]{23,}")),
    ("private key", re.compile(r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----")),
    ("local original workspace path", re.compile(r"(?i)(?<!\w)[a-z]:[/\\]+(?:dev|users[/\\]+dbezu)(?=[/\\])")),
    ("original operator setting", re.compile("Antagonist" "FBBot|harness-local-" "qwen35-4b",re.I)),
    ("private token file name", re.compile(r"(?i)(?:tg_bot|tts)_api"+r"key\.txt")),
    ("chat transcript timestamp", re.compile(r"(?m)^\[\d{2}\.\d{2}\.\d{4}\s+\d{2}:\d{2}\]")),
)
REQUIRED={
    INTRO,TESTER_CAPTION,"godot_demo/export_presets.cfg",
    "preview.py","README.md","requirements.txt",
    "editorial/memory/world_core.json","editorial/memory/character_public.json",
    "editorial/memory/acting.json","editorial/memory/scenes.json",
    "third_party/persona-workplace-template/LICENSE","third_party/persona-workplace-template/NOTICE.md",
}


def _ignored_demo_outputs(root):
    """Ignore staged art/cache only if ignored by Git and absent from its index."""
    if not (root/".git").exists():
        return set()
    candidates = sorted(GODOT_LOCAL)
    def run(*args):
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                              encoding="utf-8", timeout=5, check=False)
    try:
        tracked = run("ls-files", "--", *candidates)
        ignored = run("check-ignore", "--", *(p + "/" for p in candidates))
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        return set()
    if tracked.returncode != 0 or ignored.returncode not in (0, 1):
        return set()
    paths = tracked.stdout.splitlines()
    return {p.rstrip("/") for p in ignored.stdout.splitlines()
            if not any(entry == p.rstrip("/") or entry.startswith(p.rstrip("/") + "/") for entry in paths)}


def scan(root):
    root=Path(root).resolve()
    errors=[]
    inspected=set()
    local_demo=_ignored_demo_outputs(root)
    def visit(folder):
        for item in sorted(folder.iterdir()):
            rel=item.relative_to(root);name=rel.as_posix()
            if item.is_symlink():
                errors.append((name,"links are not source files")); continue
            if item.is_dir():
                if item.name in SKIP_DIRS:continue
                if name in local_demo:continue
                if name in GODOT_LOCAL:
                    errors.append((name,"Godot art, cache or evidence is not source"));continue
                if item.name.casefold() in NEVER or rel.parts[0] not in DIRECTORIES:
                    errors.append((name,"non-release directory"));continue
                visit(item)
                continue
            if name==INTRO:
                # Only this exact, reviewed cut may ship. Never whitelist MP4s in general.
                if item.stat().st_size > 8*1024**2 or hashlib.sha256(item.read_bytes()).hexdigest()!=INTRO_HASH:
                    errors.append((name,"unreviewed intro bytes"));continue
                inspected.add(name);continue
            if (rel.name.casefold() in NEVER or (len(rel.parts)==1 and rel.name not in ROOT_FILES)
                    or (len(rel.parts)>1 and (rel.parts[0] not in DIRECTORIES
                        or (item.suffix not in SUFFIXES and item.name!="LICENSE"
                            and name!="godot_demo/export_presets.cfg"
                            and not (rel.parts[0]=="godot_demo" and item.suffix in GODOT_SUFFIXES))))):
                errors.append((name,"non-release file"));continue
            try:
                if item.stat().st_size>256*1024:
                    errors.append((name,"source file too large"));continue
                text=item.read_text(encoding="utf-8-sig")
            except (OSError,UnicodeError):
                errors.append((name,"not readable UTF-8 source"));continue
            if "\0" in text:
                errors.append((name,"not a plain text file"));continue
            inspected.add(name)
            for description,pattern in PRIVATE_TEXT:
                # The contact card is public. Invite payloads, token patterns and local model
                # settings are still checked; nothing changes for operator code or other files.
                sample=text.replace(PUBLIC_HANDLE,"public_bot") if name in CONTACT_PAGES and description=="original operator setting" else text
                if pattern.search(sample):
                    errors.append((name,description))
            if item.suffix==".py":
                try:ast.parse(text,filename=name)
                except SyntaxError:errors.append((name,"invalid Python syntax"))
    visit(root)
    errors.extend((n,"required file missing") for n in sorted(REQUIRED-inspected))
    return len(inspected),errors


def main():
    count,errors=scan(ROOT)
    for path,reason in errors:
        print(f"{path}: {reason}",file=sys.stderr)
    print(f"Release files checked: {count}. Findings: {len(errors)}. Git history not checked.")
    return int(bool(errors))


if __name__=="__main__":
    raise SystemExit(main())
