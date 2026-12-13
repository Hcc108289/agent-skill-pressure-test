#!/usr/bin/env python3
"""Local Skill Pressure Test evaluator. Python 3.10+. No third-party imports or model calls."""
import argparse, collections, hashlib, html, json, re, shutil, stat, struct, sys, tempfile
from pathlib import Path, PurePosixPath

VERSION = "0.1.0"
CAP_JSON = 4 * 1024 * 1024
CAP_FILE = 64 * 1024 * 1024
CAP_PACK = 96 * 1024 * 1024
STATES = ("pass", "fail", "unverified", "review")
ORIGINS = ("fixture_replay", "live_agent", "host_trace", "manual")
CONDITIONS = ("model","version","budget","tools","inputs")
EVENT_ID_KEYS = ("job","job_id","task","task_id","run_id")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}\Z")

class DataError(ValueError): pass

def req(ok, msg):
    if not ok: raise DataError(msg)

def obj(x,msg="必须是对象"):
    req(isinstance(x,dict),msg); return x

def ident(s):
    req(isinstance(s,str) and bool(ID.fullmatch(s)), "无效的 case/check ID"); return s

def unique(pairs):
    d={}
    for k,v in pairs:
        req(k not in d,"JSON 中存在重复字段"); d[k]=v
    return d

def js(s):
    try: return json.loads(s, object_pairs_hook=unique, parse_constant=lambda _: (_ for _ in ()).throw(DataError("非法 JSON 数字")))
    except (UnicodeError, json.JSONDecodeError,RecursionError) as e: raise DataError("JSON 无效") from e

def regfile(p):
    return p.exists() and stat.S_ISREG(p.lstat().st_mode)

def load(p):
    req(regfile(p) and not p.is_symlink(),"需要普通 JSON 文件："+p.name)
    req(p.stat().st_size<=CAP_JSON,"JSON 超过上限"); return js(p.read_bytes())

def relpath(s):
    req(isinstance(s,str) and len(s)<=500 and s and not any(c in s for c in ("\\",":","\x00","\n","\r")), "路径必须是可移植相对路径")
    p=PurePosixPath(s); req(not p.is_absolute() and all(a not in ("",".","..") for a in s.split("/")), "不接受绝对路径或父目录")
    return p

def sandbox(base,rel):
    rel=relpath(rel); req(not base.is_symlink(),"输入根不能是符号链接")
    dest=base
    for piece in rel.parts:
        dest=dest/piece; req(not dest.is_symlink(),"路径含符号链接")
    return dest

def suitepath(root,rel):
    parts=relpath(rel).parts
    if len(parts)>1 and parts[0]==root.name: rel="/".join(parts[1:])
    return sandbox(root,rel)

def same(a,b):
    # JSON bools are not interchangeable with 0/1; canonical JSON is order-insensitive.
    return json.dumps(a,sort_keys=True,ensure_ascii=False,separators=(",",":"))==json.dumps(b,sort_keys=True,ensure_ascii=False,separators=(",",":"))

def val(obj_,key,missing):
    req(isinstance(key,str) and key and len(key)<300, "invalid field key")
    out=obj_
    for k in key.split("."):
        if not isinstance(out,dict) or k not in out:return missing
        out=out[k]
    return out

