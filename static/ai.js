'use strict';
const aiPages=$('aiPages').querySelectorAll('button');
for(const tab of aiPages){
  tab.onclick=()=>{
    for(const page of aiPages){
      const active=page===tab;
      page.setAttribute('aria-pressed',String(active));
      $(page.getAttribute('aria-controls')).classList.toggle('hidden',!active);
    }
  };
}

let aiData, selectedShop;
function searchShops(){
  const query=$('aiQuery').value.trim().toLowerCase();
  const list=$('aiShops');
  list.replaceChildren();
  if(!query){selectedShop=null;return;}
  const matches=new Map();
  for(const bill of data.bills){
    const row=[bill.merchant,bill.stall||"",bill.bill_id];
    if(row.some(value=>value.toLowerCase().includes(query))){
      const shop=row.slice(0,2);
      matches.set(JSON.stringify(shop),shop);
    }
  }
  if(matches.size===1)selectedShop=matches.values().next().value;
  if(selectedShop && matches.has(JSON.stringify(selectedShop))){
    list.textContent='已选 '+selectedShop.join(' · ');
    return;
  }
  selectedShop=null;
  list.textContent=matches.size?'请选择店铺':'当前快照没有匹配的店铺';
  for(const shop of matches.values()){
    const button=document.createElement('button');
    button.className='btn';
    button.textContent=shop.join(' · ');
    button.onclick=()=>{
      clearShop();
      selectedShop=shop;
      list.textContent='已选 '+button.textContent;
    };
    list.append(button);
  }
}
$('aiQuery').oninput=()=>{
  clearShop();
  selectedShop=null;
  searchShops();
};
function formatAnalysis(record){
  const {summary,trend,bills,fees}=record.source;
  const result=record.kind==='analyze'?record.result:record.result.analysis;
  const previous=trend.at(-2);
  const change=previous?[
    ['应收增量',summary.due-previous.due],
    ['实收增量',summary.paid-previous.paid],
    ['待收变化',summary.balance-previous.balance]
  ]:[];
  const exposure=['逾期','今日到期','未约定','未到期'].map(status=>{
    const items=Object.values(bills).filter(b=>b.deadline_status===status);
    const balance=items.reduce((total,b)=>total+b.balance_cents,0);
    return {status,balance,count:items.length};
  }).filter(item=>item.count).sort((a,b)=>b.balance-a.balance);
  const largestFee=fees.slice().sort((a,b)=>b.balance-a.balance)[0];
  const priorities=result.ids.map(id=>{
    const b=bills[id];
    return '<li><strong>'+html(b.merchant)+'</strong> · '+money(b.balance_cents)+
      '<br>'+html(b.deadline_status)+(b.promised_date?' · 约定 '+html(b.promised_date):'')+
      (b.reason?' · '+html(b.reason):'')+'</li>';
  }).join('');
  return '<div class="collectionReview"><small>截至 '+html(summary.date)+'</small>'+
    '<p class="reviewLead">'+html(result.summary)+'</p>'+
    '<h3>回款走势</h3>'+
    (previous?'<small>'+html(previous.date)+' 至 '+html(summary.date)+'</small>'+
      '<dl>'+change.map(([label,value])=>'<div><dt>'+label+'</dt><dd>'+
        (value>0?'+':'')+money(value)+'</dd></div>').join('')+'</dl>':'')+
    '<p>'+html(result.observations)+'</p>'+
    '<h3>待收风险</h3>'+
    (exposure.length?'<p>待收 '+money(summary.balance)+'，其中'+html(largestFee.fee_item)+
      '占 '+pct(largestFee.balance/summary.balance)+'。</p>'+
      exposure.map(({status,balance,count})=>'<div class="riskLine"><span>'+status+' · '+count+
        ' 笔</span><strong>'+money(balance)+' · '+pct(balance/summary.balance)+'</strong></div>').join(''):'')+
    '<p>'+html(result.risks)+'</p>'+
    '<h3>跟进安排</h3><p>'+html(result.actions)+'</p>'+
    (priorities?'<ol>'+priorities+'</ol>':'')+'</div>';
}

function formatDaily({report,groups}){
  const reasons=Object.entries(groups).sort((a,b)=>b[1].balance-a[1].balance);
  const bars=reasons.map(([name,g])=>
    '<span class="reasonRow"><strong>'+html(name)+'</strong> · '+g.count+' 笔 · '+money(g.balance)+' · '+html(g.share)+'%'+
    '<span class="reasonTrack" aria-hidden="true"><i style="width:'+Number(g.share)+'%"></i></span></span>'
  );
  const lines=report.split('\n');
  const start=lines.indexOf('重点欠费原因')+1;
  const end=lines.indexOf('重点跟进对象');
  if(!start||end<=start)throw new Error('日报缺少欠费原因区块');
  const headings=new Set(['重点欠费原因','重点跟进对象','下一步工作建议']);
  return lines.flatMap((line,index)=>{
    if(index===start)return bars.length?bars:['无欠费'];
    if(index>start&&index<end)return [];
    if(index===0)return '<strong>'+html(line)+'</strong>';
    if(headings.has(line))return '\n<strong>'+html(line)+'</strong>';
    return html(line);
  }).join('\n');
}

