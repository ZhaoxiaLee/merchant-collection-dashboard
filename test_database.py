"""Isolated acceptance test; does not alter the delivered database."""
from pathlib import Path
from tempfile import TemporaryDirectory
from openpyxl import load_workbook
import database as d

expected={
 '2025-04-18':(100,39557401,31330120,8227281,60,25,15,31330120),
 '2025-04-19':(110,43737652,33029299,10708353,66,26,18,1699179),
 '2025-04-20':(120,45188370,34599334,10589036,73,26,21,1570035),
 '2025-04-21':(135,52459250,36029971,16429279,76,29,30,1430637),
 '2025-04-22':(150,59270002,41541569,17728433,85,35,30,5511598),
}
with TemporaryDirectory() as tmp:
    p=Path(tmp)
    c=d.connect(p/'test.sqlite3')
    target='MX-250402'
    manual={'promised_date':'2025-04-19','reason':'测试：总部审批延迟','collection_note':'申请延期','last_contact':'2025-04-18','next_contact':'2025-04-21'}
    for i,(day,wanted) in enumerate(expected.items()):
        r=d.next_demo(c); assert r['date']==day and not r['skipped']
        s=d.summary(c)
        assert tuple(s[k] for k in ['count','due','paid','balance','full','partial','unpaid','daily_paid'])==wanted
        if i==0:
            assert c.execute('SELECT COUNT(*) FROM followups').fetchone()[0]==100
            d.save_followup(c,target,manual)
        c.close();c=d.connect(p/'test.sqlite3') # verify that changes survive restart
        bill=d.get_bill(c,target)
        assert all(bill[k]==v for k,v in manual.items())
        assert bill['deadline_status']=={'2025-04-18':'未到期','2025-04-19':'今日到期','2025-04-20':'逾期','2025-04-21':'逾期','2025-04-22':'已结清'}[day]
        if day=='2025-04-20': assert bill['overdue_days']==1
        if day=='2025-04-21': assert bill['overdue_days']==2
        if day=='2025-04-22': assert bill['overdue_days']==0
        again=d.import_snapshot(c,d.DEMO/f'{day}_收缴模拟输入.xlsx',day)
        assert again['skipped'] and c.execute('SELECT COUNT(*) FROM bills').fetchone()[0]==wanted[0]
        print(day, '账单、金额、状态、人工字段、重复导入均通过')
    assert c.execute('SELECT COUNT(*) FROM snapshots').fetchone()[0]==615
    assert c.execute('SELECT COUNT(*) FROM imports').fetchone()[0]==5
    assert c.execute('PRAGMA foreign_key_check').fetchall()==[]
    assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
    # Changed same-day data is refused; latest data unchanged.
    w=load_workbook(d.DEMO/'2025-04-22_收缴模拟输入.xlsx')
    src=w['数据源'];src.cell(2,3).value='测试不同数据'; f=p/'altered.xlsx';w.save(f);w.close()
    try:d.import_snapshot(c,f,'2025-04-22')
    except ValueError as e:assert '不同数据' in str(e);print('同日不同数据拒绝：通过')
    else:raise AssertionError('changed snapshot accepted')
    # A later full snapshot missing an existing bill is refused without partial insert.
    w=load_workbook(d.DEMO/'2025-04-22_收缴模拟输入.xlsx');w['数据源'].delete_rows(2,1);f=p/'missing.xlsx';w.save(f);w.close()
    try:d.import_snapshot(c,f,'2025-04-23')
    except ValueError as e:assert '缺少已存在' in str(e);print('不完整快照拒绝且事务回滚：通过')
    else:raise AssertionError('incomplete snapshot accepted')
    assert c.execute('SELECT COUNT(*) FROM imports').fetchone()[0]==5
    assert c.execute('SELECT COUNT(*) FROM bills').fetchone()[0]==150
    assert d.get_bill(c,target)['reason']==manual['reason']
    d.save_followup(c,target,{'reason':None})
    assert d.get_bill(c,target)['reason'] is None
    assert c.execute("SELECT COUNT(*) FROM followup_log WHERE bill_id=? AND field='reason'",(target,)).fetchone()[0]>=3
    print('人工字段可清空且有修改历史：通过')
    c.close()
