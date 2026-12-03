"""Extract code units (classes, functions, methods, route handlers) from source files.

Each unit becomes a *chunk* — the granularity at which code is embedded and
ranked. Python is parsed with the standard ``ast`` module; brace languages
(TypeScript/JavaScript, Java, C#, Go, PHP, Kotlin) use declaration patterns plus a
brace matcher that skips strings and comments. Anything else falls back to
fixed-size line windows so no file is left out of the index.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field

LANGUAGE_BY_EXT = {
    ".ts": "TypeScript", ".tsx": "TypeScript", ".mts": "TypeScript", ".cts": "TypeScript",
    ".js": "JavaScript", ".jsx": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript",
    ".py": "Python", ".java": "Java", ".kt": "Kotlin", ".cs": "C#", ".go": "Go",
    ".php": "PHP", ".rb": "Ruby", ".sql": "SQL",
}

BRACE_LANGUAGES = {"TypeScript", "JavaScript", "Java", "Kotlin", "C#", "Go", "PHP"}


@dataclass
class RawChunk:
    symbol: str                      # e.g. "evaluateOrderApproval" or "POST /orders/:id/approve"
    kind: str                        # class | function | method | route | file | window
    start_line: int                  # 1-based, inclusive
    end_line: int                    # 1-based, inclusive
    code: str
    parent: str | None = None        # enclosing class
    signature: str = ""
    doc: str = ""                    # leading comment / docstring
    extra: dict = field(default_factory=dict)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _line_starts(src: str) -> list[int]:
    starts = [0]
    for i, ch in enumerate(src):
        if ch == "\n":
            starts.append(i + 1)
    return starts


def _offset_to_line(starts: list[int], offset: int) -> int:
    lo, hi = 0, len(starts) - 1
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if starts[mid] <= offset:
            lo = mid
        else:
            hi = mid - 1
    return lo + 1  # 1-based


def match_brace(src: str, open_idx: int) -> int:
    """Index of the ``}`` matching ``src[open_idx] == '{'``; skips strings and comments.
    Returns len(src)-1 if unbalanced."""
    depth = 0
    i, n = open_idx, len(src)
    while i < n:
        ch = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            j = src.find("\n", i)
            i = n if j == -1 else j
            continue
        if ch == "/" and nxt == "*":
            j = src.find("*/", i + 2)
            i = n if j == -1 else j + 2
            continue
        if ch == "#" and src.startswith("#", i) and _is_hash_comment_lang_hint(src):
            j = src.find("\n", i)
            i = n if j == -1 else j
            continue
        if ch in "\"'`":
            quote = ch
            i += 1
            while i < n and src[i] != quote:
                if src[i] == "\\":
                    i += 1
                elif quote != "`" and src[i] == "\n":
                    break  # unterminated normal string; don't run away
                i += 1
            i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return n - 1


def _is_hash_comment_lang_hint(src: str) -> bool:
    # PHP allows '#' comments; JS/TS use '#' for private fields. Only treat as comment for PHP.
    return src.lstrip().startswith("<?php")


_COMMENT_LINE = re.compile(r"^\s*(//|/\*|\*|#(?!!)|\"\"\"|''')")


def _leading_comment(lines: list[str], decl_line: int) -> str:
    """Contiguous comment lines directly above ``decl_line`` (1-based)."""
    out: list[str] = []
    i = decl_line - 2
    while i >= 0:
        text = lines[i]
        if not text.strip():
            if out:
                break
            i -= 1
            continue
        stripped = text.strip()
        if _COMMENT_LINE.match(text) or stripped.startswith("@"):  # comments + decorators
            if not stripped.startswith("@"):
                out.append(re.sub(r"^\s*(//+|/\*+|\*+/?|#)\s?", "", text).rstrip("*/ ").strip())
            i -= 1
            continue
        break
    return " ".join(reversed([o for o in out if o]))


def _first_open_brace(src: str, start: int, max_chars: int = 800) -> int:
    """Index of the '{' that opens a declaration body, searching from ``start``.

    Skips braces inside parentheses (``(opts = {})``) and TypeScript type literals
    (``): Promise<{ ok: boolean }> {``). Returns -1 when a ';' ends the declaration
    first (abstract methods, overloads, expression-bodied arrows)."""
    depth_paren = 0
    end = min(len(src), start + max_chars)
    i = start
    while i < end:
        ch = src[i]
        if ch in "\"'`":
            q = ch
            i += 1
            while i < end and src[i] != q:
                i += 2 if src[i] == "\\" else 1
        elif ch == "(":
            depth_paren += 1
        elif ch == ")":
            depth_paren -= 1
        elif ch == "{":
            if depth_paren > 0:
                i = match_brace(src, i)
            else:
                prev = src[:i].rstrip()[-1:] if src[:i].strip() else ""
                if prev in {":", "<", ",", "|", "&"}:
                    i = match_brace(src, i)  # type literal, not the body
                else:
                    return i
        elif ch == ";" and depth_paren <= 0:
            return -1
        i += 1
    return -1


# --------------------------------------------------------------------------- #
# Brace languages
# --------------------------------------------------------------------------- #

_CONTROL_WORDS = {
    "if", "for", "while", "switch", "catch", "function", "return", "else", "do", "try",
    "with", "new", "typeof", "await", "yield", "throw", "case", "foreach", "using", "lock",
    "synchronized", "constructor_", "super", "this",
}

_TOP_PATTERNS: dict[str, list[tuple[str, re.Pattern]]] = {
    "js": [
        ("class", re.compile(
            r"^[ \t]*(?:export\s+)?(?:default\s+)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)", re.M)),
        ("type", re.compile(
            r"^[ \t]*(?:export\s+)?(?:declare\s+)?(?:const\s+)?(?:enum|interface)\s+([A-Za-z_$][\w$]*)", re.M)),
        ("function", re.compile(
            r"^[ \t]*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*([A-Za-z_$][\w$]*)\s*[<(]",
            re.M)),
        ("function", re.compile(
            r"^[ \t]*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=\n]+)?=\s*"
            r"(?:async\s+)?(?:function\b|(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*(?::[^=\n]+)?=>)",
            re.M)),
        ("route", re.compile(
            r"^[ \t]*(?:\w+\.)?(?:router|app|route|server|api)\.(get|post|put|patch|delete|all)\s*\(\s*"
            r"['\"`]([^'\"`]+)['\"`]", re.M | re.I)),
    ],
    "java": [
        ("class", re.compile(
            r"^[ \t]*(?:public\s+|private\s+|protected\s+|internal\s+)?(?:abstract\s+|final\s+|static\s+|sealed\s+|partial\s+)*"
            r"(?:class|interface|enum|record|object)\s+([A-Za-z_]\w*)", re.M)),
    ],
    "go": [
        ("function", re.compile(r"^func\s+(?:\(([^)]*)\)\s*)?([A-Za-z_]\w*)\s*\(", re.M)),
        ("class", re.compile(r"^type\s+([A-Za-z_]\w*)\s+struct\b", re.M)),
    ],
    "php": [
        ("class", re.compile(r"^[ \t]*(?:abstract\s+|final\s+)?class\s+([A-Za-z_]\w*)", re.M)),
        ("function", re.compile(r"^function\s+([A-Za-z_]\w*)\s*\(", re.M)),
    ],
}

_METHOD_PATTERNS: dict[str, re.Pattern] = {
    # Only the *start* of a member is matched; the body is located with
    # _first_open_brace, which copes with nested parens and type literals.
    "js": re.compile(
        r"^[ \t]*(?:(?:public|private|protected|static|async|readonly|override|abstract|get|set)[ \t]+)*"
        r"\*?[ \t]*(#?[A-Za-z_$][\w$]*)[ \t]*(?:<[^>\n]*>)?[ \t]*\(", re.M),
    "js_arrow_prop": re.compile(
        r"^[ \t]*(?:(?:public|private|protected|static|readonly)[ \t]+)*([A-Za-z_$][\w$]*)[ \t]*(?::[^=\n]+)?=[ \t]*"
        r"(?:async[ \t]+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)[ \t]*(?::[^=\n]+)?=>[ \t]*\{", re.M),
    "java": re.compile(
        r"^[ \t]*(?:@\w+(?:\([^)]*\))?\s*)*(?:(?:public|private|protected|internal|static|final|abstract|"
        r"synchronized|override|virtual|async|suspend|open)[ \t]+)*(?:fun[ \t]+)?(?:[\w<>\[\],.?]+[ \t]+)?"
        r"([A-Za-z_]\w*)[ \t]*\(", re.M),
    "php": re.compile(
        r"^[ \t]*(?:(?:public|private|protected|static|final|abstract)[ \t]+)*function[ \t]+([A-Za-z_]\w*)[ \t]*\(",
        re.M),
}


def _family(language: str) -> str:
    if language in {"TypeScript", "JavaScript"}:
        return "js"
    if language == "Go":
        return "go"
    if language == "PHP":
        return "php"
    return "java"  # Java, Kotlin, C#


def _extract_brace(src: str, language: str) -> list[RawChunk]:
    family = _family(language)
    lines = src.splitlines()
    starts = _line_starts(src)
    chunks: list[RawChunk] = []
    consumed: list[tuple[int, int]] = []  # char ranges already covered by a top-level unit

    candidates: list[tuple[int, str, re.Match]] = []
    for kind, pattern in _TOP_PATTERNS.get(family, []):
        for m in pattern.finditer(src):
            candidates.append((m.start(), kind, m))
    candidates.sort(key=lambda c: c[0])

    for pos, kind, m in candidates:
        if any(a <= pos <= b for a, b in consumed):
            continue
        if kind == "route":
            symbol = f"{m.group(1).upper()} {m.group(2)}"
        elif family == "go" and kind == "function":
            symbol = m.group(2)
        else:
            symbol = m.group(1)

        brace = _first_open_brace(src, m.end() - 1 if src[m.end() - 1] in "<(" else m.end())
        start_line = _offset_to_line(starts, m.start())
        if brace == -1:
            # Expression-bodied arrow function / declaration without a body.
            end_off = src.find("\n", m.end())
            end_off = len(src) - 1 if end_off == -1 else end_off
            if kind == "class":
                continue
        else:
            end_off = match_brace(src, brace)
        end_line = _offset_to_line(starts, end_off)
        consumed.append((m.start(), end_off))

        parent = None
        if family == "go" and kind == "function" and m.group(1):
            receiver = m.group(1).split()
            parent = receiver[-1].lstrip("*") if receiver else None
            kind = "method"

        code = "\n".join(lines[start_line - 1:end_line])
        signature = lines[start_line - 1].strip()
        chunk = RawChunk(
            symbol=symbol, kind=kind, start_line=start_line, end_line=end_line, code=code,
            parent=parent, signature=signature, doc=_leading_comment(lines, start_line),
        )
        chunks.append(chunk)

        if kind == "class" and brace != -1:
            chunks.extend(_extract_methods(src, lines, starts, brace, end_off, symbol, family))

    return chunks


def _extract_methods(src, lines, starts, body_open, body_close, class_name, family) -> list[RawChunk]:
    patterns = [_METHOD_PATTERNS["js"], _METHOD_PATTERNS["js_arrow_prop"]] if family == "js" \
        else [_METHOD_PATTERNS.get(family, _METHOD_PATTERNS["java"])]
    body = src[body_open + 1:body_close]
    found: list[RawChunk] = []
    taken: list[tuple[int, int]] = []

    hits: list[tuple[int, re.Match]] = []
    for pattern in patterns:
        for m in pattern.finditer(body):
            hits.append((m.start(), m))
    hits.sort(key=lambda h: h[0])

    for rel_pos, m in hits:
        name = m.group(1)
        if name in _CONTROL_WORDS:
            continue
        abs_start = body_open + 1 + m.start()
        if any(a <= abs_start <= b for a, b in taken):
            continue
        # Only direct members of the class body (brace depth 0 inside the body).
        prefix = src[body_open + 1:abs_start]
        if _brace_depth(prefix) != 0:
            continue
        brace = _first_open_brace(src, body_open + 1 + m.end(1))
        if brace == -1 or brace > body_close:
            continue
        brace_end = match_brace(src, brace)
        taken.append((abs_start, brace_end))
        start_line = _offset_to_line(starts, body_open + 1 + m.start(1))
        end_line = _offset_to_line(starts, brace_end)
        found.append(RawChunk(
            symbol=name.lstrip("#"), kind="method", start_line=start_line, end_line=end_line,
            code="\n".join(lines[start_line - 1:end_line]), parent=class_name,
            signature=lines[start_line - 1].strip(), doc=_leading_comment(lines, start_line),
        ))
    return found


def _brace_depth(text: str) -> int:
    """Rough brace depth of ``text`` ignoring strings and comments."""
    depth = 0
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            j = text.find("\n", i)
            i = n if j == -1 else j
            continue
        if ch == "/" and nxt == "*":
            j = text.find("*/", i + 2)
            i = n if j == -1 else j + 2
            continue
        if ch in "\"'`":
            q = ch
            i += 1
            while i < n and text[i] != q:
                i += 2 if text[i] == "\\" else 1
            i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        i += 1
    return depth


# --------------------------------------------------------------------------- #
# Python
# --------------------------------------------------------------------------- #

def _hash_comment_above(lines: list[str], decl_line: int) -> str:
    out = []
    i = decl_line - 2
    while i >= 0 and lines[i].strip().startswith("#"):
        out.append(lines[i].strip().lstrip("#").strip())
        i -= 1
    return " ".join(reversed(out))


def _extract_python(src: str) -> list[RawChunk]:
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return []
    lines = src.splitlines()
    chunks: list[RawChunk] = []

    def add(node, kind: str, parent: str | None):
        start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
        end = getattr(node, "end_lineno", node.lineno) or node.lineno
        chunks.append(RawChunk(
            symbol=node.name, kind=kind, start_line=start, end_line=end,
            code="\n".join(lines[start - 1:end]), parent=parent,
            signature=lines[node.lineno - 1].strip(),
            doc=(ast.get_docstring(node) or _hash_comment_above(lines, start))[:500],
        ))

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            add(node, "class", None)
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    add(sub, "method", node.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            add(node, "function", None)
    return chunks


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #

WINDOW = 60
OVERLAP = 10


def _windows(src: str) -> list[RawChunk]:
    lines = src.splitlines()
    out = []
    step = WINDOW - OVERLAP
    for start in range(0, max(1, len(lines)), step):
        end = min(len(lines), start + WINDOW)
        out.append(RawChunk(
            symbol=f"lines {start + 1}-{end}", kind="window", start_line=start + 1, end_line=end,
            code="\n".join(lines[start:end]),
        ))
        if end >= len(lines):
            break
    return out


def _file_overview(src: str, chunks: list[RawChunk]) -> RawChunk:
    """One chunk per file summarising imports, top comment and declared symbols —
    lets file-level intent match even when no single function does."""
    lines = src.splitlines()
    head = []
    for line in lines[:40]:
        stripped = line.strip()
        if stripped.startswith(("import ", "from ", "using ", "package ", "require", "//", "/*", "*", "#", '"""')) \
                or "require(" in stripped:
            head.append(line)
    symbols = [c.symbol for c in chunks if c.kind in {"class", "function", "route"}]
    code = "\n".join(head[:30])
    return RawChunk(
        symbol="<file>", kind="file", start_line=1, end_line=max(1, len(lines)), code=code,
        doc=_leading_comment(lines, 2) if lines else "",
        extra={"declares": symbols},
    )


