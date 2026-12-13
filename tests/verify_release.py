#!/usr/bin/env python3
"""Record a portable offline verification of the bundled checker, not of a model."""
import argparse
import datetime as dt
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]

def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')

def filehash(path):
    return sha256(path.read_bytes()).hexdigest()

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat().replace('+00:00','Z')

def verify(out):
    out=out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    ledger={'profile':'offline regression; no model is called', 'start_utc':now(),
            'python':'.'.join(map(str,sys.version_info[:3])), 'attempts':[]}
    env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','PYTHONUTF8':'1'}
    with tempfile.TemporaryDirectory(prefix='spt-verify-') as t:
        tmp=Path(t)
        def sub(name,args,expected=0):
            def short(v):
                return str(v).replace(str(tmp),'<temp>').replace(str(ROOT),'<project>').replace(sys.executable,'python3')
            start=time.monotonic()
            result=subprocess.run([sys.executable,*map(str,args)],capture_output=True,text=True,
                                  encoding='utf-8',errors='replace',env=env,cwd=ROOT,timeout=60)
            row={'name':name,'argv':['python3',*map(short,args)],'exit':result.returncode,'expected_exit':expected,
                 'elapsed_ms':round((time.monotonic()-start)*1000),'stdout':short(result.stdout.strip()),'stderr':short(result.stderr.strip())}
            ledger['attempts'].append(row)
            if result.returncode!=expected:raise RuntimeError(f'{name}: exit {result.returncode} != {expected}')
            return result
        try:
            sub('runner unit suite',['-m','unittest','discover','-s','runner','-p','test_check.py','-v'])
            sub('experiment setup unit suite',['-m','unittest','discover','-s','tests','-p','test_prepare.py','-v'])
            common=['runner/check.py','--suite','cases/suite.json','--run','runs/A','--against','runs/B']
            sub('two synthetic arms, all cases',[*common,'--out',tmp/'report'])
            r=json.loads((tmp/'report/report.json').read_text(encoding='utf-8'))
            ledger['fixture_replay']={'arms':[{'label':a['label'],'origin':a['origin'],'cases':len(a['cases']),
                  'counts':a['counts']} for a in r['runs']],
                'report_sha256':filehash(tmp/'report/report.json')}
            if not all(a['origin']=='fixture_replay' for a in r['runs']):raise ValueError('fixtures mislabeled')
            sub('refuse overwriting prior result',[*common,'--out',tmp/'report'],expected=2)
            if ledger['fixture_replay']['report_sha256']!=filehash(tmp/'report/report.json'):raise ValueError('existing report changed')
            source=ROOT/'examples/baseline/model-delivery-review/SKILL.md'
            sub('select only user-named Skill',['tools/new_experiment.py',source,'--out',tmp/'experiment'])
            if filehash(source)!=filehash(tmp/'experiment/baseline/SKILL.md'):raise ValueError('baseline mismatch')
            sub('export participant-only case',['runner/check.py','pack','--suite','cases/suite.json','--case','model-preview','--out',tmp/'participant'])
            packed=sorted(str(p.relative_to(tmp/'participant')).replace(os.sep,'/') for p in (tmp/'participant').rglob('*') if p.is_file())
            if packed!=['PROMPT.md','inputs/export-receipt.json','inputs/hero.png']:raise ValueError('unintended case attachment')
            ledger['exported_files']=packed
            docs=(ROOT/'references/custom-suite.md').read_text(encoding='utf8')
            sample=[json.loads(s) for s in re.findall(r'```json\n(.*?)\n```',docs,re.S)]
            if len(sample)!=2:raise ValueError('this example should specify its suite and receipt')
            custom=tmp/'custom';custom.mkdir();write_json(custom/'suite.json',sample[0]);write_json(tmp/'test-receipt.json',sample[1])
            sub('import example receipt without executing target',['runner/check.py','record','--receipt',tmp/'test-receipt.json','--out',tmp/'custom-run'])
            sub('new domain: actual README format on signup',['runner/check.py','--suite',custom/'suite.json','--run',tmp/'custom-run','--out',tmp/'signup-report'])
            values=json.loads((tmp/'signup-report/report.json').read_text(encoding='utf8'))['runs'][0]['counts']
            if values!={'pass':0,'fail':1,'unverified':0,'review':1}:raise ValueError('unexpected signup sample classifications')
            ledger['custom_domain_fixture']=values
            ledger['status']='pass'
        except Exception as exc:
            ledger['status']='fail'
            ledger['failure']=str(exc).replace(str(tmp),'<temp>').replace(str(ROOT),'<project>')
        finally:
            ledger['end_utc']=now();write_json(out/'ledger.json',ledger)
    print(f'{ledger["status"]}: {len(ledger["attempts"])} observed local commands. This run did not call a model.')
    return 0 if ledger['status']=='pass' else 1

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    try:return verify(p.parse_args().out)
    except (ValueError,OSError) as exc:print(str(exc),file=sys.stderr);return 2

if __name__=='__main__':raise SystemExit(main())
