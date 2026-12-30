#!/usr/bin/env python3
"""Monthly receivables database. Financial imports never overwrite manual follow-ups."""
from pathlib import Path
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import json
import sqlite3
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent
DB = ROOT/'data'/'收缴管理.sqlite3'
DEMO = ROOT/'模拟数据'
HEADERS = ['账期','账单编号','商户名称','楼层','业态','经营类别','铺位号','账单摘要','减免费用','费用项目','计费起','计费止','原始应收（元）','本期应收（元）','调整项（元）','实收（元）','剩余（元）']
DATA_FIELDS = ['bill_id','period','merchant','floor','category','operation','stall','description','fee_item','charge_start','charge_end','original_cents','waiver_cents','adjustment_cents','due_cents','paid_cents','balance_cents']
MANUAL_FIELDS = {'promised_date':'约定收缴日','collection_note':'收缴情形','reason':'欠费原因','last_contact':'最近沟通日期','next_contact':'下次跟进日期'}


def connect(path=DB):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(path,timeout=15)
    c.row_factory=sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    c.executescript((ROOT/'schema.sql').read_text(encoding='utf-8'))
    return c


def text(v):
    return str(v).strip() if v is not None else ''


def as_date(v):
    if isinstance(v,datetime): return v.date().isoformat()
    if isinstance(v,date): return v.isoformat()
    try: return date.fromisoformat(text(v)).isoformat()
    except (ValueError,TypeError): raise ValueError(f'日期无效：{v!r}，应为 YYYY-MM-DD') from None


def cents(v,loc):
    try:
        if v is None or isinstance(v,bool): raise InvalidOperation
        n=Decimal(str(v).strip())
        if not n.is_finite(): raise InvalidOperation
        return int(n.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)*100)
    except (InvalidOperation,ValueError,TypeError):
        raise ValueError(f'{loc} 金额无效：{v!r}') from None


def read_source(path,snapshot_date,include_seeds=False):
    snapshot_date=as_date(snapshot_date)
    book=load_workbook(path,read_only=True,data_only=True)
    try:
        if '数据源' not in book.sheetnames: raise ValueError('缺少数据源工作表')
        sheet=book['数据源']
        header=[text(x) for x in next(sheet.iter_rows(min_row=1,max_row=1,max_col=17,values_only=True))]
        if header!=HEADERS: raise ValueError('数据源表头与原始模板不一致')
        records={}
        for row_num,row in enumerate(sheet.iter_rows(min_row=2,max_col=17,values_only=True),2):
            if all(v in (None,'') for v in row): continue
            period,bill,merchant,floor,category,operation,stall,desc,waiver,fee,start,end,original,due,adj,paid,balance=row
            required=[period,bill,merchant,floor,category,operation,desc,fee,start,end]
            if any(not text(v) for v in required): raise ValueError(f'数据源第{row_num}行存在必填字段空白')
            bill=text(bill); period=text(period)
            if period!=snapshot_date[:7]: raise ValueError(f'{bill} 不属于导入日期的月度账期')
            if bill in records: raise ValueError(f'账单编号重复：{bill}')
            o,w,a,d,p,b=(cents(v,f'{bill} {label}') for v,label in zip([original,waiver,adj,due,paid,balance],['原始应收','减免','调整','本期应收','实收','余额']))
            if o<0 or w<0 or d<0 or not 0<=p<=d or o+a-w!=d or d-p!=b:
                raise ValueError(f'{bill} 金额不一致，请核对原始应收/调整/实收/余额')
            start,end=as_date(start),as_date(end)
            if start>end or start[:7]!=period or end[:7]!=period: raise ValueError(f'{bill} 计费区间不在当前月')
            records[bill]=(bill,period,text(merchant),text(floor),text(category),text(operation),text(stall) or None,text(desc),text(fee),start,end,o,w,a,d,p,b)
        if not records: raise ValueError('数据源无账单')
        # On the very first import, optionally retain the manual cells already present in the original report.
        seeds={}
        if include_seeds and '收缴表' in book.sheetnames:
            for row in book['收缴表'].iter_rows(min_row=7,max_col=25,values_only=True):
                bill=text(row[4])
                if bill not in records: continue
                values=[as_date(row[17]) if row[17] else None,text(row[18]) or None,text(row[22]) or None,
                        as_date(row[23]) if row[23] else None,as_date(row[24]) if row[24] else None]
                if any(values): seeds[bill]=dict(zip(MANUAL_FIELDS,values))
        return records,seeds
    finally:
        book.close()


