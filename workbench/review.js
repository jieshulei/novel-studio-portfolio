function reviewPage(){
 const active=document.querySelector('meta[name=local-api]')?.content==='review';
 const labels={keep:'建议保留',plot:'取回构思参考',missing:'暂停核对'};
 const [dev,hold]=data.trials,rows=[...dev.rows,...hold.rows];
 const counts=(set,key)=>set.rows.filter(x=>x.review[key]===x.target).length;
 const metrics=set=>['rule','model_action','action'].map(k=>'<td>'+counts(set,k)+' / '+set.total+'</td>').join('');
 $('screen').innerHTML=grid(
 '<span class="kicker">本地审读实验　 /　 Qwen2.5 1.5B</span><h2>成果带来了新决定吗？</h2><p>模型选出证据行，程序从原文取回该行，并检查行动词与否定表达。结论只供审读参考。</p>'+
 '<label>查看已保存的推理<select id="sample">'+rows.map((r,i)=>'<option value="'+i+'">'+(i<dev.total?'开发':'留出')+' · '+esc(r.name)+(r.match?'':'　分流有误')+'</option>').join('')+'</select></label>'+
 '<label>事件提纲，每行一件事<textarea id="outline" rows="5" maxlength="1200" '+(active?'':'readonly')+'></textarea></label>'+
 (active?'<button class="primary" id="infer">在本机重新审读</button><p class="dim">仅发往本机 Ollama。模型只读提纲，不自动改稿。导出的记录包含输入。</p>':'<p class="dim">当前展示已保存的真实模型输出。按工作台说明连接本地 Ollama 后可编辑重跑。</p>')+
 '<hr><h3>与预设分流一致的样例数</h3><table><tr><th>样例</th><th>规则</th><th>模型</th><th>组合</th></tr><tr><td>开发</td>'+metrics(dev)+'</tr><tr><td>留出</td>'+metrics(hold)+'</tr></table><p class="dim">留出集三种方法都答对 8 条，错误样例不同。切换「开工」可看规则误拦，「借用」可看模型过于谨慎。这些短提纲无法衡量长篇质量。</p>',
 '<div id="finding" aria-live="polite"></div>');
 function show(r,row){
  const badge=row?'已保存推理 · '+esc(row.name):'本机推理 '+r.calls+' 次 · '+r.elapsed_ms+' ms';
  $('finding').innerHTML='<span class="kicker">'+badge+'</span><h2>'+labels[r.action]+'</h2>'+
   (row?'<p class="'+(row.match?'':'warn')+'">预期为「'+labels[row.target]+'」 · '+(row.match?'一致':'分流有误')+'</p>':'')+
   (r.line?'<article><small>模型所指原文 · 第 '+r.line+' 行</small><p class="story">'+esc(r.quote)+'</p></article>':'')+
   '<b>模型意见'+(r.model_action?' · '+labels[r.model_action]:'')+'</b><p>'+esc(r.reason)+'</p>'+
   (r.guard?'<p class="warn">程序复核 · '+esc(r.guard)+'</p>':'')+
   (r.action==='plot'?'<hr><b>'+(row?'可选参考':'已组装并校验')+'</b><p>'+esc((r.reference||data.reference).split('\n').slice(1).join('\n'))+'</p>':'')+
   (r.sources?.length?'<small>'+esc(r.sources.join(' · '))+'</small>':'')+
   '<details><summary>核对输入指纹</summary><code>'+esc(r.sha256)+'</code></details>';
 }
 $('sample').onchange=()=>{const row=rows[+$('sample').value];$('outline').value=row.text;show(row.review,row)};
 $('sample').onchange();
 if(active){
  $('outline').oninput=()=>{$('finding').textContent='提纲已更改，请重新审读。'};
  $('infer').onclick=()=>run($('infer'),async()=>{
   const text=$('outline').value;
   if(!text.trim()||text.split('\n').length>20)return ()=>{$('finding').textContent='请输入 1 至 20 行提纲。'};
   const row=$('sample').value;
   const z=await api('diagnose',{text});
   return ()=>{historyLog.push({text,result:z});if(text===$('outline').value && row===$('sample').value)show(z,null)}
  })
 }
}
