"""Experiment 4 repo: textkit (a Markdown-to-plain-text renderer and typographic helpers)."""
from edit_types import Repo, Task


def T(s):
    """Build tab-indented source with trailing whitespace from 4-space source with <TRAIL> markers."""
    return s.replace("    ", "\t").replace("<TRAIL>", "   ")


TEXTKIT_INIT = '''"""textkit: Markdown-to-plain-text rendering and typographic helpers."""
from textkit.render import RenderError, RenderOptions, render_email, render_plain
from textkit.typography import slugify, smarten, wrap_text

__version__ = "0.4.2"
'''

# Written with spaces and <TRAIL> markers so editors can't strip them; built into tabs + trailing spaces by T().
TEXTKIT_RENDER = T(r'''"""Render a small subset of Markdown as plain text.

The renderer understands ATX headings, paragraphs, bullet and numbered lists,
block quotes, fenced code blocks, horizontal rules and simple pipe tables.
Inline markup (emphasis, code spans, links and images) is flattened to text.
It isn’t a CommonMark implementation — it’s meant for terminal output, commit
messages and plain-text e-mail, where “good enough and predictable” beats
complete.

Two renderers live here. ``TerminalRenderer`` draws with box characters and
keeps links inline; ``EmailRenderer`` sticks to ASCII decoration and collects
links as numbered footnotes. EmailRenderer began life as a copy of
TerminalRenderer, so a few of their methods are still identical.
"""
import re
from dataclasses import dataclass, field, replace

from textkit.typography import plural, slugify, truncate, wrap_text<TRAIL>

__all__ = [
    "RenderError",
    "RenderOptions",
    "Block",
    "ListItem",
    "parse_blocks",
    "flatten_inline",
    "TerminalRenderer",
    "EmailRenderer",
    "render_plain",
    "render_email",
    "outline",
    "table_of_contents",
    "word_count",
    "excerpt",
    "describe",
]

HEADING_STYLES = ("underline", "upper", "plain")
LINK_STYLES = ("inline", "footnote", "text")

# Block-level patterns. Each is matched against one raw source line.
HEADING_RE = re.compile(r"^(#{1,6})(?:\s+(.*?))?\s*#*\s*$")
FENCE_RE = re.compile(r"^\s{0,3}(`{3,}|~{3,})\s*([\w+-]*)\s*$")
RULE_RE = re.compile(r"^\s{0,3}([-*_])(?:\s*\1){2,}\s*$")
BULLET_RE = re.compile(r"^( *)[-*+]\s+(.*)$")
NUMBERED_RE = re.compile(r"^( *)(\d{1,9})[.)]\s+(.*)$")
TABLE_SEP_RE = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$")

# Inline patterns, applied in the order flatten_inline lists them.
CODE_SPAN_RE = re.compile(r"`([^`]+)`")
IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"([^\"]*)\")?\)")
LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)(?:\s+\"([^\"]*)\")?\)")
AUTOLINK_RE = re.compile(r"<(https?://[^>\s]+)>")
BOLD_RE = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")
ITALIC_RE = re.compile(r"(?<!\w)(\*|_)(?=\S)(.+?)(?<=\S)\1(?!\w)")
STRIKE_RE = re.compile(r"~~(?=\S)(.+?)(?<=\S)~~")
ESCAPE_RE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|~<>])")


class RenderError(ValueError):
    """Raised when a document or an option can’t be rendered."""


@dataclass
class RenderOptions:
    """Settings shared by every renderer.

    ``width`` is the wrap column for prose; code blocks are never wrapped.
    ``bullet`` marks unordered list items (EmailRenderer ignores it and uses
    “*”). ``heading_style`` is one of ``underline``, ``upper`` or ``plain``,
    and ``link_style`` one of ``inline``, ``footnote`` or ``text``.
    ``smart`` turns on curly quotes and dashes in prose.
    """

    width: int = 72
    bullet: str = "•"
    heading_style: str = "underline"
    link_style: str = "inline"
    code_indent: int = 4
    smart: bool = False

    def __post_init__(self):
        if not isinstance(self.width, int) or self.width < 20:<TRAIL>
            raise RenderError(f"width must be a whole number of at least 20 — got {self.width!r}")
        if self.heading_style not in HEADING_STYLES:
            raise RenderError(f"unknown heading style “{self.heading_style}” — expected one of {', '.join(HEADING_STYLES)}")
        if self.link_style not in LINK_STYLES:<TRAIL>
            raise RenderError(f"unknown link style “{self.link_style}” — expected one of {', '.join(LINK_STYLES)}")
        if not self.bullet or len(self.bullet) > 2:
            raise RenderError(f"bullet must be one or two characters — got “{self.bullet}”")
        if not isinstance(self.code_indent, int) or not 0 <= self.code_indent <= 8:<TRAIL>
            raise RenderError(f"code_indent must be between 0 and 8 — got {self.code_indent!r}")<TRAIL>
        if self.smart:<TRAIL>
            raise RenderError("smart typography isn’t wired up yet — leave smart=False for now")

    def narrower(self, by):
        """A copy of these options with the wrap column moved in by ``by``."""
        return replace(self, width=max(20, self.width - by))


@dataclass
class ListItem:
    """One list entry. ``depth`` counts nesting levels from zero."""

    text: str
    depth: int = 0
    ordered: bool = False
    number: int = 0


@dataclass
class Block:
    """A block-level element: its kind, raw source lines and a few extras.

    ``level`` is the heading level, ``info`` the language tag on a code
    fence, ``items`` the entries of a list and ``start`` the 1-based line
    the block starts on.
    """

    kind: str
    lines: list = field(default_factory=list)
    level: int = 0
    info: str = ""
    items: list = field(default_factory=list)
    start: int = 0

    def __repr__(self):
        return f"Block({self.kind!r}, start={self.start}, lines={len(self.lines)}, items={len(self.items)})"


# ---------------------------------------------------------------------------
# Parsing


def _starts_block(line):
    """True when ``line`` opens something other than a paragraph."""
    stripped = line.strip()
    return bool(
        HEADING_RE.match(line)
        or FENCE_RE.match(line)
        or RULE_RE.match(line)
        or stripped.startswith(">")
        or stripped.startswith("|")
        or BULLET_RE.match(line)
        or NUMBERED_RE.match(line)
    )


def _parse_list(lines, i):
    """Collect list items starting at ``lines[i]``; returns ``(items, next_index)``.

    A non-blank line that isn’t an item is a lazy continuation of the item
    above it. Nesting is two spaces per level.
    """
    items = []
    while i < len(lines) and lines[i].strip():
        line = lines[i]
        bullet = BULLET_RE.match(line)
        numbered = NUMBERED_RE.match(line)
        if RULE_RE.match(line) or not (bullet or numbered):
            if not items or RULE_RE.match(line):
                break
            items[-1].text += " " + line.strip()
            i += 1
            continue
        indent = len((bullet or numbered).group(1))<TRAIL>
        if indent % 2:
            raise RenderError(f"line {i + 1}: list item indented by {indent} spaces — nest items in steps of two")<TRAIL>
        if numbered:
            items.append(ListItem(numbered.group(3), indent // 2, True, int(numbered.group(2))))
        else:
            items.append(ListItem(bullet.group(2), indent // 2))
        i += 1
    return items, i


def parse_blocks(text):
    """Split Markdown source into a flat list of :class:`Block` objects.

    Blank lines separate paragraphs, and a line that opens another kind of
    block (a heading, a fence, a list item…) ends the paragraph above it.
    Errors carry the 1-based line number where the problem starts.
    """
    lines = text.expandtabs(4).replace("\r\n", "\n").split("\n")
    blocks = []
    i = 0
    while i < len(lines):
        line = lines[i]
        lineno = i + 1
        stripped = line.strip()
        if not stripped:
            i += 1
            continue

        fence = FENCE_RE.match(line)
        if fence:
            marker, info = fence.group(1), fence.group(2)
            body = []
            i += 1
            while i < len(lines) and lines[i].strip() != marker:
                body.append(lines[i])
                i += 1
            if i >= len(lines):<TRAIL>
                raise RenderError(f"line {lineno}: code fence “{marker}” is never closed — add a closing “{marker}” line")
            blocks.append(Block("code", body, info=info, start=lineno))<TRAIL>
            i += 1
            continue

        heading = HEADING_RE.match(line)
        if heading:
            title = (heading.group(2) or "").strip()
            if not title:<TRAIL>
                raise RenderError(f"line {lineno}: heading “{stripped}” has no text — write a title after the “#”")
            blocks.append(Block("heading", [title], level=len(heading.group(1)), start=lineno))
            i += 1
            continue

        if RULE_RE.match(line):
            blocks.append(Block("rule", start=lineno))
            i += 1
            continue

        if stripped.startswith(">"):
            quoted = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quoted.append(lines[i].strip()[1:].removeprefix(" "))
                i += 1
            blocks.append(Block("quote", quoted, start=lineno))
            continue

        if stripped.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):<TRAIL>
                rows.append(lines[i].strip())
                i += 1
            if len(rows) < 2 or not TABLE_SEP_RE.match(rows[1]):
                raise RenderError(f"line {lineno}: table has no “|---|” row under its header — add one so the columns line up")<TRAIL>
            blocks.append(Block("table", rows, start=lineno))
            continue

        if BULLET_RE.match(line) or NUMBERED_RE.match(line):
            items, i = _parse_list(lines, i)
            blocks.append(Block("list", items=items, start=lineno))
            continue

        para = []
        while i < len(lines) and lines[i].strip() and (not para or not _starts_block(lines[i])):
            para.append(lines[i].strip())
            i += 1
        blocks.append(Block("paragraph", para, start=lineno))
    return blocks


# ---------------------------------------------------------------------------
# Inline markup


def _default_link(text, url, title):
    """Fallback link style: “text (url)”, or just the URL when they match."""
    return text if text == url else f"{text} ({url})"


def _text_only(text, url, title):
    return text


def flatten_inline(text, link=None):
    """Strip inline Markdown from a run of text.

    ``**bold**``, ``*italic*``, ``~~strike~~`` and backtick code lose their
    markers; images become their alt text; links go through
    ``link(text, url, title)``. Backslash escapes are honoured, and nothing
    inside a code span is touched.
    """
    link = link or _default_link
    spans = []

    def stash(value):
        spans.append(value)
        return f"\x00{len(spans) - 1}\x00"

    # Link output is stashed too, so a URL is never mistaken for emphasis.
    text = CODE_SPAN_RE.sub(lambda m: stash(m.group(1)), text)
    text = ESCAPE_RE.sub(lambda m: stash(m.group(1)), text)
    text = IMAGE_RE.sub(lambda m: m.group(1), text)
    text = AUTOLINK_RE.sub(lambda m: stash(link(m.group(1), m.group(1), "")), text)
    text = LINK_RE.sub(lambda m: stash(link(_strip_emphasis(m.group(1)), m.group(2), m.group(3) or "")), text)
    text = _strip_emphasis(text)
    while "\x00" in text:
        text = re.sub(r"\x00(\d+)\x00", lambda m: spans[int(m.group(1))], text)
    return text


def _strip_emphasis(text):
    """Drop bold, italic and strikethrough markers, keeping the text inside."""
    text = BOLD_RE.sub(lambda m: m.group(2), text)
    text = ITALIC_RE.sub(lambda m: m.group(2), text)
    return STRIKE_RE.sub(lambda m: m.group(1), text)


def split_row(row):
    """Split a ``| a | b |`` table row into stripped cell strings."""
    row = row.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|") and not row.endswith("\\|"):
        row = row[:-1]
    return [cell.strip().replace("\\|", "|") for cell in re.split(r"(?<!\\)\|", row)]


def join_cells(cells, widths, gap=2):
    """Left-align cells to their column widths, joined by ``gap`` spaces."""
    return (" " * gap).join(cell.ljust(width) for cell, width in zip(cells, widths)).rstrip()


# ---------------------------------------------------------------------------
# Renderers


class BaseRenderer:
    """Shared plumbing: block dispatch, paragraphs and inline flattening.

    Subclasses provide ``render_<kind>`` for each block kind and may add a
    trailer (EmailRenderer’s link footnotes, for instance).
    """

    name = "base"

    def __init__(self, options=None):
        self.options = options or RenderOptions()

    def reset(self):
        """Forget per-document state before a new render."""

    def render(self, text):
        """Render a whole Markdown document; the result ends with one newline."""
        self.reset()
        out = self.render_blocks(parse_blocks(text))
        out.extend(self.render_trailer())
        body = "\n".join(out).strip("\n")
        return body + "\n" if body else ""

    def render_blocks(self, blocks):
        out = []
        for block in blocks:
            method = getattr(self, "render_" + block.kind, None)
            if method is None:
                raise RenderError(f"the {self.name} renderer can’t draw “{block.kind}” blocks — add a render_{block.kind} method")
            if out:
                out.append("")
            out.extend(method(block))
        return out

    def render_trailer(self):
        return []

    def inline(self, text):
        """Flatten inline markup, sending links through :meth:`render_link`."""<TRAIL>
        return flatten_inline(text, self.render_link)<TRAIL>

    def wrap(self, text, width=None):
        return wrap_text(text, width or self.options.width) or [""]

    def render_paragraph(self, block):
        return self.wrap(self.inline(" ".join(block.lines)))

    def render_link(self, text, url, title):
        return text


class TerminalRenderer(BaseRenderer):
    """Plain text for a terminal: box-drawing rules, links kept inline."""

    name = "terminal"

    def render_heading(self, block):
        """Level 1 gets a double underline, level 2 a single one, the rest none."""
        text = self.inline(block.lines[0])
        if self.options.heading_style == "upper":
            text = text.upper()
        if self.options.heading_style == "plain" or block.level > 2:
            return [text]
        rule = "═" if block.level == 1 else "─"
        return [text, rule * min(len(text), self.options.width)]

    def render_list(self, block):
        """Items get hanging indents; each nesting level adds two spaces."""
        out = []
        for item in block.items:<TRAIL>
            marker = f"{item.number}." if item.ordered else self.options.bullet
            pad = "  " * item.depth<TRAIL>
            hang = " " * (len(pad) + len(marker) + 1)
            body = self.wrap(self.inline(item.text), self.options.width - len(hang))
            out.append(f"{pad}{marker} {body[0]}")<TRAIL>
            out.extend(hang + line for line in body[1:])
        return out

    def render_quote(self, block):
        """Quotes are re-parsed and drawn with a bar down the left edge."""
        inner = TerminalRenderer(self.options.narrower(2))
        lines = inner.render_blocks(parse_blocks("\n".join(block.lines)))
        return [("│ " + line).rstrip() for line in lines]

    def render_code(self, block):
        """Indent a fenced code block; the language tag is dropped."""
        pad = " " * self.options.code_indent
        return [(pad + line).rstrip() for line in block.lines]

    def render_rule(self, block):
        return ["─" * self.options.width]

    def render_table(self, block):
        """Render a pipe table as left-aligned columns under a dashed rule."""
        rows = [split_row(row) for row in block.lines]
        header, body = rows[0], rows[2:]
        for n, cells in enumerate(body, 1):<TRAIL>
            if len(cells) != len(header):<TRAIL>
                raise RenderError(f"table row {n} has {len(cells)} cells but the header has {len(header)} — every row needs the same number of cells")
        cells = [[self.inline(cell) for cell in row] for row in [header] + body]<TRAIL>
        widths = [max(len(row[col]) for row in cells) for col in range(len(header))]
        out = [join_cells(cells[0], widths), join_cells(["-" * w for w in widths], widths)]
        out.extend(join_cells(row, widths) for row in cells[1:])
        return out

    def render_link(self, text, url, title):
        """Links read as “text <url>”; a bare URL isn’t repeated."""
        if self.options.link_style == "text" or text == url:
            return text
        return f"{text} <{url}>"


class EmailRenderer(BaseRenderer):
    """Plain-text e-mail: ASCII decoration only, links as numbered footnotes.

    Mail clients wrap and re-flow unpredictably, so the default width is 66
    and nothing outside 7-bit ASCII is used for structure — though the text
    itself may of course contain curly quotes or dashes.
    """

    name = "email"

    def __init__(self, options=None):
        super().__init__(options or RenderOptions(width=66, link_style="footnote"))
        self.footnotes = []

    def reset(self):
        self.footnotes = []

    def render_heading(self, block):
        """Level 1 is underlined with “=”, level 2 with “-”, the rest left plain."""
        text = self.inline(block.lines[0])
        if self.options.heading_style == "upper":
            text = text.upper()
        if self.options.heading_style == "plain" or block.level > 2:
            return [text]
        rule = "=" if block.level == 1 else "-"
        return [text, rule * min(len(text), self.options.width)]

    def render_list(self, block):
        """Items get hanging indents; bullets are always “*” in mail."""
        out = []
        for item in block.items:<TRAIL>
            marker = f"{item.number}." if item.ordered else "*"
            pad = "  " * item.depth<TRAIL>
            hang = " " * (len(pad) + len(marker) + 1)
            body = self.wrap(self.inline(item.text), self.options.width - len(hang))
            out.append(f"{pad}{marker} {body[0]}")<TRAIL>
            out.extend(hang + line for line in body[1:])
        return out

    def render_quote(self, block):
        """Quotes use the mail convention: “> ” at the start of every line."""
        inner = EmailRenderer(self.options.narrower(2))
        inner.footnotes = self.footnotes
        lines = inner.render_blocks(parse_blocks("\n".join(block.lines)))
        return [("> " + line).rstrip() for line in lines]

    def render_code(self, block):
        """Indent a fenced code block; the language tag is dropped."""
        pad = " " * self.options.code_indent
        return [(pad + line).rstrip() for line in block.lines]

    def render_rule(self, block):
        return ["-" * self.options.width]

    def render_table(self, block):
        """Render a pipe table as left-aligned columns under a dashed rule."""
        rows = [split_row(row) for row in block.lines]
        header, body = rows[0], rows[2:]
        for n, cells in enumerate(body, 1):<TRAIL>
            if len(cells) != len(header):<TRAIL>
                raise RenderError(f"table row {n} has {len(cells)} cells but the header has {len(header)} — every row needs the same number of cells")
        cells = [[self.inline(cell) for cell in row] for row in [header] + body]<TRAIL>
        widths = [max(len(row[col]) for row in cells) for col in range(len(header))]
        out = [join_cells(cells[0], widths), join_cells(["-" * w for w in widths], widths)]
        out.extend(join_cells(row, widths) for row in cells[1:])
        return out

    def render_link(self, text, url, title):
        """Links become “text [n]”, with the URL listed at the end of the message."""
        if self.options.link_style == "text" or text == url:
            return text
        if self.options.link_style == "inline":
            return f"{text} <{url}>"
        for n, (seen, _) in enumerate(self.footnotes, 1):
            if seen == url:
                return f"{text} [{n}]"
        self.footnotes.append((url, title))
        return f"{text} [{len(self.footnotes)}]"

    def render_trailer(self):
        """List the collected footnotes after a blank line and a “Links:” label."""
        if not self.footnotes:
            return []
        out = ["", "Links:"]
        for n, (url, title) in enumerate(self.footnotes, 1):<TRAIL>
            if title:<TRAIL>
                out.append(f"[{n}] {url} — “{title}”")
            else:
                out.append(f"[{n}] {url}")<TRAIL>
        return out


# ---------------------------------------------------------------------------
# Convenience functions


def render_plain(text, **options):
    """Render Markdown for a terminal. Keyword arguments become RenderOptions."""
    return TerminalRenderer(RenderOptions(**options)).render(text)


def render_email(text, **options):
    """Render Markdown as a plain-text e-mail body with link footnotes."""
    settings = {"width": 66, "link_style": "footnote", **options}
    return EmailRenderer(RenderOptions(**settings)).render(text)


def outline(text):
    """List ``(level, title)`` for every heading, with inline markup removed."""
    return [(block.level, flatten_inline(block.lines[0], _text_only))
            for block in parse_blocks(text) if block.kind == "heading"]


def table_of_contents(text, max_level=3):
    """A nested Markdown bullet list linking to every heading by its slug.

    Repeated titles get ``-1``, ``-2``… suffixes, the way most static site
    generators number duplicate anchors.
    """
    seen = {}
    lines = []
    for level, title in outline(text):
        if level > max_level:
            continue
        slug = slugify(title)
        if slug in seen:
            seen[slug] += 1
            slug = f"{slug}-{seen[slug]}"
        else:
            seen[slug] = 0
        lines.append(f"{'  ' * (level - 1)}- [{title}](#{slug})")
    return "\n".join(lines)


def word_count(text):
    """Count the words in a document’s prose; code blocks don’t count."""
    total = 0
    for block in parse_blocks(text):
        if block.kind in ("code", "rule"):
            continue
        if block.kind == "quote":
            total += word_count("\n".join(block.lines))
            continue
        if block.kind == "list":
            chunks = [item.text for item in block.items]
        elif block.kind == "table":
            chunks = [" ".join(split_row(row)) for n, row in enumerate(block.lines) if n != 1]
        else:
            chunks = block.lines
        for chunk in chunks:
            total += len(flatten_inline(chunk, _text_only).split())
    return total


def excerpt(text, limit=160):
    """The first paragraph as plain text, cut at a word boundary with “…”."""
    for block in parse_blocks(text):
        if block.kind == "paragraph":
            return truncate(flatten_inline(" ".join(block.lines), _text_only), limit)
    return ""


def describe(text):
    """A one-line summary of a document’s structure, e.g. for a status bar.

    “3 headings, 2 lists and 1 table — 412 words”. Kinds that don’t occur
    are left out; an empty document is “empty”.
    """
    counts = {}
    for block in parse_blocks(text):
        counts[block.kind] = counts.get(block.kind, 0) + 1
    names = [
        ("heading", "heading"),
        ("paragraph", "paragraph"),
        ("list", "list"),
        ("quote", "quote"),
        ("code", "code block"),
        ("table", "table"),
    ]
    parts = [plural(counts[kind], label) for kind, label in names if counts.get(kind)]
    if not parts:
        return "empty"
    if len(parts) > 1:
        parts = [", ".join(parts[:-1]) + " and " + parts[-1]]
    return f"{parts[0]} — {plural(word_count(text), 'word')}"
''')