def _save_manual(c,bill_id,updates):
    unknown=set(updates)-set(MANUAL_FIELDS)
    if unknown: raise ValueError(f'未知人工字段：{unknown}')
    if not c.execute('SELECT 1 FROM active_receivables WHERE bill_id=?',(bill_id,)).fetchone():raise ValueError('账单不存在：'+bill_id)
    old=c.execute('SELECT * FROM followups WHERE bill_id=?',(bill_id,)).fetchone()
    cleaned={}
    for field,value in updates.items():
        value=text(value) or None
        if value and field in ('promised_date','last_contact','next_contact'): value=as_date(value)
        cleaned[field]=value
    if not cleaned: return
    c.execute('INSERT OR IGNORE INTO followups(bill_id) VALUES (?)',(bill_id,))
    for field,value in cleaned.items():
        before=old[field] if old else None
        if value==before:continue
        c.execute(f'UPDATE followups SET {field}=?,updated_at=CURRENT_TIMESTAMP WHERE bill_id=?',(value,bill_id))
        c.execute('INSERT INTO followup_log(bill_id,field,old_value,new_value) VALUES (?,?,?,?)',(bill_id,field,before,value))


def save_followup(c,bill_id,updates):
    with c:
        _save_manual(c,bill_id,updates)


def save_inline_batch(c,changes):
    """Atomically save inline edits, preserving all other follow-up fields."""
    if not isinstance(changes,list) or not 1<=len(changes)<=1000:
        raise ValueError('每次可批量修改 1 至 1000 笔账单')
    ids=set()
    c.execute('BEGIN IMMEDIATE')
    try:
        for item in changes:
            if not isinstance(item,dict): raise ValueError('跟进数据格式错误')
            bill=item.get('bill_id'); fields=item.get('fields')
            if not isinstance(bill,str) or not isinstance(fields,dict) or not fields or set(fields)-{'reason','promised_date'}:
                raise ValueError('仅支持修改欠费原因和约定收缴日')
            if bill in ids: raise ValueError('批量修改中存在重复账单')
            ids.add(bill)
            for key,value in fields.items():
                if value is not None and not isinstance(value,str):raise ValueError('跟进内容必须为文本')
                if key=='reason' and value and len(value)>500:raise ValueError('欠费原因不能超过500字')
            _save_manual(c,bill,fields)
        result=[get_bill(c,item['bill_id']) for item in changes]
        c.commit()
        return result
    except Exception:
        c.rollback();raise


def _sync_missing_followups(c,seeds):
    """Supplement only unfilled, never-edited Excel follow-up fields by invoice ID."""
    changed=0
    for bill,fields in seeds.items():
        active=c.execute('SELECT 1 FROM active_receivables WHERE bill_id=?',(bill,)).fetchone()
        if not active: continue
        old=c.execute('SELECT * FROM followups WHERE bill_id=?',(bill,)).fetchone()
        updates={}
        for field in ('reason','promised_date'):
            value=fields.get(field)
            if not value or (old and old[field]): continue
            # A deliberate manual clear must survive future imports.
            if c.execute('SELECT 1 FROM followup_log WHERE bill_id=? AND field=? LIMIT 1',(bill,field)).fetchone():
                continue
            updates[field]=value
        if updates:
            _save_manual(c,bill,updates)
            changed+=1
    return changed