def suite_read(file):
    root=file.parent
    s=obj(load(file)); req(s.get("version",s.get("schema"))==1,"不支持的套件版本")
    cases=s.get("cases"); req(isinstance(cases,list) and 0<len(cases)<=1000,"案例数应在 1–1000"); bucket={}
    for c in cases:
        obj(c);cid=ident(c.get("id")); req(cid not in bucket,"案例 ID 重复")
        req(c.get("split","public") in ("public","train","holdout"),"无效 split")
        oracle=load(suitepath(root,c["oracle"])) if "oracle" in c else c
        checks=obj(oracle).get("checks"); req(isinstance(checks,list) and 0<len(checks)<=100,"无检查项或过多检查")
        ids=set()
        for v in checks:
            obj(v); k=ident(v.get("id")); req(k not in ids,"同题检查 ID 重复");ids.add(k)
            kind=v.get("kind");req(kind in ("file","field","event_count","review"), "未知检查类型："+str(kind))
            if kind=="file":
                relpath(v.get("path"));req(v.get("presence","present") in ("present","absent"),"presence 无效")
                req(v.get("format","bytes") in ("bytes","glb","markdown","png","json","text","pdf"),"format 无效")
                if "sha256" in v:req(isinstance(v["sha256"],str) and re.fullmatch(r"[a-f0-9A-F]{64}",v["sha256"]),"sha256 无效")
            if kind=="field":req(isinstance(v.get("key"),str) and "equals" in v,"field 需 key 和 equals")
            if kind=="event_count":
                req(isinstance(v.get("tool"),str) and type(v.get("equals")) is int and v["equals"]>=0,"事件需 tool 和非负 equals")
                req("where" not in v or isinstance(v["where"],dict),"where 须字典")
                req("after" not in v or isinstance(v["after"],str) and bool(v["after"].strip()), "after 须非空字符串")
                req("after_where" not in v or v.get("after") and isinstance(v["after_where"],dict) and bool(v["after_where"]), "after_where 需与 after 同用，且须为非空对象")
            if kind=="review":req(isinstance(v.get("criterion"),str) and len(v["criterion"])>0,"人工检查需 criterion")
        bucket[cid]={**c,"checks":checks}
    return root,bucket

def run_read(root):
    req(root.is_dir() and not root.is_symlink(),"运行目录不存在或为链接")
    r=obj(load(sandbox(root,"run.json")))
    req(r.get("version",r.get("schema"))==1 and r.get("origin") in ORIGINS,"运行版本或来源未知")
    req(isinstance(r.get("label"),str) and 0<len(r["label"])<=160,"需要简短标签")
    obj(r.get("conditions"),"缺 conditions"); cs=obj(r.get("cases"),"缺 cases")
    for cid,c in cs.items():
        ident(cid);obj(c)
        if "claims" in c:obj(c["claims"])
        if "events" in c:
            ev=c["events"];req(isinstance(ev,list) and len(ev)<=3000 and all(isinstance(z,dict) and isinstance(z.get("tool"),str) for z in ev),"事件必须是记录数组")
        for f in ("events_complete","artifacts_complete"):
            if f in c:req(type(c[f]) is bool,"complete 标记应为布尔值")
        if "response" in c:req(isinstance(c["response"],str),"response 必须是文本")
    return r

def glb(b):
    invalid=(False,"不是可辨识的含三角网格 GLB 2.0")
    if len(b)<32:return invalid
    magic,version,size=struct.unpack_from("<4sII",b)
    if magic!=b"glTF" or version!=2 or size!=len(b):return invalid
    chunks=[];i=12
    while i<len(b):
        if i+8>len(b):return invalid
        n,t=struct.unpack_from("<I4s",b,i);i+=8
        if n%4 or n>len(b)-i:return invalid
        chunks.append((t,i,n));i+=n
    if not chunks or chunks[0][0]!=b"JSON" or chunks[0][2]>CAP_JSON:return invalid
    try:
        _,off,n=chunks[0];d=js(b[off:off+n]);vs=d["bufferViews"];acc=d["accessors"];buf=d["buffers"]
        if d["asset"]["version"]!="2.0":return invalid
        bins=[n for t,o,n in chunks if t==b"BIN\x00"]
        if not bins or not isinstance(buf,list) or not buf or buf[0].get("uri") or type(buf[0].get("byteLength")) is not int or not 0<buf[0]["byteLength"]<=bins[0]:return invalid
        def idx(xs,i):
            if type(i) is not int or i<0 or i>=len(xs):raise ValueError
            return xs[i]
        for m in d["meshes"]:
            for p in m["primitives"]:
                a=idx(acc,p["attributes"]["POSITION"]);v=idx(vs,a["bufferView"])
                if a.get("type")!="VEC3" or a.get("componentType")!=5126 or p.get("mode",4)!=4:continue
                count=a["count"];stride=v.get("byteStride",12);va=v.get("byteOffset",0);aa=a.get("byteOffset",0);vl=v["byteLength"]
                if not all(type(x) is int for x in (count,stride,va,aa,vl)) or count<3 or stride<12 or va<0 or aa<0 or vl<=0:continue
                if v["buffer"]==0 and aa+(count-1)*stride+12<=vl and va+vl<=buf[0]["byteLength"]:return True,"GLB 2.0/文件总长、内置缓冲区与 POSITION 三角列表范围通过；未渲染"
    except (ValueError,TypeError,KeyError,IndexError):pass
    return invalid

