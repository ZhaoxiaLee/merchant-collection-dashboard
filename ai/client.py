import json
import logging
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from .config import config

ERRORS = {401:'密钥无效', 402:'余额不足', 429:'请求频率过高', 400:'请求格式错误',
          422:'模型或参数无效', 500:'服务异常', 503:'服务繁忙'}


def complete(prompt, data):
    return _request([
        {'role':'system','content':prompt},
        {'role':'user','content':json.dumps(data, ensure_ascii=False)}
    ])


def _request(messages, tools=None):
    key, model = config()
    if not key:
        raise ValueError('请先配置 DeepSeek 密钥')
    started = datetime.now(timezone.utc).isoformat()
    body = dict(model=model, stream=False, thinking={'type':'disabled'}, messages=messages)
    if tools:
        body.update(tools=[{'type':'function','function':tool} for tool in tools], tool_choice='required')
    else:
        body['response_format'] = {'type':'json_object'}
    request = Request('https://api.deepseek.com/chat/completions', json.dumps(body).encode(),
                      {'Authorization':'Bearer '+key, 'Content-Type':'application/json'})
    usage = None
    try:
        with urlopen(request, timeout=60) as response:
            result = json.load(response)
        usage = {k:result['usage'][k] for k in ('prompt_tokens','completion_tokens','total_tokens')}
        choice = result['choices'][0]
        meta = dict(model=model, started=started, usage=usage)
        if any(type(v)!=int or v<0 for v in usage.values()):
            raise ValueError
        if tools:
            calls = choice['message']['tool_calls']
            if choice['finish_reason'] != 'tool_calls' or len(calls)!=1:
                raise ValueError
            call = calls[0]
            function = call['function']
            if (call['type']!='function' or function['name'] not in {tool['name'] for tool in tools}
                    or json.loads(function['arguments'])!={} or not call['id']
                    or key in json.dumps(call)):
                raise ValueError
            return call, meta
        content = choice['message']['content']
        if choice['finish_reason'] != 'stop' or key in content:
            raise ValueError
        decoded = json.loads(content)
        if key in json.dumps(decoded,ensure_ascii=False):
            raise ValueError
        return decoded, meta
    except HTTPError as exc:
        raise ValueError(ERRORS.get(exc.code,'DeepSeek 请求失败')) from None
    except TimeoutError:
        raise ValueError('DeepSeek 请求超时') from None
    except OSError:
        raise ValueError('DeepSeek 网络连接失败') from None
    except (TypeError, ValueError, KeyError, IndexError):
        raise ValueError('DeepSeek 响应无效或不完整') from None
    finally:
        logging.getLogger(__name__).warning('DeepSeek %s %s %s', started, model, usage)


def test_connection():
    result, meta = complete('仅返回 JSON {"ok":true}', {})
    if not isinstance(result,dict) or result.get('ok') is not True:
        raise ValueError('连接测试响应异常')
    return meta
