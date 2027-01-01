#!/usr/bin/env python3

import argparse
import json
import os
import time
import tempfile
from pathlib import Path

BASE = Path("/opt/vargamesh-auxpow-bridge")

RAW = BASE / "data/vmesh/raw"
STATE = BASE / "data/vmesh/state"
LATEST = STATE / "raw-latest.json"

def get_template():
    # Raw diagnostic snapshot uses the same native identity and validation
    # as the production child builder, not a second RPC configuration.
    from vmesh_template_builder import get_gbt
    return get_gbt()


def atomic_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(obj, f, sort_keys=True, indent=2, allow_nan=False)
            f.write("\n")
            f.flush(); os.fsync(f.fileno())
        os.chmod(tmp, 0o640)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def snapshot():
    gbt = get_template()

    now = int(time.time())

    name = (
        f"{int(gbt['height'])}-"
        f"{gbt['previousblockhash']}-"
        f"{int(gbt['curtime'])}.json"
    )

    raw_path = RAW / name

    if not raw_path.exists():
        atomic_json(raw_path, gbt)

    state = {
        "format": 1,
        "service": "VargaMesh MergePool Coordinator",
        "pool_mode": "operator-configured",
        "public_host": None,

        "updated": now,

        "height": int(gbt["height"]),
        "version": int(gbt["version"]),
        "previousblockhash": gbt["previousblockhash"],
        "bits": gbt["bits"],
        "target": gbt["target"],
        "curtime": int(gbt["curtime"]),
        "coinbasevalue": int(gbt["coinbasevalue"]),
        "tx_count": len(gbt["transactions"]),

        "auxpow": True,
        "auxpow_chainid": int(gbt["auxpow_chainid"]),
        "auxpow_childnonce": int(gbt["auxpow_childnonce"]),
        "auxpow_submit": gbt["auxpow_submit"],

        "raw_template": str(raw_path),

        "status": "raw-template-ready",
        "child_template_finalized": False,
        "reason": "Diagnostic raw template; use the child builder for payout and commitment."
    }

    atomic_json(LATEST, state)

    return state


def selftest():
    gbt = get_template()

    print("VMESH AUXPOW SELFTEST PASS")
    print("height           :", gbt["height"])
    print("version          :", gbt["version"])
    print("bits             :", gbt["bits"])
    print("target           :", gbt["target"])
    print("coinbasevalue    :", gbt["coinbasevalue"])
    print("transactions     :", len(gbt["transactions"]))
    print("auxpow           :", gbt["auxpow"])
    print("auxpow_chainid   :", gbt["auxpow_chainid"])
    print("auxpow_childnonce:", gbt["auxpow_childnonce"])
    print("auxpow_submit    :", gbt["auxpow_submit"])


def main():
    ap = argparse.ArgumentParser()

    ap.add_argument(
        "--selftest",
        action="store_true"
    )

    ap.add_argument(
        "--once",
        action="store_true"
    )

    args = ap.parse_args()

    if args.selftest:
        selftest()
        return

    if args.once:
        print(
            json.dumps(
                snapshot(),
                indent=2
            )
        )
        return

    ap.error("use --selftest or --once")


if __name__ == "__main__":
    main()
