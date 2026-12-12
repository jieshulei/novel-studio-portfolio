# 长篇创作工作台

直接打开 index.html 可离线查看回放、试改交接和导出 JSON。浏览器端编辑只模拟本例规则。使用 Python 3.10+ 在仓库根目录运行 `python -B -X utf8 workbench/studio.py`，或在 Windows 双击 Start.cmd。程序只监听 127.0.0.1，关闭命令窗口即可停止。无需安装第三方包。

## 试一次换人接写

1. 在「创作回放」对照修订前后的事件提纲。初稿后暂停，恢复时从审读开始。
2. 在本机版「跨章记忆」保留默认两行，点击校验。系统发现前章承诺丢失，自动补回原句，回查前章交接并选择 LL-001。展开委托附件查看来源与指纹。
3. 点击「补上原约定」再校验。没有漏项时，程序不额外加载前章交接和经验。勾选无依据兑现后再试，流程在组包前停止。
4. 在「审读分流」由人选择问题类型，比较返回的实际输入。创作诊断由人给出，只有上一步的交接分流按检查结果自动触发。模型响应固定，无法据此推断写作效果。
5. 在「项目实测」重跑完整案例。完整回放使用固定输入与明确选用的 LL-003，和上面的现场实验分开运行。导出包含现场输入，分享前先核对。

## 实现与边界

本机版复用 [跨章合并](../SKILL/fanqie-fiction-studio/scripts/unit_continuity.py) 和 [输入组装](../SKILL/fanqie-fiction-studio/scripts/task_inputs.py)。自动选材针对本例，匹配原句，无法识别所有同义改写。检查在临时目录执行，不写入作品或长期记忆。模型调用为零。

在仓库根目录运行 `python -B -X utf8 -m unittest discover -s workbench` 验证。修改 view.html、ui.js 或样例后，运行 `python -B -X utf8 workbench/studio.py --build` 重新生成 index.html。完整复跑另见[验证记录](../docs/VERIFICATION.md)。
