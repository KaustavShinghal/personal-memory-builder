# Optional offline enrichment

The standard builder runs locally with no paid models, API keys or provider accounts. This optional command-line tool creates and checks files for a separately approved external processing workflow. It makes no network calls, performs no upload, reads a verified release, and cannot write to its archive. External processing and retention require the owner's separate decision. A local indexing or client access decision does not grant external processing access.

## Select the external scope

Use a verified release and the matching opaque owner ID. Store all files below in a private, owner-only directory outside the repository, release, and sync roots. On Windows, check the directory's access permissions before staging. These local files are plaintext and may contain personal information. Use an exact model ID and verify the chosen provider's data handling, retention, terms, supported request format and rates independently.

Generate a catalog of candidate source IDs and local message references. The catalog contains neither conversation titles nor message text. Its external eligibility screen excludes non-owner, private, undated, inactive, credential-marked, pasted or conservatively screened sensitive messages. It does not establish that the remaining text is appropriate for an external provider.

```text
python enrichment.py catalog --release /private/release --owner example-owner --mode candidates --output /private/catalog.json
```

Use the local source reader to review the actual messages. Create a separate private JSON scope file with only the source IDs the owner expressly permits for external processing. Obtain the owner and signature from the catalog. The following values are placeholders for this step.

```json
{
  "format": "enrichment-v2",
  "owner": "example-owner",
  "signature": "<signature from this catalog>",
  "mode": "candidates",
  "source_ids": ["<one selected source ID>"],
  "provider": "<chosen provider>",
  "data_handling": "<owner's permitted retention and data-use choice>"
}
```

The tool rejects missing, duplicate, stale and withheld selections. A mode change, release change, provider change, selection change or new preview requires a new check and approval. No source IDs are automatically selected.

## Approve the exact preview

Create a fresh work directory containing the exact requests and local planning information. The preview is private. This example uses synthetic placeholder rates in one chosen currency. Replace all paths with absolute paths and all pricing and limit values with verified settings for the chosen model.

```text
python enrichment.py preview --release /private/release --owner example-owner --scope /private/scope.json --work /private/new-batch --mode candidates --model EXACT-MODEL-ID --input-rate 1 --output-rate 2 --cap 5 --reserve-tokens 100 --max-input-tokens 10000 --max-output-tokens 500 --max-chars 10000
```

Review every request in `preview.json`, verify the separate source selection and the declared data handling decision, then retain the printed preview digest if the owner approves the exact preview. The preview embeds the selected text. No upload-ready JSONL is written before this approval.

```text
python enrichment.py prepare --release /private/release --owner example-owner --scope /private/scope.json --work /private/new-batch --approval <approved-preview-digest>
```

The prepare command reopens the verified release and reconstructs the preview to check its exact content, owner, release digest, external scope and settings. It stages an OpenAI-style Batch `requests.jsonl` and a manifest in the new `staged/` subdirectory. The request IDs bind the source, run, settings and selection. Requests contain no catalog source references, conversation titles or release metadata. The preview and manifest remain private. Before any separate provider submission, verify its current request schema and data-processing settings. The tool has no live provider integration.

The estimate is a conservative planning allowance in the declared currency. It counts UTF-8 bytes of each serialized request body plus the explicit per-request reserve, then adds the maximum possible completion-token charge. It rejects the preview if any request exceeds the character or input-token allowance or if the estimate exceeds the approved cap. It never downloads a tokenizer or truncates a source to fit. Tokenization, provider accounting, additional charges and rate changes are external to the estimate. The cap is a local check that cannot enforce provider-side billing. Verify the provider's own quota and spending controls. Only one attempt belongs to a preview; any retry or changed scope requires a fresh preview and budget review. There is no mechanism that executes or tracks an external attempt.

## Check responses locally

If the owner independently obtains responses, save the original provider JSONL at `responses.jsonl` in the same work directory. It must identify each submitted custom ID once and provide `response.status_code` of 200, a distinct `response.request_id`, a `response.body.model` matching the approved exact model, and actual usage. Verify the provider receipts and provenance independently. An offline file check cannot authenticate a provider.

```text
python enrichment.py reconcile --release /private/release --owner example-owner --scope /private/scope.json --work /private/new-batch --approval <approved-preview-digest>
```

Reconciliation checks the approved preview and current release again, detects altered requests and manifest, and requires complete, unique, successful responses. It rejects repeated provider IDs, malformed or duplicate-key JSON, unknown model IDs, missing usage, inconsistent token totals, token usage above the approved allowances, and reconciled cost above the local cap at declared rates. Other charges must be checked on the provider bill. Partial output is withheld. A fresh `review/` directory contains `verified.jsonl` and a `usage.json` ledger, binding the output hash to the approval and listing token usage and cost at the declared rates.

- Candidate completions require one finished choice and exactly a `candidates` array. Every claim and its exact quote must be screened, bounded and linked to one unambiguous source occurrence. A valid quote establishes a source association. Independently review whether the associated claim accurately interprets the original conversation.
- Embedding responses require one finite nonzero vector per source with uniform dimensions. Use mode `embeddings` in all commands and set the output rate to zero. This format estimates only input charges. A vector is a locally validated numeric artifact. Its provider provenance and semantic quality require separate checks.

## Use in a fresh build

Keep the owner and signature binding with the output. Review claims against the original conversation before adoption. Use `candidate_file` with the `review/verified.jsonl` path and `reviewed_candidates` with a decision about each selected ID, such as `{"<verified candidate id>":"decision"}`. The recognized categories include `preference`, `correction`, `feedback`, `decision` and `project_status`. Inspect again, approve the new plan, and build into a new release directory. The builder verifies source quotation, archive binding, identity and screening. Stored claims remain candidates and require further review before becoming a working profile or coaching conclusion. Independently prepared local candidate files are still supported through the same source and owner review procedure.

The optional vector importer accepts a complete eligible passage set from the identical screened archive. It checks archive signature, eligible passage IDs, content-derived source IDs, unique coverage, nonzero norms and uniform dimensions. It normalizes accepted vectors for local expansion of anchored retrieval. A subset may be reconciled for review but cannot serve as a complete vector index. Keep the model identity and approved scope with the vector run. Never merge results from different models or owners.

The synthetic integration test confirms a fake candidate response reaches a fresh screened ledger after human-selection configuration. Synthetic vector files are also checked offline. This release has no live submission test, no provider billing or retention verification, and no independently established enrichment quality improvement.

## Fully local semantic search

An optional local semantic encoder requires a separately supplied, licensed and trusted BGE-small-compatible ONNX encoder and tokenizer, named `model_int8.onnx` and `tokenizer.json`. Keep both in a private model directory and set `model_dir` to that directory if supported by the builder. Install compatible dependencies into your interpreter separately after reviewing their source and licensing. The standard keyword/local archive path needs no model download.

Verification must bind a newly built index to the archive and exercise a query through the encoder. Test paraphrases and literal terms on equally screened evidence. Long excerpts may be truncated by an encoder. Consult the original text to settle wording.
