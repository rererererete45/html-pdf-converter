"""Playwright(Chromium)로 HTML 파일을 PDF로 출력한다."""

from __future__ import annotations

import html
import os
from dataclasses import dataclass
from pathlib import Path

from playwright.sync_api import Browser, Playwright, sync_playwright

# 머리글·바닥글 템플릿은 본문 CSS·웹폰트를 물려받지 않으므로 시스템 한글 폰트를 직접 지정한다.
SYSTEM_KO_FONTS = "'Malgun Gothic', 'Apple SD Gothic Neo', 'Noto Sans CJK KR', 'Noto Sans KR', sans-serif"


@dataclass
class PrintOptions:
    size: str | None = None          # "A4", "A3", "Letter" ... 지정하면 CSS @page 크기를 무시하고 강제 적용
    landscape: bool = False          # size 와 함께 쓰거나, CSS 에 크기가 없을 때 적용
    page_numbers: bool = True        # 바닥글에 "현재 / 전체" 쪽번호
    footer_text: str = ""            # 바닥글 왼쪽 문구 (예: 문서 제목)
    timeout_ms: int = 30_000         # 페이지 로딩·렌더링 대기 한도
    outline: bool = True             # 제목(h1~h6)으로 PDF 책갈피(왼쪽 목차 패널) 생성

    @property
    def force_size(self) -> bool:
        return self.size is not None


class PdfPrinter:
    """브라우저를 한 번만 띄우고 여러 파일을 연달아 변환한다.

    with PdfPrinter() as printer:
        printer.print(Path("a.html"), Path("a.pdf"))
        printer.print(Path("b.html"), Path("b.pdf"))
    """

    def __init__(self, executable_path: str | None = None):
        # 환경변수 PDFCONV_CHROME 으로 이미 설치된 Chrome/Edge 를 쓸 수도 있다.
        self.executable_path = executable_path or os.environ.get("PDFCONV_CHROME") or None
        self._pw: Playwright | None = None
        self._browser: Browser | None = None

    def __enter__(self) -> "PdfPrinter":
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch(executable_path=self.executable_path)
        return self

    def __exit__(self, *exc) -> None:
        if self._browser:
            self._browser.close()
        if self._pw:
            self._pw.stop()

    def print(self, html_path: Path, pdf_path: Path, options: PrintOptions | None = None) -> Path:
        if self._browser is None:
            raise RuntimeError("PdfPrinter 는 with 문 안에서 사용하세요.")
        opts = options or PrintOptions()
        pdf_path.parent.mkdir(parents=True, exist_ok=True)

        page = self._browser.new_page()
        page.set_default_timeout(opts.timeout_ms)
        try:
            # file:// 로 열어야 상대경로 CSS·이미지·폰트를 불러올 수 있다.
            page.goto(html_path.resolve().as_uri(), wait_until="networkidle")
            page.emulate_media(media="print")
            # 웹폰트가 다 내려받아진 뒤에 출력 (안 기다리면 대체 글꼴로 찍힐 수 있음)
            page.evaluate("document.fonts.ready.then(() => true)")
            # JS 차트 등은 그리기가 끝나면 window.pdfReady = true 로 알려준다 (선택).
            if page.evaluate("'pdfReady' in window"):
                page.wait_for_function("window.pdfReady === true")
            # 크기를 강제 지정하면 HTML 의 @page 보다 뒤에 규칙을 넣어 덮어쓴다
            # (page.pdf 의 format 만 바꾸면 CSS 의 방향 지정이 남아 섞여 나올 수 있음)
            if opts.force_size:
                orientation = "landscape" if opts.landscape else "portrait"
                page.add_style_tag(content=f"@page {{ size: {opts.size} {orientation} !important; }}")

            page.pdf(path=str(pdf_path), **self._pdf_kwargs(opts))
        finally:
            page.close()
        return pdf_path

    @staticmethod
    def _pdf_kwargs(opts: PrintOptions) -> dict:
        kwargs: dict = {
            "format": opts.size or "A4",        # CSS 에 @page size 가 없을 때의 기본값
            "landscape": opts.landscape,
            "print_background": True,           # 배경색·배경 이미지 출력
            "prefer_css_page_size": True,       # 용지 크기·여백은 CSS @page 가 결정
            "outline": opts.outline,            # PDF 책갈피
            "tagged": opts.outline,             # 책갈피 생성에 필요한 구조 정보
        }
        if opts.page_numbers or opts.footer_text:
            kwargs["display_header_footer"] = True
            kwargs["header_template"] = "<div></div>"
            kwargs["footer_template"] = _footer_template(opts)
        return kwargs


def _footer_template(opts: PrintOptions) -> str:
    left = html.escape(opts.footer_text)
    right = (
        '<span class="pageNumber"></span> / <span class="totalPages"></span>'
        if opts.page_numbers
        else ""
    )
    # 크기를 명시하지 않으면 Chromium 기본값(아주 작은 글씨)이 적용된다.
    return (
        f'<div style="width:100%; box-sizing:border-box; padding:0 14mm; font-family:{SYSTEM_KO_FONTS}; '
        f'font-size:8pt; color:#8a8f98; display:flex; justify-content:space-between;">'
        f"<span>{left}</span><span>{right}</span></div>"
    )
