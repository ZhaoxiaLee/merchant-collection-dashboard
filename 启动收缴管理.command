#!/bin/bash
set -e
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null 2>&1; then
  echo "未检测到 Python 3，请先安装 Python 3，再双击本文件。"
  exit 1
fi
if [ ! -x .venv/bin/python ]; then python3 -m venv .venv; fi
if ! .venv/bin/python -c 'import openpyxl, dotenv, jsonschema' >/dev/null 2>&1; then
  echo "首次运行需要联网安装依赖..."
  .venv/bin/python -m pip install -r requirements.txt
fi
.venv/bin/python app.py