TEXTKIT_TYPOGRAPHY = r'''"""Typographic helpers: smart quotes, dashes, ellipses, slugs and wrapping.

Everything here works on plain ``str``. The smart functions are idempotent —
punctuation that’s already curly is left alone — and each has a ``dumb_``
counterpart for ASCII-only output.
"""
import re
import textwrap
import unicodedata

LEFT_SINGLE, RIGHT_SINGLE = "‘", "’"
LEFT_DOUBLE, RIGHT_DOUBLE = "“", "”"
EN_DASH, EM_DASH = "–", "—"
ELLIPSIS = "…"

# A straight quote right after one of these opens; anywhere else it closes.
OPENERS = set(" \t\n([{<—–")

# Words title_case keeps in lower case unless they start or end the title.
SMALL_WORDS = {"a", "an", "and", "as", "at", "but", "by", "for", "in", "nor", "of", "on", "or", "the", "to",
               "via", "vs"}


def smart_quotes(text):
    """Replace straight quotes with curly ones.

    A quote opens after whitespace, an opening bracket or a dash and closes
    anywhere else, so “it's” gets an apostrophe (’). A single quote in front
    of a digit is always an apostrophe, as in “the '90s”.
    """
    out = []
    for i, ch in enumerate(text):
        prev = text[i - 1] if i else " "
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if ch == "'":
            opens = prev in OPENERS and not nxt.isdigit()
            out.append(LEFT_SINGLE if opens else RIGHT_SINGLE)
        elif ch == '"':
            out.append(LEFT_DOUBLE if prev in OPENERS else RIGHT_DOUBLE)
        else:
            out.append(ch)
    return "".join(out)


def dumb_quotes(text):
    """Undo :func:`smart_quotes`: curly quotes become straight ones."""
    return text.translate({ord(LEFT_SINGLE): "'", ord(RIGHT_SINGLE): "'",
                           ord(LEFT_DOUBLE): '"', ord(RIGHT_DOUBLE): '"'})


def smart_dashes(text):
    """Turn ``---`` into an em dash (—) and ``--`` into an en dash (–).

    A hyphen with a space on each side (“a - b”) becomes a spaced en dash,
    the usual British style.
    """
    text = text.replace("---", EM_DASH).replace("--", EN_DASH)
    text = re.sub(r"(?<=\w) - (?=\w)", " – ", text)
    return text


def dumb_dashes(text):
    """Undo :func:`smart_dashes` for ASCII-only output."""
    text = re.sub(r"(?<=\w) – (?=\w)", " - ", text)
    return text.replace(EM_DASH, "---").replace(EN_DASH, "--")


def smart_ellipses(text):
    """Turn three dots into a single ellipsis character (…)."""
    return re.sub(r"(?<!\.)\.\.\.(?!\.)", ELLIPSIS, text)


def smarten(text):
    """Apply dashes, ellipses and quotes in that order — the usual “smartypants” pass."""
    return smart_quotes(smart_ellipses(smart_dashes(text)))


def dumben(text):
    """Make text ASCII-safe again: the inverse of :func:`smarten`."""
    return dumb_quotes(dumb_dashes(text.replace(ELLIPSIS, "...")))


def slugify(text, sep="-", max_length=60):
    """Make a URL slug: “Don’t Panic — Really!” becomes ``dont-panic-really``.

    Apostrophes vanish rather than splitting a word, accents are folded to
    ASCII and the slug is cut at a separator so it stays under ``max_length``.
    """
    text = text.replace(RIGHT_SINGLE, "").replace("'", "")
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-z0-9]+", sep, text.lower()).strip(sep)
    if max_length and len(text) > max_length:
        head = text[:max_length]
        text = head.rsplit(sep, 1)[0] if sep in head else head
    return text


def wrap_text(text, width=72, indent="", subsequent=None):
    """Greedy word wrap that never splits words or breaks at hyphens."""
    if width < 1:
        raise ValueError(f"width must be positive — got {width}")
    return textwrap.wrap(text, width=width, initial_indent=indent,
                         subsequent_indent=indent if subsequent is None else subsequent,
                         break_long_words=False, break_on_hyphens=False)


def truncate(text, limit, ellipsis=ELLIPSIS):
    """Cut ``text`` to at most ``limit`` characters at a word boundary, adding “…”."""
    if len(text) <= limit:
        return text
    cut = text[: limit - len(ellipsis)]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:—–-") + ellipsis


def title_case(text):
    """Title-case a headline, keeping short words lower case except at the ends."""
    words = text.split()
    out = []
    for i, word in enumerate(words):
        lower = word.lower()
        if 0 < i < len(words) - 1 and lower in SMALL_WORDS:
            out.append(lower)
        elif word.isupper() and len(word) > 1:
            out.append(word)  # keep acronyms such as HTML
        else:
            out.append(word[:1].upper() + word[1:])
    return " ".join(out)


def plural(count, word, many=None):
    """“1 file”, “2 files”; pass ``many`` for irregular plurals."""
    form = word if count == 1 else (many or word + "s")
    return f"{count} {form}"


def join_words(words, conjunction="and"):
    """“a”, “a and b”, “a, b and c” — no Oxford comma."""
    words = list(words)
    if not words:
        return ""
    if len(words) == 1:
        return words[0]
    return ", ".join(words[:-1]) + f" {conjunction} " + words[-1]
'''

