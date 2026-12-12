function recallPage(){
 const examples=[...new Set(data.history.map(r=>r.query))];
 $('screen').innerHTML=grid(
 '<span class="kicker">原文回查　 /　 按稿次与章节筛选</span><h2>写到这里，主角能知道什么？</h2><p>试着把截止章节从第三章切到第四章，观察同一个问题能找到哪些依据。</p>'+
 '<label>示例问题<select id="example">'+examples.map(x=>'<option>'+esc(x)+'</option>').join('')+'</select></label>'+
 (live?'<label>也可以自己提问<input id="question" maxlength="300" style="display:block;width:100%;padding:12px;font:inherit;border:1px solid #b6b9ad;border-radius:6px"></label>':'')+
 '<label>只查到<select id="limit">'+[1,2,3,4].map(x=>'<option value="'+x+'" '+(x===3?'selected':'')+'>第 '+x+' 章</option>').join('')+'</select></label>'+
 '<button class="primary" id="retrieve">'+(live?'查找并核对原文':'查看离线结果')+'</button><hr><div id="excluded"></div>'+
 '<p class="dim">只展示不受限检索前三段中被排除的来源，不显示未到章节的内容。当前书稿为演示指定版本。</p>',
 '<div id="results" aria-live="polite"></div>');
 const question=()=>live?$('question').value.trim():$('example').value;
 const show=r=>{
  $('excluded').innerHTML='<b>如果直接搜全部版本</b>'+(r.skipped.length?list(r.skipped.map(s=>'第 '+s.chapter+' 章 · '+s.reason+' · 已排除')):'<p>前三段中没有需排除的来源。</p>');
  $('results').innerHTML='<span class="kicker">'+(live?'本机检索':'保存的检索结果')+'　 /　 截至第 '+r.cutoff+' 章</span><h2>'+esc(r.query)+'</h2>'+
   (r.verified?'<b>已核对 '+r.excerpts.length+' 段出处</b><p class="dim">仅核对稿次和原文。匹配到的段落可能无法回答问题。</p>'+
   r.excerpts.map(d=>'<article class="new"><small>第 '+d.chapter+' 章 · 第 '+d.start+'–'+d.end+' 行</small><p class="story">'+esc(d.text)+'</p><details><summary>来源与文件指纹</summary><code>'+esc(d.file)+'<br>'+esc(d.sha256)+'</code></details></article>').join(''):
   '<p>没有找到匹配原段，已暂停组装任务。请换用原文中的称呼或动作再查。</p>')+
   '<small>本页不修改稿件。导出运行证据可保留查询与选段。</small>';
 };
 const lookup=()=>run($('retrieve'),async()=>{
  const query=question(),cutoff=+$('limit').value;
  if(!query)return ()=>{$('results').textContent='请输入问题。'};
  const result=live?await api('recall',{query,cutoff}):data.history.find(x=>x.query===query&&x.cutoff===cutoff);
  return ()=>{if(question()===query&&+$('limit').value===cutoff){show(result);historyLog.push({recall:result})}}
 });
 const change=()=>{$('results').textContent='条件已变化，请重新查询。';$('excluded').replaceChildren()};
 $('example').onchange=()=>{if(live)$('question').value=$('example').value;change();lookup()};
 $('limit').onchange=()=>{change();lookup()};
 if(live){$('question').oninput=change;$('question').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)lookup()}}
 $('retrieve').onclick=lookup;
 $('example').onchange()
}