function showOverview(){
  const records=aiData.records.filter(r=>r.current&&!r.source.query);
  const report=records.find(r=>r.kind==='report');
  const analysis=records.find(r=>r.kind==='analyze'||r.result.analysis);
  const missing='点击“更新总体分析与日报”生成当前快照的内容';
  $('aiAnalysis').innerHTML=analysis?formatAnalysis(analysis):missing;
  $('aiDaily').innerHTML=report?'<button class="btn copyScript">复制日报</button><p>'+formatDaily(report.result)+'</p>':missing;
}

function showShop({kind,source,result}){
  const entries=Object.entries(source.bills);
  const title=html(source.matches[0].join(' · '))+' · '+entries.length+' 笔 · '+money(source.summary.balance);
  const arrears=kind==='arrears';
  const content=!entries.length?'':arrears?'<h3>欠费原因总结</h3><p>'+html(result.summary)+'</p>':
    '<div class="aiScript"><button class="btn copyScript">复制话术</button><p>'+html(result.message)+'</p></div>';
  const details=entries.map(([key,b])=>'<li><strong>'+html(b.fee_item)+' · '+money(b.balance_cents)+'</strong> · '+html(b.bill_id)+'<p>'+html(b.deadline_status)+' · '+b.overdue_days+' 天逾期 · 约定 '+html(b.promised_date||'未约定')+'</p><p>原因 '+html(b.reason||'未填写')+(arrears?' · '+html(result.categories[key]):'')+'</p><p>跟进 '+html(b.collection_note||'未记录')+'</p></li>').join('');
  $('aiOutput').innerHTML='<article><h3>'+title+'</h3>'+(entries.length?content+'<ul>'+details+'</ul>':'无未结清账单')+'</article>';
}

function clearShop(){
  $('aiOutput').replaceChildren();
  $('aiMessage').textContent='';
  for(const button of $('aiButtons').querySelectorAll('button'))button.setAttribute('aria-pressed','false');
}

async function loadAI(){
  clearShop();
  try{
    const [status,history]=await Promise.all([api('/api/ai/status'),api('/api/ai/history')]);
    aiData=history;
    searchShops();
    $('aiStatus').textContent=status.model+' · '+(status.configured?'已配置密钥':'未配置密钥');
    showOverview();
  }catch(e){$('aiMessage').textContent=e.message;}
}

async function runAI(kind){
  const controls=$('ai').querySelectorAll('button,input');
  controls.forEach(b=>b.disabled=true);
  const shop=kind==='arrears'||kind==='strategy';
  const message=shop?$('aiMessage'):$('aiStatus');
  if(shop){
    clearShop();
    $('aiButtons').querySelector('[data-kind="'+kind+'"]').setAttribute('aria-pressed','true');
  }
  message.textContent='处理中，请稍候…';
  try{
    if(kind==='test'){
      const test=await api('/api/ai/test',{});
      message.textContent=test.model+' · 连接成功';
      return;
    }
    if(!await ensureSaved()){message.textContent='请先保存账单修改';return;}
    const options={fingerprint:aiData.fingerprint,mode:'original',authorized:true};
    if(shop){
      if(!selectedShop)throw new Error('请先选择店铺');
      options.query=$('aiQuery').value.trim();
      options.shop=selectedShop;
      const record=await api('/api/ai/shop/'+kind,options);
      if(record.source.matches?.length!==1||JSON.stringify(record.source.matches[0])!==JSON.stringify(selectedShop))
        throw new Error('分析范围与所选店铺不符');
      showShop(record);
      message.textContent='';
    }else{
      const record=await api('/api/ai/report',{...options,combined:true});
      if(!record.result.analysis)throw new Error('请重启服务以启用联合分析');
      aiData.records.unshift(record);
      showOverview();
      message.textContent=record.day+' · 已更新';
    }
  }catch(e){message.textContent=e.message;}
  finally{controls.forEach(b=>b.disabled=false);}
}
$('aiRefresh').onclick=()=>runAI('report');
$('aiTest').onclick=()=>runAI('test');
$('aiButtons').onclick=e=>{if(e.target.dataset.kind)runAI(e.target.dataset.kind);};
$('ai').onclick=async e=>{
  if(!e.target.matches('.copyScript'))return;
  try{
    await navigator.clipboard.writeText(e.target.nextElementSibling.textContent);
    e.target.textContent='已复制';
  }catch(error){e.target.textContent='复制失败，请手动选择文字';}
};
