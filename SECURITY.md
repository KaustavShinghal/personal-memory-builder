# Security policy

Personal Memory Builder processes potentially sensitive text. Treat every export, inventory, snapshot, client transcript and backup as private. The local database and restore copy are plaintext. Use operating-system access controls and encrypted storage as appropriate.

Scope and threat assumptions are described in [identity and privacy](docs/IDENTITY_AND_PRIVACY.md). In particular, the application cannot defend against another process with the same operating-system access to the files or a provider that has already received an excerpt.

## Report privately

If GitHub private vulnerability reporting is enabled in the repository's Security tab, use **Report a vulnerability**. If that route is unavailable, use the Request a private security contact issue template without describing the vulnerability or affected data. Do not put reproduction details, customer data or secrets in a public issue.

Include the software version, OS, minimal invented fixture, expected and observed behavior, and the affected boundary (for example, an excluded source appearing in search). Redact machine paths and remove unrelated metadata. Avoid testing against somebody else's data or service.

For a suspected real disclosure, stop the affected client, revoke its managed grant and keep the affected copy private. Consult [maintenance](docs/MAINTENANCE.md) for a withdrawal workflow. A regenerated snapshot cannot remove information already received by a third party.
