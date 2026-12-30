import re
from decimal import Decimal
from . import validator
from .context_builder import aggregate
from .report_generator import report

CATEGORIES = ['总部审批流程','商户资金周转困难','对账争议','对公付款排期','商户经营困难',
              '申请延期','尚未确认原因','其他','待核实']
TERMS = re.compile('总部|审批|批付|财务|付款|排期|对公|转账|周转|现金流|流动资金|经营困难|'
                   '对账|核对|争议|延期|申请|未确认|结算|资金紧张|备货|待支付|已支付|'
                   '催收|已联系|未回复|承诺|待回复|待确认|未到账|已沟通|待沟通|未联系')


def prepare(source, kind, mode):
    if mode not in ('masked','original'):
        raise ValueError('请选择文本处理方式')
    names = sorted({b['merchant'] for b in source['bills'].values() if b['merchant']},key=len,reverse=True)
    def clean(text):
        if not text:
            return ''
        if mode=='original':
            return text
        for name in names:
            text = text.replace(name,'[商户]')
        return ' '.join(TERMS.findall(text)) if mode=='masked' else text
    payload = {}
    for key,b in source['bills'].items():
        payload[key] = dict(reason=clean(b['reason']))
        if kind=='strategy':
            payload[key].update({k:b[k] for k in ('balance_cents','deadline_status','overdue_days',
                                'promised_date','last_contact','next_contact')})
            payload[key]['note'] = clean(b['collection_note'])
    return payload


def classify(source, payload, ask):
    categories, calls = {}, []
    pending = {k:v for k,v in payload.items() if v['reason'].strip()}
    if pending:
        categories, meta = ask('arrears_analysis',pending)
        calls.append(meta)
        validator.check(categories,{k:{'enum':CATEGORIES} for k in pending})
    groups = {}
    total = source['summary']['balance']
    for k,b in source['bills'].items():
        if k not in pending:
            categories[k] = '待核实'
        group = groups.setdefault(categories[k],dict(count=0,balance=0))
        group['count'] += 1
        group['balance'] += b['balance_cents']
    for group in groups.values():
        group['share'] = f"{Decimal(group['balance'])*100/total:.2f}"
    return dict(categories=categories,groups=dict(sorted(groups.items(),key=lambda x:-x[1]['balance']))),calls


def generate(source, options, kind, ask):
    if options.get('authorized') is not True:
        raise ValueError('请确认授权发送预览数据')
    payload = prepare(source,kind,options.get('mode'))
    if kind=='strategy':
        answers, calls = {}, []
        keys = list(payload)
        for start in range(0,len(keys),10):
            batch = {k:payload[k] for k in keys[start:start+10]}
            result,meta = ask('collection_strategy',batch)
            validator.check(result,{k:validator.obj(dict(strategy=validator.TEXT,message=validator.TEXT)) for k in batch})
            for item in result.values():
                for text in item.values():
                    validate_strategy(text)
            answers.update(result)
            calls.append(meta)
        return answers,calls
    result,calls = classify(source,payload,ask)
    if kind=='report':
        data = aggregate(source)
        data['groups'] = result['groups']
        answer,meta = ask('daily_report',data)
        calls.append(meta)
        result['narrative'] = validator.narrative(answer,source['bills'],'收缴日报')
        result['report'] = report(source,result['groups'],answer)
    return result,calls


def shop_analysis(source, kind, ask):
    if not source['bills']:
        return {}, []
    data = prepare(source,'strategy','original')
    for key, bill in source['bills'].items():
        data[key]['fee_item'] = bill['fee_item']
    if kind == 'arrears':
        result, calls = classify(source,data,ask)
        answer, meta = ask('shop_arrears',dict(bills=data, categories=result['categories']))
        validator.check(answer,dict(summary=validator.TEXT))
        validator.verify_text(answer['summary'])
        result.update(answer)
        return result, calls + [meta]
    result, meta = ask('shop_strategy',data)
    validator.check(result,dict(message=validator.TEXT))
    validate_strategy(result['message'])
    return result, [meta]


def validate_strategy(text):
    validator.verify_text(text)
    if re.search('减免|免除|优惠|折扣|延期|宽限|同意|保证|承诺(?!日期|时间|付款日)|批准|豁免|减租|免租|可以晚|允许|接受|可延|可缓',text):
        raise ValueError('催收建议涉及商业条件，请重新生成')