def import_snapshot(c,path,snapshot_date,seed_manual=False,sync_followup=False):
    snapshot_date=as_date(snapshot_date)
    records,seeds=read_source(path,snapshot_date,include_seeds=seed_manual or sync_followup)
    fingerprint=hashlib.sha256(json.dumps([records[k] for k in sorted(records)],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    # Transaction covers validation, rows, financial history and first-day manual seeds.
    c.execute('BEGIN IMMEDIATE')
    try:
        latest=c.execute('SELECT MAX(snapshot_date) FROM imports').fetchone()[0]
        old=c.execute('SELECT * FROM imports WHERE snapshot_date=?',(snapshot_date,)).fetchone()
        if old:
            if old['fingerprint']==fingerprint:
                synced=_sync_missing_followups(c,seeds) if sync_followup and snapshot_date==latest else 0
                c.commit(); return {'date':snapshot_date,'skipped':True,'count':old['bill_count'],'added':0,'followups_synced':synced}
            raise ValueError('该日期已存在不同数据。若为最新日期，请先撤销该次导入，再上传新文件。')
        if latest and (snapshot_date<=latest or snapshot_date[:7]!=latest[:7]):
            raise ValueError('目前只支持同一月份内，按日期顺序导入完整累计快照。')
        previous={r['bill_id']:r for r in c.execute('SELECT b.* FROM bills b JOIN snapshots s ON s.bill_id=b.bill_id WHERE s.snapshot_date=?',(latest,))}
        missing=set(previous)-set(records)
        if missing: raise ValueError('累计快照缺少已存在的账单：'+','.join(sorted(missing)[:8]))
        for bill,r in records.items():
            if bill in previous and r[15]<previous[bill]['paid_cents']:
                raise ValueError(f'{bill} 累计实收减少；当前版本不处理退款或冲销')
        c.execute('INSERT INTO imports(snapshot_date,period,fingerprint,source_name,bill_count) VALUES (?,?,?,?,?)',
                  (snapshot_date,snapshot_date[:7],fingerprint,Path(path).name,len(records)))
        cols=','.join(DATA_FIELDS);params=','.join('?' for _ in DATA_FIELDS)
        updates=','.join(f'{f}=excluded.{f}' for f in DATA_FIELDS[1:])
        for r in records.values():
            c.execute(f'INSERT INTO bills({cols},first_seen,last_seen) VALUES ({params},?,?) ON CONFLICT(bill_id) DO UPDATE SET {updates},first_seen=excluded.first_seen,last_seen=excluded.last_seen',
                      (*r,previous[r[0]]['first_seen'] if r[0] in previous else snapshot_date,snapshot_date))
            c.execute(f'INSERT INTO snapshots(snapshot_date,{cols}) VALUES (?,{params})',(snapshot_date,*r))
        # Import initial report's existing follow-up records only once.
        synced=0
        if latest is None and seed_manual:
            for bill,fields in seeds.items(): _save_manual(c,bill,fields)
        elif sync_followup:
            synced=_sync_missing_followups(c,seeds)
        c.commit()
        return {'date':snapshot_date,'skipped':False,'count':len(records),'added':len(set(records)-set(previous)),'followups_synced':synced}
    except Exception:
        c.rollback(); raise


def undo_latest(c,expected_date):
    """Remove only the latest effective import, atomically restore the previous snapshot.
    Keep manual records, including any linked to bills absent from the previous snapshot.
    """
    expected_date=as_date(expected_date)
    c.execute('BEGIN IMMEDIATE')
    try:
        recent=c.execute('SELECT * FROM imports ORDER BY snapshot_date DESC LIMIT 2').fetchall()
        if len(recent)<2:
            raise ValueError('首日基准数据不能撤销；至少导入第二天后才能撤销。')
        latest,previous=recent
        if latest['snapshot_date']!=expected_date:
            raise ValueError('最新数据日期已经变化，请刷新后重新确认。')
        d0,d1=latest['snapshot_date'],previous['snapshot_date']
        # Restore every active bill from the previous valid snapshot. The identity
        # of a bill added on the undone day remains only for follow-up retention.
        fields=DATA_FIELDS[1:]
        prevrows=c.execute('SELECT * FROM snapshots WHERE snapshot_date=?',(d1,)).fetchall()
        assignment=','.join(f'{field}=?' for field in fields)
        for r in prevrows:
            c.execute(f'UPDATE bills SET {assignment},last_seen=? WHERE bill_id=?',
                      (*(r[k] for k in fields),d1,r['bill_id']))
        c.execute('DELETE FROM snapshots WHERE snapshot_date=?',(d0,))
        c.execute('DELETE FROM imports WHERE snapshot_date=?',(d0,))
        # Remove abandoned bill identities when they have no saved manual fields/log.
        # Those with manual information remain hidden until the bill is reimported.
        c.execute("""DELETE FROM bills WHERE NOT EXISTS(SELECT 1 FROM snapshots s WHERE s.bill_id=bills.bill_id)
            AND NOT EXISTS(SELECT 1 FROM followups f WHERE f.bill_id=bills.bill_id)
            AND NOT EXISTS(SELECT 1 FROM followup_log l WHERE l.bill_id=bills.bill_id)""")
        c.execute('INSERT INTO undo_log(snapshot_date,source_name,bill_count) VALUES (?,?,?)',
                  (d0,latest['source_name'],latest['bill_count']))
        c.commit()
        return {'undone_date':d0,'restored_date':d1,'count':previous['bill_count'],
                'removed':latest['bill_count']-previous['bill_count']}
    except Exception:
        c.rollback();raise


def summary(c,snapshot_date=None,scope="",params=()):
    chosen=as_date(snapshot_date) if snapshot_date else c.execute('SELECT MAX(snapshot_date) FROM imports').fetchone()[0]
    if not chosen:return None
    record=c.execute('SELECT * FROM imports WHERE snapshot_date=?',(chosen,)).fetchone()
    if not record: raise ValueError('没有该日期的快照')
    q=c.execute('''SELECT COUNT(*) AS count,SUM(due_cents) due,SUM(paid_cents) paid,SUM(balance_cents) balance,
             SUM(CASE WHEN balance_cents=0 THEN 1 ELSE 0 END) AS "full",
             SUM(CASE WHEN balance_cents>0 AND paid_cents>0 THEN 1 ELSE 0 END) partial,
             SUM(CASE WHEN balance_cents>0 AND paid_cents=0 THEN 1 ELSE 0 END) unpaid
             FROM snapshots WHERE snapshot_date=?'''+scope,(chosen,*params)).fetchone()
    out=dict(q);out['date']=chosen;out['rate']=out['paid']/out['due'] if out['due'] else None
    yesterday=(date.fromisoformat(chosen)-timedelta(days=1)).isoformat()
    old=c.execute('SELECT SUM(paid_cents) FROM snapshots WHERE snapshot_date=?'+scope,(yesterday,*params)).fetchone()[0]
    first=c.execute('SELECT MIN(snapshot_date) FROM imports WHERE period=?',(chosen[:7],)).fetchone()[0]
    # The first snapshot establishes a zero opening collection balance. Later complete
    # cumulative snapshots yield daily additions, not a second sum of cumulative values.
    out['daily_paid']=out['paid'] if chosen==first else (out['paid']-old if old is not None and yesterday[:7]==chosen[:7] else None)
    return out


def get_bill(c,bill_id):
    row=c.execute('SELECT * FROM active_receivables WHERE bill_id=?',(bill_id,)).fetchone()
    return dict(row) if row else None


def current_bills(c):
    return [dict(r) for r in c.execute('SELECT * FROM active_receivables ORDER BY first_seen,bill_id')]


def next_demo(c):
    latest=c.execute('SELECT MAX(snapshot_date) FROM imports').fetchone()[0]
    files=sorted(DEMO.glob('2025-04-*_收缴模拟输入.xlsx'))
    candidates=[p for p in files if latest is None or p.name[:10]>latest]
    if not candidates:return None
    file=candidates[0]
    return import_snapshot(c,file,file.name[:10],seed_manual=latest is None)


def money(n):
    return f'¥{n/100:,.2f}' if n is not None else '缺少上一日快照'


def show(c):
    s=summary(c)
    if not s:print('暂无数据');return
    print(f"\n模拟日期 {s['date']} | 账单 {s['count']} 笔")
    print('应收',money(s['due']),' | 实收',money(s['paid']),' | 待收',money(s['balance']))
    print('今日收缴',money(s['daily_paid']),' | 收缴率',f"{s['rate']:.1%}" if s['rate'] is not None else 'n.a.')
    print(f"已结清 {s['full']} | 部分收缴 {s['partial']} | 未收缴 {s['unpaid']}")
    manual=c.execute('SELECT COUNT(*) FROM followups').fetchone()[0]
    print(f'有跟进记录的账单：{manual} 笔')


def manual_menu(c):
    bill_id=input('输入账单编号（例如 MX-250402）：').strip()
    bill=get_bill(c,bill_id)
    if not bill:print('没有找到该账单');return
    print(f"{bill['merchant']} | 应收 {money(bill['due_cents'])} | 待收 {money(bill['balance_cents'])} | {bill['financial_status']} | {bill['deadline_status']}")
    print('直接回车保留原值，输入 - 清空；日期使用 YYYY-MM-DD。')
    changes={}
    for field,label in MANUAL_FIELDS.items():
        v=input(f'{label} [{bill[field] or "空白"}]：').strip()
        if v: changes[field]=None if v=='-' else v
    save_followup(c,bill_id,changes)
    print('人工跟进信息已保存。')


def main():
    c=connect()
    try:
        if summary(c) is None:
            next_demo(c)
        while True:
            print('\n收缴管理数据库（模拟月）')
            show(c)
            print('\n1 导入下一天演示数据\n2 编辑人工跟进信息\n3 查看历史日汇总\n4 导入自选数据源\n0 退出')
            action=input('请选择：').strip()
            try:
                if action=='0':break
                if action=='1':
                    r=next_demo(c)
                    print('演示数据全部导入完毕。' if r is None else f"已导入 {r['date']}，新增 {r['added']} 笔。")
                elif action=='2':manual_menu(c)
                elif action=='3':
                    for row in c.execute('SELECT snapshot_date FROM imports ORDER BY snapshot_date'):
                        show_date(c,row[0])
                elif action=='4':
                    p=input('输入或拖入 Excel 文件路径：').strip().strip('"').strip("'")
                    d=input('累计快照日期（YYYY-MM-DD）：').strip()
                    r=import_snapshot(c,p,d)
                    print('相同数据已导入，本次跳过。' if r['skipped'] else f"已导入 {d}，新增 {r['added']} 笔。")
                else:print('请选择 0–4')
            except (ValueError,OSError,sqlite3.Error) as exc: print('操作未完成：',exc)
    except (EOFError,KeyboardInterrupt):print('\n退出，已保存的数据不会丢失。')
    finally:c.close()


def show_date(c,d):
    s=summary(c,d)
    print(f"{d} | {s['count']} 笔 | 应收 {money(s['due'])} | 实收 {money(s['paid'])} | 待收 {money(s['balance'])} | 今日新增 {money(s['daily_paid'])}")


if __name__=='__main__': main()
