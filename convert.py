#!/usr/bin/env python3
"""HTML/CSS → PDF 변환기 실행 파일. 사용법: python convert.py --help"""

import sys

from pdf_converter.cli import main

if __name__ == "__main__":
    sys.exit(main())