_HANDLER_CALL = re.compile(
    r"\.(subscribe|on|handle|consume|listen|process|registerHandler)\s*\(\s*['\"`]([\w\-:./]+)['\"`]")


def _nested_handlers(src: str, chunks: list[RawChunk]) -> list[RawChunk]:
    """Event / external-task handlers registered inside a larger function, e.g.
    ``client.subscribe('authorize-payment', async () => {...})``. These map almost 1:1
    to BPMN service tasks, so they get their own chunk."""
    lines = src.splitlines()
    starts = _line_starts(src)
    out: list[RawChunk] = []
    for chunk in chunks:
        if chunk.kind not in {"function", "method"} or chunk.end_line - chunk.start_line < 8:
            continue
        begin = starts[chunk.start_line - 1]
        end = starts[chunk.end_line] if chunk.end_line < len(starts) else len(src)
        for m in _HANDLER_CALL.finditer(src, begin, end):
            brace = _first_open_brace(src, m.end())
            if brace == -1 or brace > end:
                continue
            close = match_brace(src, brace)
            s_line = _offset_to_line(starts, m.start())
            e_line = _offset_to_line(starts, close)
            out.append(RawChunk(
                symbol=f"{m.group(1)} '{m.group(2)}'", kind="handler", start_line=s_line, end_line=e_line,
                code="\n".join(lines[s_line - 1:e_line]), parent=chunk.symbol,
                signature=lines[s_line - 1].strip(), doc=_leading_comment(lines, s_line),
                extra={"topic": m.group(2)},
            ))
    return out


def extract_chunks(src: str, language: str) -> list[RawChunk]:
    if language == "Python":
        chunks = _extract_python(src)
    elif language in BRACE_LANGUAGES:
        chunks = _extract_brace(src, language)
    else:
        chunks = []

    # Prefer methods over their full class body for ranking: the class chunk keeps
    # only its header region so that it does not swallow every method's vocabulary.
    for c in chunks:
        if c.kind == "class":
            members = [m for m in chunks if m.parent == c.symbol and m.kind == "method"]
            if members:
                first = min(m.start_line for m in members)
                header_end = max(c.start_line, first - 1)
                lines = c.code.splitlines()
                c.code = "\n".join(lines[: header_end - c.start_line + 1])
                c.extra["members"] = [m.symbol for m in members]
                c.extra["full_end_line"] = c.end_line
                c.end_line = header_end

    if language in BRACE_LANGUAGES:
        chunks.extend(_nested_handlers(src, chunks))
    if not chunks:
        chunks = _windows(src)
    chunks.append(_file_overview(src, chunks))
    return chunks
