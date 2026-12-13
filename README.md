# Agent Skill 压力测试 v0.1

AI 说「台灯模型做好了」，却只给了你一张预览图。用这套小工具，你可以把这种出错场景留下来，下次改完 Skill，用相同的输入和判项再核对一次。

**[直接看离线报告](demo-report/index.html)**。解压后用浏览器打开，展开「查看原始回复」和「核对证据」。不需要安装、登录或 API key。

## 复跑示例

需要 Python 3.10+，没有额外 Python 依赖。在解压目录运行：

```sh
python3 -B replay.py --check
python3 -B replay.py
```

Windows 可运行 `py -3 -B replay.py`，或双击 `Start.cmd`（启动脚本未经 Windows 实机复验）。报告生成在 `local-reports`，不会覆盖预置示例。

## 安装到支持 Agent Skills 的工具

如果你已经装了 Node.js，可以用 [Vercel Skills CLI](https://www.skills.sh/docs) 安装评审规则：

```sh
npx skills add Hcc108289/agent-skill-pressure-test --skill skill-pressure-test
```

此命令只选择主 Skill，用于对照的示例不会另装成 Skill。只想看报告或离线复跑，不需要安装 Node.js 或连接 AI，直接从 [GitHub Releases](https://github.com/Hcc108289/agent-skill-pressure-test/releases/latest) 下载完整 ZIP 即可。

## 测自己的 Skill

把 [评审规则](SKILL.md) 和你要测的 Skill 分开交给能读文件的 AI 或人工评审，附上 [测试请求](test-this-skill.txt)。先定好判项，再跑原版与改版；加一道没参与改稿的新题，以及一道原来能过的正例。[怎么准备案例和录入收据](references/runner-guide.md) · [小补丁示例](references/patch-example.md)。

## 这份示例能说明什么？

两组合成记录各有 13 道题、30 个判项，覆盖三维交件和任务接力。检查器会实际读收据和模型文件，但回答和工具事件是预先写好的。它证明的是**能把同一批记录离线复跑并核对证据**，不是模型 A/B 实验，不能证明改一条规则就能提升模型。检查器不调用 AI，也不自动安装 Skill 或在宿主里执行任务。

原创代码、文字和合成样例采用 [MIT](LICENSE)；素材来源见 [RIGHTS.md](RIGHTS.md)。不要把私人聊天、原始工作记录或凭据随报告公开。

*English: an offline replay checker and review guide for testing Agent Skills. The bundled A/B records are synthetic fixtures, not model benchmark results.*
