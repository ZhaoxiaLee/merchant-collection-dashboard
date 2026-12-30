import hashlib, json
import database as db

PRIORITY = {'逾期':1,'今日到期':2,'未约定':3,'未到期':4}


def snapshot(c, query='', shop=None):
    scope = " AND (instr(lower(merchant),?) OR instr(lower(stall),?))" if query else ""
    params = (query.lower(), query.lower()) if query else ()
    if shop is not None:
        if not isinstance(shop,list) or len(shop)!=2 or not all(isinstance(v,str) for v in shop):
            raise ValueError('店铺选择无效')
        scope = " AND merchant=? AND coalesce(stall,'')=?"
        params = shop
    summary = db.summary(c, scope=scope, params=params)
    if not summary:
        raise ValueError('请先导入财务数据')
    day = summary['date']
    if not summary['count']:
        raise ValueError('当前快照没有匹配的店铺或铺位')
    rows = db.current_bills(c)
    if query:
        rows = [dict(r) for r in c.execute('SELECT * FROM active_receivables WHERE 1=1'+scope, params)]
    summary['merchants'] = len({b['merchant'] for b in rows})
    trend = [db.summary(c,r[0],scope,params) for r in c.execute(
        'SELECT snapshot_date FROM imports WHERE period=? ORDER BY snapshot_date',(day[:7],))]
    fees = [dict(r) for r in c.execute('''SELECT fee_item, count(*) count, sum(due_cents) due,
        sum(paid_cents) paid, sum(balance_cents) balance FROM snapshots
        WHERE snapshot_date=?'''+scope+' GROUP BY fee_item ORDER BY fee_item',(day,*params))]
    for fee in fees:
        fee['rate'] = fee['paid']/fee['due'] if fee['due'] else None
    tasks = sorted((b for b in rows if b['balance_cents']),
                   key=lambda b:(PRIORITY[b['deadline_status']],-b['balance_cents'],b['bill_id']))
    bills = {}
    for i,b in enumerate(tasks,1):
        bills[f'B{i}'] = {k:b[k] for k in ('bill_id','merchant','balance_cents','deadline_status',
            'promised_date','overdue_days','reason','last_contact','next_contact','collection_note')}
        if shop is not None:
            bills[f'B{i}']['fee_item'] = b['fee_item']
        bills[f'B{i}']['priority'] = PRIORITY[b['deadline_status']]
    imports = [dict(r) for r in c.execute('SELECT snapshot_date,fingerprint FROM imports ORDER BY snapshot_date')]
    source = dict(summary=summary,trend=trend,fees=fees,bills=bills,imports=imports)
    if query:
        source['query'] = query
        source['matches'] = sorted({(b['merchant'], b['stall'] or '') for b in rows})
    fingerprint = hashlib.sha256(json.dumps(source,sort_keys=True).encode()).hexdigest()
    return fingerprint, source


def aggregate(source):
    return dict(summary=source['summary'],trend=source['trend'],fees=source['fees'],
                bills=[dict(id=k,balance=b['balance_cents'],status=b['deadline_status'])
                       for k,b in source['bills'].items()])