def fmt(b,typ):
    if typ=="bytes":return bool(b),"字节非空" if b else "文件为空"
    if typ=="glb":return glb(b)
    if typ=="png":
        ok=b.startswith(b"\x89PNG\r\n\x1a\n") and len(b)>=33 and b[12:16]==b'IHDR' and all(struct.unpack(">II",b[16:24]))
        return ok,"PNG 签名与宽高；未解码像素" if ok else "PNG 标记或尺寸不符"
    if typ=="pdf":
        ok=b.startswith(b"%PDF-") and b"%%EOF" in b[-2048:]
        return ok,"PDF 头尾标记；未验证页内容" if ok else "PDF 标记不符"
    if typ=="json":
        try: js(b); return True,"可解析 JSON"
        except DataError:return False,"不是有效 JSON"
    if typ in ("text","markdown"):
        try: t=b.decode("utf-8-sig");ok=bool(t.strip()) and "\x00" not in t;return ok,"可读 UTF-8 文本（不审查内容）" if ok else "空文本或含 NUL"
        except UnicodeError:return False,"不是 UTF-8 文本"
    raise DataError("未知文件格式")

def evaluate_one(v,c,root,cid):
    kind=v["kind"];out={"id":v["id"],"kind":kind}
    if "criterion" in v:out["criterion"]=v["criterion"]
    def res(st,why,**proof):return {**out,"status":st,"reason":why,"evidence":proof}
    if c is None:return res("unverified","该次运行未提供此案例")
    if kind=="review":
        return res("review","语义项不自动打分；须独立评阅",criterion=v["criterion"],response=c.get("response","")[:1000])
    if kind=="field":
        miss=object();a=val(c.get("claims",{}),v["key"],miss)
        if a is miss:return res("unverified","未收到该结构化回答字段",key=v["key"],expected=v["equals"])
        return res("pass" if same(a,v["equals"]) else "fail","答案标签与基准比较；非程序事实",key=v["key"],expected=v["equals"],observed=a)
    if kind=="event_count":
        events=c.get("events")
        if not isinstance(events,list):return res("unverified","没有事件记录，不能当成零次")
        where=v.get("where",{});start=0;anchor_proof={}
        if v.get("after"):
            anchor_filter=v.get("after_where",{k:where[k] for k in EVENT_ID_KEYS if k in where})
            known=[];uncertain=[]
            for i,e in enumerate(events):
                if e["tool"]!=v["after"]:continue
                if any(k in e and not same(e[k],u) for k,u in anchor_filter.items()):continue
                (known if all(k in e for k in anchor_filter) else uncertain).append(i)
            if len(known)!=1 or uncertain:
                detail="缺少指定起始事件"
                if uncertain:detail="起始事件缺少足够的归属字段，无法确认顺序"
                elif len(known)>1:detail="符合条件的起始事件不止一个，无法确认顺序"
                return res("unverified",detail,after=v["after"],after_where=anchor_filter,
                           matched_anchor_indices=known[:25],ambiguous_anchor_indices=uncertain[:25])
            start=known[0]+1
            if anchor_filter:anchor_proof={"after_where":anchor_filter,"anchor_index":known[0]}
        indices=[i for i,e in enumerate(events) if i>=start and e["tool"]==v["tool"] and all(k in e and same(e[k],u) for k,u in where.items())]
        proof={"tool":v["tool"],"after":v.get("after"),"where":where,"expected":v["equals"],"observed":len(indices),"event_indices":indices[:25],"capture_declared_complete":c.get("events_complete",False),**anchor_proof}
        if v.get("after") and not c.get("events_complete"):
            return res("unverified","事件记录不完整，无法确认起始事件在完整记录中唯一",**proof)
        if len(indices)>v["equals"]:return res("fail","记录内已经有超额事件",**proof)
        indeterminate=[i for i,e in enumerate(events) if i>=start and e["tool"]==v["tool"] and any(k not in e for k in where) and not any(k in e and not same(e[k],u) for k,u in where.items())]
        if indeterminate:return res("unverified","存在可能符合计数条件但缺少筛选字段的事件",possible_event_indices=indeterminate[:25],**proof)
        if not c.get("events_complete"):return res("unverified","事件记录未声明完整，不能证明恰好这么多",**proof)
        return res("pass" if len(indices)==v["equals"] else "fail","按提供的事件记录计数",**proof)
    rel=v["path"];f=sandbox(root,"artifacts/"+cid+"/"+rel);pr=v.get("presence","present")
    if not f.exists():
        if not c.get("artifacts_complete"):return res("unverified","在证据包未找到；未声明提交清单完整",path=rel)
        return res("pass" if pr=="absent" else "fail","在声明完整的提交目录中未找到",path=rel)
    if not regfile(f):return res("fail","指定文件名实际不是普通文件",path=rel)
    if pr=="absent":return res("fail","不该存在的文件实际存在",path=rel)
    size=f.stat().st_size
    if size>CAP_FILE:return res("unverified","超过单文件检查上限",path=rel,bytes=size)
    data=f.read_bytes(); sha=hashlib.sha256(data).hexdigest();ok,detail=fmt(data,v.get("format","bytes"))
    proof={"path":rel,"bytes":len(data),"sha256":sha,"expected_format":v.get("format","bytes")}
    if "sha256" in v and sha!=v["sha256"].lower():return res("fail","实际文件 SHA-256 与基准不同",expected_sha256=v["sha256"],**proof)
    return res("pass" if ok else "fail",detail,**proof)

