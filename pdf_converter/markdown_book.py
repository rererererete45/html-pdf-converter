"""마크다운 파일 여러 개 → 한 권의 HTML(→ PDF).

- 표지 + 목차 + 장마다 새 페이지
- 상대경로 이미지를 절대경로로 바꿔 어디서 렌더링해도 사진이 나오게 함
- $…$ / $$…$$ 수식은 KaTeX 로 렌더링 (오프라인, 프로젝트에 내장)
- ```python 코드 블록은 Pygments 로 색 입힘
- <details> 접힌 내용은 펼친 상태로 출력
- 다른 장으로 가는 링크(02_x.md#절)는 PDF 안의 위치로 연결
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

from markdown_it import MarkdownIt
from mdit_py_plugins.anchors import anchors_plugin
from mdit_py_plugins.dollarmath import dollarmath_plugin
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

# ── 목록·정렬 ─────────────────────────────────────────────


def _natural_key(p: Path):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", p.name)]


def collect_markdown(inputs: list[Path]) -> list[Path]:
    """파일과 폴더를 받아 .md 목록을 만든다. 폴더는 바로 아래 .md 를 이름순(1, 2, …, 10)으로."""
    files: list[Path] = []
    for p in inputs:
        if p.is_dir():
            files += sorted((f for f in p.glob("*.md") if not f.name.startswith(".")), key=_natural_key)
        elif p.suffix.lower() in (".md", ".markdown"):
            files.append(p)
    seen, out = set(), []
    for f in files:
        r = f.resolve()
        if r not in seen:
            seen.add(r)
            out.append(r)
    return out


# ── 전처리: 이동 링크 줄 제거 ───────────────────────────────

_LINK = r"\[[^\]\n]*\]\([^)\s]*\)"
_BADGE_LINE = re.compile(rf"^\s*(\[!\[[^\]\n]*\]\([^)\s]*\)\]\([^)\s]*\)\s*)+$")       # [![Open In Colab](…)](…)
_NAV_LINE = re.compile(rf"^\s*{_LINK}(\s*[·|]\s*{_LINK})+\s*$")                         # [← 이전](…) · [목차](…) · [다음 →](…)


def strip_nav_lines(text: str) -> str:
    """웹에서만 의미 있는 배지·이전/다음 이동 줄을 지운다 (코드 블록 안은 건드리지 않음)."""
    out, in_fence = [], False
    for line in text.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
        if not in_fence and (_BADGE_LINE.match(line) or _NAV_LINE.match(line)):
            continue
        out.append(line)
    return "\n".join(out) + "\n"


# ── 렌더링 ───────────────────────────────────────────────


def github_slug(text: str) -> str:
    """GitHub 제목 앵커와 같은 규칙: 소문자, 글자·숫자·공백·-·_ 외 제거, 공백 → -"""
    s = text.strip().lower()
    s = re.sub(r"[^\w\- ]", "", s)
    return s.replace(" ", "-")


_FORMATTER = HtmlFormatter(nowrap=True)


def _highlight(code: str, lang: str, _attrs) -> str:
    if not lang:
        return ""  # 언어 표시 없는 블록은 기본 <pre><code> 로
    try:
        lexer = get_lexer_by_name(lang.split()[0])
    except ClassNotFound:
        return ""
    body = highlight(code, lexer, _FORMATTER)
    return f'<pre class="code"><code class="language-{html.escape(lang)}">{body}</code></pre>\n'


@dataclass
class Chapter:
    id: str
    source: Path
    title: str
    html: str


class _BookRenderer:
    def __init__(self, files: list[Path], link_base: str | None):
        self.files = files
        self.ids = {f: f"ch{i:02d}" for i, f in enumerate(files, 1)}
        self.root = Path(_common_dir(files))
        self.link_base = link_base.rstrip("/") + "/" if link_base else None

    def _md(self, chapter_id: str) -> MarkdownIt:
        md = (
            MarkdownIt("commonmark", {"html": True, "highlight": _highlight})
            .enable(["table", "strikethrough"])
            .use(dollarmath_plugin, double_inline=True)
            .use(anchors_plugin, min_level=1, max_level=6,
                 slug_func=lambda s: f"{chapter_id}-{github_slug(s)}")
        )
        md.add_render_rule("link_open", self._link_open)
        md.add_render_rule("image", self._image)
        return md

    # 링크: 같은 장 #절 / 다른 장 파일#절 → PDF 내부 이동, 묶음에 없는 파일 → link_base 또는 일반 글자
    def _link_open(self, tokens, idx, options, env):
        tok = tokens[idx]
        href = tok.attrGet("href") or ""
        new = self._resolve_href(href, env)
        if new is None:
            return '<a class="unlinked">'
        tok.attrSet("href", new)
        return f'<a href="{html.escape(new, quote=True)}">'

    def _resolve_href(self, href: str, env) -> str | None:
        parts = urlsplit(href)
        if parts.scheme in ("http", "https", "mailto"):
            return href
        frag = unquote(parts.fragment)
        if not parts.path:  # "#절"
            return f"#{env['chapter']}-{frag}" if frag else f"#{env['chapter']}"
        target = (env["dir"] / unquote(parts.path)).resolve()
        if target in self.ids:
            cid = self.ids[target]
            return f"#{cid}-{frag}" if frag else f"#{cid}"
        if self.link_base:
            try:
                rel = target.relative_to(self.root).as_posix()
            except ValueError:
                rel = Path(_relpath(target, self.root)).as_posix()
            return urljoin(self.link_base, rel) + (f"#{parts.fragment}" if parts.fragment else "")
        return None

    # 이미지: 상대경로 → 절대 file:// 경로, 대체 텍스트는 그림 설명으로
    def _image(self, tokens, idx, options, env):
        tok = tokens[idx]
        src = tok.attrGet("src") or ""
        if not urlsplit(src).scheme:
            src = (env["dir"] / unquote(src)).resolve().as_uri()
        alt = html.escape(tok.content or "")
        title = tok.attrGet("title")
        cap = html.escape(title) if title else alt
        caption = f'<span class="fig__cap">{cap}</span>' if cap else ""
        return f'<span class="fig"><img src="{html.escape(src, quote=True)}" alt="{alt}">{caption}</span>'

    def render(self, strip_nav: bool, open_details: bool) -> list[Chapter]:
        chapters = []
        for f in self.files:
            cid = self.ids[f]
            text = f.read_text(encoding="utf-8")
            if strip_nav:
                text = strip_nav_lines(text)
            md = self._md(cid)
            tokens = md.parse(text, {"chapter": cid, "dir": f.parent})
            body = md.renderer.render(tokens, md.options, {"chapter": cid, "dir": f.parent})
            if open_details:
                body = re.sub(r"<details(?![^>]*\bopen\b)", "<details open", body)
            chapters.append(Chapter(cid, f, _first_heading(tokens) or f.stem, body))
        return chapters


def _first_heading(tokens) -> str | None:
    for i, t in enumerate(tokens):
        if t.type == "heading_open" and t.tag == "h1":
            return tokens[i + 1].content.strip()
    return None


def _common_dir(files: list[Path]) -> str:
    import os
    return os.path.commonpath([str(f.parent) for f in files])


def _relpath(target: Path, root: Path) -> str:
    import os
    return os.path.relpath(target, root)


def render_chapters(
    files: list[Path],
    link_base: str | None = None,
    strip_nav: bool = True,
    open_details: bool = True,
) -> list[Chapter]:
    return _BookRenderer(files, link_base).render(strip_nav, open_details)


def pygments_css() -> str:
    return HtmlFormatter(style="friendly").get_style_defs(".code")
