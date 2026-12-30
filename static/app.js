'use strict';
const $=id=>document.getElementById(id);
const html=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
const money=n=>n==null?'待录入':'¥'+(n/100).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
const pct=n=>n==null?'—':(n*100).toFixed(1)+'%';
const pill=s=>'<span class="pill '+(['已结清','导入成功'].includes(s)?'ok':['逾期','未收缴'].includes(s)?'bad':['部分收缴','今日到期'].includes(s)?'warn':'')+'">'+html(s||'未填写')+'</span>';
const chartColors={paid:'#3564d8',due:'#25a99c',unpaid:'#edae48',empty:'#e1e8f1'};
const labels={ai:'AI 智能分析',overview:'收缴总览',bills:'账单管理',import:'数据导入'};
let data=null,view='overview',page=0,editing=null,toastTimer;
// Track drafts by stable bill identifier. All server saves are serialized.
const drafts=new Map();
let saveQueue=Promise.resolve(), nextToken=0, pageSize=12;
const fieldKey=(id,field)=>JSON.stringify([id,field]);
const filterOptions={statusFilter:['已结清','部分收缴','未收缴'],deadlineFilter:['逾期','今日到期','未到期','未约定','已结清'],feeFilter:[]};
const filterLabels={statusFilter:'财务状态',deadlineFilter:'履约状态',feeFilter:'费用项目'};
const filterSelections={statusFilter:new Set(),deadlineFilter:new Set(),feeFilter:new Set()};
function filterLabel(id){
 const picked=[...filterSelections[id]], label=filterLabels[id];
 return picked.length===0?'全部'+label:picked.length===1?picked[0]:label+' · '+picked.length+' 项';
}
function renderFilter(id){
 const el=$(id),choices=filterOptions[id],selected=filterSelections[id];
 for(const v of [...selected])if(!choices.includes(v))selected.delete(v);
 el.querySelector('.filter-label').textContent=filterLabel(id);
 el.querySelector('.filter-menu').innerHTML='<button type="button" class="filter-clear" data-filter="'+id+'">全部'+filterLabels[id]+'</button>'+choices.map(v=>'<label><input type="checkbox" data-filter="'+id+'" value="'+html(v)+'" '+(selected.has(v)?'checked':'')+'><span>'+html(v)+'</span></label>').join('');
}
function filteredBills(){
 const q=$('search').value.trim().toLowerCase();
 const pass=(id,v)=>!filterSelections[id].size||filterSelections[id].has(v);
 return data.bills.filter(b=>(!q||[b.merchant,b.bill_id,b.stall].some(v=>String(v||'').toLowerCase().includes(q)))&&pass('statusFilter',b.financial_status)&&pass('deadlineFilter',b.deadline_status)&&pass('feeFilter',b.fee_item));
}
function filterChanged(id){$(id).querySelector('.filter-label').textContent=filterLabel(id);page=0;renderBills();}
function bindFilters(){
 for(const id of Object.keys(filterOptions)){
  const el=$(id);
  el.addEventListener('change',e=>{if(!e.target.matches('input[type=checkbox]'))return;const v=e.target.value;if(e.target.checked)filterSelections[id].add(v);else filterSelections[id].delete(v);filterChanged(id);});
  el.addEventListener('click',e=>{if(!e.target.closest('.filter-clear'))return;filterSelections[id].clear();renderFilter(id);filterChanged(id);});
  el.addEventListener('toggle',()=>{if(el.open)for(const other of Object.keys(filterOptions))if(other!==id)$(other).open=false;});
 }
 document.addEventListener('click',e=>{for(const id of Object.keys(filterOptions))if(!$(id).contains(e.target))$(id).open=false;});
 document.addEventListener('keydown',e=>{if(e.key==='Escape')for(const id of Object.keys(filterOptions))$(id).open=false;});
}

