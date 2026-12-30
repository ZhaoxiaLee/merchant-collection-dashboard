import json
from pathlib import Path
from . import client

ROOT = Path(__file__).parent
TASKS = {
    'collection_analysis': '分析整体收缴进展、风险与跟进重点。',
    'daily_report': '根据当日快照和原因分组撰写日报管理点评。',
    'arrears_analysis': '逐笔归类欠费原因，仅返回各账单的分类标签。',
    'collection_strategy': '为批量账单逐笔生成行动建议与话术。',
    'shop_arrears': '结合分类结果总结单店全部欠费的主要障碍。',
    'shop_strategy': '为单店全部欠费生成一段统一的催缴话术。'
}


def catalog():
    skills = {}
    tools = []
    for path in sorted((ROOT/'prompts').glob('*.md')):
        text = path.read_text()
        header = text.split('---', 2)[1]
        description = next(line.partition(':')[2].strip() for line in header.splitlines()
                           if line.startswith('description:'))
        skills[path.stem] = text
        tools.append(dict(name=path.stem, description=description,
                          parameters=dict(type='object', properties={}, additionalProperties=False)))
    return skills, tools


def run(task, data):
    skills, tools = catalog()
    messages = [
        {'role': 'system', 'content': (ROOT/'agents/operations_manager.md').read_text()},
        {'role': 'user', 'content': TASKS[task]}
    ]
    call, routing = client._request(messages, tools)
    selected = call['function']['name']
    if selected != task:
        raise ValueError('运营经理选择的 Skill 与任务不匹配，请重新生成')
    skill = skills[selected]
    messages.extend([
        {'role': 'assistant', 'content': None, 'tool_calls': [call]},
        {'role': 'tool', 'tool_call_id': call['id'],
         'content': json.dumps(dict(skill=skill, snapshot=data), ensure_ascii=False)}
    ])
    answer, analysis = client._request(messages)
    routing.update(agent='operations-manager', skill=call['function']['name'])
    analysis['routing'] = routing
    return answer, analysis
