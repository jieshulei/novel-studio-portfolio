# 原文回查

点击「原文回查」，选择“旧目录第七页在哪里”，将截止章节从 3 改为 4。第三章只能找到缺页记录，第四章才出现藏页位置。换到“一箱录音带”可以看到旧稿来源被排除，其他文字仍可能因“录音带”一词被检索到。结果只列原段，不替作者断言。

- 双击 index.html 查看四个问题、四个截止章节的已保存结果。
- 运行 Start.cmd 或 `python workbench/studio.py`，可在演示书内自定义查询。工作台在临时目录实际组包，导出运行证据保留选段、来源与文件指纹。网页不接受本机文件路径。
- 需要保留任务输入时，在仓库根目录使用 Python 3.10+ 执行下列命令。输出目录每次使用新名称。

```bash
python -B -X utf8 workbench/recall.py "旧目录第七页在哪里" --through 3 --output workbench/work/lookup-01
python -B -X utf8 workbench/recall.py --check --output workbench/work/lookup-01
```

成功后 input.md 是带来源记录的任务输入，question.md 为问题原件。无匹配不生成输入，失败后不能使用 pending.md。运行器可以读取 input.md，调用模型和采用稿件是后续独立动作。

## 自有资料

在上述两条命令中都加上 `--manifest book.json`。清单是一个 JSON 数组，每个对象对应一章，以下为一个对象的字段说明。路径相对清单文件，行号从 1 开始且包含两端。每章只能有一份 current。不同记录不能声明同一文件的重叠行段。sha256 为整个原文件的 SHA-256 十六进制小写值。

```json
[{"file":"chapter1.md","number":1,"start":1,"end":20,"status":"current","sha256":"替换为文件指纹"}]
```

状态可选 current、retired、candidate、plan。由资料负责人明确指定当前分支，程序不会推断作者采用状态。截止章节是含上限的整数。清单决定哪些原文可读，请只用自己核对过的清单。重新使用自己资料的任务前必须带上同一份清单执行 --check，它会额外核对 edition.json。普通工作流本身不会检查外部版本清单。运行文件内有绝对路径和原文，勿随源码共享。

## 检索与边界

过滤版次和章节后，在单章内每三个非空正文行切一段，相邻段共用一行。按中文相邻双字和英文数字串计算 BM25，取最高的三个正分片段。跳过 Markdown 标题。保留原行号，调用 task_inputs.build 与 check_content，核对来源文件和选段。近期片段、不过滤版本的搜索仅供对照，不能发行任务输入。

客户端只展示故事样例，服务端用固定文件清单。章节边界无法限制某一章内角色各自的知情范围。代词、单字、近义表达、段落很长的单行文本和信息更新都可能误导检索。匹配分数不能代表事实为真，也不能判定某个状态目前是否仍然成立。

在仓库根目录运行 `python -B -m unittest discover -s workbench`。重建页面时 recall.js 也由 studio.py --build 合并。
