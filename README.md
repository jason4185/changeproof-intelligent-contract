# ChangeProof

_Reusable GenLayer Intelligent Contract for verifying whether a declared material semantic change occurred between bounded BEFORE and AFTER external snapshots._

## Why ChangeProof

A deterministic contract can compare exact numbers, strings, or hashes. Many important changes are semantic, however: a policy may begin requiring KYC, a protocol fee may change, a package may move from one version to another, or a governance rule may change meaningfully.

ChangeProof evaluates one precise transition between two creator-selected records. The creator states what changed, identifies the subject, and supplies one bounded BEFORE source and one bounded AFTER source. The contract answers only whether that exact declared transition is supported.

It is not a generic document-diff engine, byte-comparison utility, source quorum, source-ranking system, debate, dispute process, SLA verifier, rubric, or eligibility checker.

## How It Works

1. A caller defines a `subject` and an exact `change_claim`.
2. The caller supplies one BEFORE snapshot and one AFTER snapshot.
3. `create_case` validates and stores the normalized case immutably.
4. The creator calls `evaluate`.
5. The leader and validators independently refetch both sources and reconstruct the attempt.
6. When both records are usable, the leader and validators independently rerun the semantic evaluation.
7. Complete proposal equivalence determines whether the attempt reaches storage.
8. A finalized semantic result is immutable.

The deterministic attempt path loads the immutable case before nondeterministic execution. The nondeterministic closures capture that plain case value, so they do not read contract storage while fetching sources or evaluating semantics.

```mermaid
flowchart LR
    A[Creator defines subject and claim] --> B[Immutable case]
    B --> C[Fetch BEFORE and AFTER]
    C --> D[Independent semantic evaluation]
    D --> E{Final status}
    E --> F[CHANGED]
    E --> G[NOT_CHANGED]
    E --> H[UNRESOLVED]
```

## Case Input

`create_case` accepts one JSON string with exactly these top-level fields:

```json
{
  "schema_version": "1.0",
  "title": "React package version change",
  "subject": "React package version",
  "change_claim": "The React package version changed from 19.1.0 to 19.1.1.",
  "before": {
    "label": "React 19.1.0 package metadata",
    "source_url": "https://cdn.jsdelivr.net/npm/react@19.1.0/package.json"
  },
  "after": {
    "label": "React 19.1.1 package metadata",
    "source_url": "https://cdn.jsdelivr.net/npm/react@19.1.1/package.json"
  }
}
```

Each snapshot has exactly two fields: `label` and `source_url`. The creator is derived from `gl.message.sender_address`; creator, timestamps, expected outcomes, source weights, and snapshot IDs are not caller inputs. Snapshot identity is fixed: BEFORE is index `0` and AFTER is index `1`.

The case ID returned by `create_case` is the durable handle used by later calls. The stored title, subject, claim, labels, URLs, creator, timestamp, and case digest cannot be edited or replaced.

The JSON schemas in [`schemas/`](schemas/) describe the public input and semantic-output shapes. Runtime validation additionally enforces UTF-8 byte limits, URL normalization and security policy, duplicate-key rejection, duplicate normalized URLs, and cross-field rules.

## Results

The semantic evaluator returns exactly one of three statuses:

- `CHANGED`: the usable BEFORE and AFTER records materially support the exact stored transition about the exact stored subject.
- `NOT_CHANGED`: the exact declared transition is contradicted or demonstrably did not occur.
- `UNRESOLVED`: the usable evidence is insufficient or ambiguous regarding the declared transition.

`NOT_CHANGED` does not mean that nothing in a source changed. For example, for a claim that a fee changed from `1%` to `2%`, BEFORE `1%` and AFTER `3%` produce `NOT_CHANGED`: the exact declared transition did not occur.

Missing information is not automatically `NOT_CHANGED`. If the records do not establish the claimed before and after states, the semantic result is `UNRESOLVED`.

## Validator Consensus

ChangeProof uses `gl.vm.run_nondet_unsafe` because its custom validator independently performs nondeterministic web and model calls. The case is loaded before entering that execution boundary, and the plain immutable case is captured by both closures.

For every attempt:

- the leader independently fetches BEFORE and AFTER;
- the validator independently refetches BEFORE and AFTER;
- each side independently builds the ordered observations and classifies source state;
- if both snapshots are usable, each side independently builds the bounded semantic context and reruns the model;
- the model result is reduced to the strict semantic enum only;
- the validator rebuilds the complete expected proposal and compares it with the leader proposal.

The validator does not reuse leader-fetched content, observations, semantic status, or reasoning. Lifecycle, permissions, retry behavior, source classification, timestamps, IDs, digests, and finality remain deterministic contract rules rather than model decisions.

## Source Handling

Each case has exactly one source URL per side. URLs must use HTTPS, public ASCII hostnames, and an allowed static textual suffix: `.json`, `.jsonld`, `.xml`, `.txt`, or `.md`.

The contract rejects credentials, query strings, fragments, explicit ports, raw and encoded IP-style hosts, localhost/internal suffixes, unsafe characters, malformed percent encoding, backslashes, unsafe path traversal, and duplicate normalized BEFORE/AFTER URLs. Redirect responses are unavailable rather than followed.

Accepted media is textual: `text/plain`, `text/markdown`, JSON, JSON-LD, XML, and safe application types ending in `+json` or `+xml`. HTML, SVG, images, PDF, and arbitrary binary media are rejected.

