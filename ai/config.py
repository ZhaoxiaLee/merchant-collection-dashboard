import os
from pathlib import Path
from dotenv import dotenv_values


def config():
    values = dotenv_values(Path(__file__).resolve().parents[1] / '.env', interpolate=False)
    key = os.getenv('DEEPSEEK_API_KEY', values.get('DEEPSEEK_API_KEY') or '').strip()
    model = os.getenv('DEEPSEEK_MODEL', values.get('DEEPSEEK_MODEL') or 'deepseek-flash').strip()
    if not model or key and key in model:
        raise ValueError('模型配置错误')
    return key, model


def status():
    key, model = config()
    return dict(configured=bool(key), model=model)
