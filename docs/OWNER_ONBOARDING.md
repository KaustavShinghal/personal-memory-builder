# Owner onboarding

The owner should choose the export files and review their contents locally. A friend can run the builder on their computer and share aggregate results or invented reproductions. Avoid copying someone else's conversations into your own account, repository or MCP server.

## Five questions that affect the build

1. Which files may be processed, who controls them and what material must stay out? Consider confidential projects, third parties, client accounts and sensitive topics.
2. Is any account shared? Are some messages written for someone else? If unsure, hold the material until the author and scope are reviewed.
3. Which private directory, client and users are authorized? A connected assistant may send excerpts to its provider. Ask separately about that, diagnostics, remote storage and backups.
4. What should your memory answer well? Select a few questions with known originals, including a changed decision, a conditional approval, a failed attempt and an unknown. Reserve some questions for a fresh attempt.
5. Do you want a reviewed coaching profile? Ask how to handle uncertainty and which areas should be left out. Consider timezone when selecting historical cutoffs; the archive normalizes usable dates to UTC.

The ordinary offline core has zero required model API charges. Model subscriptions, storage and optional processing are separate.

## Guided owner review

Use [guided setup](GUIDED.md) in a private local terminal. The installation keeps review and generated snapshots outside the software folder. The terminal review is where sensitive material belongs. Keep the private home under your own operating-system access controls, preferably on protected nonsynced storage.

## Advanced explicit config

For the manual operator workflow, use a private directory layout. For example:

```text
owner-work/
  owner.json
  intake/           approved source files, read-only
  plans/            review inventory for each revision
  reviews/          approved interpretations and supporting evidence
  evaluation/       private questions and expected evidence
  releases/
    r1/
  recovery/         local verified restore trial
```

Use a random owner ID from `builder.py init` for each independent installation and preserve that ID for its revisions. An owner ID is an integrity binding, not a secret credential.

```json
{
  "format": "builder-config-v1",
  "owner": "example_94a",
  "sources": [
    {"platform":"chatgpt", "path":"D:/private/intake/export.zip"},
    {"platform":"claude", "path":"D:/private/intake/conversations.json"}
  ],
  "shared": true,
  "allow": {},
  "exclude": [],
  "hold_terms": ["restricted contract"],
  "projects": {},
  "families": {}
}
```

Substitute the generated owner ID and real absolute source paths. A `hold_terms` match is a review lead; project and family maps group eligible conversations. Each allow entry binds a reviewed conversation ID to its exact inventory digest. See [identity and privacy](IDENTITY_AND_PRIVACY.md).

Leave optional `review_file`, `cards_file`, `support_file`, `vectors_file` and `model_dir` absent from the initial manual build. Reinspect and verify any subsequent additions and use a new release directory.