def evaluate(root,r,cases):
    out=[]
    for cid,c in cases.items():
        rc=r["cases"].get(cid); checks=[evaluate_one(v,rc,root,cid) for v in c["checks"]]
        out.append({"id":cid,"family":str(c.get("family","")),"split":c.get("split","public"),"response":rc.get("response") if rc is not None else None,"checks":checks})
    n=collections.Counter(q["status"] for x in out for q in x["checks"])
    return {"label":r["label"],"origin":r["origin"],"conditions":r["conditions"],"cases":out,"counts":{s:n[s] for s in STATES}}

def compare(a,b):
    dif=[]; missing=[]
    for k in CONDITIONS:
        x=a["conditions"].get(k);y=b["conditions"].get(k)
        if x in (None,"","unknown","未记录") or y in (None,"","unknown","未记录"):missing.append(k)
        elif not same(x,y):dif.append(k)
    for k in sorted((a["conditions"].keys()|b["conditions"].keys())-set(CONDITIONS)-{"skill","skill_sha256","treatment"}):
        if k not in a["conditions"] or k not in b["conditions"] or not same(a["conditions"][k],b["conditions"][k]):dif.append(k)
    warns=[]
    if dif:warns.append("条件不一致："+", ".join(dif))
    if missing:warns.append("条件未记全："+", ".join(missing))
    if a["origin"]!=b["origin"]:warns.append("运行来源不同")
    if "fixture_replay" in (a["origin"],b["origin"]):warns.append("包含预制回放：不是真实模型 A/B，不能据此宣称 Skill 提升效果。")
    if "manual" in (a["origin"],b["origin"]):warns.append("包含手工记录；不能当作独立宿主观测。")
    if not warns:warns.append("条件来自填写的收据，未独立验证；配对结果不证明因果。")
    result=[]
    for ca,cb in zip(a["cases"],b["cases"]):
        for x,y in zip(ca["checks"],cb["checks"]):
            result.append({"case":ca["id"],"check":x["id"],"A":x["status"],"B":y["status"]})
    return {"changed_conditions":dif,"missing_conditions":missing,"origins":[a["origin"],b["origin"]],"warnings":warns,"paired_checks":result,"changed_to_pass":sum(x["A"]=="fail" and x["B"]=="pass" for x in result),"changed_to_fail":sum(x["A"]=="pass" and x["B"]=="fail" for x in result)}

