# VMESH mainnet AuxPoW integration

Parent chain: Bitcoin (SHA-256d). Child chain: VargaMesh Core v0.3.3 (native required AuxPoW, chain ID and child nonce 22093). This bridge is a mainnet operator component, not a pool service or a custody wallet.

## Prepare privately

1. Verify the [Core release](https://github.com/ati1993de/vargamesh-core/releases/tag/v0.3.3), the matched [CKPool parent integration](https://github.com/ati1993de/vargamesh-ckpool-auxpow) and the bridge file checksums.
2. Install the complete bridge tree including `bridge_validation.py` at `/opt/vargamesh-auxpow-bridge`. Give the dedicated coordinator and submitter only the file permissions and RPC access they require. Keep the RPC endpoint restricted and the CLI config and spool private. Never expose the node's RPC port publicly.
3. The native CLI must resolve as `vargamesh-cli`. The bridge uses `/etc/vargamesh-auxpow-bridge/vmesh-cli.conf` and `/opt/vargamesh-auxpow-bridge/run/vmesh-cli-datadir`. Configure them for your own synchronized VMESH mainnet node; do not commit credentials.
4. Copy the example to the private `config/pool.env`, set a valid mainnet `vm1...` SegWit receiving address, and use restrictive access (e.g. 0600 for the owner, or controlled read access for the dedicated operator services). No real address is supplied as a payout example.

## Build and inspect

The raw diagnostic `coordinator/vmesh_coordinator.py --selftest` queries native GBT and validates its chain, target and metadata. `--once` saves a raw template diagnostic only. It is not a live child job.

`coordinator/vmesh_template_builder.py --once` builds an immutable child template and atomically publishes the latest pointer. Run its `--selftest` and the submitter's `--selftest` to check the published serialization and a synthetic parent commitment; neither self-test mines nor submits a block. The production loop refreshes every two seconds and withdraws its latest pointer on failure or stop. Consumers must also independently enforce freshness, canonical tip, valid commitment and the exact immutable template associated with each job. Old immutable templates must not be used to advertise new jobs.

The builder checks native SegWit GBT, chain ID/nonce, target, transactions and integer subsidy plus fees. It leaves space for the complete AuxPoW proof; if necessary, it retains only a dependency-closed prefix and recomputes transaction fees and witness commitment. No removed fee is included in the coinbase.

## Candidate path

The pool embeds the exact 44-byte commitment in the Bitcoin coinbase, sends the original candidate fields (see [Pool Integration](POOL-INTEGRATION.md)), and submits a VMESH child only if its parent SHA-256d hash meets the child target. Bitcoin parent submission remains the separate parent pool's responsibility.

```sh
submitter/vmesh-submit --check-only candidate.json
# After deliberate operator review, the normal candidate path submits to VMESH:
# submitter/vmesh-submit candidate.json
```

Check-only does not contact the native node or submit a block. It reports whether the exact target is reached; exit 0 does not itself imply a hit. The normal path validates the synchronized current tip and target again, records the attempted block and writes a result. Exit 0 can also indicate a valid near-miss or stale skip; inspect the result/status. Exit 2 indicates no positive RPC acceptance (native rejection or uncertain transport). Exit 1 indicates an exception/invalid input. An RPC null/empty success is **not** a guarantee of canonical inclusion; confirm the child hash/height against native chain data and observe 100-confirmation coinbase maturity. Reorganizations can invalidate immature or confirmed observations.

## Test-only native integration

The unit suite is offline. For actual native verification, the optional harness requires a **separate test-only low-PoW build** of VMESH Core v0.3.3 with regtest chain ID 22093, subsidy 25 VMESH, 1,051,200-block halving and mandatory AuxPoW from height 1. Stock mainnet and ordinary stock regtest are not the same test profile. The harness explicitly checks the isolated regtest identity/target, uses a disposable datadir/wallet, ephemeral loopback RPC, and disabled networking. Do not supply a production data directory or use a production wallet. Run inside an isolated network namespace where available.

```sh
python3 tests/native_regtest_integration.py \
  --daemon /path/to/test-only-vargameshd \
  --cli /path/to/vargamesh-cli \
  --run-test-only-regtest
```

The test builds and submits a low-PoW child with a real large witness transaction, exercises native CLI stdin beyond the Linux per-argument limit, verifies exact 1% economic outputs, stale replay and 100 confirmations. The synthetic parent is not submitted to Bitcoin. It does not claim stock mainnet PoW, an independent security audit or production deployment verification.

## Hosted alternative

[MiningHashPool](https://mininghashpool.com/) provides separate hosted BTC/BCH/VMESH pool modes. [MergedSOLO](https://mergedsolo.vargamesh.com/) is a distinct merged-mining service. This repository's fixed source fee and public service terms must not be confused.
