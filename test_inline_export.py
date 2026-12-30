"""Integration test on an isolated db: inline batch, atomic rollback, audit and Excel export."""
import io,json,sqlite3,urllib.request,urllib.error,subprocess,sys,shutil
from tempfile import TemporaryDirectory
from pathlib import Path
from openpyxl import load_workbook
ROOT=Path(__file__).resolve().parent
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
with TemporaryDirectory() as tmp:
    db=Path(tmp)/'test.sqlite3';shutil.copy2(ROOT/'data'/'收缴管理.sqlite3',db)
    proc=subprocess.Popen([sys.executable,str(ROOT/'app.py'),'--no-browser','--port','0','--db',str(db)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
    try:
        url=proc.stdout.readline().strip().split('：')[-1].rstrip('/')
        def get(path):return opener.open(url+path,timeout=15).read()
        def post(changes):
            req=urllib.request.Request(url+'/api/followup-batch',data=json.dumps({'changes':changes},ensure_ascii=False).encode(),headers={'Content-Type':'application/json'},method='POST')
            return json.loads(opener.open(req,timeout=15).read())
        old=json.loads(get('/api/state'));assert old['summary']['count']==100
        original={b['bill_id']:b for b in old['bills']}
        p1='MX-250402';p2='MX-250403';p3='MX-250404'
        # Date, custom text, blank reason, and formula-looking literal in one transaction.
        r=post([{'bill_id':p1,'fields':{'reason':'测试：总部审批','promised_date':'2025-04-18'}},{'bill_id':p2,'fields':{'reason':'=原样显示，不是公式','promised_date':'2025-04-28'}},{'bill_id':p3,'fields':{'reason':None}}])
        assert len(r['bills'])==3 and r['bills'][0]['deadline_status']=='今日到期'
        for k in ('due_cents','paid_cents','balance_cents','collection_note','last_contact','next_contact'):
            assert r['bills'][0][k]==original[p1][k],k
        # One invalid bill/date must roll back the entire batch.
        try:post([{'bill_id':p1,'fields':{'reason':'不能提交'}},{'bill_id':p2,'fields':{'promised_date':'2025-02-30'}}])
        except urllib.error.HTTPError as e:assert e.code==400
        else:raise AssertionError('invalid batch accepted')
        state=json.loads(get('/api/state'));by={b['bill_id']:b for b in state['bills']}
        assert by[p1]['reason']=='测试：总部审批' and by[p2]['promised_date']=='2025-04-28'
        try:post([{'bill_id':p1,'fields':{'reason':'不能提交'}},{'bill_id':'invalid','fields':{'reason':'不存在'}}])
        except urllib.error.HTTPError as e:assert e.code==400
        else:raise AssertionError('unknown bill accepted')
        assert json.loads(get('/api/state'))['summary']==old['summary']
        # Verify every exported invoice's dates, reasons, and money against DB state.
        w=load_workbook(io.BytesIO(get('/api/export')),data_only=False);s=w['收缴表'];assert s['R6'].value=='约定收缴日' and s['W6'].value=='欠费原因'
        ix={s.cell(i,5).value:i for i in range(7,s.max_row+1) if s.cell(i,5).value}
        assert len(ix)==100 and s['H3'].value==313301.20 and s['A3'].value==313301.20
        for id,b in by.items():
            i=ix[id];v=s.cell(i,18).value
            assert (v.date().isoformat() if v else None)==b['promised_date'],id
            assert s.cell(i,23).value==b['reason'],id
            assert round(s.cell(i,13).value*100)==b['due_cents']
            assert round(s.cell(i,14).value*100)==b['paid_cents']
        assert s.cell(ix[p2],23).data_type=='s'
        history=json.loads(get('/api/followup-history?bill_id='+p1))['logs']
        assert any(x['field']=='reason' and x['new_value']=='测试：总部审批' for x in history)
        c=sqlite3.connect(db)
        assert c.execute('select count(*) from followup_log where bill_id=? and new_value=?',(p1,'测试：总部审批')).fetchone()[0]==1
        assert c.execute('pragma integrity_check').fetchone()[0]=='ok'
        c.close()
        print('HTTP批量保存、事务回滚、履约状态、100笔Excel日期及原因逐笔核对、账款不变、修改日志：全部通过')
    finally:
        proc.terminate();proc.wait()