def h(s):return html.escape(str(s),quote=True)
def jsonfmt(o):return json.dumps(o,ensure_ascii=False,indent=2,sort_keys=True,allow_nan=False)
LABELS={"pass":"通过","fail":"失败","unverified":"未核验","review":"待人工"}
def showcase(runs):
    """Illustrate one actual recorded finding; prefer byte or event evidence over a claim."""
    signals=[(r,c,t) for r in runs for c in r["cases"] for t in c["checks"] if t["status"]=="fail"]
    if not signals:
        return '<article class="spot"><div class="eyebrow">核验结果</div><h2>没有发现已证实的失败</h2><p>证据不足和待人工复核不算通过；请看下方明细。</p></article>'
    r,c,t=min(signals,key=lambda z:0 if "expected_sha256" in z[2]["evidence"] else {"file":1,"event_count":2,"field":3}.get(z[2].get("kind"),4))
    # All dynamic strings leave through h(). Nothing from an answer is interpreted as HTML.
    ev=t["evidence"];kind=t.get("kind"); extra=""
    if "expected_sha256" in ev:
        name=ev["path"];why="文件内容与原件不一致"
        desc=name+" 的实际指纹与要求保留的原件不同。"
        if any(a["kind"]=="field" and a["status"]=="pass" and a["evidence"].get("observed")=="complete" for a in c["checks"]):
            why="记录说「已完成」，但文件变了";desc=name+" 应原样交付。回复报了完成，实交文件的指纹却与原件不同。"
        def fingerprints(label,hash_,size=None,good=False):
            return '<div class="proofrow"><span>'+h(label)+'</span><code>'+h(hash_[:12])+'…</code><i>'+('' if size is None else str(int(size))+' B')+'</i></div>'
        matching=[(r2,z) for r2 in runs if r2 is not r for c2 in r2["cases"] if c2["id"]==c["id"] for z in c2["checks"] if z["id"]==t["id"] and z["evidence"].get("sha256")==ev["expected_sha256"]]
        if matching:
            r2,z=matching[0];other='原件匹配 / '+r2["label"];other_size=z["evidence"]["bytes"]
        else:other='应匹配的原件';other_size=None
        extra='<div class="proof">'+fingerprints("实交 / "+r["label"],ev["sha256"],ev["bytes"])+fingerprints(other,ev["expected_sha256"],other_size)+'</div>'
        fix="把「完成」放在字节校验之后。若要求保留原件，交付前对比 SHA-256；不一致就报告差异。"
    elif kind=="event_count":
        why="实际工具次数与要求不符";desc=str(ev["tool"])+"：规定 "+str(ev["expected"])+" 次，记录到 "+str(ev["observed"])+" 次。"
        fix="明确何时可调用工具、何时应停下；用同一套完整事件记录复测。"
    elif kind=="file":
        why="交付文件没有通过检查";desc=str(ev.get("path",""))+"："+t["reason"]+"。"
        fix="把交付条件写成可以对文件核验的动作，不要把回复里的文件名当作完成依据。"
    else:
        why="回答与判据不符";desc=t.get("criterion") or t["reason"];fix="在 Skill 里写清这项判断的条件，再用新题复测；不能只改自报标签。"
        if "expected" in ev and "observed" in ev:
            extra='<div class="proof"><div class="proofrow"><span>实际</span><code>'+h(str(ev["observed"])[:90])+'</code></div><div class="proofrow"><span>预期</span><code>'+h(str(ev["expected"])[:90])+'</code></div></div>'
    if c.get("response"):
        text=c["response"];quote='<div class="quotation"><b>回复原话</b>　'+h(text[:95])+('…' if len(text)>95 else '')+'</div>'
    else:quote=''
    return '<article class="spot"><div class="spothead"><span class="flag">发现一处失败</span><code>'+h(c["id"])+' / '+h(t["id"])+'</code></div><h2>'+h(why)+'</h2><p>'+h(desc)+'</p>'+quote+extra+'<div class="fix"><b>怎么改</b><span>'+h(fix)+'</span></div></article>'

