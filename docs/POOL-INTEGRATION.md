# Pool integration requirements

A compatible Bitcoin-parent pool must preserve the **exact immutable VMESH child template** used for each parent job. The bridge supports a single auxiliary-chain leaf: VMESH only, tree size 1, tree nonce 0, chain index 0. VMESH requires chain ID and child nonce 22093. The parent header itself is normal Bitcoin SHA-256d work, and its hash is not the child block ID.

The candidate JSON fields are:

| Field | Encoding / meaning |
|---|---|
| `child_hash` | 64 hex characters, displayed big-endian VMESH child header hash |
| `parent_header` | 160 hex characters, exact serialized 80-byte Bitcoin parent header |
| `parent_coinbase` | Full serialized parent coinbase transaction (legacy or witness), hex |
| `parent_merkle_branch` | Ordered array of 32-byte hashes in **internal serialized byte order**, hex; zero to 32 entries |
| `parent_index` | JSON integer 0 only, the coinbase is transaction zero |
| `parent_hash` | Optional displayed big-endian SHA-256d hash of the parent header; if given, exact match required |

Use the builder's exact `commitment_hex`. It is 44 bytes: `fabe6d6d` + displayed child hash + little-endian tree size 1 + little-endian nonce 0. Embed it exactly once in the parent coinbase scriptSig; do not reverse it again. The native Core requires the root's first occurrence immediately after the marker. The parent coinbase must actually be coinbase, and its stripped txid plus merkle branch must match the parent header root.

The submitter verifies full child transaction vector, txid Merkle root, witness commitment, BIP34 height, native header nBits and exact economics. It accepts a parent coinbase up to 32 KiB and branch up to 32 hashes, with a conservative full-block weight bound. If a candidate does not reach the child target, it is not submitted; a Bitcoin parent block is not required for VMESH child acceptance. Native VMESH RPC remains the final consensus authority.

Keep candidate files and immutable templates private, integrity-protected and bounded, and do not accept arbitrary public file paths. Prevent unbounded spool growth using your own retention policy after verifying settled/canonical records. Do not delete the exact child template while a parent job can still reference it.

The child pays the fixed source-level developer fee and the explicitly configured VMESH destination only. It does not bind arbitrary BTC usernames to a VMESH wallet. If per-miner VMESH payout attribution or pooled distribution is needed, implement and validate it separately; do not claim this bridge already provides it.

[MiningHashPool](https://mininghashpool.com/) is a separate hosted mining alternative; see [VMESH Together](https://mininghashpool.com/together/vmesh/) and the service's current terms.
