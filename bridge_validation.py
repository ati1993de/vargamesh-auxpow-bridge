"""Strict VMESH v0.3.3 bridge wire validation (MIT). No RPC or wallet access."""
import hashlib
import json
import math
import re
import struct

CHAIN_ID = 22093
MAX_MONEY = 52_560_000 * 100_000_000
MAX_WEIGHT = 4_000_000
MAX_SIGOPS = 80_000
DIFF1 = 0x00000000FFFF0000000000000000000000000000000000000000000000000000
POW_LIMIT = (1 << 224) - 1
REGTEST_LIMIT = (1 << 255) - 1
MAX_PARENT_COINBASE = 32_768
MAX_PARENT_BRANCH = 32
# Count/header, <=32 KiB parent coinbase, max branch, legacy indices,
# two economic outputs up to 42-byte scripts and zero commitment.
BLOCK_RESERVE_WEIGHT = 4 * (80 + 9 + MAX_PARENT_COINBASE + 32 + 3 + 32 * MAX_PARENT_BRANCH + 4 + 1 + 4 + 80 + 512 + 36)
WITNESS_MARKER = bytes.fromhex("6a24aa21a9ed")
MERGED_MARKER = bytes.fromhex("fabe6d6d")
GENESIS = "00000000b0c55c00c13e2ee67b54fe33c327c8806f8da5050cfa47095d182d9a"

def need(ok, message):
    if not ok:
        raise RuntimeError(message)

def dsha(data):
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()

def varint(n):
    need(type(n) is int and 0 <= n < 2**64, "CompactSize range")
    if n < 253:
        return bytes([n])
    if n <= 0xffff:
        return b"\xfd" + struct.pack("<H", n)
    if n <= 0xffffffff:
        return b"\xfe" + struct.pack("<I", n)
    return b"\xff" + struct.pack("<Q", n)

def take(raw, pos, n):
    need(type(n) is int and n >= 0 and 0 <= pos <= len(raw) and pos + n <= len(raw), "truncated serialization")
    return raw[pos:pos+n], pos+n

def read_varint(raw, pos):
    x, pos = take(raw, pos, 1)
    n = x[0]
    if n < 253:
        return n, pos
    size = {253: 2, 254: 4, 255: 8}[n]
    x, pos = take(raw, pos, size)
    v = int.from_bytes(x, "little")
    need(v >= {2: 253, 4: 65536, 8: 4294967296}[size], "noncanonical CompactSize")
    return v, pos

def readvec(raw, pos):
    n, pos = read_varint(raw, pos)
    return take(raw, pos, n)

def hexbytes(value, n=None):
    need(isinstance(value, str) and len(value) % 2 == 0 and re.fullmatch(r"[a-fA-F0-9]*", value) is not None, "invalid hex")
    if n is not None:
        need(len(value) == 2*n, "hex length")
    return bytes.fromhex(value)

def target(bits):
    need(type(bits) is int and 0 < bits < 2**32, "compact target")
    e, m = bits >> 24, bits & 0x7fffff
    need(not bits & 0x800000 and m > 0 and 1 <= e <= 32, "compact target sign/range")
    v = m << (8*(e-3)) if e >= 3 else m >> (8*(3-e))
    need(0 < v < 1<<256, "compact target overflow")
    return v

def merkle(leaves):
    need(bool(leaves), "empty merkle tree")
    while len(leaves) > 1:
        if len(leaves) % 2:
            leaves = [*leaves, leaves[-1]]
        leaves = [dsha(leaves[i]+leaves[i+1]) for i in range(0,len(leaves),2)]
    return leaves[0]

