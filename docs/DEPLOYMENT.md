# Remote hosting status

Personal Memory Builder 1.0 is a local application. Remote hosting is outside the shipped template and unavailable as a supported deployment path. The earlier experimental packaging and gateway prototype has been excluded. It had local tests but no verified production deployment, actual client authentication, immediate access revocation, provider-side cost control, or live provider removal and recovery test.

To evaluate a separate hosting implementation in the future, first verify all of the following for its intended owner and account.

- Create independent, constrained deployment resources, credentials and access scope. Verify owner and release identity, integrity, supported package format and model/index compatibility at startup and query time.
- Authenticate the intended HTTPS origin and exact authorized redirects. Use expiring authorization and a tested immediate revocation mechanism. Detect tampering and cross-owner access. Test expired grants, replay, recovery, rotation and actual client behavior.
- Limit concurrency, request size, response size, processing time and billing exposure. Minimize query and response logs. Confirm the provider's data handling and retention, including backups, infrastructure metadata and account administrator access.
- Secure the release and any decryption or signing material. Establish secure storage for a local backup and verify restoration independently. Exercise removal of hosted data and destruction or revocation of associated credentials.
- Audit and pin deployment dependencies. Run synthetic denied and allowed queries, confirm that withheld information cannot be retrieved, and test authentication, privacy and cost controls in the actual separately authorized environment.

Use the local read-only interface in [MCP_SERVER.md](MCP_SERVER.md) for the supported offline workflow. Connecting a client still exposes selected memory data to that client's access and retention policies. Review those policies before registering any real archive.
