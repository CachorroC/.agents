#!/usr/bin/env python3
"""Leaves a folder ready for an investigation. Standard library only; safe to run again.

  setup_folder.py <folder>

Creates what is missing: the folders, .gitignore, AGENTS.md, CLAUDE.md, TODO.md and the git repository.
Never overwrites, moves or deletes a file. The only file it adds to is .gitignore. It makes no commit.
"""
import shutil, subprocess, sys
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / "assets"
# the same list as MAP in investigation-context/scripts/folder_map.py, and the tree in assets/AGENTS.md
MAP = ["derechos_de_peticion", "respuestas_de_entidades", "media/fotos", "media/videos", "media/audios", "media/maps", "data/raw", "interviews/raw", "interviews/transcripts",
       "fieldwork", "news_and_web_pages", "news_and_web_pages/search", "documentos_tecnicos", "leyes_y_sentencias", "notas", "secop", "species"]
IGNORE = ["**/fotos/", "**/videos/"]
COPIES = ["AGENTS.md", "CLAUDE.md", "TODO.md"]
CODE = ["package.json", "pyproject.toml", "Cargo.toml", "go.mod", "SKILL.md"]
SIGNS = ["PLAN.md", "investigation-plan.md", "CONTEXT.md", "PETITIONS.md", "REQUESTS.md", "DRAFT.md"]


def git(folder, *args):
    try:
        return subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True)
    except FileNotFoundError:
        return None


def refuse(folder):
    if not folder.is_dir():
        return "it isn't a folder"
    if folder in (Path.home().resolve(), Path(folder.anchor)):
        return "it is the home or the root folder of the computer"
    code = [x for x in CODE if (folder / x).exists()]
    if code:
        return f"it holds code or a skill ({', '.join(code)})"
    inside = [d.name for d in sorted(folder.iterdir()) if d.is_dir() and not d.name.startswith(".") and (d / "PLAN.md").is_file()]
    if inside and not any((folder / x).exists() for x in SIGNS):
        return f"it is the folder that contains other investigations ({', '.join(inside)}). Each one needs its own folder"
    return None


def repository(folder):
    """Lines about git. Starts a repository only if this folder isn't already kept by one"""
    r = git(folder, "rev-parse", "--show-toplevel")
    if r is None:
        return ["GIT: not installed, so no repository was started"]
    out, top = [], Path(r.stdout.strip()).resolve() if r.returncode == 0 else None
    if top and top != folder:
        rel = folder.relative_to(top).as_posix() if folder.is_relative_to(top) else folder.name
        if git(folder, "ls-files", "--", ".").stdout.strip():
            out.append(f"GIT: the repository {top} already keeps files of this folder, so none was started here")
        else:
            hidden = git(top, "check-ignore", "-q", rel).returncode == 0
            top = None
            out.append("GIT: this folder is inside another repository, and has its own" + ("" if hidden else f". To keep them apart, the other one needs this line in its .gitignore: /{rel}/"))
    if top is None:
        r = git(folder, "init", "--quiet")
        out.insert(0, "GIT: repository started, with no commit" if r.returncode == 0 else f"GIT: could not start a repository: {r.stderr.strip()}")
    r = git(folder, "ls-files", "-ci", "--exclude-standard")
    kept = [x for x in r.stdout.splitlines() if x] if r.returncode == 0 else []
    if kept:
        out.append(f"GIT: {len(kept)} files are ignored now but were committed before, so git still keeps them: {', '.join(kept[:5])}{'...' if len(kept) > 5 else ''}")
    return out


def main(folder):
    why = refuse(folder)
    if why:
        sys.exit(f"NOTHING WAS CREATED: {folder}: {why}")
    old = [x for x in SIGNS if (folder / x).exists()]
    print(f"EXISTING investigation ({', '.join(old)})" if old else "NEW investigation")

    clash = [x for x in MAP if any((folder / y).exists() and not (folder / y).is_dir() for y in (x, x.split("/")[0]))]
    made = [x for x in MAP if x not in clash and not (folder / x).is_dir()]
    for x in made:
        (folder / x).mkdir(parents=True, exist_ok=True)
    print("FOLDERS: " + (f"created {', '.join(made)}" if made else "nothing to create"))
    if clash:
        print(f"NOT CREATED, there is a file with that name: {', '.join(clash)}")

    f = folder / ".gitignore"
    was = f.read_text("utf-8") if f.exists() else ""
    add = [x for x in IGNORE if x not in [l.strip() for l in was.splitlines()]]
    if add:
        f.write_text(was + ("\n" if was and not was.endswith("\n") else "") + "\n".join(add) + "\n", "utf-8")
    print(".gitignore: " + (("added " if was else "created with ") + ", ".join(add) if add else "nothing to add"))

    names = {p.name.lower(): p for p in folder.iterdir()}
    for x in COPIES:
        p = names.get(x.lower())
        if not p:
            shutil.copyfile(ASSETS / x, folder / x)
            print(f"{x}: created")
        elif x == "TODO.md" or p.is_file() and p.read_bytes() == (ASSETS / x).read_bytes():
            print(f"{p.name}: already there")
        elif x == "CLAUDE.md" and "@agents.md" in p.read_text("utf-8", "replace").lower():
            print(f"{p.name}: already there, and it loads AGENTS.md")
        else:
            print(f"{p.name}: KEPT as it was. It differs from {ASSETS / x}")
    for l in repository(folder):
        print(l)
    if "readme.md" not in names:
        print("README.md: missing. It is written after PLAN.md")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] in ("-h", "--help"):
        sys.exit(__doc__)
    main(Path(sys.argv[1]).expanduser().resolve())
