"""Names of the plan and the draft in the investigation skills. Standard library only.
The same file is in every investigation skill that has scripts.

They were investigation-plan.md and investigation-draft.md before. rename() moves an old one to its new name.
PLAN.md and DRAFT.md are common names, so they count only in the root: a plan.md in a subfolder is somebody else's document, and a source.
"""
from pathlib import Path

PLAN, DRAFT = "PLAN.md", "DRAFT.md"
OLD = {"investigation-plan.md": PLAN, "investigation-draft.md": DRAFT}      # old name -> current name
NAMES = {PLAN.lower(), DRAFT.lower(), *OLD}      # in lower case; never evidence


def now(name):
    """Current name of a file recorded under its old one"""
    return OLD.get(name, name)


def path(p):
    """The same path under the current name, when somebody passes the old one of a file already renamed"""
    p = Path(p)
    new = p.with_name(now(p.name))
    return new if not p.exists() and new.exists() else p


def rename(folder):
    for old, new in OLD.items():
        a, b = Path(folder) / old, Path(folder) / new
        if not a.is_file():
            continue
        if b.exists():
            print(f"TWO FILES: {new} is the one in use; {old} is an older one. Tell the user, and don't delete it")
        else:
            a.rename(b)
            print(f"RENAMED: {old} -> {new}, same content")
