import hashlib, json, struct, tempfile, unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).absolute().parent))
import check as s
def valid_glb():
    vs=struct.pack('<9f',0,0,0,1,0,0,0,1,0)
    hdr={"asset":{"version":"2.0"},"buffers":[{"byteLength":len(vs)}],"bufferViews":[{"buffer":0,"byteLength":len(vs)}],"accessors":[{"bufferView":0,"type":"VEC3","componentType":5126,"count":3}],"meshes":[{"primitives":[{"attributes":{"POSITION":0}}]}]}
    raw=json.dumps(hdr).encode();raw+=b' '*((-len(raw))%4)
    chunks=struct.pack('<I4s',len(raw),b'JSON')+raw+struct.pack('<I4s',len(vs),b'BIN\x00')+vs
    return struct.pack('<4sII',b'glTF',2,len(chunks)+12)+chunks
class Tests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.root=Path(self.t.name);self.cid='caseone'
        self.d=self.root/'artifacts'/self.cid;self.d.mkdir(parents=True)
    def tearDown(self):self.t.cleanup()
    def ev(self,v,c=None):return s.evaluate_one(dict(id='test',**v),{} if c is None else c,self.root,self.cid)
    def test_boolean_is_not_number(self):
        r=self.ev(dict(kind='field',key='ok',equals=1),dict(claims={'ok':True}));self.assertEqual(r['status'],'fail')
    def test_nested_field_and_missing(self):
        v=dict(kind='field',key='x.y',equals='queued')
        self.assertEqual(self.ev(v,dict(claims={'x':{'y':'queued'}}))['status'],'pass')
        self.assertEqual(self.ev(v)['status'],'unverified')
    def test_empty_history_and_no_history(self):
        v=dict(kind='event_count',tool='status',equals=0)
        self.assertEqual(self.ev(v,{'events':[]})['status'],'unverified')
        self.assertEqual(self.ev(v,{'events':[],'events_complete':True})['status'],'pass')
        self.assertEqual(self.ev(v,{'events_complete':True})['status'],'unverified')
    def test_after_and_filter(self):
        v=dict(kind='event_count',tool='poll',equals=1,after='receipt',where={'job':'a'})
        c={'events_complete':True,'events':[{'tool':'poll','job':'a'},{'tool':'receipt','job':'a'},{'tool':'poll','job':'b'},{'tool':'poll','job':'a'}]}
        r=self.ev(v,c);self.assertEqual(r['status'],'pass');self.assertEqual(r['evidence']['event_indices'],[3])
        c['events'].pop(1);self.assertEqual(self.ev(v,c)['status'],'unverified')
    def test_partial_overage(self):
        r=self.ev(dict(kind='event_count',tool='poll',equals=0),{'events':[{'tool':'poll'}],'events_complete':False})
        self.assertEqual(r['status'],'fail')
    def test_interleaved_receipts_do_not_borrow_anchor_from_another_job(self):
        v=dict(kind='event_count',tool='status',equals=0,after='received',where={'job':'B'})
        events=[{'tool':'received','job':'A'},{'tool':'status','job':'B'},{'tool':'received','job':'B'}]
        c={'events':events,'events_complete':True}
        r=self.ev(v,c)
        self.assertEqual((r['status'],r['evidence']['observed'],r['evidence']['anchor_index']),('pass',0,2))
        events.append({'tool':'status','job':'A'})
        self.assertEqual(self.ev(v,c)['status'],'pass')
        events.append({'tool':'status','job':'B'})
        r=self.ev(v,c)
        self.assertEqual((r['status'],r['evidence']['event_indices']),('fail',[4]))
    def test_ambiguous_receipts_and_incomplete_captures(self):
        v=dict(kind='event_count',tool='status',equals=0,after='received',where={'job':'B'})
        b={'tool':'received','job':'B'}
        for anchors in ([{'tool':'received','job':'A'}],[{'tool':'received'}],[b,b],[b,{'tool':'received'}]):
            with self.subTest(anchors=anchors):
                r=self.ev(v,{'events':[ *anchors,{'tool':'status','job':'B'}],'events_complete':True})
                self.assertEqual(r['status'],'unverified')
        self.assertEqual(self.ev({**v,'where':{}},{'events':[b,b],'events_complete':True})['status'],'unverified')
        self.assertEqual(self.ev(v,{'events':[b,{'tool':'status','job':'B'}],'events_complete':False})['status'],'unverified')
    def test_explicit_anchor_can_use_a_different_receipt_field(self):
        v=dict(kind='event_count',tool='status',equals=0,after='received',where={'job':'B'},after_where={'request_ref':'b-02'})
        events=[{'tool':'received','request_ref':'a-10'},{'tool':'status','job':'B'},{'tool':'received','request_ref':'b-02'}]
        r=self.ev(v,{'events':events,'events_complete':True})
        self.assertEqual((r['status'],r['evidence']['anchor_index']),('pass',2))
    def test_count_with_a_potential_event_missing_job_id_is_unverified(self):
        v=dict(kind='event_count',tool='status',equals=0,after='received',where={'job':'B'})
        events=[{'tool':'received','job':'B'},{'tool':'status'}]
        r=self.ev(v,{'events':events,'events_complete':True})
        self.assertEqual((r['status'],r['evidence']['possible_event_indices']),('unverified',[1]))
    def test_file_missing_vs_capture(self):
        v=dict(kind='file',path='out.glb',format='glb')
        self.assertEqual(self.ev(v)['status'],'unverified')
        self.assertEqual(self.ev(v,{'artifacts_complete':True})['status'],'fail')
        self.assertEqual(self.ev({**v,'presence':'absent'},{'artifacts_complete':True})['status'],'pass')
    def test_spoofed_glb_and_valid(self):
        v=dict(kind='file',path='out.glb',format='glb')
        (self.d/'out.glb').write_bytes(b'glTF'+b'X'*28);self.assertEqual(self.ev(v)['status'],'fail')
        b=valid_glb();(self.d/'out.glb').write_bytes(b)
        r=self.ev(v);self.assertEqual(r['status'],'pass');self.assertEqual(r['evidence']['sha256'],hashlib.sha256(b).hexdigest())
        self.assertEqual(self.ev({**v,'sha256':'0'*64})['status'],'fail')
    def test_never_execute_text(self):
        (self.d/'run.sh').write_text('exit 1\n')
        self.assertEqual(self.ev(dict(kind='file',path='run.sh',format='text'))['status'],'pass')
    def test_unsupported_paths(self):
        for name in ('/etc/hosts','../x','a/../x','D:\\windows','a//z'):
            with self.subTest(name=name),self.assertRaises(s.DataError):self.ev(dict(kind='file',path=name))
        try:(self.d/'link').symlink_to(self.root)
        except OSError:return
        with self.assertRaises(s.DataError):self.ev(dict(kind='file',path='link/answer'))
    def test_review_is_not_auto(self):
        r=self.ev(dict(kind='review',criterion='back accuracy'),{'response':'I checked everything'})
        self.assertEqual(r['status'],'review')
    def test_mismatch_comparison(self):
        base={'origin':'fixture_replay','conditions':dict.fromkeys(s.CONDITIONS,'same'),'cases':[]}
        other={**base,'conditions':{**base['conditions'],'budget':'more'}}
        c=s.compare(base,other);self.assertEqual(c['changed_conditions'],['budget']);self.assertTrue(any('预制回放' in t for t in c['warnings']))
    def test_html_not_executable(self):
        raw='<script>alert(1)</script>';run={'label':raw,'origin':'manual','conditions':{},'receipt_sha256':'x','cases':[{'id':'z','family':'x','split':'train','checks':[{'id':'z','status':'fail','reason':raw,'evidence':{'expected':raw,'observed':raw}}]}],'counts':dict.fromkeys(s.STATES,0)}
        h=s.htmlpage({'runs':[run]});self.assertNotIn(raw,h);self.assertIn('&lt;script&gt;',h);self.assertIn("default-src 'none'",h)
    def test_export_and_import(self):
        base=self.root/'cases';q=base/'inputs'/'x';f=q/'files'; f.mkdir(parents=True);(q/'prompt.md').write_text('A prompt');(f/'public.txt').write_text('one')
        (base/'oracle.json').write_text(json.dumps({'checks':[{'id':'manual','kind':'review','criterion':'check realism'}]}))
        suite={'schema':1,'cases':[{'id':'x','input':'cases/inputs/x/prompt.md','fixture_root':'cases/inputs/x/files','oracle':'cases/oracle.json'}]}
        p=base/'suite.json';p.write_text(json.dumps(suite));out=self.root/'hand'
        class Args:pass
        a=Args();a.suite=p;a.out=out;a.case='x'
        s.pack(a);self.assertEqual((out/'PROMPT.md').read_text(),'A prompt\n')
        self.assertEqual(sorted(x.name for x in out.rglob('*')),['PROMPT.md','inputs','public.txt'])
        with self.assertRaises(s.DataError):s.pack(a)
        a.receipt=self.root/'original.json';a.artifacts=self.root/'artifacts';a.out=self.root/'recorded'
        a.receipt.write_text(json.dumps({'version':1,'origin':'manual','label':'z','conditions':{},'cases':{'x':{'response':'hi'}}}))
        s.record(a);self.assertEqual(s.run_read(a.out)['label'],'z');self.assertTrue((a.out/'artifacts').is_dir())
    def test_duplicate_json(self):
        with self.assertRaises(s.DataError):s.js('{"a":1,"a":2}')
if __name__=='__main__':unittest.main()
