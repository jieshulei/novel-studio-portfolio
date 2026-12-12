# 运行 Novel Studio

所有命令从仓库根目录执行。在使用 python3 的系统上，将 python 换成 python3。

| 想做什么 | 如何启动 | 使用的材料 |
| --- | --- | --- |
| 看演示、试改清单 | 下载并解压仓库，双击 `workbench/index.html` | 浏览器模拟交接规则，展示已保存的写作回放和 22 条模型审读记录 |
| 运行 Python 检查 | `python -B -X utf8 workbench/studio.py`，Windows 也可以双击 `workbench/Start.cmd` | Python 3.10+ 标准库，使用合成数据和固定写作响应，不调用模型 |
| 用本机模型审读新提纲 | 按下方说明指定已有的 Ollama 模型 | 只将输入的事件提纲送到本机服务，运行后可核对引文和建议 |

工作台只监听本机回环地址。按 Ctrl+C 关闭服务。导出 JSON 包含本次输入，分享前请检查。下载包不含模型权重和私人书稿。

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