const inlineInputs=()=>Array.from(document.querySelectorAll('#billRows .inline-input'));
function billValue(id,field){return data.bills.find(b=>b.bill_id===id)?.[field]??'';}
function inlineCell(b,field){
 const isDate=field==='promised_date', entry=drafts.get(fieldKey(b.bill_id,field));
 const val=entry?entry.value:b[field]??'';
 return '<input class="inline-input" type="'+(isDate?'date':'text')+'" '+(isDate?'':'list="reasonChoices" maxlength="500" placeholder="填写欠费原因"')+' data-id="'+html(b.bill_id)+'" data-field="'+field+'" data-state="'+(entry?.state||'saved')+'" aria-label="'+html(b.bill_id+' '+(isDate?'约定收缴日':'欠费原因'))+'" value="'+html(val)+'" title="'+html(val)+'">';
}
function inlineStatus(){
 const values=[...drafts.values()], bad=values.filter(x=>x.state==='error').length, pending=values.filter(x=>x.state!=='error').length;
 $('inlineStatus').textContent=bad?'保存失败 '+bad+' 项，内容已保留':pending?'待保存 / 保存中 '+pending+' 项':'所有修改已保存';
 $('inlineStatus').dataset.state=bad?'error':pending?'pending':'saved';
 $('retryInline').classList.toggle('hidden',!bad);
 for(const input of inlineInputs()){
  const entry=drafts.get(fieldKey(input.dataset.id,input.dataset.field));
  input.dataset.state=entry?.state||'saved';
 }
}
function noteInput(input){
 const {id,field}=input.dataset, key=fieldKey(id,field), value=input.value;
 const old=drafts.get(key);
 if(old?.value===value)return;
 if(!old&&value===billValue(id,field))return;
 drafts.set(key,{id,field,value,state:'dirty',token:++nextToken});inlineStatus();
}
function commitInput(input){
 noteInput(input);
 const key=fieldKey(input.dataset.id,input.dataset.field), e=drafts.get(key);
 if(e&&e.state!=='saving')return queueEntries([e]);
}
function applyBills(bills){
 for(const b of bills){
  const i=data.bills.findIndex(x=>x.bill_id===b.bill_id);
  if(i>=0)data.bills[i]=b;
  for(const input of inlineInputs().filter(x=>x.dataset.id===b.bill_id)){
   const key=fieldKey(b.bill_id,input.dataset.field);
   if(!drafts.has(key)&&document.activeElement!==input){input.value=b[input.dataset.field]??'';input.title=input.value;}
   const deadline=input.closest('tr')?.querySelector('.deadline-cell');if(deadline)deadline.innerHTML=pill(b.deadline_status)+(b.overdue_days?'<small>逾期 '+b.overdue_days+' 天</small>':'');
  }
 }
}
function queueEntries(entries){
 const items=entries.filter(e=>drafts.get(fieldKey(e.id,e.field))?.token===e.token&&e.state!=='saving');
 if(!items.length)return saveQueue;
 for(const e of items)e.state='saving';
 inlineStatus();
 const byId=new Map();
 for(const e of items){if(!byId.has(e.id))byId.set(e.id,{});byId.get(e.id)[e.field]=e.value||null;}
 const changes=[...byId].map(([bill_id,fields])=>({bill_id,fields}));
 saveQueue=saveQueue.then(async()=>{
  try{
   const out=await api('/api/followup-batch',{changes});
   for(const e of items){const key=fieldKey(e.id,e.field);if(drafts.get(key)?.token===e.token)drafts.delete(key);}
   applyBills(out.bills);
   toast('已保存 '+changes.length+' 笔账单的跟进信息');
  }catch(err){
   for(const e of items){const key=fieldKey(e.id,e.field);if(drafts.get(key)?.token===e.token)e.state='error';}
   toast('保存失败：'+err.message+'。修改已保留，可重试。',true);
  }finally{inlineStatus();}
 });
 return saveQueue;
}
async function ensureSaved(){
 const active=document.activeElement;if(active?.classList?.contains('inline-input'))commitInput(active);
 queueEntries([...drafts.values()].filter(e=>e.state==='dirty'));
 await saveQueue;
 if(drafts.size){toast('有未保存的修改，请返回账单管理重试保存后再继续。',true);return false;}
 return true;
}
function normalizeDate(raw){
 const v=raw.trim();if(!v)return '';
 const m=v.match(/^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$/);
 if(!m)throw Error('日期需为 YYYY-MM-DD（也支持 / 或 . 分隔）');
 const iso=m[1]+'-'+m[2].padStart(2,'0')+'-'+m[3].padStart(2,'0');
 const d=new Date(iso+'T00:00:00Z');if(!Number.isFinite(+d)||d.toISOString().slice(0,10)!==iso)throw Error('日期无效：'+raw);
 return iso;
}
function pasteInline(e){
 const text=e.clipboardData?.getData('text/plain');if(!text)return;
 const input=e.currentTarget, {id,field}=input.dataset;
 if(!/[\r\n\t]/.test(text)&&field==='reason')return; // normal single text paste
 e.preventDefault();
 try{
  // Spreadsheet tabs separate columns; a trailing row separator isn't another bill.
  const lines=text.replace(/\r\n/g,'\n').replace(/\r/g,'\n').replace(/\n$/,'').split('\n').map(line=>line.split('\t'));
  const list=filteredBills(), start=list.findIndex(b=>b.bill_id===id);
  if(start<0||start+lines.length>list.length)throw Error('粘贴行数超过筛选后的剩余账单，请缩短范围');
  if(lines.length>1000)throw Error('每次最多粘贴1000笔账单');
  const pairs=lines.map((cols,i)=>{
   if(cols.length>2||(field==='reason'&&cols.length>1))throw Error('请粘贴一列；或从约定收缴日开始粘贴日期及原因两列');
   const b=list[start+i];return cols.map((raw,j)=>{
    const f=j===0?field:'reason',value=f==='promised_date'?normalizeDate(raw):raw.trim();
    if(f==='reason'&&value.length>500)throw Error('欠费原因不能超过500字');
    return {id:b.bill_id,field:f,value};
   });
  }).flat();
  if(!confirm('按当前筛选顺序更新 '+lines.length+' 笔账单（'+list[start].bill_id+' 至 '+list[start+lines.length-1].bill_id+'）。空白单元格将清空对应字段，是否继续？'))return;
  const changes=pairs.map(v=>({...v,state:'dirty',token:++nextToken}));
  for(const entry of changes)drafts.set(fieldKey(entry.id,entry.field),entry);
  for(const node of inlineInputs()){const entry=drafts.get(fieldKey(node.dataset.id,node.dataset.field));if(entry)node.value=entry.value;}
  queueEntries(changes);
 }catch(err){toast(err.message,true);}
}
function bindInline(){
 for(const input of inlineInputs()){
  input.addEventListener('input',()=>noteInput(input));
  input.addEventListener('blur',()=>commitInput(input));
  input.addEventListener('paste',pasteInline);
  input.addEventListener('keydown',e=>{
   if(e.isComposing||e.keyCode===229)return;
   if(e.key==='Enter'||e.key==='Tab'){
    const list=inlineInputs(),i=list.indexOf(input);
    const target=e.key==='Enter'?list.slice(i+1).find(x=>x.dataset.field===input.dataset.field):list[i+(e.shiftKey?-1:1)];
    if(e.key==='Enter'||target){e.preventDefault();commitInput(input);if(target)target.focus();else input.blur();}
   }else if(e.key==='Escape'){
    const key=fieldKey(input.dataset.id,input.dataset.field),d=drafts.get(key);
    if(d&&d.state!=='saving'){drafts.delete(key);input.value=billValue(input.dataset.id,input.dataset.field);inlineStatus();}
   }
  });
 }
 inlineStatus();
}

