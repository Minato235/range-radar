"""Read and index the local Markdown Knowledge Base for any frontend."""

from dataclasses import dataclass
from pathlib import Path
import re
from urllib.parse import urlencode


DOCS_DIR = Path(__file__).resolve().parent / "docs"
DOCUMENT_IDS = ("glossary", "methodology", "trading_rules", "research", "architecture", "changelog")
SECTION_HEADING = re.compile(r"^## (.+)$", re.MULTILINE)
MARKDOWN_LINK = re.compile(r"\[([^\]\n]+)\]\(([\w./#-]+)\)")


def section_id(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def learn_url(document: str, section: str = "") -> str:
    params = {"learn": document}
    if section:
        params["section"] = section
    return "?" + urlencode(params)


@dataclass(frozen=True)
class Section:
    title: str
    markdown: str

    @property
    def definition(self) -> str:
        return " ".join(self.markdown.split("\n\n", 1)[0].split())


@dataclass(frozen=True)
class Document:
    title: str
    markdown: str
    sections: dict[str, Section]


def load_documents() -> dict[str, Document]:
    documents = {}
    for key in DOCUMENT_IDS:
        title, _, markdown = (DOCS_DIR / f"{key}.md").read_text(encoding="utf-8").partition("\n")
        sections = {}
        headings = list(SECTION_HEADING.finditer(markdown))
        for i, heading in enumerate(headings):
            name = heading[1]
            end = headings[i + 1].start() if i + 1 < len(headings) else len(markdown)
            slug = section_id(name)
            if slug in sections:
                raise ValueError(f"Duplicate section {slug!r} in {key}.md")
            sections[slug] = Section(name, markdown[heading.end():end].strip())
        documents[key] = Document(title.removeprefix("# "), markdown.strip(), sections)
    return documents


def dashboard_markdown(markdown: str) -> str:
    """Route document cross-references through Learn instead of raw file paths."""
    def replace(match: re.Match) -> str:
        label, target = match.groups()
        path, _, section = target.partition("#")
        if path.endswith(".md") and path[:-3] in DOCUMENT_IDS:
            return f"[{label}]({learn_url(path[:-3], section)})"
        if path.startswith("../") and path.endswith(".py"):
            # Repository source references work in Markdown readers, but the local
            # dashboard does not serve source files.
            return f"`{label}`"
        return match[0]

    return MARKDOWN_LINK.sub(replace, markdown)
