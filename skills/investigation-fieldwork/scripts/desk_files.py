"""How the investigation skills recognise the working files of the folder: README.md, AGENTS.md, CLAUDE.md, TODO.md and the list of petitions, derechos_de_peticion/TODO.md. Standard library only.
The same file is in every investigation skill that has a scanner.

They say what the investigation is, how to work in it and what is left to do. README.md is made from the plan: read as a source, a hypothesis would confirm itself.
"""

KIND = "working file, not a source"
NAMES = {"readme.md", "agents.md", "claude.md", "todo.md", "derechos_de_peticion/todo.md"}


def is_desk(rel):
    """Only in the root, and the list of petitions in its folder: a README.md that came with a dataset or a reply is a source"""
    return rel.lower() in NAMES
