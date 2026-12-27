"""How the investigation skills recognise POST.md, the file that investigation-publish keeps (before, PUBLISH.md). Standard library only.
The same file is in every investigation skill that has scripts.

POST.md is made from the draft, so it is never evidence: reading it as a source would let the story confirm itself.
"""
import re
from pathlib import Path

NAME, OLD_NAME = "POST.md", "PUBLISH.md"
KIND = "post made from the draft"


def is_post(folder, rel):
    """Only in the root and with its eight sections: a post.md saved from social media, or somebody's own notes, is a source"""
    p = Path(folder) / rel
    if "/" in rel or rel.lower() not in (NAME.lower(), OLD_NAME.lower()) or not p.is_file():
        return False
    t = p.read_text("utf-8-sig", "replace")
    return all(re.search(rf"^## {n}\b", t, re.M) for n in range(1, 9))
