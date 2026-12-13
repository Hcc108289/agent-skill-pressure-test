#!/usr/bin/env python3
"""Start a clean local experiment for a target SKILL.md without running it."""
import argparse
import datetime as dt
from hashlib import sha256
import json
from pathlib import Path
import sys

MAX_BYTES = 1024 * 1024

def prepare(source: Path, output: Path) -> Path:
    if source.is_dir() and not source.is_symlink():
        source = source / 'SKILL.md'
    if source.is_symlink() or not source.is_file():
        raise ValueError('Target must be an existing regular Markdown file, not a symlink.')
    if source.suffix.lower() != '.md':
        raise ValueError('Select a single Markdown file (or a folder containing SKILL.md).')
    if source.stat().st_size > MAX_BYTES:
        raise ValueError('Selected Markdown exceeds the 1 MiB input limit.')
    raw = source.read_bytes()
    if len(raw) > MAX_BYTES or b'\x00' in raw:
        raise ValueError('Expected a UTF-8 Markdown file up to 1 MiB.')
    text = raw.decode('utf-8-sig')
    if not text.strip():
        raise ValueError('The target is empty.')
    if output.exists() or output.is_symlink():
        raise ValueError('Output already exists. Pick a new directory; nothing overwritten.')
    # Use an exclusive top-level creation so a simultaneous trial cannot replace it.
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    inputs = output/'baseline'
    inputs.mkdir()
    (inputs/'SKILL.md').write_bytes(raw)
    info = {
        'schema_version': 1,
        'target': 'baseline/SKILL.md',
        'sha256': sha256(raw).hexdigest(), 'bytes': len(raw),
        'created_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
        'evidence_level': 'setup_only', 'target_executed': False,
        'metadata_only': 'Only the selected Markdown was copied. Referenced assets were not read.',
        'conditions': {'model': None,'model_version':None,'budget':None,'tools':None,'host':None},
        'runs_observed': 0
    }
    (output/'experiment.json').write_text(json.dumps(info,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (output/'brief.md').write_text(
        '# 测试简报（待填，不是测试结果）\n\n'
        '本目录尚未执行任何模型或目标 Skill。基线在 baseline/SKILL.md，摘要见 experiment.json。只选择了这一份文档；需引用其他资料时先明确可读范围。\n\n'
        '## 目标义务\n用户在什么条件下要什么？哪句是原文？何时不该触发？怎样证明做到了？\n\n'
        '## 一条普通题，一条反例和一条不该触发的题\n逐项写：输入、允许工具、期待结果、外部证据、不能判定的部分。执行者只领题面，不看答案。\n\n'
        '## 保留变体\n交给未参与改写的人先定题，再冻结补丁。不要把保留题或金标放进被测对话。\n\n'
        '## 实测与候选修订\n每次填模型、条件、初始状态、完整证据、原始回复和输出，失败也留档。可写 SKILL.proposed.md，不覆盖 baseline。\n',
        encoding='utf-8')
    return output

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path,help='explicitly selected target Markdown or directory')
    p.add_argument('--out',type=Path,required=True,help='new output directory; never overwrite')
    a=p.parse_args(argv)
    try:
        dest=prepare(a.source,a.out)
    except (ValueError,OSError) as exc:
        print('Cannot prepare experiment: '+str(exc),file=sys.stderr)
        return 2
    print('Prepared '+str(dest)+'; setup only: target was not executed or modified.')
    return 0
if __name__=='__main__':
    raise SystemExit(main())