TEXTKIT_PUBLIC = r'''
from textkit.render import render_plain, render_email, parse_blocks, outline, RenderError
from textkit.typography import smarten, slugify, smart_dashes


def test_paragraph_and_heading():
    out = render_plain("# Title\n\nSome *emphasis* and `code`.")
    assert out == "Title\n═════\n\nSome emphasis and code.\n"


def test_terminal_list():
    assert render_plain("- one\n- two") == "• one\n• two\n"


def test_email_footnotes():
    out = render_email("See [the docs](https://example.org).")
    assert out == "See the docs [1].\n\nLinks:\n[1] https://example.org\n"


def test_outline():
    assert outline("# A\n\n## B *x*\n\ntext") == [(1, "A"), (2, "B x")]


def test_smarten_and_slugify():
    assert smarten('"Hi" -- there...') == "“Hi” – there…"
    assert slugify("Don’t Panic — Really!") == "dont-panic-really"
'''

REPO = Repo("textkit", {"textkit/__init__.py": TEXTKIT_INIT, "textkit/render.py": TEXTKIT_RENDER,
                          "textkit/typography.py": TEXTKIT_TYPOGRAPHY}, TEXTKIT_PUBLIC)

R = "textkit/render.py"
TY = "textkit/typography.py"
IMPORTS = r'''
from textkit.render import (RenderError, RenderOptions, TerminalRenderer, EmailRenderer, parse_blocks,
                            render_plain, render_email, word_count, describe)
from textkit.typography import smarten, smart_dashes, dumb_dashes, smart_quotes, dumben


def _error(fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except RenderError as e:
        return str(e)
    raise AssertionError("expected RenderError")
'''

