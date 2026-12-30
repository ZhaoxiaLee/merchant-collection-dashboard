#!/usr/bin/env python3
"""Local receivables web app. Bind to localhost; no external services."""
import argparse, base64, io, json, mimetypes, re, tempfile, webbrowser, threading
from copy import copy
from datetime import date, datetime
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs, quote
from zipfile import ZipFile, BadZipFile
from openpyxl import load_workbook
from openpyxl.styles import PatternFill
import database as db
from ai import analyzer

ROOT=Path(__file__).resolve().parent
STATIC=ROOT/'static'
DB_PATH=db.DB
MAX_UPLOAD=10*1024*1024

def state():
    with db.connect(DB_PATH) as c:
        latest=db.summary(c)
        history=[db.summary(c,r[0]) for r in c.execute('SELECT snapshot_date FROM imports ORDER BY snapshot_date')]
        imports=[dict(r) for r in c.execute('SELECT snapshot_date,source_name,bill_count,imported_at FROM imports ORDER BY snapshot_date DESC')]
        files=sorted(db.DEMO.glob('2025-04-*_收缴模拟输入.xlsx'))
        nextday=next((p.name[:10] for p in files if not latest or p.name[:10]>latest['date']),None)
        return {'summary':latest,'history':history,'bills':db.current_bills(c),'imports':imports,'nextDemo':nextday}

def xlsx_report():
    with db.connect(DB_PATH) as c:
        c.execute('BEGIN')
        stats=db.summary(c)
        if not stats:raise ValueError('尚未导入账单')
        rows=db.current_bills(c)
    w=load_workbook(db.DEMO/'2025-04-18_收缴模拟输入.xlsx')
    m,s=w['收缴表'],w['数据源']
    samples_m=[copy(m.cell(7,col)._style) for col in range(1,26)]
    samples_s=[copy(s.cell(2,col)._style) for col in range(1,18)]
    # Clear template bodies, retain layouts and sheet names; write current database records.
    for sh,start,endcol in [(m,7,25),(s,2,17)]:
        for row in sh.iter_rows(min_row=start,max_row=max(sh.max_row,start),max_col=endcol):
            for cell in row:cell.value=None
    def dt(v):return datetime.fromisoformat(v) if v else None
    def amount(v):return v/100
    for i,r in enumerate(rows):
        values=['当月','当月',r['stall'],'正铺' if r['stall'] else '多经',r['bill_id'],r['merchant'],r['floor'],r['operation'],r['description'],r['fee_item'],dt(r['charge_start']),dt(r['charge_end']),amount(r['due_cents']),amount(r['paid_cents']),amount(r['balance_cents']),r['paid_cents']/r['due_cents'] if r['due_cents'] else 'n.a.','是' if r['balance_cents']==0 else '否',dt(r['promised_date']),r['collection_note'],r['financial_status'],r['deadline_status'],r['overdue_days'],r['reason'],dt(r['last_contact']),dt(r['next_contact'])]
        source=[r['period'],r['bill_id'],r['merchant'],r['floor'],r['category'],r['operation'],r['stall'],r['description'],amount(r['waiver_cents']),r['fee_item'],dt(r['charge_start']),dt(r['charge_end']),amount(r['original_cents']),amount(r['due_cents']),amount(r['adjustment_cents']),amount(r['paid_cents']),amount(r['balance_cents'])]
        for sh,row,data,styles in [(m,7+i,values,samples_m),(s,2+i,source,samples_s)]:
            for col,v in enumerate(data,1):
                cell=sh.cell(row,col);cell._style=copy(styles[col-1]);cell.value=v
                a=copy(cell.alignment);a.horizontal='right';cell.alignment=a
        # Follow-up text is literal user data, including strings starting with '='.
        reason_cell=m.cell(7+i,23)
        if isinstance(reason_cell.value,str):reason_cell.data_type='s'
        a=copy(reason_cell.alignment);a.horizontal='left';a.wrap_text=True;reason_cell.alignment=a
        if r['reason']:
            import math
            lines=sum(max(1,math.ceil(sum(2 if ord(ch)>127 else 1 for ch in line)/34)) for line in r['reason'].splitlines())
            m.row_dimensions[7+i].height=max(16, min(390,lines*15))
        m.cell(7+i,16).number_format='0.0%'
        for col in (11,12,18,24,25):m.cell(7+i,col).number_format='yyyy-mm-dd'
        for col in (13,14,15):m.cell(7+i,col).number_format='#,##0.00'
        for col in (11,12):s.cell(2+i,col).number_format='yyyy-mm-dd'
        for col in (13,14,15,16,17):s.cell(2+i,col).number_format='#,##0.00'
        m.cell(7+i,19).fill=PatternFill('solid',fgColor='75BD42') if r['collection_note']=='已完成' else PatternFill()
    m['A3']=amount(stats['paid']);m['H3']=amount(stats['daily_paid']) if stats['daily_paid'] is not None else '缺少上一日快照';m['O3']=stats['rate'] if stats['rate'] is not None else 'n.a.'
    m['H3'].number_format='¥#,##0.00';m['O3'].number_format='0.0%';m['U2']=dt(stats['date']);m['U2'].number_format='yyyy-mm-dd'
    # Extend S validation if original template had it.
    for dv in m.data_validations.dataValidation:
        if str(dv.sqref).startswith('S7:'):dv.sqref=f'S7:S{6+len(rows)}'
    out=io.BytesIO();w.save(out);w.close()
    return out.getvalue(),f"收缴报表_{stats['date']}.xlsx"

