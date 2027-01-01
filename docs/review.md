# Preview qualification

Three independent read-only source reviews were used for this draft. Test execution and remediation belong to the author. No merge, release, deployment or approval is implied.

| Round | Findings and action |
|---|---|
| 1 | P1 queue saturation could leave files outside quota. Reserve the job before attachment. The capacity regression asserts no blob directory and no committed pin. Also handle punctuation-only FTS, preserve password whitespace and include membership target IDs in review. |
| 2 | P1 automatic Inbox selection by title could redirect a save. Require a destination outside a board and identify grant options by short ID. P1 external anchors risk speculative DNS. Render a button, defer navigation to a click and disable DNS prefetch. Browser checks cover duplicate Inbox names and opening link detail. |
| 3 | Checked the fixes at 90db5fe. No new P0/P1. P2 verification worker liveness remains open. |

## Outstanding gates and limitations

- Security gate remains red for Pillow 13.0.0 CVE-2026-137940. Keep audit failures visible. Recheck upstream availability, pin a corrected compatible wheel with new hashes and rerun all checks. No downgrade or waiver. Fetching arbitrary remote URLs remains unavailable. The approved Joinery release is still a private candidate.
- P2 large catalogs. Board discovery is unpaginated. MCP caps structured results at 64 KiB. Reduce the pin page where possible or use REST for large results. Extensive scale, simultaneous large image memory, tmpfs capacity for exports and queue retention remain to be measured.
- P2 worker supervision. A database exception can terminate the integrity verification thread without changing readiness. Doctor verifies all asset hashes offline. Restart after addressing storage errors. Add worker monitoring, retry of transient database errors and retention before wider use. A filesystem error during multi-file publication can leave orphaned immutable bytes. No automatic garbage collection.
- P2 host isolation. Session cookies span ports. Keep loopback private, use a dedicated trusted host and separate browser profiles. No protection from a compromised host operator. A full security review, native dependency and base-image scanning remain outstanding. License inventories are engineering checks only.
- P3 and external checks. Review assistive technology, actual phone layouts, arm64, Malcador and the existing Hermes account separately. CLI calls exercise the official SDK in this app's environment. This does not prove the external runtime. No external registration or real household content needed.
- Known Joinery follow-ups include SDK validation error reflection and oversized CLI input handling. Keep tooling on trusted clients. The archive adapter fixes a reference filename internally. Exposing a configurable restored database filename would avoid that consumer naming dependency. No Joinery or Slipcase edits were required.

## Two-level boards · stacked PR #2

The original three reviews above refer to the flat catalog. This change received three fresh independent source reviews. Round one also exercised SQLite constraints in memory. Its P2 legacy restore failure window was addressed by staging migration and verification before promotion, with a failure and retry regression. Round two found ambiguous duplicate sibling names and grant labels. The UI now adds short IDs to duplicate titles and identifies paths and resources during grant review. Round three inspected these fixes at 8e8fb9b. No P0/P1 finding was reported. The author ran the browser, installation and recovery checks separately.

The underlying preview limitations still apply. Board metadata remains unpaginated. Short identifiers are visual hints, not unique security credentials. Board titles and pin text are user-supplied. There is no automatic redaction of words people deliberately put in shared content. Real-device, assistive technology and external runtime checks remain separate.
