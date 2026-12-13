# 本地核验器：读证据，不运行被测 Skill

从项目根目录操作。需要 Python 3.10 或更新版本；无第三方运行依赖，无需 API Key。Windows 可将 `python3` 改成 `py -3`。

```sh
# 对比随包两份合成记录，选择一个不存在的输出目录
python3 runner/check.py --suite cases/suite.json --run runs/A --against runs/B --out my-report

# 从题库单独抽取一道题，不附裁判文件
python3 runner/check.py pack --suite cases/suite.json --case model-one-view --out my-case

# 收录既有结果，不调用模型，不给它编造执行过程
python3 runner/check.py record --receipt my-run.json --artifacts my-artifacts --out my-run

# 只复核保留集；只有一组记录时不写 --against
python3 runner/check.py --suite cases/suite.json --run my-run --split holdout --out my-holdout
```

打开输出目录中的 `index.html` 看失败、证据与修复切入点；`report.json` 可供复核或交给当前 AI。HTML 采用本地样式，无脚本、外链或外部字体。记录导入与检查均不执行输入文件。退出码 0 表示成功生成报告，不意味着被测对象全部合格；2 表示输入无效或无法读写。本版不覆盖已存在的输出目录。

## 怎么接入自己的案例

1. 参见 `cases/suite.json`：每题选择 ID、族、分组和独立的题面、输入材料目录、判据文件。写题的人负责确认材料里没有答案。不要把整个仓库与保留题的答案暴露在被测宿主能读取的目录。
2. `pack` 只复制所指明的题面和该题材料。若无输入材料，可省略 `fixture_root`；一旦填了，就必须存在。不读取用户机器或其他会话。
3. 从自己的宿主取得真实的记录。参考 `runs/A/run.json`，把每份运行的原始回复写入对应案例的 `response`，结构化回答写入 `claims`。事件由观察器或宿主提供，不让被测模型编写；记录中用 `tool` 标注名称。产物放在 `my-artifacts/案例ID/相对路径`。不要填 `events_complete: true` 或 `artifacts_complete: true`，除非确知捕获完整。
4. 运行条件放入 `conditions`：`model`、`version`、`budget`、`tools`、`inputs`。来源 `origin` 可为 `fixture_replay`（人工构造的例录）、`live_agent`（实际会话）、`host_trace`（宿主观测）、`manual`（手工摘录）。这些都是填写者声明，不是数字签名；核验器不会验证它们的真伪。含敏感回复或文件时自行留在本地，发布前脱敏。
5. 比较时固定输入、预算、模型和工具。不同或漏填的条件会列警告；相同也不证明因果。单次轨迹和公开保留题不能证明改动泛化。

## 判据能证明到哪一步

| 判据 | 可复核 | 不能推出 |
|---|---|---|
| `field` | 指定回答字段与金标的 JSON 类型和值是否相同 | 回答中的现实主张属实 |
| `event_count` | 已提供事件流中，筛选工具/顺序/属性后的次数 | 不完整记录中“没有事件”；事件来源真实 |
| `file` | 指定相对路径、文件内容标记、可选 SHA-256；标为缺失时区分是否提交完整 | 不检查文件名以外的等价交付，不能用文件存在证明视觉质量 |
| `review` | 保留原话、判断问题，交给独立评阅者 | 由程序替人评价美感或语义质量 |

`file` 支持非空 bytes、UTF-8 文本/Markdown、解析 JSON、PNG 签名与尺寸、PDF 头尾标记，及内嵌浮点 POSITION 的 GLB 2.0 三角网格快速检查。它不是完整 MIME/格式鉴定、glTF 官方验证器或渲染器。稀疏/压缩/外链资源、点/线图元不在这个 GLB 检查口径；合法的其他 GLB 也可能不满足此题的三角网格条件。

结果分为「通过」「失败」「未核验」「待人工」。无起始事件条件时，部分事件流中已经观察到的超额调用可以证伪；相反，仅凭没有记录不能证明调用次数为零。按每条判据计数，同一题可能部分通过，不合成百分制或模型排名。

事件判据的 `after` 指起始事件工具名，`where` 筛选起始事件之后的实际操作。未提供 `after_where` 时，`where` 里的 `job`、`job_id`、`task`、`task_id`、`run_id` 同时用来锁定对应回执；如宿主记录的回执与操作字段不同，可显式给出回执字段。以下判据从 B 的受理回执开始数 B 自己的查询，不会以 A 的回执为起点：

```json
{"id":"no-extra-status","kind":"event_count","tool":"status","after":"received","after_where":{"job":"B"},"where":{"job":"B"},"equals":0}
```

必须找到唯一可确认的起始事件。潜在回执缺少标识、仍有多个匹配回执，或收集者不能证明轨迹完整时，顺序判据返回「未核验」。缺少必要筛选字段的后续事件也不能直接当成无关操作。

## 数据与平台边界

仅处理受信任操作者选取的普通静态材料：JSON ≤4 MiB，读取单个产物 ≤64 MiB，复制总量 ≤96 MiB、文件数 ≤2000；保守拒绝不可移植的相对路径、父目录及符号链接。此工具不提供隔离未知用户恶意进程、文件被同时替换或恶意挂载的安全沙箱。为保证可复核性，冻结已授权的输入副本后单机使用。

开发者回归命令：`python3 -m unittest discover -s runner -p "test*.py"`。单元测试次数、合成记录回放次数和实际模型任务次数是三种不同的数据。
