let data=DATA,page=0,historyLog=[],epoch=0;
const $=id=>document.getElementById(id),live=!!document.querySelector('meta[name=local-api]'),esc=t=>String(t).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;'),names=['创作回放','跨章记忆','人工分流','项目实测','模型审读','原文回查'];
const hosted=!!document.querySelector('meta[name=static-demo]');
$('mode').textContent=hosted?'静态演示 · 无实时推理':live?'本机 Python · 可重新执行':'离线快照 · 可交互回放';
const button=(name,n)=>'<button class="primary" onclick="go('+n+')">'+name+'　→</button>';
const grid=(a,b)=>'<div class="grid"><div class="paper">'+a+'</div><aside>'+b+'</aside></div>';
const path=arr=>'<div class="path">'+arr.map(x=>'<span>'+esc(x)+'</span>').join('')+'</div>';
const list=arr=>'<ul>'+arr.map(x=>'<li>'+esc(x)+'</li>').join('')+'</ul>';
async function api(url,obj){
 if(hosted || !live)throw Error('静态页面不调用服务');
 const res=await fetch('/'+url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(obj)});
 if(!res.ok)throw Error('请求失败');return await res.json()
}
async function run(btn,fn){
 let at=epoch;btn.disabled=true;$('status').textContent='正在执行，请稍候…';
 try{let cb=await fn();if(at===epoch){$('status').textContent='';cb()}}
 catch(err){if(at===epoch)$('status').textContent='未完成。请检查本机服务及输入，或重新打开离线快照。'}
 finally{btn.disabled=false}
}
function go(n){
 epoch++;page=n;$('status').textContent='';
 document.querySelector('nav').innerHTML=names.map((x,i)=>'<button class="'+(i===n?'active':'')+'" aria-pressed="'+(i===n)+'" onclick="go('+i+')">'+x+'</button>').join('');
 const {material:m,auto:a,report:r,raw}=data,o=r.same_omission,item=o.item;
 if(n===4)reviewPage(); if(n===5)recallPage();
 if(n===0){
 const story=t=>esc(t).replaceAll('- ','');
 $('screen').innerHTML=grid(
 '<span class="kicker">第 002 章　 /　 事件提纲对照</span><h2>从收齐工具，到约好再来</h2><article><small>初稿　·　要求返修</small><p class="story">'+story(m['without-follow-up'])+'</p></article><article class="new"><b>修订稿　·　终审保留</b><p class="story">'+story(m['with-follow-up']).replace('下次开放录音带柜','<mark>下次开放录音带柜</mark>')+'</p></article><details><summary>查看构思与终审依据</summary>'+esc(m.plan)+'<hr>'+esc(m['final-review'])+'<pre>SHA-256　'+a.candidate_sha256+'</pre></details>',
 '<span class="kicker">审读意见　 /　 REVISE</span><h2>谁因这次修理改变了决定？</h2><p>'+esc(m['request-revision'])+'</p><hr><b>执行记录</b>'+path([...a.stages_before_pause,'暂停并恢复',...a.stages_after_resume])+'<p class="dim">初稿落盘后暂停。恢复时从审读继续，只执行后三步。最终交付仍需作者决定。</p>'+button('检查下一章的交接',1));
 }
 if(n===1){
 $('screen').innerHTML=grid('<span class="kicker">第 003 章　 /　 交接检查</span><h2>换了写手，开柜的约定去哪了？</h2><b>前章留下的事</b><p class="story">'+esc(item.text)+'</p><label>本次交回的待办，每行一项<textarea id="incoming" rows="3" maxlength="500">'+esc(raw.pending_payoffs.join('\n'))+'</textarea></label><label><input id="claim" type="checkbox"> 试着将开柜标成已发生，不附正文证据</label><div class="row"><button class="primary" id="check">'+(live?'运行 Python 校验':'运行本页规则模拟')+'</button><button id="restore">补上原约定</button></div><div id="merged" aria-live="polite"></div>',
 '<span class="kicker">完整回放　 /　 固定原始输入</span><h2>同一份回稿，两种结果</h2><p>旧流程留下 '+o.legacy_pending.length+' 项，漏掉开柜约定。校验后留下 '+o.checked_pending.length+' 项，原约定持续到第 4 份委托。</p><b>第四份委托仍需兑现</b>'+list(r.unit_3.pending.map(x=>x.text))+'<details><summary>查看原始出处与经验</summary><code>'+item.id+'<br>'+item.origin.handoff+'</code><p>'+esc(data.lesson)+'</p></details><hr><b>五类错误提交的拦截记录</b><select id="fault" aria-label="错误类型">'+Object.keys(r.rejections).map((k,i)=>'<option value="'+k+'">'+['旧稿审读','引文变更','缺作者决定','无证据兑现','上次归档换版'][i]+'</option>').join('')+'</select><div id="reason"></div><hr>'+button('试验审读分流',2));
 $('fault').onchange=()=>{let z=r.rejections[$('fault').value];$('reason').innerHTML='<code>'+esc(z.code)+'</code><div>'+esc(z.message)+'</div>'};$('fault').onchange();
 $('restore').onclick=()=>{$('incoming').value=[...new Set([...$('incoming').value.split('\n'),item.text])].join('\n');$('claim').checked=false;$('merged').innerHTML=''};
 $('check').onclick=()=>run($('check'),async()=>{
 const text=$('incoming').value,claim=$('claim').checked,lines=text.split('\n').map(x=>x.trim()).filter(Boolean);
 let z=live?await api('merge',{text,claim}):claim?{error:r.rejections['moved-to-happened'].message}:{lost:lines.includes(item.text)?[]:[item.text],pending:[...new Set([item.text,...lines])]};
 if(!live && !claim && lines.some(x=>raw.happened.includes(x)||raw.author_decisions.includes(x)))z={error:'交接条目重复，须核其当前实际归属。'};
return ()=>{historyLog.push({text,claim,result:z});$('merged').innerHTML='<hr>'+(z.error?'<b class="warn">已阻止归档</b><p>'+esc(z.error)+'</p>':'<b>补回 '+z.lost.length+' 项 · 待兑现 '+z.pending.length+' 项</b>'+list(z.pending))+(z.trace?path(z.trace)+(z.sha?'<details><summary>下次委托附件与指纹</summary><pre>'+esc(z.packet)+'\n已核对来源　'+esc(z.sources.join(' · '))+'\n附件 SHA-256 '+esc(z.sha)+'</pre></details>':''):'')+'<small>只核对原句和证据状态。改写后的同义句仍需审读者判断。本机版自动按漏项选材，右侧为固定回放。</small>'}
 });
 }
 if(n===2){
 $('screen').innerHTML=grid('<span class="kicker">策略试验　 /　 人工诊断</span><h2>同一份初稿，下一步做什么？</h2><p>由审读者给出问题类型，规则选择材料或暂停。反馈只进入本次委托。</p><label>审读结论<select id="tag"><option value="plot">缺少新的选择 → 重新构思</option><option value="fact">前后矛盾 → 回读作品事实</option><option value="style">未留下期待 → 选取写作经验</option><option value="missing">缺少依据 → 暂停补证</option><option value="keep">原稿可用 → 保留候选</option></select></label><label>本轮反馈<textarea id="note" maxlength="400">店主为什么愿意再让主角来一次？</textarea></label><button class="primary" id="route">'+(live?'重新组装并执行':'预览分流结果')+'</button><hr><small>前三条路径选入不同材料后使用相同的五阶段样例，后两条直接停止。模型响应固定，无法据此判断新反馈是否改善了文笔。</small>',
 '<span class="kicker">下一轮委托</span><div id="packet" aria-live="polite">执行后可核对所选材料和反馈。</div><hr>'+button('试用模型审读',4));
 $('route').onclick=()=>run($('route'),async()=>{
 const tag=$('tag').value,note=$('note').value,source={plot:'研究原段 · 让小结果促使另一个人作出新的决定。',fact:'现行前文 · 收音机仍待修好，店主尚未承诺开柜。',style:'LL-001 · 保留还值得看的事，未确认的盒号留待下一次。',missing:'缺少原文，暂停补证。',keep:'保留候选，等待作者采用。'}[tag];
 const z=live?await api('route',{tag,note}):{trace:['离线预览',$('tag').selectedOptions[0].text],packet:source+(tag==='missing'?'':'\n'+note)};
 return ()=>{historyLog.push({tag,note,result:z});$('packet').innerHTML=path(z.trace)+'<pre>'+esc(z.packet)+'</pre>'}
 });
 }
 if(n===3){
 $('screen').innerHTML=grid('<span class="kicker">个人项目　 /　 2026 年 9—12 月记录</span><h2>从一次委托，到换会话接写</h2><p>我负责定义创作目标、记忆层次、模型分工和验收标准，与 AI 协作实现 Python 工具和测试。作品采用权留给作者。</p><hr><h3><span class="num">03</span> 章候选 · 一次真实 CLI 委托</h3><p>夜市试写跑完构思、初稿、审读、修订和交付。推荐稿后来又做了事件重构。第六章另由新会话自行找到五章本，作者中途没有找文件、转稿或催办。</p><h3><span class="num">120</span> 章自有文本 · 索引验证</h3><p>验证章界定位和同源索引复用。跨章事项另用合成案例验证，未测百章事实召回率。</p><h3><span class="num">30</span> 份自修章稿 · 模型盲评</h3><p>同一题材、同一执笔模型，每组两次生成。第六章末由两份模型答卷提供四次比较。</p><table><tr><th>比较</th><th>胜</th><th>平</th><th>负</th></tr><tr><td>旧版 vs 无额外 Skill</td><td>3</td><td>1</td><td>0</td></tr><tr><td>新版 vs 无额外 Skill</td><td>3</td><td>1</td><td>0</td></tr><tr><td>新版 vs 旧版</td><td>1</td><td>2</td><td>1</td></tr></table>',
 '<span class="kicker">一次改变方向的实验</span><h2>新版没有达到预设的三胜</h2><p>继续加写作规则的依据不足。下一轮优先检查第一次回报之后，读者还期待谁做什么。模型偏好无法替代真人追读数据。</p><hr><b>实现分工</b><p>任务层保存委托与原段，作品层管理事实和未兑现事项，跨作品层保留方法与反例。Python 做版本核对、断点恢复和遗漏检查，审读者负责判断情节是否成立。</p><hr><a href="https://github.com/jieshulei/novel-studio-portfolio/blob/main/docs/PROJECT_CASES.md" target="_blank" rel="noopener">查看公开案例依据 ↗</a><hr>'+(live?'<button id="replay" class="primary">重新执行完整合成回放</button><p id="done"></p>':'<p>在本机版可重跑完整合成回放。</p>')+'<small>导出内容含当前回放证据和本页会话输入。刷新或重置后清空输入记录。</small>');
 if(live)$('replay').onclick=()=>run($('replay'),async()=>{let result=await api('replay',{});return ()=>{data=result;$('done').textContent='已重跑。五类提交均被拒绝，第四次委托来源校验通过。'}})
 }
}
$('reset').onclick=e=>{e.preventDefault();data=DATA;historyLog=[];go(0)};
$('save').onclick=e=>{e.preventDefault();let link=document.createElement('a');link.download='novel-studio-evidence.json';link.href=URL.createObjectURL(new Blob([JSON.stringify({mode:live?'localhost':'offline-preview',data,historyLog},null,2)],{type:'application/json'}));link.click();setTimeout(()=>URL.revokeObjectURL(link.href),5000)};
go(0);
