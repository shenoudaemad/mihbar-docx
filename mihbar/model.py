"""Document model: what a DOCX means once the XML has been read."""
from dataclasses import dataclass, field


@dataclass
class RunStyle:
    family: str = "Noto Naskh Arabic"
    size: float = 12.0
    bold: bool = False
    italic: bool = False
    underline: bool = False
    color: tuple = (0, 0, 0)
    rtl: bool = False

    def key(self):
        return (self.family, round(self.size, 2), self.bold, self.italic,
                self.underline, self.color, self.rtl)


@dataclass
class ParaStyle:
    align: str = "start"          # start|end|left|right|center|justify
    bidi: bool = False
    space_before: float = 0.0
    space_after: float = 0.0
    line_spacing: float = 1.0
    line_spacing_exact: float = 0.0
    indent_start: float = 0.0
    indent_end: float = 0.0
    first_line: float = 0.0
    style_id: str = ""
    keep_next: bool = False


@dataclass
class Run:
    text: str
    style: RunStyle


@dataclass
class Numbering:
    num_id: int
    level: int
    label: str = ""
    fmt: str = "bullet"


@dataclass
class Paragraph:
    runs: list = field(default_factory=list)
    style: ParaStyle = field(default_factory=ParaStyle)
    numbering: Numbering = None

    def text(self):
        return "".join(r.text for r in self.runs)


@dataclass
class Cell:
    blocks: list = field(default_factory=list)
    span: int = 1
    width: float = 0.0
    background: tuple = None
    valign: str = "top"
    borders: dict = field(default_factory=dict)


@dataclass
class Table:
    rows: list = field(default_factory=list)     # list[list[Cell]]
    widths: list = field(default_factory=list)   # column widths in pt
    bidi_visual: bool = False
    borders: dict = field(default_factory=dict)
    header_rows: int = 0
    align: str = "start"


@dataclass
class Section:
    page_width: float = 595.276
    page_height: float = 841.89
    margin_top: float = 72.0
    margin_bottom: float = 72.0
    margin_left: float = 72.0
    margin_right: float = 72.0
    bidi: bool = False


@dataclass
class Document:
    blocks: list = field(default_factory=list)
    section: Section = field(default_factory=Section)
    default_style: RunStyle = field(default_factory=RunStyle)
    title: str = ""
    author: str = ""
    source: str = ""
