"""Regression test: fill missing Excel follow-ups by invoice ID without overwrites."""
from pathlib import Path
from tempfile import TemporaryDirectory
from openpyxl import load_workbook
import database as d
with TemporaryDirectory() as tmp:
    p=Path(tmp); c=d.connect(p/'test.sqlite3')
    first=d.DEMO/'2025-04-18_收缴模拟输入.xlsx'
    d.import_snapshot(c,first,'2025-04-18')
    d.save_followup(c,'MX-250402',{'reason':'人工确认保留','promised_date':'2025-04-25'})
    d.save_followup(c,'MX-250403',{'reason':'人工后清空'})
    d.save_followup(c,'MX-250403',{'reason':None})
    r=d.import_snapshot(c,first,'2025-04-18',sync_followup=True)
    assert r['skipped'] and r['followups_synced']==99,r
    assert d.get_bill(c,'MX-250402')['reason']=='人工确认保留'
    assert d.get_bill(c,'MX-250402')['promised_date']=='2025-04-25'
    assert d.get_bill(c,'MX-250403')['reason'] is None
    assert d.get_bill(c,'MX-250403')['promised_date']=='2025-04-20'
    assert d.get_bill(c,'MX-250404')['reason']=='换季备货占用资金，剩余租金待补'
    assert d.import_snapshot(c,first,'2025-04-18',sync_followup=True)['followups_synced']==0
    assert d.summary(c)['count']==100
    second=d.DEMO/'2025-04-19_收缴模拟输入.xlsx'
    w=load_workbook(second);s=w['收缴表']
    old=set(r[0] for r in c.execute('SELECT bill_id FROM bills'))
    new=next(r[1] for r in w['数据源'].iter_rows(min_row=2,values_only=True) if r[1] not in old)
    row=next((i for i in range(7,s.max_row+1) if s.cell(i,5).value==new),s.max_row+1)
    s.cell(row,5).value=new;s.cell(row,23).value='新增账单跟进原因';s.cell(row,18).value='2025-04-24'
    f=p/'second.xlsx';w.save(f)
    r=d.import_snapshot(c,f,'2025-04-19',sync_followup=True)
    assert r['followups_synced']>=1
    assert d.get_bill(c,new)['reason']=='新增账单跟进原因' and d.get_bill(c,new)['promised_date']=='2025-04-24'
    assert d.get_bill(c,'MX-250402')['reason']=='人工确认保留'
    assert d.import_snapshot(c,first,'2025-04-18',sync_followup=True)['followups_synced']==0
    assert d.summary(c)['count']==110
    print('Excel 同日补充、新账单补充、保留人工值和主动清空、重复导入及历史保护：通过')
    c.close()
