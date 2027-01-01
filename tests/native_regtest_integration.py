"""Manual, explicitly isolated native AuxPoW regression. Requires a
test-only low-PoW VMESH Core v0.3.3 regtest with chainID 22093, initial
subsidy 25, halving 1,051,200, mandatory AuxPoW from height 1.
Never run against a live node. No BTC or mainnet submission."""
import argparse
import contextlib
import json
import os
import socket
import struct
import subprocess
import tempfile
import time
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from test_bridge_validation import builder, submitter, parent_candidate, v

def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1",0));return s.getsockname()[1]

def mainnet_address(script):
    # Encode the fixture wallet's v0 witness program as the bridge's
    # mainnet HRP without exposing or importing any private key.
    assert script[:2]==b"\x00\x14" and len(script)==22
    data=[0];acc=bits=0
    for b in script[2:]:
        acc=(acc<<8)|b;bits+=8
        while bits>=5:
            bits-=5;data.append((acc>>bits)&31)
    if bits:data.append((acc<<(5-bits))&31)
    hrp="vm";chk=builder.polymod([ord(c)>>5 for c in hrp]+[0]+[ord(c)&31 for c in hrp]+data+[0]*6)^1
    return hrp+"1"+"".join(builder.CHARSET[x] for x in data+[(chk>>(5*(5-i)))&31 for i in range(6)])

