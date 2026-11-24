"""Fail closed on obvious non-source material. Does not inspect git history or print matches."""
import ast
from pathlib import Path
import re
import sys

ROOT=Path(__file__).resolve().parents[1]
ROOT_FILES={".env.example",".gitignore",".gitattributes","AGENTS.md","README.md","SECURITY.md",
            "app.py","preview.py","private_chat.py","requirements.txt"}
DIRECTORIES={".github","avatar","docs","editorial","performance_rev2","personas",
             "tests","tests_runtime","third_party","tools","workspaces"}
SUFFIXES={".md",".py",".json",".txt",".yaml",".yml"}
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
    "preview.py","README.md","requirements.txt",
    "editorial/memory/world_core.json","editorial/memory/character_public.json",
    "editorial/memory/acting.json","editorial/memory/scenes.json",
    "third_party/persona-workplace-template/LICENSE","third_party/persona-workplace-template/NOTICE.md",
}


def scan(root):
    root=Path(root).resolve()
    errors=[]
    inspected=set()
    def visit(folder):
        for item in sorted(folder.iterdir()):
            rel=item.relative_to(root);name=rel.as_posix()
            if item.is_symlink():
                errors.append((name,"links are not source files")); continue
            if item.is_dir():
                if item.name in SKIP_DIRS:continue
                if item.name.casefold() in NEVER or rel.parts[0] not in DIRECTORIES:
                    errors.append((name,"non-release directory"));continue
                visit(item)
                continue
            if (rel.name.casefold() in NEVER or (len(rel.parts)==1 and rel.name not in ROOT_FILES)
                    or (len(rel.parts)>1 and (rel.parts[0] not in DIRECTORIES
                        or (item.suffix not in SUFFIXES and item.name!="LICENSE")))):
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
                if pattern.search(text):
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
    print(f"Source files checked: {count}. Findings: {len(errors)}. Git history not checked.")
    return int(bool(errors))


if __name__=="__main__":
    raise SystemExit(main())
