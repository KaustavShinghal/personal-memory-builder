# How the system fits together

One verified local snapshot belongs to one owner. Each new owner starts with an empty installation and separate storage. The selected source archive supplies the evidence. Retrieval, optional models and human-reviewed interpretations all depend on that evidence.

```text
Authorized exports ──► readers ──► private inventory ──► owner screening
                                                            │
                                              normalized active text
                                                            │
                       ┌────────────────────────────────────┴──────────┐
                       ▼                                               ▼
              SQLite, FTS5, ledger                          review queue and leads
              conversation and node IDs                    owner review of exceptions
              optional vector indexes                      versioned interpretations
                       └─────────────────┬─────────────────────────────┘
                                         ▼
                              new release + checksums
                                         │
                     verification ───────┼────── restore rehearsal
                                         ▼
                        read-only MCP, one owner per process
                                         │
                          receiving AI checks originals,
                       dates, conditions and missing outcomes
```

## Implementation map

| Responsibility | Entry points | What another installation supplies |
|---|---|---|
| Local operations | `builder.py`, `intake.py`, `adapters.py` | Approved absolute paths, source formats, owner ID, speaker decisions |
| Guided installation | `guided.py`, `connections.py` | Private terminal review, approved snapshot scope and selected local client |
| Evidence store | `assemble.py`, `engine/memory.py` | Active branches, hashes and masked text. Each passage points to one source span |
| Retrieval | `engine/task_context.py`, `engine/memory_review.py`, `engine/memory_inspection.py` | Questions, project labels, optional local model assets and optional provider vectors |
| Timeline | `engine/project_history.py`, `engine/evidence_links.py` | Scoped provisional user statements and nearby candidate relationships |
| Learning and advice | `review_queue.py`, `profile_build.py`, `engine/*_index.py`, `engine/*_profile.py`, `engine/decision_journal.py` | Owner-verified events, counterexamples, interpretation, dates and revision tests |
| Dispatch and review | `engine/memory_mcp.py`, `engine/project_focus.py`, `engine/decision_review.py` | Current request, immediate subjects, source restrictions and optional draft |
| Optional processing | `enrichment.py` | Offline preparation or validation steps for separately approved data and model work |
| Checks | `evaluate.py`, `tests/`, `examples/` | Frozen owner-specific expectations, independent answer scoring and a restore target |

## What one release contains

- `release.json` identifies the `builder-release-v2` snapshot format, owner, content signature, counts and file hashes. Earlier snapshot formats require rebuilding from approved original exports. Its hash map covers the database and companion files. Store an independent copy of its checksum with the private run record.
- `archive.sqlite3` contains included conversations, screened messages, source spans, full-text indexes, dated candidate ledger rows, project membership, evidence links, optional support records and optional provider vectors. A single combined store makes a second platform optional. Exact lookups use conversation and node together.
- `development-profile-v1.json` holds longitudinal observations and qualifications. `experience-profile-v1.json` separates attempts, observations and lessons. `evolution-v1.json` adds versioned and expiring hypotheses. `advice-history-v1.json` tracks recommendations and subsequent reports. `decision-journal-v1.json` records prospective checks. `project-focus-v1.json` resolves short follow-ups and links reviewed projects.
- With a supported `model_dir` the release can also contain three local semantic files. The optional BGE-small-compatible 384-dimensional CLS-pooling encoder uses separately installed `numpy`, `onnxruntime` and `tokenizers`. No real model is bundled. The model and tokenizer are copied from trusted inputs. The index is constructed anew from eligible user and assistant spans. No Python packages are loaded from the release.

## Ordering and failure recovery

Inspect hashes and scope first. Build the eligible database into a new temporary directory. Create user and combined indexes. Compile profiles against the sealed source signature, plus any approved additions. Verify hashes, integrity, references and reader compatibility. Rename the staged directory only after these checks pass. Explicit operator processes keep their specified release path until stopped. A guided installation manages its current snapshot and revokes guided grants before changing coverage. It provides no fallback to private files from another installation.

A refresh rebuilds the full selected snapshot. Content signatures include the owner ID, normalized messages, projects and family assignments. Changed inputs invalidate the approved plan. A changed screened archive invalidates reviewed supplements. Recovery restores allowlisted snapshot files to a new path and performs reader checks. Guided state and connection grants are not part of a snapshot restore. Keeping an old release is allowed only under the agreed retention policy.

## Boundaries

The client supplies the reasoning model. The offline builder does not train or fine-tune one. It derives candidate statements and signals locally. It does not automatically infer a complete biography or fill in missing outcomes. English retrieval heuristics can miss other languages or domains. The local baseline provides the 23-tool interface, with contents determined by available evidence and review. The guided connection layer creates one dedicated local project per approved grant. Custom capture, automatic feedback writes, laptop-wide discovery and synchronized updates are outside the default. [Deployment](DEPLOYMENT.md) describes requirements for separate future remote integration.
