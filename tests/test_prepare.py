import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

modspec = importlib.util.spec_from_file_location('prepare',Path(__file__).resolve().parents[1]/'tools/new_experiment.py')
prepare = importlib.util.module_from_spec(modspec); modspec.loader.exec_module(prepare)

class PrepCases(unittest.TestCase):
    def test_read_one_explicit_file(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); target=root/'source';target.mkdir()
            b=b'---\nname: dummy\n---\n'
            (target/'SKILL.md').write_bytes(b);(target/'other.md').write_text('not requested')
            prepare.prepare(target,root/'exp')
            x=json.loads((root/'exp'/'experiment.json').read_text())
            self.assertEqual(hashlib.sha256(b).hexdigest(),x['sha256'])
            self.assertFalse(x['target_executed']);self.assertEqual(x['runs_observed'],0)
            self.assertEqual((root/'exp'/'baseline'/'SKILL.md').read_bytes(),b)
            self.assertFalse((root/'exp'/'baseline'/'other.md').exists())
            self.assertEqual((target/'SKILL.md').read_bytes(),b)

    def test_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);s=base/'SKILL.md';s.write_text('a')
            prepare.prepare(s,base/'exp')
            with self.assertRaises(ValueError):prepare.prepare(s,base/'exp')

    def test_refuses_non_markdown(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);s=base/'data.txt';s.write_text('a')
            with self.assertRaises(ValueError):prepare.prepare(s,base/'exp')
            self.assertFalse((base/'exp').exists())

if __name__=='__main__':unittest.main()