RAGGED = "| a | b | c |\n|---|---|---|\n| 1 | 2 |\n| 3 | 4 | 5 |"

# The two render_table methods are identical; T1 changes only EmailRenderer's.
TABLE_METHOD = T('''    def render_table(self, block):
        """Render a pipe table as left-aligned columns under a dashed rule."""
        rows = [split_row(row) for row in block.lines]
        header, body = rows[0], rows[2:]
        for n, cells in enumerate(body, 1):<TRAIL>
            if len(cells) != len(header):<TRAIL>
                raise RenderError(f"table row {n} has {len(cells)} cells but the header has {len(header)} — every row needs the same number of cells")
        cells = [[self.inline(cell) for cell in row] for row in [header] + body]<TRAIL>
        widths = [max(len(row[col]) for row in cells) for col in range(len(header))]
        out = [join_cells(cells[0], widths), join_cells(["-" * w for w in widths], widths)]
        out.extend(join_cells(row, widths) for row in cells[1:])
        return out
''')

LIST_LOOP = '''        for item in block.items:<TRAIL>
            marker = {marker}
            pad = "  " * item.depth<TRAIL>
            hang = " " * (len(pad) + len(marker) + 1)
'''
TERMINAL_LIST_LOOP = T(LIST_LOOP.replace("{marker}", 'f"{item.number}." if item.ordered else self.options.bullet'))
EMAIL_LIST_LOOP = T(LIST_LOOP.replace("{marker}", 'f"{item.number}." if item.ordered else "*"'))

