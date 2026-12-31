const book=DATA.book, jobs=book.runs, wide=()=>innerWidth>900;
const titleMap={checked:'核对后',recall:'检索组',recent:'最近一章',fresh:'完整重跑'};
const chapters=['蓝色收音机','开柜的约定','缺失的第七页','值班簿','第五章'];
const stageMap={plan:'构思',draft:'初稿',review:'初审',revision:'修订', 'final-review':'终审'};
const versions=[];
for(const key of ['fresh','checked','recall','recent']){
 const r=jobs[key];if(!r)continue;
 for(const stage of ['revision','draft']){
  if(!r.stages[stage]||key==='checked'&&stage==='draft')continue;
  const raw=r.stages[stage].trim();
  const name=raw.split('\n')[0].replace(/^#+\s*/,'').replace(/^第五章\s*/,'').replace(/[《》]/g,'');
  versions.push({key,stage,name,raw,body:raw.startsWith('#')?raw.slice(raw.indexOf('\n')).trim():raw});
 }
}
let current=versions.length?4:3,version=0,editing=false,tab='审读',size=18;
const drafts=new Map();
function runInfo(){return versions[version]&&jobs[versions[version].key]}
function draftKey(){const v=versions[version];return v?'novel-studio-'+runInfo().events.find(e=>e.stage===v.stage&&e.status==='received').sha256:''}
function docText(){return current===4?versions[version].body:book.chapters[current]}
function plainText(){return $('bodycopy').innerText.replace(/\n{3,}/g,'\n\n').trim()}
function updateCount(){const t=editing?plainText():docText();$('wordcount').textContent=(t.match(/[一-鿿]/g)||[]).length+' 汉字'}
function saveEdit(){
 if(!editing)return;
 const key=draftKey(),body=$('bodycopy').innerText;
 drafts.set(key,body);
 if(hosted)$('copyState').textContent='仅当前页面保留 · 刷新前请导出';
 else try{localStorage.setItem(key,body);$('copyState').textContent='副本已存此浏览器 · 建议导出'}catch{$('copyState').textContent='仅当前页面保留 · 请导出'}
 updateCount()
}
function leaveEdit(){if(editing){saveEdit();editing=false}}
function closePanel(){$('desk').classList.remove('left','right');$('panelToggle').textContent='审读'}
function inspect(which){
 tab=which;
 const r=runInfo(),v=versions[version];
 $('tabs').innerHTML=['审读','前情','委托','记录'].map(x=>'<button class="plain '+(tab===x?'active':'')+'" data-tab="'+x+'">'+x+'</button>').join('');
 let html='';
 if(which==='委托')html='<div class="label">本轮输入</div><h2>写作目标与停止点</h2><div class="context">'+esc(r?.brief||book.brief)+'</div>';
 if(which==='前情')html='<div class="label">本轮实际输入</div><h2>写作前查到了什么</h2>'+(r?'<div class="context">'+esc(r.sources)+'</div>':'<p>尚无第五章运行记录。</p>')+'<button onclick="tools(5)">按问题回查原文 →</button>';
 if(which==='记录')html='<div class="label">工作流</div><h2>从构思到交付</h2>'+(r?r.events.map((e,i)=>'<div class="log"><em>'+(i+1)+'</em><div><strong>'+stageMap[e.stage]+'</strong>　'+(e.source==='reused'?'复用原件':e.seconds+' 秒')+'<small>'+esc(r.model)+' / '+esc(e.effort)+(e.han?' · '+e.han+' 字':'')+'</small></div></div>').join('')+'<details><summary>查看构思</summary><div class="context">'+esc(r.stages.plan)+'</div></details>':'没有运行记录');
 if(which==='审读'){
  if(current!==4)html='<div class="label">故事资料</div><h2>前情摘录</h2><p>第 1 至 4 章来自公开演示用的情节材料。这里只保留与续写有关的片段。</p><button onclick="tools(5)">回查章节依据 →</button>';
  else{
   const stage=v.stage==='draft'?'review':'final-review';
   const raw=r.stages[stage]||'';
   const blocks=raw.replace(/^DECISION:.*$/gm,'').replace(/^ROUTE:.*$/gm,'').replace(/\*\*/g,'').trim().split(/\n+/);
   const ok=raw.startsWith('DECISION: KEEP');
   html='<div class="label">'+(stage==='review'?'初稿审读':'修订后复核')+'　/　'+esc(titleMap[v.key])+'</div><h2>'+(ok?'建议保留，待作者选择':'仍需返修')+'</h2>';
   if(editing)html+='<div class="callout pending">意见针对原稿，未对编辑副本重新审读。</div>';
   if(v.key==='checked')html+='<div class="callout">原稿曾把已取消的还钥匙安排写回来。加入作者决定后，初审要求核对前情并返修。</div>';
   if(v.key==='recall')html+='<div class="callout pending">旧审读漏判了已取消的还钥匙安排。请对照「核对后」版本。</div>';
   html+=blocks.map(s=>'<p>'+esc(s)+'</p>').join('');
   if(stage==='final-review')html+='<details><summary>返修前的意见</summary><div class="context">'+esc(r.stages.review)+'</div></details>';
   html+='<hr><small>模型意见供作者参考。未自动采用或发布。</small>';
  }
 }
 $('inspect').innerHTML=html;
 $('inspector').scrollTop=0
}
function renderDoc(){
 const v=versions[version];
 $('tree').innerHTML=chapters.slice(0,versions.length?5:4).map((s,i)=>'<button class="'+(current===i?'chosen':'')+'" data-index="'+i+'"><span class="numId">0'+(i+1)+'</span>'+esc(i===4?v.name:s)+'</button>').join('');
 $('version').innerHTML=current===4?versions.map((x,i)=>'<option value="'+i+'">'+esc(titleMap[x.key]+' · '+stageMap[x.stage]+' / '+x.name)+'</option>').join(''):'<option>前情摘录</option>';
 $('version').disabled=current!==4;
 if(current===4)$('version').value=version;
 $('eyebrow').textContent='听风修理店　/　第 '+(current+1)+' 章';
 $('title').textContent=current===4?v.name:chapters[current];
 $('edit').hidden=current!==4;
 $('caseStart').hidden=editing || current!==4 || !$('caseBtn');
 $('edit').textContent=editing?'返回原稿':'编辑副本';
 $('bodycopy').contentEditable=editing?'true':'false';
 if(editing){
  let old=drafts.get(draftKey());
  if(!hosted && old===undefined)try{old=localStorage.getItem(draftKey())}catch{}
  $('bodycopy').innerText=old??docText();
  $('copyState').textContent=hosted?'编辑副本 · 刷新后清空':'编辑副本 · 不会覆盖原稿';
  $('bodycopy').focus()
 }else{
  $('bodycopy').innerHTML=docText().split('\n').filter(x=>x.trim()).map(x=>'<p>'+esc(x.replace(/^- /,''))+'</p>').join('');
  $('copyState').textContent=current===4?'只读候选 · 待作者决定':'合成前情 · 摘录';
 }
 $('draftState').textContent=current===4?titleMap[v.key]+' / '+stageMap[v.stage]:'';
 $('reading').scrollTop=0;updateCount();inspect(tab)
}
function tools(n){
 leaveEdit();$('desk').hidden=true;$('lab').hidden=false;
 $('bookTab').classList.remove('active');$('labTab').classList.add('active');
 $('exportDoc').hidden=true;$('panelToggle').hidden=true;go(n)
}
function home(){
 epoch++;$('status').textContent='';$('desk').hidden=false;$('lab').hidden=true;
 $('labTab').classList.remove('active');$('bookTab').classList.add('active');
 $('exportDoc').hidden=false;$('panelToggle').hidden=false;
 closePanel();renderDoc()
}
$('tree').onclick=e=>{const btn=e.target.closest('[data-index]');if(btn){leaveEdit();current=+btn.dataset.index;closePanel();tab='审读';renderDoc()}};
$('version').onchange=e=>{const i=+e.target.value;leaveEdit();version=i;tab='审读';renderDoc()};
$('desk').onclick=e=>{const btn=e.target.closest('[data-tab]');if(btn){inspect(btn.dataset.tab);if(!wide()){$('desk').classList.remove('left');$('desk').classList.add('right');$('panelToggle').textContent='正文'}}};
$('bookTab').onclick=home;$('labTab').onclick=()=>tools(page);
$('edit').onclick=()=>{if(editing)leaveEdit();else editing=true;renderDoc()};
$('bodycopy').oninput=saveEdit;
$('bodycopy').onpaste=e=>{if(editing){e.preventDefault();document.execCommand('insertText',false,e.clipboardData.getData('text/plain'))}};
$('bodycopy').ondrop=e=>e.preventDefault();
$('menuBtn').onclick=()=>{if(wide())$('desk').classList.toggle('focus');else{$('desk').classList.remove('focus');$('desk').classList.add('left');$('panelToggle').textContent='正文'}};
$('panelToggle').onclick=()=>{if($('desk').matches('.right,.left'))closePanel();else{$('desk').classList.remove('focus');$('desk').classList.add('right');$('panelToggle').textContent='正文'}};
$('focus').onclick=()=>{$('desk').classList.toggle('focus');$('focus').textContent=$('desk').classList.contains('focus')?'退出专注':'专注'};
$('processBtn').onclick=()=>{inspect('记录');if(!wide()){$('desk').classList.remove('left');$('desk').classList.add('right');$('panelToggle').textContent='正文'}};
$('searchBtn').onclick=()=>tools(5);
for(const [id,d] of [['minus',-1],['plus',1]])$(id).onclick=()=>{size=Math.min(26,Math.max(15,size+d));$('page').style.setProperty('--size',size+'px')};
$('exportDoc').onclick=()=>{
 const a=document.createElement('a');a.download='听风修理店-'+$('title').textContent+(editing?'-副本':'-原稿')+'.md';
 a.href=URL.createObjectURL(new Blob(['# '+$('title').textContent+'\n\n'+(editing?plainText():docText())],{type:'text/markdown'}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500)
};
document.addEventListener('keydown',e=>{if(e.key==='Escape'){closePanel();$('desk').classList.remove('focus');$('focus').textContent='专注'}});
// Only the bundled demonstration has both sides of the recorded recheck.
if(jobs.recall && jobs.checked && jobs.recall.stages.draft===jobs.checked.stages.draft){
 const before=jobs.recall.stages.draft,after=jobs.checked.stages.revision;
 const sample=(s)=>s.split('\n').find(line=>line.includes('店主从腰间解下一串钥匙'));
 if(sample(before)&&sample(after)){
  const dialog=$('caseDialog'),toggle=$('withDecision');
  const openCase=()=>{dialog.showModal();dialog.scrollTop=0};
  $('caseStart').onclick=openCase;
  const entry=document.createElement('button');
  entry.id='caseBtn';entry.textContent='审读对照 · 两把钥匙';entry.onclick=openCase;
  $('searchBtn').after(entry);
  $('caseSource').textContent=jobs.recall.sources.split('\n').find(s=>s.includes('备用钥匙'));
  const showDecision=()=>{
   $('fixedCase').hidden=!toggle.checked;
   $('caseDecision').textContent=toggle.checked
    ? jobs.checked.decisions.join('')+'店主仍要用自己的钥匙开柜。仅修改下面这一段。'
    : '当时只给了旧章，模型没有看到后来的取消决定。勾选上方选项查看修订。';
  };
  toggle.onchange=()=>{
   showDecision();
   if(toggle.checked)$('fixedCase').scrollIntoView({block:'nearest'});
  };
  showDecision();
  $('caseBefore').textContent=sample(before);
  $('caseAfter').textContent=sample(after);
  for(const [id,key,raw] of [['viewOld','recall',before],['viewNew','checked',after]]){
   $(id).onclick=()=>{
    dialog.close();leaveEdit();current=4;version=versions.findIndex(x=>x.key===key);tab='审读';
    home();
    const target=Array.from($('bodycopy').children).find(p=>p.textContent===sample(raw));
    if(target){target.classList.add('caseTarget');target.scrollIntoView({block:'center'})}
   };
  }
  if(location.hash==='#case' || (hosted && !location.hash)) openCase();
 }
}
home();
