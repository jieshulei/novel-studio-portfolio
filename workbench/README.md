# 运行 Novel Studio

[直接在线体验](https://jieshulei.github.io/novel-studio-portfolio/)会打开「两把钥匙」。网站使用合成前情与已保存的模型记录，不连接 Python 或模型。编辑只留在当前页面，刷新前可导出。下方指引适用于下载版。

静态站点使用独立的 `gh-pages` 分支。运行 `python -B -X utf8 workbench/build_pages.py` 可从审核过的离线页生成网站，发布文件只有 `workbench/work/pages/index.html` 和同目录的 `.nojekyll`。不要部署整个工作目录。

想快速看一次审读漏判，打开 `index.html`，点章名下的「两把钥匙」，勾选「加入作者决定」。点击定位按钮查看完整上下文，右侧展示对应稿次的模型意见。可在[案例复盘](../docs/REVIEW.md)核对实验限制。

双击 `index.html` 直接读《听风修理店》第五章《敲两下》。切换上方稿次，对照初稿、修订稿和只看上一章的《留一面》。右侧可查委托、前情、审读和执行记录。编辑只保存浏览器副本，离开前建议导出。原有检查工具在「实验室」。

只想验证程序时，可直接跳到[跨章接续回放](#试一次换人接写)或[工程复验](#工程复验)。下方试写和旧稿返修会调用真实模型，取决于账号可用型号与额度。

## 可选的真实模型试写

Windows 双击 `Write.cmd` 并选择 Y。需要 Python 3.10+ 和已登录、能调用 gpt-6.3-astra 的 Codex CLI。会向模型提交试写委托、所选前情、作者决定和阶段内容，使用账号额度。普通阅读、Start.cmd 和实验室的固定回放不会启动这次写作。

```bash
python -B -X utf8 workbench/compose.py workbench/work/sample-01 --preview
```

以 `brief.md` 为委托，保留上一章，用开头 300 字检索此前最多四个片段，叠加示例作者决定。构思与审读用 medium，初稿与修订用 low。需要修改时最多返修一次。事实问题回查原文，情节问题取示例研究材料，表达问题给出语言提示，缺分类时沿用审读意见。除标题外不足 2000 或超过 3000 汉字会触发返修或停留待处理。候选在输出目录的 `run/candidate.md`，阅读页为 `reading.html`。网页直接展示已保存的运行结果，编辑副本不会触发审读。

相同命令可以续跑，输入变更或想重写请换新目录。用 `--mode recent` 可只取上一章，用 `--recheck 旧目录` 可保留原构思和初稿重新审读。这两种模式都去掉 `--preview`。自备独立试写用 `--brief 委托.md --manifest book.json --through 截止章号 --authority 决定.json`，也去掉阅读页选项。章节清单见 [原文回查](RECALL.md)，决定文件形如 `{"author_decisions":["已取消某项安排"]}`。自备清单不会自动带入示例决定，请仅使用获准提交给模型的材料。工作目录包含本机路径和稿件，不要对外分享。

示例前四章只有合成情节片段。初次检索找回了已取消的还钥匙安排，旧审读还放行了它。切换「检索组」和「核对后」可看到同一初稿在补上作者决定后的处理差别。模型建议保留仍需作者决定。

## 其他入口

### 用自己的旧稿做对照

#### 剧情审读、偏好核查和返修损失检查

在根目录执行下列命令。需要已登录、支持对应模型的 Codex CLI。用于已授权的试验副本，会提交所选内容并使用额度。第一份是前情，后面连续两章是返修对象。文件须有 Markdown 章名。这个入口会为每个目标章生成一份试改稿，即使初审建议保持也会做压缩对照。

```powershell
python -B -X utf8 workbench/plot_review.py workbench/work/trial-new workbench/work/05.md workbench/work/06.md workbench/work/07.md --start 5 --book sample --memory workbench/work/feedback.json
```

省略 `--memory` 就完全不使用偏好。提供反馈时用 JSON 数组，每一项如下面所示。引文必须逐字出现在来源文件中，路径相对清单，sha256 用整个来源文件字节计算。只用同书、有效、作者来源且标注章节不包含目标章的记录。清单维护人应确认来源和章节标注，程序无法识别未标注的剧透。

```json
[{"book":"sample","kind":"author","status":"active","chapters":[2,3],"source":"notes.md","sha256":"填写文件的64位十六进制摘要","quote":"填写记录中的原句"}]
```

1. `blind.md` 只看原稿和前情，评估动机、行动、得失和承接。提供合格偏好后另生成 `memory.md`，不改变第一份判断。
2. 两个独立的 gpt-6.3-astra / low 写作调用接收相邻章、检索段落和意见。可用 `--cli` 传入支持该模型的本机 Codex 可执行文件绝对路径。审读使用默认 CLI 上的 gpt-6.2-sol / medium。调用失败时停止，不切换执笔模型。
3. `loss.md` 对照初稿检查事实、语言和剧情损失。程序另核章名及 2000—3000 汉字。最多追加一轮复修，再看 `recheck.md` 和 `result.json`。退出码 2 表示仍有未解决章节。可在同一目录续跑，改变稿件请换新目录。每次运行会保存输入和各版正文，勿分享私人输出。

可加 `--local-fix` 对仍需修改的章节做一次局部修补，每章限六处。若复核还有遗漏，再对照原稿恢复一次，之后停止。程序验证原句唯一、不重叠、标题未动和修后字数。查看 `patched-result.json` 或最后一次恢复的 `restored-result.json`。原文证据和改动的必要性由模型判断，仍可能误判。即使复核通过也仍需作者决定。

#### 仅按审读结论选章的旧稿回放

仅对允许交给 Codex 的独立副本使用。按顺序传入一章前情和至少两章连续旧稿，每份文件只有章名和正文。命令会实际消耗模型额度。不要把退修意见、后续修订或任务说明混进旧稿。

```bash
python -B -X utf8 workbench/historical.py workbench/work/read-01 prior.md a.md b.md c.md
```

默认先通读选章，再从前文检索相关段落，结合相邻章返修至多两章，最后复核整组。用 `--limit 1` 只选一章。加 `--sequence` 并换新目录，额外独立检查相邻章之间的因果，再按连读审读选章。该模式用于判断第二次检查的价值，不能计入第一次盲审。运行器按显式文件顺序信任用户给出的历史版本。序号 1 是前情。结果留在输出目录，未选中返修时只保留审读。篇幅不合格会记入 `result.json` 的 `length_issues`，任何结果都不回写作品。演示包不含个人历史稿。

所有命令从仓库根目录执行。在使用 python3 的系统上，将 python 换成 python3。

| 想做什么 | 如何启动 | 使用的材料 |
| --- | --- | --- |
| 看演示、试改清单 | 下载并解压仓库，双击 `workbench/index.html` | 浏览器模拟交接规则，展示已保存的写作回放和 22 条模型审读记录 |
| 运行 Python 检查 | `python -B -X utf8 workbench/studio.py`，Windows 也可以双击 `workbench/Start.cmd` | Python 3.10+ 标准库，使用合成数据和固定写作响应，不调用模型 |
| 用本机模型审读新提纲 | 按下方说明指定已有的 Ollama 模型 | 只将输入的事件提纲送到本机服务，运行后可核对引文和建议 |

工作台只监听本机回环地址。按 Ctrl+C 关闭服务。导出 JSON 包含本次输入，分享前请检查。下载包不含模型权重和私人书稿。

## 查找前文

打开「原文回查」，切换第三章和第四章，比较同一问题能引用的段落。[查询、独立任务输入与版本清单](RECALL.md)

## 试一次换人接写

1. 在「创作回放」对照不同稿件。初稿后暂停，恢复时从审读开始。
2. 在 Python 版「跨章记忆」保留默认两行，点击校验。系统补回开柜约定，回查前章交接并选择经验 LL-001。展开附件查看来源与指纹。
3. 点击「补上原约定」再校验。没有遗漏时，程序跳过额外的前章交接和经验。勾选无依据兑现后再试，流程会在生成下一次任务前暂停。这里匹配原句，同义改写仍可能留下两条。
4. 在「人工分流」选择不同问题，查看下一轮分别读了哪些材料。写作阶段回复固定，无法据此比较生成质量。
5. 在「项目实测」重跑完整案例。它使用固定输入，明确选用经验 LL-003，与第二步手动编辑的内容相互独立。

## 模型审读实验

在「模型审读」里选择样例即可查看历史输出。若要现场重跑，先确认本机已有 Ollama 服务和本地模型。使用 `ollama list` 查看模型名称，将下面的 `MODEL_NAME` 替换为实际名称。这里假设服务监听本机 11434 端口。

```bash
python -B -X utf8 workbench/studio.py --review-port 11434 --model MODEL_NAME
```

选择「模型审读」，编辑事件提纲，每行一件事，再点击「在本机重新审读」。程序将行号对应到实际输入，检查行动词、否定表达和缺失信息。需要重新构思时，程序取回研究材料并核对来源。它不会自动改稿或归档。输出超长时最多重试一次，只取行号与结论。无法解析时暂停核对。

历史实验用 Qwen2.5 1.5B Instruct Q4_K_M，模型摘要前缀 `9ef4b87fc5b9`。开发机的 `Review.cmd` 是可选入口，要求预先在 `workbench/work/models` 中准备 Ollama 模型库和 `novel-review-local:latest` 标签。普通下载者可直接用上面的命令连接已有本地服务。

### 对照结果

每条提纲预先指定一个操作，分别为保留、取回构思参考或暂停核对。下表数字表示判断与预设操作一致的条数。

| 样例 | 纯规则 | 模型原判 | 组合判断 |
| --- | --- | --- | --- |
| [12 条开发样例](development.json) | 12 | 7 | 12 |
| [10 条留出样例](holdout.json) | 8 | 8 | 8 |

调整时只看开发样例。留出组与开发组来自同一开发过程，没有外部独立标注。保存的结果来自首次留出运行，后来加了输出超长重试。不同环境和重复运行的结果可能变化。

- 「开工」里模型读懂了“拍板”，规则没识别，组合判断误拦。
- 「缺页」里规则因出现“决定”建议保留，模型识别到信息残缺，组合判断转为暂停。
- 这组结果没有证明加入模型或规则能提高总体判断准确性。它也不衡量长篇文学质量、真人追读或节省工时。

重新生成报告时请用新的文件名。目标标签只在评分时使用，不传给模型。

```bash
python -B -X utf8 workbench/evaluate_review.py workbench/work/dev-run.json --port 11434 --model MODEL_NAME
python -B -X utf8 workbench/evaluate_review.py workbench/work/test-run.json --port 11434 --model MODEL_NAME --holdout
```

如输出目录尚不存在，请先创建 `workbench/work`。也可将报告写到已有的其他目录。

## 工程复验

```bash
python -B -X utf8 -m unittest discover -s SKILL/fanqie-fiction-studio/scripts
python -B -X utf8 -m unittest discover -s interview
python -B -X utf8 -m unittest discover -s workbench
```

修改 view.html、ui.js、review.js 或样例后，运行 `python -B -X utf8 workbench/studio.py --build` 重新生成 index.html。该命令使用记录好的模型判断，不发起新的推理。详见[工作流复验](../docs/VERIFICATION.md)、[跨章检查](../SKILL/fanqie-fiction-studio/scripts/unit_continuity.py)和[输入组装](../SKILL/fanqie-fiction-studio/scripts/task_inputs.py)。
