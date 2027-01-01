import copy
import importlib.util
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from importlib.machinery import SourceFileLoader

ROOT=Path(__file__).resolve().parents[1]
def load_module(name,path):
    spec=importlib.util.spec_from_loader(name,SourceFileLoader(name,str(path)))
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module
builder=load_module("bridge_builder_tests",ROOT/"coordinator/vmesh_template_builder.py")
submitter=load_module("bridge_submitter_tests",ROOT/"submitter/vmesh-submit")
import bridge_validation as v

ADDRESS="vm1qsfsgj70pdv86nguvexzvsflmcknz4lrsj87wx9"

def fake_gbt(txs=(), height=16888):
    rows=[]
    for raw, fee, deps in txs:
        t,end=v.tx(raw);assert end==len(raw)
        rows.append(dict(data=raw.hex(),txid=t["txid"][::-1].hex(),hash=t["wtxid"][::-1].hex(),weight=v.weight(t),fee=fee,sigops=0,depends=deps))
    return dict(height=height,version=0x20000100,previousblockhash="11"*32,bits="1d00ffff",target=f"{v.target(0x1d00ffff):064x}",curtime=1730000000,mintime=1729999999,coinbasevalue=v.subsidy(height)+sum(x[1] for x in txs),transactions=rows,coinbaseaux={},rules=["csv","!segwit"],weightlimit=4_000_000,sigoplimit=80_000,sizelimit=4_000_000,auxpow=True,auxpow_chainid=22093,auxpow_childnonce=22093,auxpow_submit="submitblock",noncerange="0000564d0000564d",default_witness_commitment=v.witness_commitment([v.tx(x[0])[0] for x in txs]).hex())

def normal_tx(parents, output=b"\x51", witness=False):
    inputs=b"".join(p+struct.pack("<I",i)+b"\x00"+b"\xff"*4 for p,i in parents)
    return (struct.pack("<I",2)+(b"\x00\x01" if witness else b"")+v.varint(len(parents))+inputs+b"\x01"+struct.pack("<Q",1)+v.varint(len(output))+output+(b"\x01\x01\x51"*len(parents) if witness else b"")+bytes(4))

def parent_candidate(t, script=None, prev=None, branch=None, index=0, witness=False):
    script=b"/fixture/"+bytes.fromhex(t["commitment_hex"]) if script is None else script
    prev=bytes(32)+b"\xff"*4 if prev is None else prev
    branch=[] if branch is None else branch
    cb=(struct.pack("<I",2)+(b"\x00\x01" if witness else b"")+b"\x01"+prev+v.varint(len(script))+script+b"\xff"*4+b"\x01"+struct.pack("<Q",0)+b"\x01\x51"+(b"\x01\x20"+bytes(32) if witness else b"")+bytes(4))
    parsed=submitter.parse_tx(cb)
    root=submitter.merkle(parsed["txid_internal"],branch,index)
    h=struct.pack("<I",0x20000000)+bytes(32)+root+struct.pack("<III",t["curtime"],0x1d00ffff,0)
    return dict(child_hash=t["child_hash"],parent_hash=v.dsha(h)[::-1].hex(),parent_header=h.hex(),parent_coinbase=cb.hex(),parent_merkle_branch=[x.hex() for x in branch],parent_index=index)

class ValidatorTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        cfg=self.root/"pool.env";cfg.write_text("VMESH_PAYOUT_ADDRESS="+ADDRESS+"\n")
        self.patches=[patch.object(builder,k,val) for k,val in dict(CFG=cfg,RAW=self.root/"raw",STATE=self.root/"state",TEMPLATES=self.root/"templates",get_gbt=lambda:fake_gbt(),check_current_template=lambda g:None).items()]
        self.patches += [patch.object(submitter,k,val) for k,val in dict(TEMPLATES=self.root/"templates",STATE=self.root/"state",SUBMITTED=self.root/"submitted").items()]
        for p in self.patches:p.start()
    def tearDown(self):
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()
    def template(self):
        state=builder.build();p=Path(state["template"]);return p,json.loads(p.read_bytes())
    def test_strict_gbt(self):
        g=fake_gbt();self.assertEqual(v.validate_gbt(g),[])
        for key,value in (("target","ff"*32),("bits","1d80ffff"),("auxpow_chainid",22094),("auxpow_childnonce","22093"),("noncerange","00000000ffffffff"),("default_witness_commitment","6a24aa21a9ed"+"22"*32),("coinbasevalue",g["coinbasevalue"]+1)):
            with self.subTest(key=key),self.assertRaises(RuntimeError):v.validate_gbt(dict(g,**{key:value}))
    def test_witness_dependencies_and_fitted_fees(self):
        a=normal_tx([(b"\x11"*32,0)],witness=True);tid=v.tx(a)[0]["txid"]
        b=normal_tx([(tid,0),(tid,1)],witness=True)
        g=fake_gbt([(a,100,[]),(b,200,[1,1])]);v.validate_gbt(g)
        for key,value in (("depends",[1]),("hash","ff"*32),("weight",123)):
            bad=copy.deepcopy(g);bad["transactions"][1][key]=value
            with self.assertRaises(RuntimeError):v.validate_gbt(bad)
        large=normal_tx([(b"\x22"*32,0)],b"\x51"*970_000)
        full=fake_gbt([(large,123,[])])
        fitted=v.fit_gbt(full);self.assertEqual(fitted["transactions"],[]);self.assertEqual(fitted["coinbasevalue"],v.subsidy(full["height"]));v.validate_gbt(fitted)
    def test_parent_and_child_binding(self):
        p,t=self.template()
        good=parent_candidate(t,witness=True,branch=[b"\x77"*32])
        checked=submitter.inspect_candidate(good);self.assertEqual(checked["template"]["child_hash"],t["child_hash"])
        for bad in (parent_candidate(t,index=1,branch=[b"\x77"*32]),parent_candidate(t,prev=b"\x88"*36),dict(good,parent_merkle_branch=["11"*32]*33),parent_candidate(t,script=bytes.fromhex(t["child_hash"])+bytes.fromhex(t["commitment_hex"])),dict(good,parent_hash="ff"*32)):
            with self.assertRaises(RuntimeError):submitter.inspect_candidate(bad)
        for key,value in (("target","ff"*32),("bits","1c00ffff"),("commitment_hex","fabe6d6d"+"ff"*32+"0100000000000000"),("tx_vector",t["tx_vector"]+"00"),("merkle_root","ff"*32),("height",t["height"]+1),("miner_coinbase_value",1)):
            p.write_text(json.dumps(dict(t,**{key:value})))
            with self.subTest(key=key),self.assertRaises(RuntimeError):submitter.inspect_candidate(good)
        p.write_text(json.dumps(t));self.assertEqual(submitter.inspect_candidate(good)["target"],t["target"])
    def test_check_only_no_rpc_and_stdin_large(self):
        _,t=self.template();p=self.root/"candidate.json";p.write_text(json.dumps(parent_candidate(t)))
        with patch.object(submitter,"rpc",side_effect=AssertionError("RPC must not run")):self.assertEqual(submitter.process(p,check_only=True),0)
        data="ab"*100_000
        with patch.object(submitter.subprocess,"run") as run:
            run.return_value.returncode=0;run.return_value.stdout="";run.return_value.stderr=""
            self.assertEqual(submitter.rpc("submitblock",data),"")
            args,kw=run.call_args;self.assertIn("-stdin",args[0]);self.assertNotIn(data,args[0]);self.assertEqual(kw["input"],data+"\n")
    def test_rpc_response_records(self):
        _,t=self.template();p=self.root/"candidate.json";p.write_text(json.dumps(parent_candidate(t)))
        info=submitter.inspect_candidate(json.loads(p.read_bytes()));info["target_hit"]=True
        chain=dict(chain="main",initialblockdownload=False,headers=t["height"]-1,blocks=t["height"]-1,bestblockhash=t["previousblockhash"])
        for outcome,expected,status in (("",0,"rpc-accepted"),("bad-auxpow",2,"rpc-not-accepted"),(TimeoutError(),2,"rpc-unknown")):
            def rpc(m,*args):
                if m=="getblockchaininfo":return json.dumps(chain)
                if m=="getblockhash":return v.GENESIS
                if m=="getblocktemplate":return json.dumps(fake_gbt())
                if m=="getbestblockhash":return t["previousblockhash"]
                if m=="submitblock":
                    self.assertTrue(list(submitter.SUBMITTED.glob("*.block.hex")))
                    if isinstance(outcome,Exception):raise outcome
                    return outcome
                raise AssertionError(m)
            with patch.object(submitter,"inspect_candidate",return_value=info),patch.object(submitter,"rpc",side_effect=rpc):self.assertEqual(submitter.process(p),expected)
            record=json.loads(next(submitter.SUBMITTED.glob("*.result.json")).read_bytes());self.assertEqual(record["status"],status);self.assertEqual(record["accepted"],expected==0);self.assertFalse(record["canonical_verified"])
    def test_chain_scope_and_canonical_varints(self):
        base=dict(chain="main",initialblockdownload=False,headers=5,blocks=5,bestblockhash="11"*32)
        def rpc(m,*a):return json.dumps(base) if m=="getblockchaininfo" else v.GENESIS
        self.assertEqual(v.synchronized_chain(rpc)["blocks"],5)
        for k,value in (("chain","regtest"),("initialblockdownload",True),("headers",6),("blocks",True)):
            with self.assertRaises(RuntimeError):v.synchronized_chain(lambda m,*a:json.dumps(dict(base,**{k:value})))
        with self.assertRaises(RuntimeError):v.read_varint(b"\xfd\x01\x00",0)
        with self.assertRaises(RuntimeError):v.target(0x20800001)
if __name__=="__main__":unittest.main()
