"""How the investigation skills recognise the working files of the folder: README.md, AGENTS.md, CLAUDE.md, TODO.md, the list of petitions, derechos_de_peticion/TODO.md, and the log and the discards of the web search. Standard library only.
The same file is in every investigation skill that has a scanner.

They say what the investigation is, how to work in it and what is left to do. README.md is made from the plan: read as a source, a hypothesis would confirm itself.
news_and_web_pages/search/SEARCH.md lists what the web search of investigation-plan found, and search/set_aside/ holds what investigation-context read and discarded.
"""

KIND = "working file, not a source"
NAMES = {"readme.md", "agents.md", "claude.md", "todo.md", "derechos_de_peticion/todo.md", "news_and_web_pages/search/search.md"}
ASIDE = "news_and_web_pages/search/set_aside/"


def is_desk(rel):
    """Only in the root, the list of petitions and the search log in their folders, and what was set aside: a README.md that came with a dataset or a reply is a source"""
    return rel.lower() in NAMES or rel.lower().startswith(ASIDE)