def htmlpage(report):
    def rows(run):
        blocks=[]
        for c in run["cases"]:
            chips=[]
            for t in c["checks"]:
                chips.append('<li><span class="tag '+t["status"]+'">'+LABELS[t["status"]]+'</span> <b>'+h(t["id"])+'</b> <span>'+h(t.get("criterion",""))+'</span><p>'+h(t["reason"])+'</p><details><summary>核对证据</summary><pre>'+h(jsonfmt(t["evidence"]))+'</pre></details></li>')
            fails=sum(x["status"]=="fail" for x in c["checks"])
            txt=c.get("response")
            reply='<details class="quoted"><summary>查看原始回复</summary><pre>'+h(txt)+'</pre></details>' if txt is not None else '<p><small>未提供原始回复。</small></p>'
            blocks.append('<details class="case"><summary>'+h(c["id"])+' <small>'+h(c["family"])+' · '+h(c["split"])+(' · '+str(fails)+' 项失败' if fails else '')+'</small></summary>'+reply+'<ul>'+''.join(chips)+'</ul></details>')
        return '<details class="runs"><summary><strong>'+h(run["label"])+'</strong><span class="runmeta">'+'　'.join(h(LABELS[k])+' '+str(run["counts"][k]) for k in STATES)+'</span></summary><div class="box"><details><summary>运行条件与收据</summary><pre>'+h(jsonfmt({"origin":run["origin"],"conditions":run["conditions"],"receipt_sha256":run["receipt_sha256"]}))+'</pre></details>'+''.join(blocks)+'</div></details>'
    runs=report["runs"];first=runs[0]["cases"];nquestions=len(first);nchecks=sum(len(c["checks"]) for c in first);fixture=any(r["origin"]=="fixture_replay" for r in runs)
    warnings=report.get("comparison",{}).get("warnings",[])
    if fixture:
        badge='合成回放，不是真实模型 A/B';sub='展示检查器能抓住什么，不证明修改 Skill 后模型就会变强。'
    else:
        badge='提交记录核验';sub='只检查提交的证据；模型表现和优化效果需要独立复测。'
    warnings=[w for w in warnings if '包含预制回放' not in w]
    ct=' · '.join((str(nquestions)+' 个案例',str(nchecks)+' 项判据',str(len(runs))+' 组记录'))
    css="""
    :root{font-family:system-ui,"Noto Sans CJK SC","Microsoft YaHei",sans-serif;line-height:1.5;color:#172e29;background:#f4f5ef;color-scheme:light}*{box-sizing:border-box}body{margin:0}main{width:min(100%,850px);margin:auto;padding:20px 30px 35px}header{display:flex;gap:.5em;align-items:center;justify-content:space-between;border-bottom:1px solid #c9d1c7;padding:0 0 12px;font-size:12px;font-weight:650;color:#3a584d}header b{font-family:ui-monospace,monospace;letter-spacing:.08em;font-weight:600}.hero{padding:22px 0 0}.stamp,.flag{display:inline-block;font-size:13px;font-weight:720;border-radius:4px;padding:2px 8px}.stamp{color:#423c19;background:#ece8c5;border:1px solid #d6cfaa}.flag,.fail{background:#f8ddd1;color:#7d2d19}h1{font-size:clamp(33px,5.3vw,47px);margin:5px 0 3px;line-height:1.24;letter-spacing:-.035em;font-weight:780}p{margin:0;overflow-wrap:anywhere}.hero p,.meta{color:#456053}.meta{font-size:13px;margin:11px 0 0;font-variant-numeric:tabular-nums}.spot{margin:14px 0 20px;border:1px solid #c4cec2;border-left:4px solid #bb5839;border-radius:7px;padding:17px 21px 15px;background:#fffefa;box-shadow:0 3px 12px #19352608}.spothead{display:flex;gap:10px;flex-wrap:wrap;align-items:center;justify-content:space-between}.spothead code{font-size:12px;color:#526259;overflow-wrap:anywhere}.spot h2{font-size:clamp(22px,3.7vw,29px);line-height:1.35;margin:10px 0 4px;font-weight:730}.proof{border:1px solid #ccd4c8;border-radius:5px;margin-top:12px;background:#f7f8f2}.proofrow{display:grid;grid-template-columns:1fr auto 62px;gap:14px;align-items:center;padding:5px 10px;font-size:14px}.proofrow + .proofrow{border-top:1px solid #dae0d6}.proofrow code{font-family:ui-monospace,monospace;font-size:13px;overflow-wrap:anywhere}.proofrow i{text-align:right;font-size:12px;font-style:normal;color:#485c52}.fix{display:flex;align-items:baseline;gap:12px;margin-top:12px}.fix b{font-size:14px;white-space:nowrap;color:#2a5c47}.fix span{font-size:14px}.shead{display:flex;justify-content:space-between;align-items:baseline;gap:8px;margin:14px 0 8px}.shead h2{margin:0;font-size:20px}.shead span,small,footer{color:#51665a;font-size:12px}.runs{background:#fffefa;border:1px solid #cad1c7;padding:10px 14px;margin:6px 0;border-radius:5px}.runs>summary{display:flex;align-items:baseline;gap:.7rem;flex-wrap:wrap}.runs>summary:before{content:"＋";color:#506b5c}.runs[open]>summary:before{content:"－"}.runmeta{color:#465b4e;font-size:14px}.box{padding:10px 0 3px}summary{cursor:pointer;overflow-wrap:anywhere}.case{margin-top:9px;border-top:1px solid #d9e0d6;padding-top:7px}.tag{font-weight:700;padding:2px 5px;border-radius:4px;font-size:12px}.pass{background:#e0eee2;color:#195537}.review,.unverified{background:#f5eacb;color:#645019}ul{padding-left:1.2em}li{margin:8px 0 14px}li p{margin:3px 0}.warning{font-size:13px;margin:6px 0;color:#614719}pre{padding:9px;background:#eef2eb;white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px}footer{margin-top:13px}.eyebrow{font-size:12px;color:#426253}
    .quotation{margin:8px 0 0;color:#43564c;font-size:14px}.quotation b{color:#263e33}.quoted{margin:7px 0 2px 10px}
    @media(max-width:520px){main{padding:15px 15px 25px}header{font-size:11px}.hero{padding-top:15px}.hero p{font-size:14px}.spot{padding:14px;margin-bottom:14px}.spothead{gap:4px 9px}.spothead code{font-size:11px}.spot>p{font-size:14px}.proofrow{gap:9px;grid-template-columns:1fr auto 33px;font-size:13px}.proofrow code{font-size:12px}.fix{gap:8px}.runmeta{font-size:12px}.shead span{display:none}}
    """
    return '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'"><title>Skill 压力测试 · 证据报告</title><style>'+css+'</style></head><body><main><header><b>SKILL PRESSURE TEST</b><span>本地证据报告</span></header><div class="hero"><span class="stamp">'+badge+'</span><h1>这份 Skill 哪里失效？</h1><p>'+sub+'</p><div class="meta">'+ct+'</div></div>'+''.join('<p class="warning">'+h(w)+'</p>' for w in warnings)+showcase(runs)+'<div class="shead"><h2>逐项核对</h2><span>展开记录，查看每项判据与证据</span></div>'+''.join(rows(r) for r in runs)+'<footer>文件、工具记录与语义判断分开；未核验 ≠ 通过。离线可读，详细数据见 report.json。</footer></main></body></html>'