function toast(msg,error=false){clearTimeout(toastTimer);$('toast').textContent=msg;$('toast').className='show'+(error?' error':'');toastTimer=setTimeout(()=>$('toast').className='',4500);}
async function api(path,payload){const r=await fetch(path,payload===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});if(!r.ok){const e=await r.json().catch(()=>({error:'请求失败'}));throw Error(e.error||'请求失败');}return await r.json();}
async function load(){data=await api('/api/state');render();}
function showView(name){view=name;document.body.dataset.screen=name;for(const n of Object.keys(labels))$(n).classList.toggle('hidden',n!==name);document.querySelectorAll('.nav').forEach(n=>n.classList.toggle('active',n.dataset.view===name));$('title').textContent=name==='overview'?'收缴数据概览':labels[name];$('crumb').textContent='经营管理 / '+labels[name];if(name==='overview'){if(data)render();requestAnimationFrame(drawTrend);}if(name==='bills')renderBills();if(name==='ai')loadAI();}
function render(){
 const s=data.summary;
 const moneyOrGap=n=>n==null?'—':money(n);
 $('asof').textContent='数据日期 '+s.date;
 $('period-line').textContent=s.date.slice(0,7)+' 月度账期 · '+s.count+' 笔账单';
 const overdue=data.bills.filter(b=>b.deadline_status==='逾期');
 const overdueAmount=overdue.reduce((sum,b)=>sum+b.balance_cents,0);
 const merchants=new Set(data.bills.map(b=>b.merchant)).size;
 const progressRate=Math.max(0,Math.min(100,(s.rate??0)*100));
 const metric=(cls,label,icon,value,sub,extra='')=>'<article class="panel kpi '+cls+'"><div class="kpi-head"><span class="kpi-icon" aria-hidden="true">'+icon+'</span><span>'+label+'</span></div><strong class="kpi-value">'+value+'</strong><div class="kpi-foot">'+sub+'</div>'+extra+'</article>';
 $('metrics').innerHTML=
  metric('hero due-kpi','本月应收','▤',money(s.due),'<span>商户数量</span><b>'+merchants+' 家</b>')+
  metric('today-kpi','今日收缴','↗',moneyOrGap(s.daily_paid),'<span>'+(s.daily_paid==null?'缺少上一日快照':data.history.length===1?'首日实收':'当日新增实收')+'</span><b>'+html(s.date.slice(5).replace('-','/'))+'</b>')+
  metric('paid-kpi','累计实收','¥',money(s.paid),'<span>收缴进度</span><b>'+pct(s.rate)+'</b>','<div class="progress"><i style="width:'+progressRate+'%"></i></div>')+
  metric('balance','待收余额','◷',money(s.balance),'<span>逾期待收</span><b>'+money(overdueAmount)+'</b>');
 const states=[['已结清',s.full,chartColors.paid],['部分收缴',s.partial,chartColors.due],['未收缴',s.unpaid,chartColors.unpaid]];
 let cursor=0;const stops=states.map(([_,n,c])=>{const from=cursor;cursor+=s.count?n/s.count*100:0;return c+' '+from+'% '+cursor+'%';}).join(',');
 $('statusChart').innerHTML='<div class="donut-layout"><div class="donut" role="img" aria-label="已结清 '+s.full+'，部分收缴 '+s.partial+'，未收缴 '+s.unpaid+'" style="background:'+(s.count?'conic-gradient('+stops+')':chartColors.empty)+'"><div class="donut-core"><strong>'+s.count+'</strong><span>账单总数</span></div></div>'+
  '<div class="donut-legend">'+states.map(([label,n,c])=>'<div class="donut-item"><i style="background:'+c+'"></i><div><span>'+label+'</span><b>'+n+' 笔</b></div><small>'+pct(s.count?n/s.count:0)+'</small></div>').join('')+'</div></div>';
 const fees={};for(const b of data.bills){const f=fees[b.fee_item]??={due:0,paid:0};f.due+=b.due_cents;f.paid+=b.paid_cents;}
 const sorted=Object.entries(fees).sort((a,b)=>b[1].due-a[1].due);
 const max=Math.max(1,...sorted.map(([_,f])=>f.due));
 const top=Math.ceil(max/5000000)*5000000||5000000;
 const fmt=n=>(n/1000000).toFixed(1)+'万';
 $('feeChart').innerHTML='<div class="fee-grid" style="--groups:'+Math.max(1,sorted.length)+'"><div class="fee-axis">'+[1,.75,.5,.25,0].map(t=>'<span>'+fmt(top*t)+'</span>').join('')+'</div><div class="fee-plot">'+sorted.map(([k,f])=>'<div class="fee-group"><div class="barpair"><div class="bar-slot"><div class="bar due" role="img" aria-label="'+html(k+' 应收 '+money(f.due))+'" style="height:'+f.due/top*100+'%"><span>'+fmt(f.due)+'</span></div></div><div class="bar-slot"><div class="bar paid" role="img" aria-label="'+html(k+' 实收 '+money(f.paid))+'" style="height:'+f.paid/top*100+'%"><span>'+fmt(f.paid)+'</span></div></div></div><span class="fee-name">'+html(k)+'</span></div>').join('')+'</div></div>';
 const attention=[['逾期','bad','超过约定日期'],['今日到期','warn','需确认付款'],['未约定','','待补充日期']];
 $('attention').innerHTML=attention.map(([k,c,desc])=>'<div class="attention-tile"><div><span class="pill '+c+'">'+k+'</span><small>'+desc+'</small></div><strong>'+data.bills.filter(b=>b.deadline_status===k).length+'<small> 笔</small></strong></div>').join('');
 filterOptions.feeFilter=Object.keys(fees);
 for(const id of Object.keys(filterOptions))renderFilter(id);
 renderBills();renderImports();renderHistory();if(view==='overview')requestAnimationFrame(drawTrend);
}
function drawTrend(){
 if(!data||view!=='overview')return;
 const canvas=$('trendCanvas'),r=canvas.getBoundingClientRect(),W=r.width,H=Math.max(140,Math.round(r.height||270));if(W<=0)return;
 const scale=window.devicePixelRatio||1;canvas.width=Math.round(W*scale);canvas.height=Math.round(H*scale);
 const g=canvas.getContext('2d');g.scale(scale,scale);
 const h=data.history;if(!h.length)return;
 const L=48,R=38,T=20,B=32,aw=W-L-R,ah=H-T-B;
 const max=Math.max(1000000,Math.ceil(Math.max(...h.map(v=>v.due))/10000000)*10000000);
 g.font='11px -apple-system,BlinkMacSystemFont,sans-serif';g.fillStyle='#8290a2';g.textAlign='right';g.textBaseline='middle';
 for(let i=0;i<=4;i++){const y=T+ah*i/4;g.beginPath();g.moveTo(L,y);g.lineTo(W-R,y);g.strokeStyle='#e8edf6';g.lineWidth=1;g.stroke();g.fillText((max*(1-i/4)/1000000).toFixed(0)+'万',L-8,y);}
 const xpos=i=>h.length===1?L+aw/2:L+i*aw/(h.length-1),ypos=n=>T+ah*(1-n/max);
 const path=(points)=>{g.moveTo(points[0][0],points[0][1]);for(let i=1;i<points.length;i++){const [x0,y0]=points[i-1],[x1,y1]=points[i],m=(x0+x1)/2;g.bezierCurveTo(m,y0,m,y1,x1,y1);}};
 const paid=h.map((v,i)=>[xpos(i),ypos(v.paid)]),due=h.map((v,i)=>[xpos(i),ypos(v.due)]);
 if(h.length>1){const gradient=g.createLinearGradient(0,T,0,H-B);gradient.addColorStop(0,'rgba(53,100,216,.23)');gradient.addColorStop(1,'rgba(53,100,216,.01)');g.beginPath();path(paid);g.lineTo(paid.at(-1)[0],H-B);g.lineTo(paid[0][0],H-B);g.closePath();g.fillStyle=gradient;g.fill();}
 for(const [points,color,dash] of [[due,chartColors.due,[4,5]],[paid,chartColors.paid,[]]]){
  g.beginPath();path(points);g.lineWidth=2.6;g.strokeStyle=color;g.setLineDash(dash);g.stroke();g.setLineDash([]);
  for(const [x,y] of points){g.beginPath();g.arc(x,y,4,0,Math.PI*2);g.fillStyle='#fff';g.fill();g.strokeStyle=color;g.lineWidth=2;g.stroke();}
 }
 g.fillStyle='#7b889a';g.textAlign='center';g.textBaseline='top';
 h.forEach((v,i)=>{if(h.length<=8||i===0||i===h.length-1||i%Math.ceil(h.length/6)===0)g.fillText(v.date.slice(5).replace('-','/'),xpos(i),H-B+8);});
 const last=h.at(-1);g.font='600 12px -apple-system,BlinkMacSystemFont,sans-serif';g.fillStyle=chartColors.paid;g.textAlign=h.length===1?'center':'right';g.textBaseline='bottom';g.fillText(money(last.paid),xpos(h.length-1),ypos(last.paid)-9);
 $('trend-empty').textContent=h.length===1?'首日数据已计入今日收缴，导入下一日后形成连续趋势。':'蓝色实线为累计实收，青绿色虚线为累计应收。';
}

