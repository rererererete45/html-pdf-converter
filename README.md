# html-pdf-converter

**Python + HTML + CSS + Playwright** 로 만드는 PDF 변환기입니다.
문서의 내용은 JSON 으로, 모양은 HTML·CSS 로 관리하고, Playwright 가 띄운 Chromium 이 그 HTML 을 그대로 PDF 로 출력합니다.

![미리보기](docs/preview.png)

- 결과 예시: [`examples/sample_report.pdf`](examples/sample_report.pdf) (템플릿 모드), [`examples/landscape_card.pdf`](examples/landscape_card.pdf) (HTML 모드)

## 특징

- **CSS 그대로**: Grid, Flexbox, 웹폰트, SVG, JS 차트까지 브라우저에서 보이는 모습 그대로 PDF 로 출력
- **한글 폰트 내장**: Pretendard(woff2)를 프로젝트에 포함해 어느 PC 에서 돌려도 결과가 같음
- **두 가지 모드**: Jinja2 템플릿 + JSON 데이터 → PDF / 이미 있는 HTML 파일 → PDF
- **일괄 변환**: 브라우저를 한 번만 띄우고 여러 파일을 연달아 변환
- **인쇄 설정**: `@page` 로 용지·방향·여백, 쪽번호 바닥글, 표·그림 잘림 방지, 표 머리행 반복

## 설치

```bash
pip install -r requirements.txt
playwright install chromium
```

> 회사 PC 등에서 `playwright install` 이 막혀 있다면, 이미 설치된 Chrome/Edge 를 쓸 수 있습니다.
> `--chrome "C:\Program Files\Google\Chrome\Application\chrome.exe"` 옵션을 주거나 환경변수 `PDFCONV_CHROME` 에 경로를 지정하세요.

## 사용법

### 1) 템플릿 + 데이터 → PDF

```bash
python convert.py render report.html data/sample_report.json -o output/report.pdf

# 같은 데이터로 A4 가로형
python convert.py render report.html data/sample_report.json -o output/report_landscape.pdf --landscape

# 중간 HTML 도 저장 (브라우저로 열어서 디자인 확인할 때)
python convert.py render report.html data/sample_report.json -o output/report.pdf --keep-html
```

### 2) HTML 파일 → PDF

```bash
python convert.py html examples/landscape_card.html                 # HTML 옆에 PDF 저장
python convert.py html a.html b.html c.html -o output/              # 여러 개를 폴더로
python convert.py html page.html -o out.pdf --size A3 --landscape   # 용지 강제 지정
```

### 공통 옵션

| 옵션 | 설명 |
|---|---|
| `--size A4` | 용지 크기 강제 지정. 생략하면 HTML 의 CSS `@page` 를 따름 |
| `--landscape` | 가로 방향 |
| `--no-page-numbers` | 바닥글 쪽번호 끄기 |
| `--footer "문구"` | 바닥글 왼쪽 문구 (템플릿 모드는 기본값이 문서 제목) |
| `--timeout 30` | 렌더링 대기 한도(초) |
| `--chrome 경로` | Playwright Chromium 대신 쓸 Chrome/Edge 실행 파일 |

### 파이썬 코드에서 쓰기

```python
from pathlib import Path
from pdf_converter import PdfPrinter, PrintOptions

with PdfPrinter() as printer:                       # 브라우저 1회 실행
    for html in Path("pages").glob("*.html"):
        printer.print(html, Path("output") / f"{html.stem}.pdf",
                      PrintOptions(footer_text="사내 보고서"))
```

## 폴더 구조

```
html-pdf-converter/
├── convert.py               # 실행 파일 (python convert.py --help)
├── pdf_converter/
│   ├── render.py            # Jinja2 템플릿 렌더링 (+ comma, signed 필터)
│   ├── printer.py           # Playwright 로 PDF 출력 (폰트·JS 렌더링 대기, 바닥글)
│   └── cli.py               # 명령줄 옵션
├── templates/
│   ├── base.html            # 공통 뼈대: 폰트·인쇄 CSS·@page
│   └── report.html          # 보고서 예시 (표지·요약·KPI·막대그래프·표·본문)
├── static/
│   ├── css/base.css         # 폰트 정의, 페이지 나눔 규칙
│   ├── css/report.css       # 보고서 디자인
│   └── fonts/               # Pretendard woff2 + OFL 라이선스
├── data/sample_report.json  # 예시 데이터 (가상)
└── examples/                # 예시 HTML 과 결과 PDF
```

## 새 문서 형식 만들기

1. `templates/` 에 새 HTML 을 만들고 `{% extends "base.html" %}` 로 상속 → 폰트·인쇄 설정이 자동 적용
2. 디자인은 `static/css/` 에 CSS 파일을 추가해 `{% block head %}` 에서 불러오기
3. 데이터 JSON 을 만들고 `python convert.py render 새템플릿.html 데이터.json`

템플릿 안에서 정적 파일은 `{{ static_url }}/css/파일.css` 처럼 참조합니다.
데이터 키에 오타가 있으면 조용히 빈칸으로 넘어가지 않고 에러가 나도록 설정돼 있습니다(`StrictUndefined`). 없어도 되는 값은 `{{ 값 | default("") }}` 로 쓰세요.

## 인쇄 CSS 요령

```css
@page { size: A4 landscape; margin: 15mm; }       /* 용지·방향·여백 */
.page-break { break-after: page; }                /* 강제 페이지 넘김 */
table, figure, .card { break-inside: avoid; }     /* 페이지 경계에서 잘리지 않게 */
h2 { break-after: avoid; }                        /* 제목만 페이지 끝에 남지 않게 */
thead { display: table-header-group; }            /* 표 머리행을 페이지마다 반복 */
body { print-color-adjust: exact; }               /* 배경색 출력 */
```

**JS 로 그리는 차트**는 그리기가 끝난 시점에 `window.pdfReady = true` 를 설정하면, 변환기가 그때까지 기다렸다가 출력합니다. 페이지 맨 앞에서 `window.pdfReady = false` 로 선언해 두면 됩니다 ([예시](examples/landscape_card.html)). 차트 애니메이션은 꺼 두는 편이 안전합니다.

## 자주 생기는 문제

- **한글이 □ 로 나옴** → 본문은 내장 폰트를 쓰지만, 바닥글은 시스템 폰트(맑은 고딕 등)를 씁니다. 리눅스 서버라면 `fonts-noto-cjk` 를 설치하세요.
- **배경색이 안 나옴** → `print_background=True` 가 기본으로 켜져 있습니다. CSS 에 `print-color-adjust: exact` 가 있는지 확인하세요.
- **바닥글이 안 보임** → `@page` 의 아래 여백이 너무 작으면 바닥글이 들어갈 자리가 없습니다 (15mm 이상 권장).
- **이미지가 빠짐** → HTML 을 `file://` 로 여는 구조라 상대경로가 동작합니다. HTML 파일 기준 경로가 맞는지 확인하세요.

## 라이선스

- 폰트: [Pretendard](https://github.com/orioncactus/pretendard) — SIL Open Font License 1.1 (`static/fonts/OFL.txt`)
