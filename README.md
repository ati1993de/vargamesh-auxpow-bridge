# VargaMesh AuxPoW Bridge

**Bitcoin parent · VargaMesh (VMESH) child · SHA-256d merged mining · MIT**

Reference tooling for pool operators integrating native VMESH AuxPoW with a Bitcoin-parent pool. This is not a hosted pool, a wallet, or a standalone Stratum server.

## Compatibility

- [VargaMesh Core v0.3.3](https://github.com/ati1993de/vargamesh-core/releases/tag/v0.3.3): VMESH mainnet, required native AuxPoW from height 1, chain ID/child nonce **22093 (0x564d)**, SHA-256d parent proof, 120-second target spacing, ASERT, 25 VMESH initial subsidy, halving every 1,051,200 blocks and 100-confirmation coinbase maturity.
- Native RPCs: `getblockchaininfo`, `getblockhash`, `getblocktemplate {"rules":["segwit"]}`, and child `submitblock`. A synchronized mainnet node and the actual native GBT target are required.
- The child ID is the hash of its 80-byte header, not the Bitcoin parent hash. The parent proof must reach the VMESH target; a Bitcoin block is not required for a VMESH block.
- The companion [VargaMesh CKPool AuxPoW](https://github.com/ati1993de/vargamesh-ckpool-auxpow) supplies the parent work and candidate information. This bridge does **not** submit Bitcoin blocks.

## Fixed VMESH developer fee — 1%

Every valid child block template produced by these unmodified components pays **1.00% of the VMESH coinbase value**, rounded down to atomic units, directly to the fixed, public developer receiving address:

`vm1qsfsgj70pdv86nguvexzvsflmcknz4lrsj87wx9`

The remaining amount (99%, subject to integer rounding) goes to the operator-configured `VMESH_PAYOUT_ADDRESS`; the native SegWit witness commitment has zero value. Included transaction fees are part of the split. If transactions need to be removed to reserve room for the AuxPoW proof, their fees are removed from the advertised reward too.

The rate/address are defined in the builder and independently checked against the exact serialized child coinbase before submission. There is no runtime switch to disable or redirect this fee. A reward too small to produce a positive integer fee is refused.

**Not a consensus fee:** anyone can modify this MIT-licensed code or choose another implementation/pool. This fee is not imposed by VMESH Core on independent miners.

## Bitcoin parent fee — separate policy

The companion CKPool fork implements its own fixed **1% BTC** developer output. It applies only when Bitcoin itself accepts a parent block; this bridge's child fee applies to VMESH only. Neither implies the other chain found a block. See the [companion repository](https://github.com/ati1993de/vargamesh-ckpool-auxpow) for its exact BTC fee policy. These source-level policies are not a claim about fees on every public pool.

## Operator workflow

1. Install the complete matching repository, including `bridge_validation.py`, at `/opt/vargamesh-auxpow-bridge` on your own Linux pool host. Use Python 3.10+ and the native v0.3.3 RPC client; preserve executable scripts and MIT notices.
2. Keep the node RPC connection private; configure `/etc/vargamesh-auxpow-bridge/vmesh-cli.conf` and the private CLI data directory. Copy `examples/vmesh.env.example` to `config/pool.env` and set your own valid VMESH mainnet SegWit address.
3. Run the coordinator's raw diagnostic or the child builder once, then inspect the fee/target/commitment and immutable child template. See [integration instructions](docs/MAINNET-INTEGRATION.md).
4. Bind the exact immutable child hash to each parent job. Pass the original parent header, coinbase, Merkle branch and zero coinbase index to the submitter. See [candidate schema](docs/POOL-INTEGRATION.md).
5. Use `submitter/vmesh-submit --check-only candidate.json` for structural and target inspection without an RPC submission. Only the operator's reviewed candidate path should invoke the normal submitter.

The builder verifies native chain sync, nBits/target, transaction IDs/weight, dependency order, reward and witness data before publishing. The submitter revalidates the full child header/vector, exact fee, parent commitment, parent coinbase position and Merkle proof, and checks the current native target/tip again before submit. It uses native CLI stdin for large blocks. A transport exception is an unknown result; a native RPC acceptance is not evidence that the block remains canonical or spendable.

## Tests

```sh
python3 -m unittest discover -s tests -v
sha256sum -c SHA256SUMS
```

Unit tests cover fixed fees, txid/wtxid and dependencies, exact nBits/target, child and parent proof tampering, large-block RPC stdin, and response semantics. The optional [native test-only regtest harness](tests/native_regtest_integration.py) requires a separately built low-PoW VMESH Core fixture; see the integration instructions. It is not a stock mainnet proof or an external security audit.

## Mining without operating your own bridge

- **[MiningHashPool](https://mininghashpool.com/)** — hosted BTC, BCH and VMESH mining alternatives; see the [connection guide](https://mininghashpool.com/connect/) and [VMESH Together](https://mininghashpool.com/together/vmesh/) for current modes and terms. Mining VMESH on a native-only pool does not automatically produce a Bitcoin block.
- **[MergedSOLO](https://mergedsolo.vargamesh.com/)** — a separate Bitcoin-parent/VMESH-child merged-mining service; its live settings and fees are documented on its own website.
- **[VargaMesh](https://vargamesh.com/)** · [Explorer](https://mempool.vargamesh.com/) · [Core source](https://github.com/ati1993de/vargamesh-core)

Pool-specific fees, availability, hashrate and payouts are governed by those services, not by this reference repository. Block finds are never guaranteed.

License: [MIT](LICENSE). See [NOTICE](NOTICE).
