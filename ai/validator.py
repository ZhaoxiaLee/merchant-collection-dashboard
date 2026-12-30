import re
from jsonschema import validate, ValidationError

TEXT = {'type':'string','minLength':1,'maxLength':600,'pattern':r'\S'}


def obj(fields):
    return dict(type='object',properties=fields,required=list(fields),additionalProperties=False)


def check(result, fields):
    try:
        validate(result,obj(fields))
    except ValidationError:
        raise ValueError('AI 返回字段或账单标识不符合要求') from None


def narrative(result, ids, task='分析'):
    check(result,dict(summary=TEXT,observations=TEXT,risks=TEXT,actions=TEXT,
                      ids=dict(type='array',items=dict(type='string',enum=list(ids)) if ids else False,uniqueItems=True)))
    for field, label in [('summary','结论'),('observations','依据'),('risks','风险'),('actions','跟进建议')]:
        verify_text(result[field], f'{task}的{label}')
    return result


NUMERIC_TEXT = re.compile(
    r'[\d%％¥￥]|百分之|千分之|万分之'
    r'|[零〇一二两三四五六七八九十壹贰叁肆伍陆柒捌玖拾佰仟][零〇一二两三四五六七八九十壹贰叁肆伍陆柒捌玖拾佰仟百千万亿]*'
    r'(?:[万亿千百]+(?!货|一|全|分|元化)|元(?!化|素)|块|成|倍|点|角|厘)'
    r'|(?:金额|余额|欠款|实收|应收|回款)\s*(?:为|约|达|超)?\s*[百千万亿](?!货|一|全)'
)


def verify_text(value, field='AI 文本'):
    if NUMERIC_TEXT.search(value):
        raise ValueError(f'{field}包含未经核对的数值，请重新生成')