def tx(raw, pos=0, coinbase=False, money_limit=MAX_MONEY):
    start = pos
    version, pos = take(raw, pos, 4)
    seg = False
    if pos+2 <= len(raw) and raw[pos] == 0:
        need(raw[pos+1] == 1, "unsupported witness flag")
        seg = True
        pos += 2
    body_start = pos
    n, pos = read_varint(raw, pos)
    need(0 < n <= (len(raw)-start)//41 and (not coinbase or n == 1), "transaction input count")
    inputs, scripts = [], []
    for _ in range(n):
        prev, pos = take(raw, pos, 36)
        script, pos = readvec(raw, pos)
        _, pos = take(raw, pos, 4)
        is_cb = prev == bytes(32)+b"\xff"*4
        need(is_cb == coinbase, "coinbase prevout mismatch")
        if coinbase:
            need(2 <= len(script) <= 100, "coinbase scriptSig length")
        inputs.append(prev)
        scripts.append(script)
    count, pos = read_varint(raw, pos)
    need(0 < count <= (len(raw)-start)//9, "transaction output count")
    outputs, total = [], 0
    for _ in range(count):
        v, pos = take(raw, pos, 8)
        value = int.from_bytes(v, "little")
        script, pos = readvec(raw, pos)
        total += value
        need(value <= money_limit and total <= money_limit, "transaction money range")
        outputs.append((value, script))
    body_end = pos
    witness = []
    if seg:
        for _ in range(n):
            items, pos = read_varint(raw, pos)
            need(items <= len(raw)-pos, "witness count")
            stack = []
            for _ in range(items):
                data, pos = readvec(raw, pos)
                stack.append(data)
            witness.append(stack)
        need(any(witness), "superfluous witness marker")
    lock, pos = take(raw, pos, 4)
    stripped = version + raw[body_start:body_end] + lock
    return dict(raw=raw[start:pos], stripped=stripped, txid=dsha(stripped), wtxid=dsha(raw[start:pos]),
                inputs=inputs, scripts=scripts, outputs=outputs, witness=witness, segwit=seg), pos

def weight(t):
    return len(t["stripped"])*3 + len(t["raw"])

def coinbase_height(script):
    need(bool(script), "empty coinbase height")
    if 81 <= script[0] <= 96:
        return script[0]-80
    n = script[0]
    need(1 <= n <= 5 and len(script) > n, "BIP34 height push")
    v = script[1:n+1]
    need(not v[-1]&128 and not (v[-1]&127 == 0 and (len(v)==1 or not v[-2]&128)), "nonminimal BIP34 height")
    return int.from_bytes(v, "little")

def witness_commitment(txs):
    return WITNESS_MARKER + dsha(merkle([bytes(32), *[t["wtxid"] for t in txs]]) + bytes(32))

def subsidy(height):
    halvings = height // 1_051_200
    return 0 if halvings >= 64 else (25*100_000_000) >> halvings

def header_target(bits, advertised, test_only=False):
    v = target(int.from_bytes(hexbytes(bits,4), "big"))
    need(int.from_bytes(hexbytes(advertised,32),"big") == v and v <= (REGTEST_LIMIT if test_only else POW_LIMIT), "nBits/target mismatch or powLimit")
    return v

def synchronized_chain(rpc, *, test_only=False):
    c = json.loads(rpc("getblockchaininfo"))
    need(type(c) is dict and c.get("chain") == ("regtest" if test_only else "main") and c.get("initialblockdownload") is False and type(c.get("blocks")) is int and c["blocks"] >= 0 and type(c.get("headers")) is int and c["headers"] == c["blocks"], "VMESH node not synchronized or wrong chain")
    hexbytes(c.get("bestblockhash"),32)
    if not test_only:
        need(rpc("getblockhash", "0") == GENESIS, "wrong VMESH mainnet genesis")
    return c

def validate_gbt(g, *, test_only=False):
    need(type(g) is dict and type(g.get("height")) is int and g["height"] > 0, "native template height")
    hexbytes(g["previousblockhash"],32)
    need(type(g.get("version")) is int and 0 <= g["version"] < 2**31 and g["version"] & 0x100, "native AuxPoW version")
    need(g.get("auxpow") is True and type(g.get("auxpow_chainid")) is int and g["auxpow_chainid"] == CHAIN_ID and type(g.get("auxpow_childnonce")) is int and g["auxpow_childnonce"] == CHAIN_ID and g.get("auxpow_submit")=="submitblock" and g.get("noncerange")=="0000564d0000564d", "native chain ID/nonce/submit method")
    header_target(g["bits"], g["target"], test_only)
    need(type(g.get("mintime")) is int and type(g.get("curtime")) is int and 0 <= g["mintime"] <= g["curtime"] < 2**32, "native template time")
    need(isinstance(g.get("rules"),list) and any(x in ("segwit","!segwit") for x in g["rules"]) and g.get("weightlimit")==MAX_WEIGHT and g.get("sigoplimit")==MAX_SIGOPS and g.get("sizelimit")==MAX_WEIGHT, "native SegWit limits")
    need(isinstance(g.get("transactions"),list) and type(g.get("coinbasevalue")) is int and 0 < g["coinbasevalue"] <= MAX_MONEY, "native reward/transaction vector")
    rows, seen = [], {}
    wt = fee = sigops = 0
    for row in g["transactions"]:
        raw = hexbytes(row["data"])
        need(0 < len(raw) <= MAX_WEIGHT, "GBT transaction size")
        t, end = tx(raw)
        tid, wid = t["txid"][::-1].hex(), t["wtxid"][::-1].hex()
        need(end==len(raw) and tid==row.get("txid") and wid==row.get("hash") and tid not in seen and type(row.get("weight")) is int and row["weight"]==weight(t), "native txid/wtxid/weight mismatch")
        need(type(row.get("fee")) is int and 0 <= row["fee"] <= MAX_MONEY and type(row.get("sigops")) is int and 0 <= row["sigops"] <= MAX_SIGOPS, "native fee/sigops")
        seen[tid] = len(rows)+1
        rows.append(t)
        wt += weight(t); fee += row["fee"]; sigops += row["sigops"]
        need(wt <= MAX_WEIGHT and fee <= MAX_MONEY and sigops <= MAX_SIGOPS, "GBT aggregate limits")
    for i, (row,t) in enumerate(zip(g["transactions"], rows),1):
        parent = [seen[p[:32][::-1].hex()] for p in t["inputs"] if p[:32][::-1].hex() in seen]
        deps = row.get("depends")
        need(isinstance(deps,list) and all(type(x) is int and 1 <= x < i for x in deps) and sorted(deps)==sorted(parent), "GBT dependency multiplicity/order")
    need(g["coinbasevalue"] == subsidy(g["height"])+fee, "VMESH subsidy/fee mismatch")
    need(hexbytes(g["default_witness_commitment"],38)==witness_commitment(rows), "witness commitment mismatch")
    return rows

def fit_gbt(g, *, test_only=False):
    # Keep only an ordered dependency-closed prefix if the native GBT did
    # not reserve enough room for the parent AuxPoW proof. Recompute fees
    # and commitment; never claim removed transactions' fees.
    rows = validate_gbt(g, test_only=test_only)
    total = fee = sigops = 0
    count = 0
    for row,t in zip(g["transactions"], rows):
        if total+weight(t)+BLOCK_RESERVE_WEIGHT > MAX_WEIGHT or sigops+row["sigops"]+12 > MAX_SIGOPS:
            break
        total += weight(t); fee += row["fee"]; sigops += row["sigops"]; count += 1
    fitted = dict(g, transactions=g["transactions"][:count], coinbasevalue=subsidy(g["height"])+fee,
                  default_witness_commitment=witness_commitment(rows[:count]).hex())
    validate_gbt(fitted, test_only=test_only)
    return fitted

def validate_child(t, *, test_only=False):
    header = hexbytes(t["child_header"],80)
    child_hash = dsha(header)[::-1].hex()
    need(t["child_hash"] == child_hash and header[4:36][::-1].hex()==t["previousblockhash"], "child hash/tip mismatch")
    version, timestamp, bits, nonce = struct.unpack("<I",header[:4])[0], *struct.unpack("<III", header[68:80])
    need(type(t["version"]) is int and version==t["version"] and version&0x100 and type(t["nonce"]) is int and nonce==t["nonce"]==CHAIN_ID and type(t["curtime"]) is int and timestamp==t["curtime"], "child header metadata")
    need(type(t["auxpow_chainid"]) is int and t["auxpow_chainid"]==CHAIN_ID and type(t["auxpow_childnonce"]) is int and t["auxpow_childnonce"]==CHAIN_ID and t["auxpow_submit"]=="submitblock", "child AuxPoW metadata")
    need(t["bits"] == f"{bits:08x}", "child nBits mismatch")
    v = header_target(t["bits"],t["target"],test_only)
    need(type(t.get("format")) is int and t["format"]==2 and t.get("version_hex")==f"{version:08x}" and type(t.get("network_diff")) in (int,float) and math.isfinite(t["network_diff"]) and t["network_diff"]==float(DIFF1/v), "child difficulty/format metadata")
    need(t["commitment_hex"] == (MERGED_MARKER+bytes.fromhex(child_hash)+struct.pack("<II",1,0)).hex(), "child commitment mismatch")
    vector = hexbytes(t["tx_vector"])
    need(0 < len(vector) <= MAX_WEIGHT, "child vector size")
    n, pos = read_varint(vector,0)
    need(type(t["tx_count"]) is int and n==t["tx_count"] and 0 < n <= len(vector)//10, "child vector count")
    cb, pos = tx(vector,pos,coinbase=True)
    need(cb["segwit"] and cb["witness"]==[[bytes(32)]] and cb["raw"].hex()==t["coinbase"] and cb["stripped"].hex()==t["coinbase_no_witness"] and cb["txid"][::-1].hex()==t["coinbase_txid"], "child coinbase/witness mismatch")
    need(type(t["height"]) is int and t["height"]>0 and coinbase_height(cb["scripts"][0])==t["height"] and cb["scripts"][0].hex()==t["coinbase_scriptSig"], "child coinbase height/script mismatch")
    txs = []
    seen = {cb["txid"]}
    for _ in range(n-1):
        q,pos = tx(vector,pos)
        need(q["txid"] not in seen, "duplicate child transaction")
        seen.add(q["txid"]);txs.append(q)
    need(pos==len(vector), "child vector trailing/short data")
    root = merkle([cb["txid"],*[q["txid"] for q in txs]])
    need(root==header[36:68] and root[::-1].hex()==t["merkle_root"], "child merkle mismatch")
    commitment = witness_commitment(txs)
    need(hexbytes(t["witness_commitment"],38)==commitment and cb["outputs"][-1]==(0,commitment), "child witness commitment mismatch")
    return dict(target=v, coinbase=cb, txs=txs, weight=4*(80+len(varint(n)))+weight(cb)+sum(weight(q) for q in txs))
