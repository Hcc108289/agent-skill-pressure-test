# 本地验证入口

Python 3.10+，标准库。进入此目录的上一级（项目根），再运行：

```
python3 runner/check.py --suite cases/suite.json --run runs/A --against runs/B --out my-report
```

打开生成的 `my-report/index.html`（如该目录已存在请换名）。Windows 如没有 `python3` 命令，改为 `py -3`。这个命令读取**人为构造的两组记录**，不联网、不调用模型、不自动生成一份“更强”的 Skill。

测试自己的 Skill：
1. 在获授权的目录运行 `python3 tools/new_experiment.py /path/to/SKILL.md --out my-experiment`。这只复制指定的 Markdown、记录指纹并给出填写模板，不执行目标程序或复制同目录里的私有数据。
2. 当前 AI 读模板，按实际 Skill 写出不依赖词频的义务、题面及判据。先冻结原版和案例；需要其他引用材料时由操作者明确选取。放入本地 runner 的数据格式参照随包 manifest、runs 及其说明。
3. 将纯题面交给新的对话或有模型的宿主。可用 `python3 runner/check.py pack --suite cases/suite.json --case CASE_ID --out fresh-case` 从现有题库抽题；如果题面已经公开，不承诺秘密。无授权工具或模型时停止在静态评审，不用假响应填记录。
4. 由观察器或操作者收集两组回复、完整性信息和授权产物，独立复核；再用同一判据评分。提出候选补丁后另开保留题复测，不改原记录。

## 收录自己的真实记录

`runner/check.py record --receipt receipt.json --artifacts collected-files --out my-observed` 只把观察者给定的 JSON 和附件存到未存在的目录中；不会验证“观察者是谁”，也不会启动另一个聊天。若无可收集的产物就省略 `--artifacts`，并把该题的 `artifacts_complete` 留为 `false`。提供产物时，`collected-files/<case-id>/` 下是该题的产物。之后用 `--run my-observed` 核对；比较两个版本时再加 `--against other-observed`。结构化 `claims` 需要与真实回复核对，有歧义留待人工。各类收据的可复制 JSON 格式见[最小的自定义题](custom-suite.md)。

按题过滤：`--case model-preview`；按分组过滤：`--split train` 或 `--split holdout`。过滤不是数据保密：不要把评分文件或改稿过程放进执行者的对话。如果同一个人打开过留出的金标，就换新题。

维护者可用 `python3 tests/verify_release.py --out my-release-check` 做一次纯离线的回归。它运行本项目代码，但不运行被测 Skill 的文档指令，也不会调用模型。每次换新目录，原始标准输出/退出码写入 `ledger.json`。