def run(daemon,cli):
    daemon=Path(daemon).resolve(strict=True);cli=Path(cli).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="vmesh-bridge-native-regtest-") as tmp:
        root=Path(tmp);node=root/"node";node.mkdir();rpcport,p2p=port(),port()
        assert rpcport!=p2p and rpcport not in (29667,39667)
        conf=node/"fixture.conf";conf.write_text(f"regtest=1\n[regtest]\nrpcport={rpcport}\nrpcconnect=127.0.0.1\n")
        flags=[f"-datadir={node}",f"-conf={conf}"]
        base=[str(cli),*flags]
        def rpc(m,*args,wallet=False,stdin=False):
            cmd=base+(["-rpcwallet=fixture"] if wallet else [])+(["-stdin"] if stdin else [])+[m]
            argv=[json.dumps(x,separators=(",",":")) if isinstance(x,(list,dict,bool)) else str(x) for x in args]
            r=subprocess.run(cmd+([] if stdin else argv),input=("\n".join(argv)+"\n") if stdin else None,text=True,capture_output=True,timeout=60)
            if r.returncode:raise RuntimeError(m+": "+r.stderr[-300:])
            if not r.stdout.strip():return None
            try:return json.loads(r.stdout,parse_float=Decimal)
            except ValueError:return r.stdout.strip()
        args=[str(daemon),*flags,"-server=1","-rpcbind=127.0.0.1","-rpcallowip=127.0.0.1",f"-port={p2p}","-listen=0","-connect=0","-dnsseed=0","-discover=0","-networkactive=0","-maxconnections=0","-dbcache=64","-par=1","-printtoconsole=1","-fallbackfee=0.0002"]
        with (root/"node.log").open("wb") as log:
            proc=subprocess.Popen(args,stdout=log,stderr=log,cwd=node)
            try:
                for _ in range(100):
                    try:chain=rpc("getblockchaininfo");break
                    except Exception:time.sleep(.2)
                else:raise RuntimeError("isolated native daemon not ready")
                network=rpc("getnetworkinfo")
                assert chain["chain"]=="regtest" and chain["blocks"]==0 and network["networkactive"] is False and network["connections"]==0
                first=rpc("getblocktemplate",{"rules":["segwit"]})
                assert first["height"]==1 and first["auxpow"] is True and first["auxpow_chainid"]==22093 and first["bits"]=="207fffff" and first["coinbasevalue"]==2_500_000_000, "not the required low-PoW test-only binary"
                rpc("createwallet","fixture")
                payout=rpc("getnewaddress","","bech32",wallet=True)
                rpc("generatetoaddress",101,payout)
                script=bytes.fromhex(rpc("validateaddress",payout)["scriptPubKey"])
                address=mainnet_address(script)
                assert builder.segwit_script(address)==script
                # Real large witness transaction; full block hex exceeds the
                # Linux individual argument limit, exercising native -stdin.
                u=rpc("listunspent",wallet=True)[0]
                value=int(Decimal(u["amount"])*100_000_000)
                count=2500;per=100_000;fee=100_000
                out=struct.pack("<Q",per)+v.varint(len(script))+script
                change=value-count*per-fee;assert change>0
                raw=struct.pack("<I",2)+b"\x01"+bytes.fromhex(u["txid"])[::-1]+struct.pack("<I",u["vout"])+b"\x00"+b"\xff"*4+v.varint(count+1)+out*count+struct.pack("<Q",change)+v.varint(len(script))+script+bytes(4)
                signed=rpc("signrawtransactionwithwallet",raw.hex(),wallet=True,stdin=True);assert signed["complete"]
                txid=rpc("sendrawtransaction",signed["hex"],stdin=True)
                assert txid in rpc("getrawmempool")
                cfg=root/"pool.env";cfg.write_text("VMESH_PAYOUT_ADDRESS="+address+"\n")
                # Test-only allowance is process-local mock of pure validators;
                # no runtime CLI/config switch in deployed bridge admits regtest.
                funcs={n:getattr(v,n) for n in ("synchronized_chain","validate_gbt","fit_gbt","validate_child")}
                with contextlib.ExitStack() as stack:
                    for n,f in funcs.items():
                        stack.enter_context(patch.object(v,n,lambda *a,_f=f,**kw:_f(*a,**dict(kw,test_only=True))))
                    for k,val in dict(CLI=str(cli),CONF=str(conf),DATADIR=str(node),CFG=cfg,RAW=root/"raw",STATE=root/"state",TEMPLATES=root/"templates").items():stack.enter_context(patch.object(builder,k,val))
                    for k,val in dict(CLI=str(cli),CONF=str(conf),DATADIR=str(node),TEMPLATES=root/"templates",STATE=root/"state",SUBMITTED=root/"submitted").items():stack.enter_context(patch.object(submitter,k,val))
                    state=builder.build();t=json.loads(Path(state["template"]).read_bytes())
                    assert t["height"]==102 and t["tx_count"]==2
                    cand=parent_candidate(t,witness=True,branch=[b"\x33"*32])
                    # Parent is synthetic, never submitted to Bitcoin. Find an
                    # isolated low-PoW header only; its child is real native VMESH.
                    header=bytearray.fromhex(cand["parent_header"])
                    for nonce in range(10000):
                        header[76:80]=struct.pack("<I",nonce)
                        if int.from_bytes(v.dsha(header),"little")<=int(t["target"],16):break
                    else:raise AssertionError("test-only proof not found")
                    cand["parent_header"]=header.hex();cand["parent_hash"]=v.dsha(header)[::-1].hex()
                    candidate=root/"candidate.json";candidate.write_text(json.dumps(cand))
                    info=submitter.inspect_candidate(cand);assert info["target_hit"] and len(info["full_block"].hex())>131072
                    assert submitter.process(candidate,check_only=True)==0
                    assert rpc("getblockchaininfo")["blocks"]==101
                    assert submitter.process(candidate)==0
                    h=rpc("getbestblockhash");assert h==t["child_hash"] and rpc("getblockchaininfo")["blocks"]==102
                    block=rpc("getblock",h,2);cb=block["tx"][0]
                    assert block["nonce"]==22093 and block["version"]&256 and txid in [x["txid"] for x in block["tx"]]
                    outputs=[(int(Decimal(x["value"])*100_000_000),x["scriptPubKey"]["hex"]) for x in cb["vout"]]
                    assert outputs==[(t["miner_coinbase_value"],script.hex()),(t["developer_fee_value"],submitter.VMESH_DEV_FEE_SCRIPT.hex()),(0,t["witness_commitment"])]
                    record=json.loads(next((root/"submitted").glob("*.result.json")).read_bytes())
                    assert record["accepted"] is True and record["status"]=="rpc-accepted" and record["canonical_verified"] is False
                    # A second identical stale candidate cannot launch another submit.
                    assert submitter.process(candidate)==0
                    rpc("generatetoaddress",99,payout)
                    for i,(amount,spk) in enumerate(outputs[:2]):
                        u=rpc("gettxout",cb["txid"],i,True)
                        assert u["coinbase"] is True and u["confirmations"]>=100 and int(Decimal(u["value"])*100_000_000)==amount and u["scriptPubKey"]["hex"]==spk
                    print("PASS actual test-only native VMESH: genuine >128 KiB hex block via -stdin, witness transaction, strict merkle/target, exact fixed 1% outputs, canonical 100 confirmations, stale replay skipped.")
            finally:
                if proc.poll() is None:
                    try:
                        assert rpc("getblockchaininfo")["chain"]=="regtest"
                        rpc("stop")
                    except Exception:proc.terminate()
                    try:proc.wait(timeout=20)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--daemon",required=True);p.add_argument("--cli",required=True)
    p.add_argument("--run-test-only-regtest",action="store_true",required=True)
    a=p.parse_args();run(a.daemon,a.cli)