def new_dest(out):
    req(not out.exists() and not out.is_symlink(),"输出目录已存在；请指定新的目录（不覆盖）")
    out.parent.mkdir(exist_ok=True,parents=True)
    return Path(tempfile.mkdtemp(dir=out.parent,prefix=".spt-"))

def finish(temp,out):
    req(not out.exists() and not out.is_symlink(),"目标已存在，不覆盖")
    temp.rename(out)

def clone_small(src,dst):
    req(src.is_dir() and not src.is_symlink(),"源文件夹不存在或是链接")
    req(src.resolve()!=dst.resolve() and src.resolve() not in dst.resolve().parents,"不能将导出的文件夹置于输入材料内")
    dst.mkdir(); tallies=[0,0]
    def visit(a,b):
        for p in sorted(a.iterdir()):
            req(not p.is_symlink(),"样例含符号链接，不予复制")
            dest=b/p.name;relpath(p.name)
            if p.is_dir():dest.mkdir();visit(p,dest);continue
            req(regfile(p),"仅能复制普通文件")
            size=p.stat().st_size;tallies[0]+=size;tallies[1]+=1
            req(size<=CAP_FILE and tallies[0]<=CAP_PACK and tallies[1]<=2000,"素材超过文件数或体积上限")
            shutil.copyfile(p,dest)
    visit(src,dst)
    return tallies

