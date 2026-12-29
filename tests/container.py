"""Build and test only newly allocated, uniquely named volumes."""

import os, subprocess, tempfile, uuid
from pathlib import Path
from test_acceptance import scenario, recovery, wait, post


def docker(*args, ok=True):
    p = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=100)
    if ok and p.returncode:
        raise RuntimeError(p.stderr)
    if not ok:
        assert p.returncode != 0
    return p.stdout.strip()


def run():
    name = "corkboard-" + uuid.uuid4().hex
    other = name + "-restore"
    port = os.environ.get("TEST_PORT", "18261")
    base = "http://127.0.0.1:" + port
    subprocess.run(
        ["./install.sh", name, port], check=True, env=dict(os.environ, CORK_MCP="1")
    )
    try:
        assert subprocess.run(["./install.sh", name, port]).returncode
        image = docker("inspect", "--format", "{{.Image}}", name)
        assert docker("exec", name, "id", "-u") == "10001"
        print(docker("exec", name, "cat", "/venv/checksums"))
        print(docker("exec", name, "pip", "check"))
        docker("exec", name, "corkboard", "doctor", ok=False)
        docker(
            "run",
            "--rm",
            "--network=none",
            "-v",
            name + ":/data",
            image,
            "serve",
            ok=False,
        )
        with tempfile.TemporaryDirectory() as tmp:
            result = scenario(
                base, docker("exec", name, "cat", "/data/catalog/setup"), Path(tmp)
            )
        docker("restart", name)
        wait(base)
        assert post(result[1], "do/browse", q="Canopy")["pins"]
        docker("stop", name)
        docker(
            "run",
            "--rm",
            "--network=none",
            "-v",
            name + ":/data",
            image,
            "backup",
            "--archive",
            "/data/offline.zip",
        )
        docker(
            "run",
            "--rm",
            "--network=none",
            "-v",
            other + ":/data",
            "-v",
            name + ":/old:ro",
            image,
            "restore",
            "--archive",
            "/old/offline.zip",
        )
        docker("run", "--rm", "--network=none", "-v", other + ":/data", image, "doctor")
        docker(
            "run",
            "-d",
            "--name",
            other,
            "-v",
            other + ":/data",
            "-e",
            "CORK_ORIGIN=" + base,
            "-p",
            "127.0.0.1:" + port + ":8100",
            image,
        )
        wait(base)
        recovery(base, *result)
        import httpx

        assert httpx.get(base + "/mcp").status_code == 404
        print("Container recovery passed", image)
    finally:
        for n in (other, name):
            subprocess.run(["docker", "rm", "-f", n])
            subprocess.run(["docker", "volume", "rm", n])


if __name__ == "__main__":
    run()
