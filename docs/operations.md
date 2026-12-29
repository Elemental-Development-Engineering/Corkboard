# Isolated Malcador checklist

Use only fresh synthetic inputs. Keep Docker and Hermes under their separate existing accounts. No changes to registrations, installed services, tailnet, firewall or production storage. Keep credentials out of transcripts. Do not share a Docker socket or a data directory with Hermes. Stop if the host or either port is in use. Use Bash.

### Docker account

Use the reviewed 40-character PR head from the receipt. Verify the selected Docker context is the existing local rootless daemon. Do not change contexts in this drill.

```bash
set -eu
umask 077
read -rp 'Reviewed head SHA: ' sha
[[ "$sha" =~ ^[0-9a-f]{40}$ ]]
docker info --format '{{json .SecurityOptions}}' | grep rootless
work=$(mktemp -d)
git clone --branch feature/private-catalog https://github.com/Elemental-Development-Engineering/Corkboard.git "$work/src"
cd "$work/src"
test "$(git rev-parse HEAD)" = "$sha"
sha256sum -c joinery.sha256
uv sync --locked
npm ci --ignore-scripts --no-audit
. .venv/bin/activate
make check
python tests/container.py
name=corkboard-$(cat /proc/sys/kernel/random/uuid)
fresh=$name-restore
CORK_MCP=1 ./install.sh "$name" 18262
image=$(docker inspect --format '{{.Image}}' "$name")
echo "$name $fresh $image"
docker exec "$name" cat /venv/checksums
docker exec "$name" pip check
docker exec "$name" cat /data/catalog/setup
```

The automated drill uses 18261 and its own named volumes. Confirm the installed CLI, scoped creation and replay, household sharing, hidden neighbor, inert link, responsive browser, second-process refusal, restart, verified media and revoked auth pass. The separate 18262 instance is for manual Hermes interoperability. Open its loopback URL in an isolated browser profile. Claim the synthetic owner with the private setup code. Issue a disposable Home space token with add, create and propose. Keep a separate private space with one hidden board. Transfer only the ephemeral bearer through a private channel. Use no existing secrets.

### Hermes account

Use the existing Hermes Python environment on the same host. The script creates an SDK session only. Do not install packages or register a server. If the installed SDK differs, record the mismatch and stop this part.

```bash
set +x
python - <<'PY'
import asyncio, getpass, importlib.metadata, uuid, httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
assert importlib.metadata.version("mcp") == "2.3.0"
async def main():
    headers = {"Authorization": "Bearer " + getpass.getpass("Disposable token: ")}
    async with httpx2.AsyncClient(headers=headers, trust_env=False) as http:
        async with streamable_http_client("http://127.0.0.1:18262/mcp", http_client=http) as streams:
            async with ClientSession(*streams) as client:
                await client.initialize()
                assert {t.name for t in (await client.list_tools()).tools} == {"browse","board","pin","remove","collect"}
                async def call(tool, **args):
                    reply = await client.call_tool(tool, args)
                    assert not reply.is_error
                    return reply.structured_content
                library = await call("browse")
                assert len(library["spaces"]) == 1
                data = dict(space=library["spaces"][0]["id"], title="DynaHail", idempotency_key=uuid.uuid4().hex)
                board = (await call("board", **data))["result"]["id"]
                assert (await call("board", **data))["replayed"]
                data = dict(board=board, title="Sketch notes", tags="Googie", url="https://study.invalid/", idempotency_key=uuid.uuid4().hex)
                pin = (await call("pin", **data))["result"]["id"]
                assert (await call("pin", **data))["replayed"]
                assert (await call("remove", board=board, pin=pin))["review_required"]
                assert (await call("browse", board=board, q="Googie"))["pins"][0]["id"] == pin
                print("Scoped Hermes SDK drill passed")
asyncio.run(main())
PY
```

The owner should see the pending proposal and unchanged pin. Reject it. Add a local synthetic image and verify preview, favorite and approval independently. Confirm export contains catalog.json and the sanitized image.

### Offline backup and fresh recovery

Back in the original Docker account shell, preserve the original container and volume. Use fresh destinations only. The backup contains password verifiers, content and history. Keep it private and encrypted. Checksums detect damage and do not authenticate the source. Only restore trusted archives. Reserve space for snapshots, hard links and vacuum on local POSIX storage. Archive limits are 512 MiB SQLite, 2 GiB payload and 20,000 distinct blobs.

```bash
docker stop "$name"
docker run --rm --network none -v "$name:/data" "$image" doctor
docker run --rm --network none -v "$name:/data" "$image" backup --archive /data/private.zip
if docker volume inspect "$fresh" >/dev/null 2>&1; then exit 1; fi
docker run --rm --network none -v "$fresh:/data" -v "$name:/old:ro" "$image" restore --archive /old/private.zip
docker run --rm --network none -v "$fresh:/data" "$image" doctor
docker run -d --name "$fresh" --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges -v "$fresh:/data" -e CORK_MCP=1 -e CORK_ORIGIN=http://127.0.0.1:18262 -p 127.0.0.1:18262:8100 "$image"
curl --retry 12 --retry-connrefused --retry-delay 1 -fsS http://127.0.0.1:18262/ready
```

Confirm the old browser session is rejected after reload. Use a clean profile for fresh login. The old agent must fail authentication. Issue a new scoped token, repeat discovery and check search and images. Backup clears sessions, agents, jobs and replay receipts. Reconcile existing creations before retrying after restore. Reject stale proposals and refile under current credentials. For rollback stop the fresh container and start the original with its matching image. To end the drill leave both stopped. Record SHA, image ID, rootless and SDK versions, checks and open gates only.
