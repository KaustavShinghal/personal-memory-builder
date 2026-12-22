# Research companion

**Building a Personal AI Memory System from Thousands of Conversations**
Kaustav Shinghal · December 21, 2026 · Preprint

[Paper and accompanying verification materials on Zenodo](https://doi.org/10.5281/zenodo.25495763) · [Author ORCID](https://orcid.org/0009-0006-8335-4833) · [Citation file](../CITATION.cff)

## Does the assistant find the message that changed the decision?

Retrieval systems often evaluate whether a relevant document is returned. An AI conversation is also an evolving record. An earlier approval may survive a later change, a recommendation may have been tried and failed, and a message that changes only one part of a plan may be easy to omit.

The preprint reports a single-owner screened archive spanning 2,539 conversations and 29,625 messages across four platforms. It compares dense search, standalone hybrid search and one task brief from historical software v0.14.1 on 60 reconstructed questions. A common model answered from supplied original passages. The same model graded separate responses with the method labels hidden.

For the 36 decision questions in that study:

| Observation | Count |
|---|---:|
| Task brief reached the intended conversation | 33/36 |
| Task brief supplied all designated message evidence | 15/36 |
| Answers from one task brief met the reported criteria | 24/36 |
| Answers from standalone hybrid search met the criteria | 29/36 |
| Answers from dense search met the criteria | 28/36 |
| Tuned task-brief retrieval supplied all designated messages after replay | 27/36 |

The tuned replay reused those questions and generated no new answers. Nine incomplete-evidence cases still yielded answers that passed the study's grading. Six of the 12 retrieval gains occurred where the original answers had already passed. These observations make the distinction between document retrieval, delivered passage completeness and answer quality testable.

The task-brief result was 13.9 percentage points below the hybrid result on these decision cases. The reported descriptive 95% paired bootstrap interval ranged from −30.6 to +2.8 percentage points. The brief supplied about 2,554 evidence tokens on average compared with 3,420 for hybrid. Context efficiency and evidence completeness each deserve their own measurement.

The paper is a preprint with a single owner and reconstructed questions. Models supplied and graded the answers. It does not establish independent-owner generalization, human grading, or a performance result for an interactive assistant using the full present-day tool suite. These numbers belong to historical v0.14.1, separate from Personal Memory Builder 1.0.0. The current release's own [result card](../docs/RESULTS.md) contains its observed tests.

## Inspect a separate synthetic exercise

[Harbor demo](../site/demo/index.html) · [Invented original messages](../examples/conversations.json) · [Automated assertions](../examples/checks.json)

The fictional example illustrates a cover-color correction, a proof requirement that survives, a difference between rehearsal and real outcome, and missing information. It provides reproducible examples without the original owner's conversations.

Use [the replication guide](REPLICATION.md) to repeat the checks and design additional independent ones. A meaningful future test could compare equal evidence budgets across methods, record passage completeness before answers, and score a new held-out set before tuning.

## Citation

Shinghal, K. (2026). *Building a Personal AI Memory System from Thousands of Conversations*. Zenodo. [doi:10.5281/zenodo.25495763](https://doi.org/10.5281/zenodo.25495763).

To cite this software, use the [software citation metadata](../CITATION.cff) for the release you tested. The paper DOI identifies the historical research record. This repository links to the accompanying materials at their original distribution location.
