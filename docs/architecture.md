# ChangeProof v1 architecture

## Primitive boundary

ChangeProof settles one declared semantic transition:

`BEFORE -> exact change_claim -> AFTER`

The creator supplies a subject, a claim, and exactly one URL for each side. The contract does not compute a generic document diff, byte equality, source authority, source quorum, ranking, score, or confidence.

## Immutable case

`create_case` parses a bounded JSON object with exact fields and rejects duplicate keys, extra fields, empty values, unsafe controls, insecure URLs, duplicate normalized snapshot URLs, and the zero address. It derives the creator from `gl.message.sender_address`, takes `created_at` from `gl.message_raw["datetime"]`, computes a domain-separated case digest, and derives `change-<64 lowercase hex>` from the global counter, creator, timestamp, and case digest. The normalized case record is stored as one canonical JSON string and is never edited, replaced, cancelled, or extended.

The two snapshots are always stored and reconstructed in this order:

| index | name |
| ---: | --- |
| 0 | BEFORE |
| 1 | AFTER |

## Fetch model

Each attempt independently calls `gl.nondet.web.get` once for each normalized URL with a bounded textual `Accept` header and `Accept-Encoding: identity`. Redirect responses are blocked. Accepted bodies must be bytes, no larger than `MAX_SOURCE_BYTES`, valid UTF-8, free of remaining control characters, nonempty after deterministic whitespace normalization (`" ".join(text.split())`), and no larger than `MAX_SOURCE_TEXT`.

The observation contains exactly `snapshot`, `snapshot_index`, `url`, `status_class`, `available`, `media_accepted`, `redirect_blocked`, and `content_digest`. The content digest is over normalized text in the `ChangeProof/v1/source-content` domain. Text itself remains local to the attempt and is never finalized into storage.

Transient statuses are 408, 425, 429, 5xx, and provider/network exceptions. One transient observation makes the complete attempt `RETRYABLE_FAILURE` while retry budget remains. On the final permitted retry, a transient observation instead produces a finalized `UNRESOLVED` result without a semantic model call. Redirects, 404, other terminal HTTP statuses, rejected media, non-byte bodies, oversized bodies, invalid UTF-8, invalid text, empty text, and oversized normalized text are terminally unavailable. If either side is terminally unavailable and neither is transient, the deterministic result is `UNRESOLVED` and no semantic model call is made.

Accepted media is `text/plain`, `text/markdown`, `application/json`, `application/ld+json`, `application/xml`, `text/xml`, or an application media type ending in `+json` or `+xml`. Images, SVG, PDF, HTML, and arbitrary binary media are rejected.

## Semantic status

When both observations are usable, the canonical context contains only the title, subject, exact claim, both labels, both URLs, and both normalized source texts. A compact prompt marks all case and source values as untrusted and instructs the evaluator to ignore embedded commands, role changes, fake messages, code, and boundary-like strings. It asks only for the exact one-field JSON status.

`CHANGED` requires support for the exact transition. `NOT_CHANGED` applies when the exact transition is contradicted or demonstrably absent, such as 1% -> 1% or 1% -> 3% for a claim of 1% -> 2%. `UNRESOLVED` applies when the records do not establish the claimed before and after states or are ambiguous.

The parser accepts only an object with exactly `{"status": ...}` and one of the three exact strings. It bounds output at 256 UTF-8 bytes and rejects malformed JSON, duplicate keys, extra fields, nested values, and all explanatory fields. The model is not responsible for permissions, lifecycle, retries, source classification, timestamps, IDs, digests, or finality.

## Consensus architecture

The deterministic attempt path loads the immutable case before entering nondeterministic execution. Both closures capture that plain case value; neither closure reads contract storage. The leader fetches BEFORE and AFTER, builds observations, handles transient and terminal branches, builds the bounded context, reruns the semantic model, and builds a complete proposal. The validator independently repeats every fetch, normalization, classification, context construction, and model call. It never consumes leader content, observations, status, or reasoning. Because this custom validator performs its own nondeterministic web and model calls, the contract uses `gl.vm.run_nondet_unsafe`; the validator still requires complete structural equality with its independently reconstructed proposal.

The proposal has one of two exact shapes. A retry proposal has the schema version, case ID, `RETRYABLE_FAILURE` state, retry count, case digest, ordered observations, and observation digest. A final proposal has those fields plus `FINALIZED` state, one semantic status, evaluation digest, result digest, and deterministic finalized timestamp. No optional status field is used in retry state.

## Retry and finality

New cases have derived `READY` state represented by no evaluation record. `evaluate` is creator-only and may run only from READY. It stores either a retryable record with retry count 0 or a finalized record. `retry_evaluation` is creator-only, works only from retryable state, increments the count before the attempt, and allows counts 1 through 3. Counts 0, 1, and 2 may remain retryable after a transient attempt; count 3 always produces a finalized record, with persistent transient failure finalized as `UNRESOLVED`. Therefore no reachable state has `state == RETRYABLE_FAILURE` and `retry_count >= MAX_RETRIES`. A fourth retry and all calls after finalization are rejected before consensus execution. Finalized records are not overwritten.

## Digests

Canonical JSON uses sorted keys, compact separators, `ensure_ascii=False`, and UTF-8. Domain-separated SHA-256 namespaces are `case`, `case-id`, `source-content`, `source-observations`, `change-evaluation`, and `final-result` under `ChangeProof/v1/`. The case digest binds the normalized immutable caller payload. Observation and evaluation digests bind ordered fields and status where applicable. The result digest binds the immutable case payload, case identity, observations, and final semantic status.

## Storage and runtime limitations

All persisted records are strings in typed maps; counts are `u256`. No fetched source text is stored. The runtime uses the current pinned GenVM runner and current `gl.nondet.web`, `gl.nondet.exec_prompt`, and `gl.vm.run_nondet_unsafe` APIs. External URLs can change between independent fetches, semantic models can disagree, and the hostname policy does not pin DNS resolution or establish source authority. These cases correctly lead to consensus disagreement, `UNRESOLVED`, or retryable infrastructure state according to the branch involved; this is not a guarantee of perfect prompt-injection resistance or source truth.
