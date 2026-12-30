'use strict';
const $=id=>document.getElementById(id);
const html=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
const money=n=>n==null?'待录入':'¥'+(n/100).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
const pct=n=>n==null?'—':(n*100).toFixed(1)+'%';
const pill=s=>'<span class="pill '+(['已结清','导入成功'].includes(s)?'ok':['逾期','未收缴'].includes(s)?'bad':['部分收缴','今日到期'].includes(s)?'warn':'')+'">'+html(s||'未填写')+'</span>';
const chartColors={paid:'#3564d8',due:'#25a99c',unpaid:'#edae48',empty:'#e1e8f1'};
const labels={ai:'AI 智能分析',overview:'收缴总览',bills:'账单管理',import:'数据导入'};
let data=null,view='overview',page=0,editing=null,toastTimer;
let pageSize=12;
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

function render(){
 const s=data.summary;
 const moneyOrGap=n=>n==null?'—':money(n);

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
 renderBills();if(view==='overview')requestAnimationFrame(drawTrend);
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
 $('billRows').innerHTML=rows.slice(page*pageSize,(page+1)*pageSize).map(b=>'<tr><td><strong>'+html(b.merchant)+'</strong><small>'+html(b.bill_id)+'</small></td><td>'+html(b.stall||'多经')+'<small>'+html(b.floor)+'</small></td><td>'+html(b.fee_item)+'</td><td class="num">'+money(b.due_cents)+'</td><td class="num">'+money(b.paid_cents)+'</td><td class="num">'+money(b.balance_cents)+'</td><td>'+pill(b.financial_status)+'</td><td class="deadline-cell">'+pill(b.deadline_status)+(b.overdue_days?'<small>逾期 '+b.overdue_days+' 天</small>':'')+'</td><td class="date-cell">'+html(b.promised_date||'—')+'</td><td class="reason-cell">'+html(b.reason||'—')+'</td></tr>').join('')||'<tr><td class="empty" colspan="10">没有符合筛选条件的账单</td></tr>';
 $('pageText').textContent='第 '+(page+1)+' / '+pages+' 页，共 '+rows.length+' 笔';$('prev').disabled=page===0;$('next').disabled=page>=pages-1;
}

function showView(name){
 view=name;
 document.body.dataset.screen=name;
 document.querySelectorAll('.view').forEach(el=>el.classList.toggle('hidden',el.id!==name));
 document.querySelectorAll('.nav').forEach(el=>el.classList.toggle('active',el.dataset.view===name));
 $('title').textContent=name==='overview'?'收缴数据概览':labels[name];
 $('crumb').textContent='经营管理 / '+labels[name];
 $('asof').parentElement.hidden=name==='ai';
 if(name==='overview')requestAnimationFrame(drawTrend);
}
function selectDate(){
 data=snapshots[Number($('asof').value)];
 page=0;
 render();
}
snapshots.forEach((item,i)=>$('asof').add(new Option(item.summary.date,i)));
$('asof').value=snapshots.length-1;
$('asof').onchange=selectDate;
document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>showView(b.dataset.view));
document.querySelectorAll('[data-go]').forEach(b=>b.onclick=()=>showView(b.dataset.go));
$('search').oninput=()=>{page=0;renderBills()};
$('pageSize').onchange=()=>{pageSize=Number($('pageSize').value);page=0;renderBills()};
$('prev').onclick=()=>{page--;renderBills()};
$('next').onclick=()=>{page++;renderBills()};
window.addEventListener('resize',()=>requestAnimationFrame(drawTrend));
bindFilters();
selectDate();
