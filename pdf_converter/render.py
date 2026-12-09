"""Jinja2 템플릿 + 데이터 → HTML 렌더링."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = PROJECT_ROOT / "templates"
STATIC_DIR = PROJECT_ROOT / "static"


def _comma(value: Any, digits: int = 0) -> str:
    """천 단위 콤마. 숫자가 아니면 그대로 돌려준다."""
    try:
        return f"{float(value):,.{digits}f}"
    except (TypeError, ValueError):
        return str(value)


def _signed(value: Any, digits: int = 1) -> str:
    """증감률 표시용: +3.2 / -1.0"""
    try:
        return f"{float(value):+.{digits}f}"
    except (TypeError, ValueError):
        return str(value)


def build_env(templates_dir: Path = TEMPLATES_DIR) -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html", "htm"]),
        undefined=StrictUndefined,  # 데이터 키 오타를 조용히 넘기지 않고 바로 에러로 알림
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["comma"] = _comma
    env.filters["signed"] = _signed
    return env


def render_template(
    template_name: str,
    context: dict[str, Any],
    templates_dir: Path = TEMPLATES_DIR,
    static_dir: Path = STATIC_DIR,
) -> str:
    """템플릿을 렌더링해 HTML 문자열을 돌려준다.

    템플릿 안에서는 ``{{ static_url }}/css/base.css`` 처럼 정적 파일을 참조한다.
    static_url 은 절대 file:// 경로라서, 렌더링된 HTML 을 어디에 저장해도
    CSS·폰트·이미지가 깨지지 않는다.
    """
    env = build_env(templates_dir)
    ctx = {"page": {}, **context, "static_url": static_dir.resolve().as_uri()}
    return env.get_template(template_name).render(**ctx)