def import_uploaded(payload):
    filename=Path(str(payload.get('filename',''))).name
    if not filename.lower().endswith('.xlsx'):raise ValueError('只支持 .xlsx 文件')
    raw=base64.b64decode(payload.get('content',''),validate=True)
    if len(raw)>MAX_UPLOAD:raise ValueError('文件过大（上限 10 MB）')
    with ZipFile(io.BytesIO(raw)) as z:
        if sum(x.file_size for x in z.infolist())>100*1024*1024:raise ValueError('Excel 解压后过大')
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/filename;path.write_bytes(raw)
        with db.connect(DB_PATH) as c:return db.import_snapshot(c,path,payload['date'],sync_followup=True)

class Handler(BaseHTTPRequestHandler):
    def reply(self,status,body,ctype='application/json; charset=utf-8',extra=None):
        self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(body)))
        self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
        if extra:
            for k,v in extra.items():self.send_header(k,v)
        self.end_headers();self.wfile.write(body)
    def json(self,body,status=200):self.reply(status,json.dumps(body,ensure_ascii=False).encode())
    def do_GET(self):
        path=urlparse(self.path).path
        try:
            if path.startswith('/api/ai/'):return self.json(analyzer.dispatch(path[8:],DB_PATH))
            if path=='/api/state':return self.json(state())
            if path=='/api/followup-history':
                bill_id=parse_qs(urlparse(self.path).query).get('bill_id',[''])[0]
                with db.connect(DB_PATH) as c:
                    if not db.get_bill(c,bill_id):raise ValueError('账单不存在')
                    logs=[dict(x) for x in c.execute('SELECT field,old_value,new_value,changed_at FROM followup_log WHERE bill_id=? ORDER BY id DESC LIMIT 50',(bill_id,))]
                return self.json({'logs':logs})
            if path=='/api/export':
                data,name=xlsx_report()
                return self.reply(200,data,'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',{'Content-Disposition':"attachment; filename*=UTF-8''"+quote(name)})
            file={'/ai.js':'ai.js','/ai.css':'ai.css','/':'index.html','/app.js':'app.js','/style.css':'style.css'}.get(path)
            if not file:return self.json({'error':'页面不存在'},404)
            mime={'ai.js':'text/javascript; charset=utf-8','ai.css':'text/css; charset=utf-8','index.html':'text/html; charset=utf-8','app.js':'text/javascript; charset=utf-8','style.css':'text/css; charset=utf-8'}[file]
            self.reply(200,(STATIC/file).read_bytes(),mime)
        except Exception as e:self.json({'error':str(e)},400)
    def do_POST(self):
        try:
            if not self.headers.get('Content-Type','').startswith('application/json'):return self.json({'error':'仅支持 JSON 请求'},415)
            origin=self.headers.get('Origin')
            if origin and origin!=f'http://{self.headers.get("Host")}':return self.json({'error':'拒绝跨站请求'},403)
            n=int(self.headers.get('Content-Length','0'))
            if n>MAX_UPLOAD*2:return self.json({'error':'上传文件过大'},413)
            p=json.loads(self.rfile.read(n))
            if self.path.startswith('/api/ai/'):return self.json(analyzer.dispatch(self.path[8:],DB_PATH,p))
            if self.path=='/api/demo-next':
                with db.connect(DB_PATH) as c:r=db.next_demo(c)
                if r is None:raise ValueError('五天演示数据已全部导入')
            elif self.path=='/api/import':r=import_uploaded(p)
            elif self.path=='/api/undo':
                with db.connect(DB_PATH) as c:r=db.undo_latest(c,p['date'])
            elif self.path=='/api/followup-batch':
                with db.connect(DB_PATH) as c:r={'bills':db.save_inline_batch(c,p['changes'])}
            elif self.path=='/api/followup':
                with db.connect(DB_PATH) as c:
                    db.save_followup(c,p['bill_id'],p['fields']);r={'bill':db.get_bill(c,p['bill_id'])}
            else:return self.json({'error':'接口不存在'},404)
            self.json(r)
        except (ValueError,KeyError,BadZipFile) as e:self.json({'error':str(e)},400)
        except Exception as e:self.json({'error':'操作未完成：'+str(e)},400)
    def log_message(self,*args):pass

def main():
    global DB_PATH
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=0);parser.add_argument('--no-browser',action='store_true');parser.add_argument('--db',type=Path,default=db.DB)
    args=parser.parse_args();DB_PATH=args.db
    with db.connect(DB_PATH) as c:
        if db.summary(c) is None:db.next_demo(c)
    server=ThreadingHTTPServer(('127.0.0.1',args.port),Handler)
    url=f'http://127.0.0.1:{server.server_port}/'
    print('收缴管理工具已启动：'+url,flush=True)
    print('关闭终端或按 Ctrl+C 停止服务；数据保存在 SQLite 文件。',flush=True)
    if not args.no_browser:threading.Timer(.4,lambda:webbrowser.open(url)).start()
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
if __name__=='__main__':main()