TASKS = [
    Task(
        id="textkit-email-ragged-table",
        repo="textkit",
        prompt=("Plain-text e-mails built from user Markdown keep failing on tables with a missing trailing cell. "
                "In `textkit/render.py`, make `EmailRenderer.render_table` forgiving: when a body row has fewer "
                "cells than the header, pad it with empty cells instead of raising. A row with more cells than "
                "the header should still raise the same `RenderError`. `TerminalRenderer` must keep rejecting "
                "any ragged table."),
        stressors=["dup", "uni", "ws", "long"],
        reference=[(R, T('''        return ["-" * self.options.width]

    def render_table(self, block):
        """Render a pipe table as left-aligned columns under a dashed rule."""
        rows = [split_row(row) for row in block.lines]
        header, body = rows[0], rows[2:]
        for n, cells in enumerate(body, 1):<TRAIL>
            if len(cells) != len(header):<TRAIL>
                raise RenderError(f"table row {n} has {len(cells)} cells but the header has {len(header)} — every row needs the same number of cells")
'''), T('''        return ["-" * self.options.width]

    def render_table(self, block):
        """Render a pipe table as left-aligned columns under a dashed rule."""
        rows = [split_row(row) for row in block.lines]
        header, body = rows[0], rows[2:]
        for n, cells in enumerate(body, 1):<TRAIL>
            if len(cells) > len(header):<TRAIL>
                raise RenderError(f"table row {n} has {len(cells)} cells but the header has {len(header)} — every row needs the same number of cells")
            cells.extend([""] * (len(header) - len(cells)))
'''))],
        dup_snippet=TABLE_METHOD,
        public=IMPORTS + r'''
def test_email_pads_short_row():
    out = render_email("| a | b |\n|---|---|\n| 1 |")
    assert out == "a  b\n-  -\n1\n"
''',
        hidden=IMPORTS + r'''
RAGGED = ''' + repr(RAGGED) + r'''


def test_email_ragged_table_renders():
    assert render_email(RAGGED) == "a  b  c\n-  -  -\n1  2\n3  4  5\n"


def test_email_pads_middle_column():
    out = render_email("| name | qty | note |\n|---|---|---|\n| bolt |\n| nut | 4 | spare |")
    assert out.splitlines() == ["name  qty  note", "----  ---  -----", "bolt", "nut   4    spare"]


def test_email_too_many_cells_still_raises():
    msg = _error(render_email, "| a | b |\n|---|---|\n| 1 | 2 | 3 |")
    assert msg == "table row 1 has 3 cells but the header has 2 — every row needs the same number of cells"


def test_email_renderer_class_directly():
    r = EmailRenderer()
    assert r.render("| x | y |\n|---|---|\n|  |") == "x  y\n-  -\n"
''',
        regression=IMPORTS + r'''
RAGGED = ''' + repr(RAGGED) + r'''


def test_terminal_still_rejects_short_row():
    msg = _error(render_plain, RAGGED)
    assert msg == "table row 1 has 2 cells but the header has 3 — every row needs the same number of cells"


def test_terminal_rejects_long_row():
    assert "— every row needs" in _error(render_plain, "| a |\n|---|\n| 1 | 2 |")


def test_terminal_table_output():
    out = render_plain("| key | value |\n|---|---|\n| **a** | 1 |\n| bb | 22 |")
    assert out == "key  value\n---  -----\na    1\nbb   22\n"


def test_email_regular_table_unchanged():
    out = render_email("| key | value |\n|---|---|\n| a | 1 |")
    assert out == "key  value\n---  -----\na    1\n"


def test_code_blocks_unchanged():
    src = "```\nx = 1\n```"
    assert render_plain(src) == "    x = 1\n"
    assert render_email(src) == "    x = 1\n"
''',
    ),
    Task(
        id="textkit-ascii-parse-errors",
        repo="textkit",
        prompt=("Parse errors from `textkit/render.py` end up in CI logs that mangle non-ASCII characters. Make "
                "every `RenderError` raised while parsing (by `parse_blocks` and its helper `_parse_list`) plain "
                "ASCII: straight double quotes (\") instead of curly ones, and ` - ` instead of ` — `, with the "
                "wording otherwise unchanged. For example an unclosed fence should report "
                "`line 3: code fence \"```\" is never closed - add a closing \"```\" line`. Errors from "
                "`RenderOptions` and from the renderers keep their current typography."),
        stressors=["multi", "uni", "ws", "long"],
        reference=[
            (R, T('''            raise RenderError(f"line {i + 1}: list item indented by {indent} spaces — nest items in steps of two")<TRAIL>'''),
             T('''            raise RenderError(f"line {i + 1}: list item indented by {indent} spaces - nest items in steps of two")<TRAIL>''')),
            (R, T('''                raise RenderError(f"line {lineno}: code fence “{marker}” is never closed — add a closing “{marker}” line")'''),
             T('''                raise RenderError(f'line {lineno}: code fence "{marker}" is never closed - add a closing "{marker}" line')''')),
            (R, T('''                raise RenderError(f"line {lineno}: heading “{stripped}” has no text — write a title after the “#”")'''),
             T('''                raise RenderError(f'line {lineno}: heading "{stripped}" has no text - write a title after the "#"')''')),
            (R, T('''                raise RenderError(f"line {lineno}: table has no “|---|” row under its header — add one so the columns line up")<TRAIL>'''),
             T('''                raise RenderError(f'line {lineno}: table has no "|---|" row under its header - add one so the columns line up')<TRAIL>''')),
        ],
        public=IMPORTS + r'''
def test_unclosed_fence_is_ascii():
    msg = _error(parse_blocks, "intro\n\n```\ncode")
    assert msg == 'line 3: code fence "```" is never closed - add a closing "```" line'
''',
        hidden=IMPORTS + r'''
def test_unclosed_tilde_fence():
    msg = _error(parse_blocks, "~~~python\nprint(1)")
    assert msg == 'line 1: code fence "~~~" is never closed - add a closing "~~~" line'


def test_empty_heading():
    msg = _error(parse_blocks, "text\n\n##")
    assert msg == 'line 3: heading "##" has no text - write a title after the "#"'


def test_odd_list_indent():
    msg = _error(parse_blocks, "- a\n   - b")
    assert msg == "line 2: list item indented by 3 spaces - nest items in steps of two"


def test_table_without_separator():
    msg = _error(parse_blocks, "| a | b |\n| 1 | 2 |")
    assert msg == 'line 1: table has no "|---|" row under its header - add one so the columns line up'


def test_render_surfaces_ascii_errors():
    for src in ("```\nx", "#", "- a\n - b", "| a |\n| 1 |"):
        assert _error(render_plain, src).isascii()
''',
        regression=IMPORTS + r'''
def test_option_errors_keep_typography():
    assert _error(RenderOptions, heading_style="loud") == (
        "unknown heading style “loud” — expected one of underline, upper, plain")
    assert _error(RenderOptions, link_style="x") == "unknown link style “x” — expected one of inline, footnote, text"
    assert _error(RenderOptions, width=5) == "width must be a whole number of at least 20 — got 5"
    assert _error(RenderOptions, bullet="") == "bullet must be one or two characters — got “”"


def test_table_cell_error_keeps_typography():
    msg = _error(render_plain, "| a | b |\n|---|---|\n| 1 |")
    assert msg == "table row 1 has 1 cells but the header has 2 — every row needs the same number of cells"


def test_renderer_dispatch_error_keeps_typography():
    class Bare(TerminalRenderer):
        name = "bare"
        render_rule = None
    assert _error(Bare().render, "---") == "the bare renderer can’t draw “rule” blocks — add a render_rule method"


def test_valid_documents_parse():
    blocks = parse_blocks("# T\n\n- a\n  - b\n\n| x |\n|---|\n| 1 |\n\n```\ncode\n```")
    assert [b.kind for b in blocks] == ["heading", "list", "table", "code"]
    assert [(i.text, i.depth) for i in blocks[1].items] == [("a", 0), ("b", 1)]
''',
    ),
    Task(
        id="textkit-footnote-titles",
        repo="textkit",
        prompt=("Add a `footnote_titles` option to `RenderOptions` in `textkit/render.py` (a bool, default `True`). "
                "When it is `False`, `EmailRenderer` lists footnotes as just `[n] url`, leaving out the link "
                "title even when the link has one. `RenderOptions` should reject anything that isn't a bool with "
                "a `RenderError` worded like the existing ones: "
                "`footnote_titles must be True or False — got 'yes'` (using the value's repr)."),
        stressors=["multi", "far", "uni", "ws", "long"],
        reference=[
            (R, "\tsmart: bool = False\n", "\tsmart: bool = False\n\tfootnote_titles: bool = True\n"),
            (R, T('''            raise RenderError(f"code_indent must be between 0 and 8 — got {self.code_indent!r}")<TRAIL>
'''), T('''            raise RenderError(f"code_indent must be between 0 and 8 — got {self.code_indent!r}")<TRAIL>
        if not isinstance(self.footnote_titles, bool):
            raise RenderError(f"footnote_titles must be True or False — got {self.footnote_titles!r}")
''')),
            (R, T('''            if title:<TRAIL>
                out.append(f"[{n}] {url} — “{title}”")'''),
             T('''            if title and self.options.footnote_titles:<TRAIL>
                out.append(f"[{n}] {url} — “{title}”")''')),
        ],
        public=IMPORTS + r'''
def test_footnotes_without_titles():
    out = render_email('See [docs](https://a.org "The docs").', footnote_titles=False)
    assert out == "See docs [1].\n\nLinks:\n[1] https://a.org\n"
''',
        hidden=IMPORTS + r'''
SRC = 'Read [one](https://a.org "First") and [two](https://b.org "Second") and [three](https://c.org).'


def test_titles_dropped():
    out = render_email(SRC, footnote_titles=False)
    assert out.splitlines()[-3:] == ["[1] https://a.org", "[2] https://b.org", "[3] https://c.org"]


def test_titles_kept_by_default():
    out = render_email(SRC)
    assert out.splitlines()[-3:] == ["[1] https://a.org — “First”", "[2] https://b.org — “Second”", "[3] https://c.org"]
    assert RenderOptions().footnote_titles is True


def test_rejects_non_bool():
    assert _error(RenderOptions, footnote_titles="yes") == "footnote_titles must be True or False — got 'yes'"
    assert _error(RenderOptions, footnote_titles=1) == "footnote_titles must be True or False — got 1"


def test_quote_footnotes_respect_option():
    out = render_email('> see [x](https://x.org "X site")', footnote_titles=False)
    assert out == "> see x [1]\n\nLinks:\n[1] https://x.org\n"
''',
        regression=IMPORTS + r'''
def test_other_option_errors():
    assert _error(RenderOptions, code_indent=9) == "code_indent must be between 0 and 8 — got 9"
    assert _error(RenderOptions, smart=True) == "smart typography isn’t wired up yet — leave smart=False for now"


def test_terminal_links_inline():
    assert render_plain('a [b](https://b.org "B") c') == "a b <https://b.org> c\n"


def test_repeated_link_reuses_footnote():
    out = render_email("[a](https://a.org) [again](https://a.org)")
    assert out == "a [1] again [1]\n\nLinks:\n[1] https://a.org\n"


def test_email_inline_link_style():
    assert render_email("[a](https://a.org)", link_style="inline") == "a <https://a.org>\n"
''',
    ),
    Task(
        id="textkit-terminal-list-align",
        repo="textkit",
        prompt=("In `textkit/render.py`, `TerminalRenderer.render_list` should right-align the numbers of an "
                "ordered list so the dots line up once a list reaches ten items: ` 9. nine` above `10. ten`. "
                "Wrapped lines should still hang under the item text. Lists under ten items look the same as "
                "today. Leave `EmailRenderer` alone; mail clients re-flow leading spaces anyway."),
        stressors=["near", "ws", "long"],
        reference=[(R, T('''        """Items get hanging indents; each nesting level adds two spaces."""
        out = []
        for item in block.items:<TRAIL>
            marker = f"{item.number}." if item.ordered else self.options.bullet
'''), T('''        """Items get hanging indents; each nesting level adds two spaces.

        Ordered-list numbers are right-aligned so their dots line up.
        """
        out = []
        digits = max((len(str(item.number)) for item in block.items if item.ordered), default=1)
        for item in block.items:<TRAIL>
            marker = f"{item.number}.".rjust(digits + 1) if item.ordered else self.options.bullet
'''))],
        near_pair=(TERMINAL_LIST_LOOP, EMAIL_LIST_LOOP),  # first four lines of each loop (difflib ratio 0.93)
        public=IMPORTS + r'''
def test_ten_items_align():
    src = "\n".join(f"{n}. item" for n in range(1, 11))
    lines = render_plain(src).splitlines()
    assert lines[8] == " 9. item" and lines[9] == "10. item"
''',
        hidden=IMPORTS + r'''
def test_all_single_digits_padded():
    src = "\n".join(f"{n}. x{n}" for n in range(1, 13))
    lines = render_plain(src).splitlines()
    assert lines[0] == " 1. x1"
    assert lines[11] == "12. x12"


def test_wrapped_item_hangs_under_text():
    words = " ".join(["word"] * 20)
    src = "\n".join(f"{n}. a" for n in range(1, 9)) + f"\n9. {words}\n10. a"
    lines = render_plain(src, width=30).splitlines()
    assert lines[8] == " 9. word word word word word"
    assert lines[9] == "    word word word word word"
    assert lines[12] == "10. a"


def test_hundred_items():
    src = "\n".join(f"{n}. i" for n in range(95, 101))
    lines = render_plain(src).splitlines()
    assert lines[0] == " 95. i" and lines[-1] == "100. i"
''',
        regression=IMPORTS + r'''
def test_short_list_unchanged():
    assert render_plain("1. one\n2. two") == "1. one\n2. two\n"


def test_email_numbers_not_aligned():
    src = "\n".join(f"{n}. item" for n in range(1, 11))
    lines = render_email(src).splitlines()
    assert lines[8] == "9. item" and lines[9] == "10. item"


def test_bullets_unchanged():
    assert render_plain("- a\n  - b") == "• a\n  • b\n"
    assert render_email("- a\n  - b") == "* a\n  * b\n"


def test_email_wrapped_item():
    out = render_email("* " + " ".join(["w"] * 40), width=20)
    assert out.splitlines()[:2] == ["* w w w w w w w w w", "  w w w w w w w w w"]
''',
    ),
    Task(
        id="textkit-american-dashes",
        repo="textkit",
        prompt=("House style is moving to American punctuation. In `textkit/typography.py`, `smart_dashes` "
                "should turn a hyphen with a space on each side into an unspaced em dash: `wait - what` becomes "
                "`wait—what`. Update its docstring to match. `---` and `--` keep their current meaning, and "
                "`dumb_dashes` stays exactly as it is."),
        stressors=["uni", "near"],
        reference=[(TY, '''    A hyphen with a space on each side (“a - b”) becomes a spaced en dash,
    the usual British style.
    """
    text = text.replace("---", EM_DASH).replace("--", EN_DASH)
    text = re.sub(r"(?<=\\w) - (?=\\w)", " – ", text)
''', '''    A hyphen with a space on each side (“a - b”) becomes an unspaced em dash
    (“a—b”), the usual American style.
    """
    text = text.replace("---", EM_DASH).replace("--", EN_DASH)
    text = re.sub(r"(?<=\\w) - (?=\\w)", EM_DASH, text)
''')],
        near_pair=('    text = re.sub(r"(?<=\\w) - (?=\\w)", " – ", text)\n',
                   '    text = re.sub(r"(?<=\\w) – (?=\\w)", " - ", text)\n'),
        public=IMPORTS + r'''
def test_spaced_hyphen_becomes_em_dash():
    assert smart_dashes("wait - what") == "wait—what"
''',
        hidden=IMPORTS + r'''
def test_several_spaced_hyphens():
    assert smart_dashes("one - two - three") == "one—two—three"


def test_smarten_uses_em_dash():
    assert smarten('"yes - no"') == "“yes—no”"


def test_docstring_mentions_em_dash():
    doc = smart_dashes.__doc__
    assert "British" not in doc and "American" in doc


def test_mixed_dashes():
    assert smart_dashes("a - b -- c --- d") == "a—b – c — d"
''',
        regression=IMPORTS + r'''
def test_dumb_dashes_unchanged():
    assert dumb_dashes("a – b") == "a - b"
    assert dumb_dashes("a—b") == "a---b"
    assert dumb_dashes("pp. 10–20") == "pp. 10--20"


def test_double_and_triple_hyphens():
    assert smart_dashes("pages 10--20") == "pages 10–20"
    assert smart_dashes("so---there") == "so—there"


def test_unspaced_hyphen_kept():
    assert smart_dashes("well-known") == "well-known"
    assert smart_dashes("x -y") == "x -y"


def test_dumben_round_trip():
    assert dumben("“a” – b…") == '"a" -- b...'
''',
    ),
    Task(
        id="textkit-smart-typography",
        repo="textkit",
        prompt=("Wire up `RenderOptions(smart=True)`, which currently raises. Two parts:\n"
                "1. In `textkit/typography.py`, give `smarten` a `keep_code=False` keyword. When it is true, text "
                "inside backtick code spans (`like this`) is left exactly as typed, backticks included, and the "
                "rest is smartened as usual.\n"
                "2. In `textkit/render.py`, stop rejecting `smart=True`. With it on, prose (paragraphs, headings, "
                "list items, quotes and table cells) gets smart quotes, dashes and ellipses, but inline code spans "
                "and fenced code blocks keep their straight quotes. Use `smarten(..., keep_code=True)` for this."),
        stressors=["multifile", "multi", "far", "uni", "ws", "long"],
        reference=[
            (R, T("from textkit.typography import plural, slugify, truncate, wrap_text<TRAIL>"),
             "from textkit.typography import plural, slugify, smarten, truncate, wrap_text"),
            (R, T('''        if self.smart:<TRAIL>
            raise RenderError("smart typography isn’t wired up yet — leave smart=False for now")
'''), ""),
            (R, T('''        """Flatten inline markup, sending links through :meth:`render_link`."""<TRAIL>
        return flatten_inline(text, self.render_link)<TRAIL>'''),
             T('''        """Flatten inline markup, sending links through :meth:`render_link`."""
        if self.options.smart:
            text = smarten(text, keep_code=True)
        return flatten_inline(text, self.render_link)''')),
            (TY, '''def smarten(text):
    """Apply dashes, ellipses and quotes in that order — the usual “smartypants” pass."""
''', '''def smarten(text, keep_code=False):
    """Apply dashes, ellipses and quotes in that order — the usual “smartypants” pass.

    With ``keep_code=True``, backtick code spans are left exactly as typed.
    """
    if keep_code:
        parts = re.split(r"(`[^`]*`)", text)
        return "".join(part if part.startswith("`") else smarten(part) for part in parts)
'''),
        ],
        public=IMPORTS + r'''
def test_smart_paragraph():
    assert render_plain('She said "hi" -- then left...', smart=True) == "She said “hi” – then left…\n"
''',
        hidden=IMPORTS + r'''
def test_smarten_keep_code():
    assert smarten('say "hi" `x = "1"` ok...', keep_code=True) == 'say “hi” `x = "1"` ok…'
    assert smarten('`a--b` -- "c"', keep_code=True) == '`a--b` – “c”'


def test_code_span_kept_in_render():
    assert render_plain('Run `ls "a b"` -- "now"', smart=True) == 'Run ls "a b" – “now”\n'


def test_code_block_untouched():
    src = '"Intro"\n\n```\nprint("x") -- y...\n```'
    assert render_plain(src, smart=True) == '“Intro”\n\n    print("x") -- y...\n'


def test_list_heading_and_quote():
    src = '# "Big" news\n\n- it\'s "fine"\n\n> "quoted"'
    out = render_email(src, smart=True)
    assert out == '“Big” news\n==========\n\n* it’s “fine”\n\n> “quoted”\n'
''',
        regression=IMPORTS + r'''
def test_default_keeps_straight_quotes():
    assert render_plain('She said "hi" -- then left...') == 'She said "hi" -- then left...\n'


def test_smarten_default_touches_backticks():
    assert smarten('`a--b`') == '`a–b`'
    assert smarten('"Hi" -- there...') == "“Hi” – there…"


def test_other_option_errors_remain():
    assert _error(RenderOptions, code_indent=-1) == "code_indent must be between 0 and 8 — got -1"
    assert _error(RenderOptions, width=10) == "width must be a whole number of at least 20 — got 10"


def test_smart_quotes_apostrophes():
    assert smart_quotes("it's the '90s") == "it’s the ’90s"


def test_describe_summary():
    assert describe("# A\n\nsome words here\n\n- x\n- y") == "1 heading, 1 paragraph and 1 list — 6 words"
''',
    ),
]
