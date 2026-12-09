"""명령줄 실행.

  # 1) 템플릿 + JSON 데이터 → PDF
  python convert.py render report.html data/sample_report.json -o output/report.pdf

  # 2) 이미 있는 HTML 파일(여러 개 가능) → PDF
  python convert.py html page1.html page2.html -o output/
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from pathlib import Path

from .printer import PdfPrinter, PrintOptions
from .render import TEMPLATES_DIR, render_template


def _add_print_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--size", help="용지 크기 강제 지정 (A4, A3, Letter 등). 생략하면 HTML 의 CSS @page 를 따름")
    p.add_argument("--landscape", action="store_true", help="가로 방향")
    p.add_argument("--no-page-numbers", action="store_true", help="바닥글 쪽번호 끄기")
    p.add_argument("--footer", default=None, help="바닥글 왼쪽 문구")
    p.add_argument("--timeout", type=int, default=30, help="렌더링 대기 한도(초), 기본 30")
    p.add_argument("--chrome", default=None, help="Playwright Chromium 대신 쓸 Chrome/Edge 실행 파일 경로")


def _print_options(args: argparse.Namespace, footer_default: str = "") -> PrintOptions:
    return PrintOptions(
        size=args.size,
        landscape=args.landscape,
        page_numbers=not args.no_page_numbers,
        footer_text=args.footer if args.footer is not None else footer_default,
        timeout_ms=args.timeout * 1000,
    )


def cmd_render(args: argparse.Namespace) -> int:
    templates_dir = Path(args.templates).resolve()
    data = json.loads(Path(args.data).read_text(encoding="utf-8")) if args.data else {}

    # 명령줄 옵션이 데이터의 page 설정보다 우선
    page = dict(data.get("page", {}))
    if args.landscape:
        page["orientation"] = "landscape"
    if args.size:
        page["size"] = args.size
    data["page"] = page

    html = render_template(args.template, data, templates_dir=templates_dir)

    out_pdf = Path(args.output or Path(args.template).with_suffix(".pdf").name)
    if args.keep_html:
        html_path = out_pdf.with_suffix(".html")
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(html, encoding="utf-8")
    else:
        tmp = tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8")
        tmp.write(html)
        tmp.close()
        html_path = Path(tmp.name)

    title = data.get("meta", {}).get("title", "")
    opts = _print_options(args, footer_default=title)
    opts.size = None  # 템플릿 모드는 크기·방향을 CSS(@page)로 넘겼으므로 CSS 를 따른다

    t0 = time.perf_counter()
    try:
        with PdfPrinter(args.chrome) as printer:
            printer.print(html_path, out_pdf, opts)
    finally:
        if not args.keep_html:
            html_path.unlink(missing_ok=True)
    print(f"✔ {out_pdf}  ({time.perf_counter() - t0:.1f}s)")
    if args.keep_html:
        print(f"  HTML: {html_path}")
    return 0


def cmd_html(args: argparse.Namespace) -> int:
    inputs = [Path(p) for p in args.inputs]
    missing = [p for p in inputs if not p.exists()]
    if missing:
        print("✘ 파일을 찾을 수 없습니다: " + ", ".join(map(str, missing)), file=sys.stderr)
        return 1

    out = Path(args.output) if args.output else None
    if out and len(inputs) > 1 and out.suffix.lower() == ".pdf":
        print("✘ 입력이 여러 개면 -o 에는 폴더를 지정하세요.", file=sys.stderr)
        return 1

    opts = _print_options(args)
    if args.landscape and not args.size:
        opts.size = "A4"  # 가로 지정 시 CSS 보다 명령줄을 우선

    failed = 0
    with PdfPrinter(args.chrome) as printer:  # 브라우저 1회 실행 후 재사용
        for src in inputs:
            if out is None:
                dst = src.with_suffix(".pdf")
            elif out.suffix.lower() == ".pdf":
                dst = out
            else:
                dst = out / f"{src.stem}.pdf"
            t0 = time.perf_counter()
            try:
                printer.print(src, dst, opts)
                print(f"✔ {src} → {dst}  ({time.perf_counter() - t0:.1f}s)")
            except Exception as e:  # 한 파일 실패가 전체를 멈추지 않게
                failed += 1
                print(f"✘ {src}: {e}", file=sys.stderr)
    return 1 if failed else 0


def cmd_md(args: argparse.Namespace) -> int:
    from datetime import date

    from .markdown_book import collect_markdown, pygments_css, render_chapters

    inputs = [Path(p) for p in args.inputs]
    missing = [p for p in inputs if not p.exists()]
    if missing:
        print("✘ 찾을 수 없습니다: " + ", ".join(map(str, missing)), file=sys.stderr)
        return 1
    files = collect_markdown(inputs)
    if not files:
        print("✘ 마크다운(.md) 파일이 없습니다.", file=sys.stderr)
        return 1

    chapters = render_chapters(
        files, link_base=args.link_base, strip_nav=not args.keep_nav, open_details=not args.keep_folded
    )
    title = args.title or (inputs[0].resolve().name if inputs[0].is_dir() else chapters[0].title)
    page = {"orientation": "landscape"} if args.landscape else {}
    if args.size:
        page["size"] = args.size
    html = render_template("markdown_book.html", {
        "title": title,
        "subtitle": args.subtitle or "",
        "date": date.today().strftime("%Y. %m. %d."),
        "chapters": chapters,
        "cover": not args.no_cover,
        "toc": not args.no_toc and len(chapters) > 1,
        "code_css": pygments_css(),
        "page": page,
    })

    out_pdf = Path(args.output or f"{title}.pdf")
    if args.keep_html:
        html_path = out_pdf.with_suffix(".html")
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(html, encoding="utf-8")
    else:
        tmp = tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8")
        tmp.write(html)
        tmp.close()
        html_path = Path(tmp.name)

    opts = _print_options(args, footer_default=title)
    opts.size = None  # 크기·방향은 CSS(@page)로 넘김
    opts.timeout_ms = max(opts.timeout_ms, 120_000)  # 이미지가 많으면 오래 걸릴 수 있음

    for f in files:
        print(f"  · {f.name}")
    t0 = time.perf_counter()
    try:
        with PdfPrinter(args.chrome) as printer:
            printer.print(html_path, out_pdf, opts)
    finally:
        if not args.keep_html:
            html_path.unlink(missing_ok=True)
    print(f"✔ {out_pdf}  ({len(files)}개 파일, {time.perf_counter() - t0:.1f}s)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="convert.py", description="HTML/CSS → PDF 변환기 (Playwright)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_render = sub.add_parser("render", help="Jinja2 템플릿 + JSON 데이터 → PDF")
    p_render.add_argument("template", help="templates 폴더 안의 템플릿 파일명 (예: report.html)")
    p_render.add_argument("data", nargs="?", help="템플릿에 넣을 JSON 파일")
    p_render.add_argument("-o", "--output", help="출력 PDF 경로")
    p_render.add_argument("--templates", default=str(TEMPLATES_DIR), help="템플릿 폴더 (기본: ./templates)")
    p_render.add_argument("--keep-html", action="store_true", help="중간 HTML 을 PDF 옆에 저장 (디자인 확인용)")
    _add_print_args(p_render)
    p_render.set_defaults(func=cmd_render)

    p_html = sub.add_parser("html", help="HTML 파일 → PDF (여러 개 일괄 변환 가능)")
    p_html.add_argument("inputs", nargs="+", help="변환할 HTML 파일들")
    p_html.add_argument("-o", "--output", help="출력 PDF 파일 또는 폴더 (생략 시 HTML 옆에 저장)")
    _add_print_args(p_html)
    p_html.set_defaults(func=cmd_html)

    p_md = sub.add_parser("md", help="마크다운 여러 개 → 표지·목차가 있는 PDF 한 권")
    p_md.add_argument("inputs", nargs="+", help=".md 파일 또는 폴더 (폴더는 안의 .md 를 이름순으로)")
    p_md.add_argument("-o", "--output", help="출력 PDF 경로 (기본: 제목.pdf)")
    p_md.add_argument("--title", help="표지 제목 (기본: 폴더 이름)")
    p_md.add_argument("--subtitle", help="표지 부제")
    p_md.add_argument("--link-base", help="묶음에 없는 문서로 가는 링크의 기준 URL "
                                         "(예: https://github.com/사용자/저장소/blob/main/폴더/)")
    p_md.add_argument("--keep-nav", action="store_true", help="배지·이전/다음 이동 줄을 지우지 않음")
    p_md.add_argument("--keep-folded", action="store_true", help="<details> 를 펼치지 않음 (요약 줄만 출력)")
    p_md.add_argument("--no-cover", action="store_true", help="표지 빼기")
    p_md.add_argument("--no-toc", action="store_true", help="목차 빼기")
    p_md.add_argument("--keep-html", action="store_true", help="중간 HTML 을 PDF 옆에 저장")
    _add_print_args(p_md)
    p_md.set_defaults(func=cmd_md)

    args = parser.parse_args(argv)
    return args.func(args)