Both sources are fetched with bounded textual `Accept` values and `Accept-Encoding: identity`. Bodies must be bytes, within the source byte bound, valid UTF-8, free of remaining control characters, nonempty after deterministic whitespace normalization, and within the normalized text bound. Normalized source content is used only during the attempt and is not stored; its digest is retained in the observations.

## Lifecycle and Permissions

Anyone may create a case. Only the derived creator may call `evaluate` or `retry_evaluation`. All views are public, and authorization is checked before consensus execution.

The lifecycle is:

```mermaid
flowchart LR
    A[READY] --> B[FINALIZED]
    A --> C[RETRYABLE_FAILURE]
    C --> D[retry_evaluation]
    D --> B
    D --> C
```

READY is represented by the absence of an evaluation record. A terminally unavailable source produces a deterministic finalized `UNRESOLVED` result without a semantic model call. A transient response or provider/network exception produces `RETRYABLE_FAILURE` and no semantic status while retry budget remains. Up to three retries are permitted. If the final permitted retry still encounters a transient failure, the case deterministically finalizes as `UNRESOLVED` with the truthful transient observations instead of remaining indefinitely retryable. There is no reachable `RETRYABLE_FAILURE` state at `retry_count` 3; a fourth retry, a second evaluation, and all calls after finalization are rejected.

## Storage and Integrity

The contract uses bounded string records and scalar typed storage:

- `case_records: TreeMap[str, str]`
- `evaluation_records: TreeMap[str, str]`
- `creator_case_count: TreeMap[str, u256]`
- `creator_case_id: TreeMap[str, str]`
- `case_count: u256`

There is no DynRay or DynArray storage. Fetched text is not persisted. Canonical, domain-separated SHA-256 digests bind the immutable case, ordered source observations, semantic evaluation, and finalized result. Finalized evaluation records cannot be overwritten.

## Public ABI

The contract has no constructor arguments and exposes exactly nine public methods.

Writes:

- `create_case(case_json: str) -> str`
- `evaluate(case_id: str) -> None`
- `retry_evaluation(case_id: str) -> None`

Views:

- `get_case(case_id: str) -> dict`
- `get_evaluation(case_id: str) -> dict`
- `get_snapshot(case_id: str, snapshot: str) -> dict`
- `is_finalized(case_id: str) -> bool`
- `get_creator_case_count(creator: str) -> int`
- `get_creator_case_id(creator: str, index: int) -> str`

Snapshot view names are uppercase `BEFORE` and `AFTER`. Creator case indexes are one-based.

## Builder Integration

A typical integration is:

1. Encode the exact JSON input using the extracted ABI.
2. Call `create_case` and retain the returned `case_id`.
3. Have the creator call `evaluate`.
4. If the evaluation is retryable, call `retry_evaluation` up to the allowed limit.
5. Read `get_evaluation` and consume the finalized `status` and `result_digest`.

Other contracts, governance tools, monitoring agents, policy systems, and compliance workflows can use the finalized status as a composable signal for the declared transition. Integrators should preserve the case ID and digest alongside whatever application action depends on the result.

## Live Example

For the package metadata sources shown above, the declared transition from React `19.1.0` to `19.1.1` is evaluated as `CHANGED` when both records establish that exact version transition.

For the same claim with BEFORE `19.1.0` and AFTER still `19.1.0`, the result is `NOT_CHANGED`. If one or both records are terminally unavailable, the deterministic result is `UNRESOLVED`. A transient source failure is retryable while retry budget remains; on the final permitted retry, it finalizes as `UNRESOLVED` instead.

## Deployment

Bradbury testnet deployment:

[View ChangeProof on GenExplorer](https://explorer-bradbury.genlayer.com/address/0xC91881506Bba06b1560381d88B827c0027303d45)

## Testing and Validation

The repository includes direct tests for creation, immutable storage, URL and media handling, fetch classification, semantic parsing, retry/finality, views, and digest binding. Consensus tests exercise independent source refetching, independent model evaluation, proposal tampering rejection, and the React version transition. Serialization tests cover VM state and validator-closure pickling; one restore-hook test is intentionally environment-dependent.

Static validation covers the pinned GenVM runner, ABI extraction, typechecking, strict schemas, Python syntax, UTF-8, whitespace, contract size, and forbidden dynamic-storage scans. The repository is designed to be tested locally without deployment or Bradbury transactions.

## Source Trust Model

The creator selects both snapshots, and validators independently refetch those exact sources. URL safety reduces unsafe fetch behavior, but it does not establish source authority, completeness, provenance quality, or truth outside the selected records.

Integrators that require approved domains, provenance rules, or resolver controls should enforce those policies before creating a case. ChangeProof does not rank sources, vote across sources, or add a source quorum.

## Limitations

- External content can change between independent executions, which can affect source observations or semantic agreement.
- The supported GenLayer interface does not provide DNS pinning for these fetches.
- Semantic ambiguity or incomplete records can produce `UNRESOLVED`.
- The contract verifies the declared transition among the creator-selected records; it does not prove that those records are authoritative or complete.

## Repository Layout

```text
contract/ChangeProof.py              Contract source
schemas/                             Strict input/output schemas
tests/direct/                        Direct VM behavior tests
tests/consensus/                     Independent consensus tests
tests/serialization/                 State and closure serialization tests
tests/deployment/                    Static and source audits
tests/unit/                          Pure-rule and proposal tests
docs/architecture.md                Technical architecture
```