function renderBills(){
 if(!data)return;const rows=filteredBills();
 const pages=Math.max(1,Math.ceil(rows.length/pageSize));page=Math.min(page,pages-1);$('billCount').textContent=rows.length+' / '+data.bills.length+' 笔';
 $('billRows').innerHTML=rows.slice(page*pageSize,(page+1)*pageSize).map(b=>'<tr><td><strong>'+html(b.merchant)+'</strong><small>'+html(b.bill_id)+'</small></td><td>'+html(b.stall||'多经')+'<small>'+html(b.floor)+'</small></td><td>'+html(b.fee_item)+'</td><td class="num">'+money(b.due_cents)+'</td><td class="num">'+money(b.paid_cents)+'</td><td class="num">'+money(b.balance_cents)+'</td><td>'+pill(b.financial_status)+'</td><td class="deadline-cell">'+pill(b.deadline_status)+(b.overdue_days?'<small>逾期 '+b.overdue_days+' 天</small>':'')+'</td><td class="date-cell">'+inlineCell(b,'promised_date')+'</td><td class="reason-cell">'+inlineCell(b,'reason')+'</td><td><button class="textbtn edit" data-id="'+html(b.bill_id)+'">编辑跟进</button></td></tr>').join('')||'<tr><td class="empty" colspan="11">没有符合筛选条件的账单</td></tr>';
 $('pageText').textContent='第 '+(page+1)+' / '+pages+' 页，共 '+rows.length+' 笔';$('prev').disabled=page===0;$('next').disabled=page>=pages-1;
 document.querySelectorAll('.edit').forEach(x=>x.addEventListener('click',async()=>{if(await ensureSaved())openEditor(x.dataset.id);}));
 bindInline();
}
function renderImports(){
 const existing=new Set(data.imports.map(x=>x.snapshot_date));
 $('undoLatest').disabled=data.imports.length<2; $('undoLatest').title=data.imports.length<2?'首日基准数据保留，导入第二天后可撤销':'恢复至前一天有效数据，保留人工跟进';
 $('demoSteps').innerHTML=Array.from({length:5},(_,i)=>'2025-04-'+(18+i)).map((d,i)=>'<div class="step '+(existing.has(d)?'done':'')+'"><span class="dot"></span><span>'+d+'</span><span class="pill '+(existing.has(d)?'ok':'')+'">'+(existing.has(d)?'已导入':d===data.nextDemo?'待导入':'未导入')+'</span></div>').join('');
 $('demoNext').disabled=!data.nextDemo;$('demoNext').textContent=data.nextDemo?'导入 '+data.nextDemo:'五天演示数据已导入';if(!$('importDate').value&&data.nextDemo)$('importDate').value=data.nextDemo;
 $('importRows').innerHTML=data.imports.map(i=>'<tr><td>'+html(i.snapshot_date)+'</td><td>'+html(i.source_name)+'</td><td class="num">'+i.bill_count+'</td><td>'+pill('导入成功')+'</td></tr>').join('');
}
function renderHistory(){
 $('historyRows').innerHTML=data.history.slice().reverse().map(s=>'<tr><td>'+html(s.date)+'</td><td class="num">'+s.count+'</td><td class="num">'+money(s.due)+'</td><td class="num">'+money(s.paid)+'</td><td class="num">'+money(s.balance)+'</td><td class="num">'+(s.daily_paid==null?'缺少上一日快照':money(s.daily_paid))+'</td><td class="num">'+pct(s.rate)+'</td></tr>').join('');
}
function openEditor(id){
 const b=data.bills.find(x=>x.bill_id===id);if(!b)return;editing=id;$('editId').textContent=b.bill_id+' · '+b.fee_item;$('editTitle').textContent=b.merchant;
 $('editSummary').innerHTML='<b>待收 '+money(b.balance_cents)+'</b> '+pill(b.financial_status)+' '+pill(b.deadline_status);
 const form=$('editForm');for(const k of ['promised_date','collection_note','reason','last_contact','next_contact']){const el=form.elements[k];if(k==='collection_note'){for(const opt of [...el.options])if(opt.dataset.extra)opt.remove();if(b[k]&&!Array.from(el.options).some(x=>x.value===b[k])){const op=new Option(b[k],b[k]);op.dataset.extra='1';el.add(op);}}el.value=b[k]||'';}
 $('followHistory').open=false;$('historyList').textContent='正在加载…';
 $('editor').showModal();
 api('/api/followup-history?bill_id='+encodeURIComponent(id)).then(r=>{
  if(editing!==id)return;
  const labels={ai:'AI 智能分析',reason:'欠费原因',promised_date:'约定收缴日',collection_note:'收缴情形',last_contact:'最近沟通日期',next_contact:'下次跟进日期'};
  $('historyList').innerHTML=r.logs.length?r.logs.map(x=>'<div class="history-entry"><strong>'+html(labels[x.field]||x.field)+'</strong><small>'+html(x.changed_at)+' UTC</small><div>'+html(x.old_value||'未填写')+' → '+html(x.new_value||'已清空')+'</div></div>').join(''):'暂无修改记录';
 }).catch(e=>{if(editing===id)$('historyList').textContent='记录加载失败：'+e.message;});
}
async function runButton(btn,fn){if(btn.disabled)return;btn.disabled=true;try{if(!await ensureSaved())return;await fn();}catch(e){toast(e.message,true);}finally{btn.disabled=false;if(btn===$('demoNext')&&data)btn.disabled=!data.nextDemo;if(btn===$('undoLatest')&&data)btn.disabled=data.imports.length<2;}}
document.querySelectorAll('[data-view]').forEach(b=>b.addEventListener('click',()=>showView(b.dataset.view)));
document.querySelectorAll('[data-go]').forEach(b=>b.addEventListener('click',()=>showView(b.dataset.go)));
$('search').addEventListener('input',()=>{page=0;renderBills();});bindFilters();
$('pageSize').addEventListener('change',()=>{pageSize=Number($('pageSize').value)||12;page=0;renderBills();});
$('retryInline').addEventListener('click',()=>queueEntries([...drafts.values()].filter(e=>e.state==='error'||e.state==='dirty')));
$('export').addEventListener('click',async e=>{e.preventDefault();if(await ensureSaved())window.location.assign('/api/export');});
window.addEventListener('beforeunload',e=>{if(drafts.size){e.preventDefault();e.returnValue='';}});
$('prev').addEventListener('click',()=>{page--;renderBills();});$('next').addEventListener('click',()=>{page++;renderBills();});
$('closeEditor').onclick=$('cancelEditor').onclick=()=>$('editor').close();
$('editForm').addEventListener('submit',e=>{e.preventDefault();const fields=Object.fromEntries(new FormData(e.target));runButton($('saveEditor'),async()=>{await api('/api/followup',{bill_id:editing,fields});$('editor').close();await load();toast('跟进信息已保存');});});
$('demoNext').addEventListener('click',()=>runButton($('demoNext'),async()=>{const r=await api('/api/demo-next',{});await load();$('importDate').value=data.nextDemo||'';toast('已导入 '+r.date+' · 新增 '+r.added+' 笔');}));
$('file').addEventListener('change',()=>{$('fileLabel').textContent=$('file').files[0]?.name||'选择 Excel 文件';});
$('uploadForm').addEventListener('submit',e=>{e.preventDefault();runButton($('uploadBtn'),async()=>{const f=$('file').files[0];if(!f)throw Error('请选择文件');if(f.size>10*1024*1024)throw Error('文件超过 10 MB');const ar=new Uint8Array(await f.arrayBuffer());let bin='';for(let i=0;i<ar.length;i+=8192)bin+=String.fromCharCode(...ar.subarray(i,i+8192));const r=await api('/api/import',{filename:f.name,date:$('importDate').value,content:btoa(bin)});await load();toast((r.skipped?'相同日期数据已存在，未重复导入':'导入成功：'+r.count+' 笔账单')+(r.followups_synced?' · 补充跟进 '+r.followups_synced+' 笔':''));});});
$('undoLatest').addEventListener('click',()=>{if(!data||data.imports.length<2)return;const latest=data.imports[0].snapshot_date,previous=data.imports[1].snapshot_date;if(!confirm('撤销 '+latest+' 的财务数据并恢复至 '+previous+'？人工跟进记录会保留。撤销后可重新上传 '+latest+' 的文件。'))return;runButton($('undoLatest'),async()=>{const r=await api('/api/undo',{date:latest});await load();$('importDate').value=r.undone_date;toast('已撤销 '+r.undone_date+'，恢复至 '+r.restored_date+'。请重新上传当日数据。');});});
window.addEventListener('resize',()=>requestAnimationFrame(drawTrend));
load().catch(e=>toast('加载失败：'+e.message,true));
