"""Isolated regression: undo latest import, re-upload, preserve manual data."""
from tempfile import TemporaryDirectory
from pathlib import Path
from copy import copy
from openpyxl import load_workbook
import base64,json,threading,urllib.request,urllib.error,io,shutil
import app,database as d
with TemporaryDirectory() as tmp:
    p=Path(tmp)
    app.DB_PATH=p/'migrated.sqlite3'
    shutil.copy2(d.DB,app.DB_PATH) # old database schema: auto upgrade without data loss
    with d.connect(app.DB_PATH) as c:
        initial_undo_count = c.execute('SELECT COUNT(*) FROM undo_log').fetchone()[0]
    server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
    th=threading.Thread(target=server.serve_forever,daemon=True);th.start()
    url=f'http://127.0.0.1:{server.server_port}'
    def req(path,p=None):
        if p is None:r=urllib.request.urlopen(url+path)
        else:r=urllib.request.urlopen(urllib.request.Request(url+path,data=json.dumps(p).encode(),headers={'Content-Type':'application/json','Origin':url}))
        return r.read()
    def obj(path,p=None):return json.loads(req(path,p))
    def expect_error(path,p,part):
        try:obj(path,p)
        except urllib.error.HTTPError as e:assert part in json.loads(e.read())['error']
        else:raise AssertionError('unexpected success')
    def upload(file,day):
        return obj('/api/import',{'date':day,'filename':file.name,'content':base64.b64encode(file.read_bytes()).decode()})
    baseline=obj('/api/state')['summary']
    assert baseline['count']==100
    expect_error('/api/undo',{'date':'2025-04-18'},'首日基准数据')
    obj('/api/demo-next',{})
    st=obj('/api/state');assert st['summary']['count']==110
    added=next(b['bill_id'] for b in st['bills'] if b['first_seen']=='2025-04-19')
    obj('/api/followup',{'bill_id':added,'fields':{'reason':'测试：撤销后仍保留','promised_date':'2025-04-22'}})
    obj('/api/followup',{'bill_id':'MX-250402','fields':{'reason':'已人工编辑'}})
    expect_error('/api/undo',{'date':'2025-04-18'},'最新数据日期')
    r=obj('/api/undo',{'date':'2025-04-19'})
    assert r['count']==100 and r['removed']==10
    st=obj('/api/state');assert st['summary']==baseline and len(st['bills'])==100 and len(st['history'])==1
    assert next(b for b in st['bills'] if b['bill_id']=='MX-250402')['reason']=='已人工编辑'
    assert not any(b['bill_id']==added for b in st['bills'])
    # Replacement file excludes an abandoned new bill and changes payment of an existing bill.
    f=d.DEMO/'2025-04-19_收缴模拟输入.xlsx'
    w=load_workbook(f);src=w['数据源']
    for i in range(2,src.max_row+1):
        if src.cell(i,2).value=='MX-250402':
            src.cell(i,16).value=9500;src.cell(i,17).value=2500
            break
    for i in range(2,src.max_row+1):
        if src.cell(i,2).value==added:src.delete_rows(i,1);break
    replacement=p/'4月19日_重新上传.xlsx';w.save(replacement);w.close()
    r=upload(replacement,'2025-04-19');assert r['count']==109
    st=obj('/api/state');assert len(st['bills'])==109 and st['summary']['count']==109
    assert not any(b['bill_id']==added for b in st['bills'])
    assert next(b for b in st['bills'] if b['bill_id']=='MX-250402')['paid_cents']==950000
    assert st['summary']['daily_paid']==st['summary']['paid']-baseline['paid']
    assert upload(replacement,'2025-04-19')['skipped']
    expect_error('/api/import',{'date':'2025-04-19','filename':f.name,'content':base64.b64encode(f.read_bytes()).decode()},'先撤销')
    # New bill reappears on the next day; archived manual fields return.
    obj('/api/demo-next',{})
    st=obj('/api/state');assert st['summary']['count']==120
    assert next(b for b in st['bills'] if b['bill_id']==added)['reason']=='测试：撤销后仍保留'
    assert len([i for i in st['imports'] if i['snapshot_date']=='2025-04-19'])==1
    expect_error('/api/undo',{'date':'2025-04-19'},'最新数据日期')
    assert obj('/api/undo',{'date':'2025-04-20'})['count']==109
    with d.connect(app.DB_PATH) as c:
        assert c.execute('PRAGMA foreign_key_check').fetchall()==[]
        assert c.execute('SELECT COUNT(*) FROM snapshots').fetchone()[0]==209
        assert c.execute('SELECT COUNT(*) FROM undo_log').fetchone()[0]==initial_undo_count+2
    server.shutdown();server.server_close()
print('撤销、恢复前日、重新上传、人工记录保留、取消新增账单不参与统计、再次出现时恢复跟进、同日唯一有效、历史保护：全部通过')
