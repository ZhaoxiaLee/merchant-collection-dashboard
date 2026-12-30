import json
from contextlib import closing
from datetime import datetime, timezone
import database as db
from . import client, config, validator, operations, manager
from .context_builder import snapshot

def analyze(source, options):
    trend = source['trend']
    changes = [
        dict(start=prev['date'], end=current['date'],
             due_change=current['due']-prev['due'], paid_change=current['paid']-prev['paid'],
             balance_change=current['balance']-prev['balance'])
        for prev, current in zip(trend, trend[1:])
    ]
    bills = [dict(id=key, balance=b['balance_cents'], status=b['deadline_status'],
                  overdue_days=b['overdue_days'], promised_date=b['promised_date'],
                  last_contact=b['last_contact'], next_contact=b['next_contact'],
                  reason=b['reason'], note=b['collection_note'])
             for key,b in source['bills'].items()]
    exposure = {}
    for bill in bills:
        status = bill['status']
        exposure[status] = exposure.get(status,0) + bill['balance']
    data = dict(summary=source['summary'], changes=changes, fees=source['fees'],
                balance_by_status=exposure, bills=bills)
    answer, meta = manager.run('collection_analysis', data)
    return validator.narrative(answer,source['bills'],'收缴分析'), [meta]


HANDLERS = ('analyze','arrears','strategy','report')


def dispatch(path, db_path, options=None):
    shop_request = path.startswith('shop/')
    if shop_request:
        path = path[5:]
        if path not in ('arrears','strategy') or not isinstance(options,dict) or not options.get('shop') or not options.get('query') or options.get('kind')=='report':
            raise ValueError('店铺分析范围无效')
    if options is None and path=='status':
        return config.status()
    if options is not None and path=='test':
        return client.test_connection()
    with closing(db.connect(db_path)) as c:
        c.execute('BEGIN')
        fingerprint, source = snapshot(c)
        if options is None and path=='history':
            records = []
            for row in c.execute('SELECT * FROM ai_analysis_records ORDER BY id DESC'):
                record = dict(row)
                record['current'] = row['fingerprint']==fingerprint
                for k in ('source','result','usage'):
                    record[k] = json.loads(row[k])
                records.append(record)
            return dict(records=records,source=source,fingerprint=fingerprint)
        if isinstance(options,dict) and not shop_request and (options.get('query') or options.get('shop')):
            raise ValueError('总体分析仅支持全量数据')
        if shop_request:
            query = options.get('query','')
            if not isinstance(query,str):
                raise ValueError('搜索条件无效')
            if not query.strip():
                raise ValueError('请选择店铺')
            _, source = snapshot(c,query.strip(),options['shop'])
        c.commit()
        if path=='preview' and isinstance(options,dict):
            if options.get('fingerprint')!=fingerprint:
                raise ValueError('数据已变化，请刷新后重新确认')
            kind = options.get('kind')
            if kind not in ('arrears','strategy','report'):
                raise ValueError('预览类型错误')
            return operations.prepare(source,kind,options.get('mode'))
        if options is None or path not in HANDLERS or not isinstance(options,dict):
            raise ValueError('AI 请求无效')
        if options.get('fingerprint')!=fingerprint:
            raise ValueError('数据已变化，请刷新后重新确认')
        if shop_request:
            result, calls = operations.shop_analysis(source,path,manager.run)
        elif path=='analyze':
            result, calls = analyze(source,options)
        else:
            result, calls = operations.generate(source,options,path,manager.run)
        if path=='report' and options.get('combined'):
            result['analysis'], extra = analyze(source,options)
            calls.extend(extra)
        with c:
            c.execute('BEGIN IMMEDIATE')
            if snapshot(c)[0]!=fingerprint:
                raise ValueError('分析期间数据已变化，请重新生成')
            record = dict(kind=path,day=source['summary']['date'],fingerprint=fingerprint,
                          created=datetime.now(timezone.utc).isoformat(),version='1.0',
                          model=calls[0]['model'] if calls else '本地统计',
                          source=source,result=result,usage=calls)
            c.execute('''INSERT INTO ai_analysis_records
                (kind,day,fingerprint,created,version,model,source,result,usage)
                VALUES (:kind,:day,:fingerprint,:created,:version,:model,:source,:result,:usage)''',
                {k:json.dumps(v,ensure_ascii=False) if isinstance(v,(dict,list)) else v for k,v in record.items()})
        return record