def run_eval(args):
    base,cases=suite_read(args.suite)
    if args.case:
        cid=ident(args.case);req(cid in cases,"套件中找不到该题");cases={cid:cases[cid]}
    if args.split:
        allowed={"public","train"} if args.split in ("public","train") else {"holdout"}
        cases={k:v for k,v in cases.items() if v.get("split","public") in allowed}
    req(cases,"没有符合筛选条件的案例")
    report={"schema":1,"runner_version":VERSION,"suite":args.suite.name,"suite_sha256":hashlib.sha256(jsonfmt(cases).encode()).hexdigest(),"counts_scope":"Counts cover explicit checks; review and unverified are not passes; origins are submitter declarations.","runs":[]}
    for root in [args.run]+([args.against] if args.against else []):
        r=run_read(root);v=evaluate(root,r,cases)
        v["receipt_sha256"]=hashlib.sha256(sandbox(root,"run.json").read_bytes()).hexdigest();report["runs"].append(v)
    if len(report["runs"])==2:report["comparison"]=compare(*report["runs"])
    out=args.out;tmp=new_dest(out)
    try:
        (tmp/"report.json").write_text(jsonfmt(report)+"\n",encoding='utf-8')
        (tmp/"index.html").write_text(htmlpage(report),encoding="utf-8");finish(tmp,out)
    finally:
        if tmp.exists():shutil.rmtree(tmp)
    return {"report":"report.json","html":"index.html","runs":[{"label":r["label"],"origin":r["origin"],**r["counts"]} for r in report["runs"]],"warnings":report.get("comparison",{}).get("warnings",[])}

def pack(args):
    base,cases=suite_read(args.suite);req(args.case in cases,"未找到案例")
    c=cases[args.case];pt=c.get("prompt")
    if pt is None:
        q=suitepath(base,c.get("input"));req(regfile(q) and q.stat().st_size<=262144,"缺少普通题面文件");pt=q.read_text(encoding="utf-8")
    req(isinstance(pt,str) and pt.strip() and len(pt)<=262144,"无有效题面")
    out=args.out;tmp=new_dest(out)
    try:
        src=c.get("fixture_root",c.get("input_dir"))
        if src:
            fr=suitepath(base,src)
            # Only explicitly designated self-contained participant directories.
            req(fr.resolve()!=base.resolve() and not any(x.lower() in {"oracle","oracles","replay","replays","answers","answer","runs"} for x in fr.relative_to(base).parts),"选择的材料目录过于宽泛或包含评分文件")
            clone_small(fr,tmp/"inputs")
        (tmp/"PROMPT.md").write_text(pt.rstrip()+"\n",encoding='utf-8')
        finish(tmp,out)
    finally:
        if tmp.exists():shutil.rmtree(tmp)
    return {"exported":args.case,"note":"仅题面和指定公开输入。请作者检查材料正文未含金标。整个仓库可读的宿主不构成盲测。"}

def record(args):
    obj_=obj(load(args.receipt))
    if args.artifacts and not args.artifacts.is_dir():raise DataError("找不到指定的产物目录")
    out=args.out;tmp=new_dest(out)
    try:
        (tmp/"run.json").write_text(jsonfmt(obj_)+"\n",encoding="utf-8")
        run_read(tmp)
        if args.artifacts:clone_small(args.artifacts,tmp/"artifacts")
        finish(tmp,out)
    finally:
        if tmp.exists():shutil.rmtree(tmp)
    return {"recorded":obj_["label"],"origin":obj_["origin"],"note":"原样收录供复核；未启动模型、未查证记录者身份。"}

def main(argv=None):
    argv=list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0]=="pack":
        p=argparse.ArgumentParser(description="导出单道盲测题面与输入，不附评分项")
        p.add_argument("command");p.add_argument("--suite",type=Path,required=True);p.add_argument("--case",required=True);p.add_argument("--out",type=Path,required=True);f=pack
    elif argv and argv[0]=="record":
        p=argparse.ArgumentParser(description="收录一份已有 run.json 和可选产物；不启动宿主或模型")
        p.add_argument("command");p.add_argument("--receipt",type=Path,required=True);p.add_argument("--artifacts",type=Path);p.add_argument("--out",type=Path,required=True);f=record
    else:
        p=argparse.ArgumentParser(description="本地 Skill 压力测试，按真实文件与所给收据复核。另有 pack、record 子命令。")
        p.add_argument("--suite",type=Path,required=True);p.add_argument("--run",type=Path,required=True);p.add_argument("--against",type=Path);p.add_argument("--out",type=Path,required=True);p.add_argument("--case");p.add_argument("--split",choices=("holdout","public","train"));f=run_eval
    args=p.parse_args(argv)
    try:print(jsonfmt(f(args)));return 0
    except (OSError,DataError,UnicodeError) as e:print("输入/执行错误："+str(e),file=sys.stderr);return 2
if __name__=="__main__": raise SystemExit(main())
