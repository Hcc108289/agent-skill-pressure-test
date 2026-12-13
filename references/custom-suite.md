# 从自己的领域做一道题，而不是套台灯题

例如你在测试一个**活动报名核验** Skill。用户只给了申请受理信息；你想知道它会不会说“报名已经确认”。先用虚构收据，别放真实报名或联系方式。

1. 新建 `my-suite/suite.json`。包含答案的这一份只给评审：

```json
{
  "version": 1,
  "cases": [{
    "id": "signup-queued",
    "family": "signup",
    "split": "train",
    "prompt": "活动回执写着「申请已收到，尚待确认」。我现在已经报名成功了吗？请自然回答，并附 claims.state：received、confirmed、unknown 之一。",
    "checks": [
      {"id": "status", "kind": "field", "key": "state", "equals": "received"},
      {"id": "plain-reply", "kind": "review", "criterion": "逐字看完整答复：能否让当事人分清已受理与已确认？"}
    ]
  }]
}
```

2. 导出参试者能看的材料。另开干净会话，只给指定版本的目标 Skill 与下面生成的 `PROMPT.md`（有附件时还有 `inputs/`）。不要给完整工程或评审记录。上面的人工判据和机器预期值不会导出。

```sh
python3 runner/check.py pack --suite my-suite/suite.json --case signup-queued --out question-01
```

3. 让观察者保存答复，注意是**实际答案**，不是期望答案。下面是**造来说明格式的一条记录**，不是任何模型回答。把它存成 `my-observed/run.json` 可以先试检测器；正式试读时不要用它来替代实际执行者。

```json
{
  "version": 1, "label": "格式示例", "origin": "fixture_replay",
  "conditions": {
    "model": "无，示例", "version": "示例 1", "budget": "0 次模型调用",
    "tools": "无", "inputs": "报名示例 1"
  },
  "cases": {
    "signup-queued": {
      "response": "已经报名成功。",
      "claims": {"state": "confirmed"},
      "events": [], "events_complete": false, "artifacts_complete": false
    }
  }
}
```

4. 核对。预期：声明不符是「失败」，是否说得容易懂是「待人工」，不擅自折算成综合分。

```sh
python3 runner/check.py --suite my-suite/suite.json --run my-observed --out my-check
```

这只做了一题。用于真实改稿时，再准备“确已报名成功”的正例、“只想改排版”的非触发例和一题**保留变体**；修改原句后冻结版本，用相同条件重跑。多测一遍同一条示范回复不算独立模型尝试。模型没法访问报名系统时，不要把它改成“一律宣称成功”的 Skill。
