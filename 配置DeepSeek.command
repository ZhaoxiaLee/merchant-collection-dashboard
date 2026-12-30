#!/bin/bash
set -e
cd "$(dirname "$0")"
umask 077
.venv/bin/python - <<'PY'
import getpass
from pathlib import Path
from dotenv import set_key
key = getpass.getpass('请输入 DeepSeek API Key（隐藏输入）').strip()
if not key or any(ch.isspace() for ch in key):
    raise SystemExit('密钥格式错误')
path = Path('.env')
path.touch(mode=0o600)
path.chmod(0o600)
set_key(str(path), 'DEEPSEEK_API_KEY', key)
print('已保存，请在 AI 智能分析页面测试连接。')
PY
