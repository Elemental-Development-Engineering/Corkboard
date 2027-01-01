# Corkboard

A private place for visual research and household projects. Pin a sketch to two boards, add a source link without contacting its host and find it later by tag or note. Keep a personal favorite list separate from the owner's approval. No online account, tracking, recommendation feed or model required.

**0.1.0a1 · engineering preview. Use disposable synthetic material only.** Pillow 13.0.0 is flagged for CVE-2026-137940 in ImageMath. This app does not use that API. The dependency audit stays blocking until a corrected version is available, pinned and tested. No release or production deployment has been qualified.

## Try it locally

Use Linux, local POSIX storage, a trusted rootless Docker daemon with BuildKit, curl and an unused loopback port. Build from a reviewed checkout. Building requires access to package registries. The running application uses a single container and named volume. The installer refuses existing names.

```sh
./install.sh corkboard-demo 18100
docker exec corkboard-demo cat /data/catalog/setup
```

Read that one-time code only in a private terminal. Open http://127.0.0.1:18100 on that host. Choose a local username (3–32 lowercase letters, digits, dots, underscores or hyphens, starting with a letter or digit) and a unique password of at least 12 characters. The code expires after one hour. Restart an unclaimed container to refresh it. Restart a claimed instance with `docker restart corkboard-demo`. The cookie lasts a day. Browser cookies are shared across ports, so use a trusted dedicated host and isolated browser profile. Never expose this HTTP configuration on a network.

1. Choose **Boards** to find the Home Inbox or create a separate private space. Choose **+ Board**, select the space and describe a project. The latest image becomes its cover.
2. Choose **Add pin**. Select a board and give the pin a title. A local JPEG, PNG or WebP, notes, link, attribution and tags are optional. Details offer a deliberate external navigation action. Opening a link discloses your visit to that site.
3. From the account button, choose **Household login** to provision a separate username and password for one existing board. Deliver them privately. That person can browse, export, add and favorite pins on that board. Revoke the login in **Access & review**. Revocation disables that account permanently. Pick a fresh username to reissue access.
4. Owners can save existing pins to another board within the same space. Pins are immutable. Membership removal retains the other memberships and underlying content. Removing the final membership hides the pin. This preview has no permanent erasure or password reset workflow.
5. **Export board** downloads a ZIP with catalog.json and sanitized masters named by pin ID. Protect this portable copy. Use the full backup procedure for recovery.

## Subboards

Open a project from **Boards** and choose **＋ Subboard**. Each board lists, searches and exports its own pins. Exact board grants stay local to that board. See [two-level navigation, API and recovery](docs/subboards.md).

## Agents and security

See [permissions and scope design](docs/design.md) and [agent examples](docs/tools.md). MCP is opt-in at installation with `CORK_MCP=1`. Keep tokens out of logs, command arguments and source control. Use **Access & review** to decide removals and revoke agents. Only the owner can grant access. A space grant covers all its current and future boards. Choose a board grant for narrower access. Shared content displays its creator's chosen name. Treat all content, including links and instructions in notes, as untrusted data.

The server checks an exact configured Host and any supplied Origin, ignores forwarded headers, and requires CSRF on session writes. Local setup and login require the custom X-Cork header. No permissive CORS. Bearer credentials and cookies cannot be mixed. The default installation only maps loopback. A future HTTPS deployment needs a dedicated trusted TLS boundary with exact CORK_ORIGIN, private upstream isolation and separate security review. No network retrieval tools are registered. Joinery's outbound helpers still need an overall DNS and redirect deadline plus IPv6 site-local exclusion before consideration.

## Build and qualify

Embedded [Joinery 3552dc1](https://github.com/Elemental-Development-Engineering/Joinery/commit/3552dc137aafcb4a2cda0e4a62cae516072ee4d4) uses the verified MIT wheel and UI tarball in vendor. The app owns the Alembic migration, SQLite state and credential policies. The db/reference.sqlite3 filename matches the pinned Archive restore layout. No reference application code or second service is required. Docker installs hashed dependencies and compares installed package files with the actual wheels. `/venv/checksums` records the build inputs, application wheel and bundled script. The image includes MIT notices for Joinery and React dependencies, plus Python distribution metadata.

For development use Python 3.12, uv 0.13.9, Node 24, npm 11 and local Chromium or Google Chrome. Use a new virtual environment per checkout.

```sh
sha256sum -c joinery.sha256
uv sync --locked
npm ci --ignore-scripts --no-audit
. .venv/bin/activate
make check
python tests/container.py
npm audit
pip-audit --disable-pip --no-deps -r requirements.txt
```

The last command audits every pinned active Python runtime requirement. The local Joinery wheel is verified separately. The functional check generates CycloneDX inventories and license declarations in dist/, runs the real CLI and Playwright against disposable data, and fails on unexpected server socket activity. The Docker drill uses port 18261 by default, creates new random names and removes only its scratch containers and volumes. A private build CA can be supplied via CORK_BUILD_CA as an absolute path to a trusted PEM bundle. Do not disable TLS verification.

[Recovery and Malcador acceptance](docs/operations.md) · [Review and limitations](docs/review.md) · [MIT](LICENSE)
