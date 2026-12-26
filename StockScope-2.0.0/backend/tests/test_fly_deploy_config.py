"""Pin Fly.io deployment invariants: single always-on machine, SQLite on
the /data volume, health check, secrets by name only (never values)."""
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def fly():
    return tomllib.loads((ROOT / "fly.toml").read_text())


def test_fly_single_always_on_machine_with_volume():
    cfg = fly()
    svc = cfg["http_service"]
    assert svc["internal_port"] == 8080
    assert svc["force_https"] is True
    assert svc["auto_stop_machines"] == "off"
    assert svc["min_machines_running"] == 1
    assert svc["checks"][0]["path"] == "/api/health"
    assert cfg["mounts"] == [
        {"source": "stockscope_data", "destination": "/data", "initial_size": "1gb"}
    ]
    assert cfg["env"]["STOCKSCOPE_DB"] == "/data/stockscope.db"
    assert cfg["env"]["STOCKSCOPE_DURABLE"] == "true"
    assert cfg["env"]["PORT"] == "8080"
    assert cfg["vm"][0]["memory"] == "512mb"


def test_fly_toml_contains_no_secret_values():
    text = (ROOT / "fly.toml").read_text()
    for name in ("STOCKSCOPE_JOB_SECRET", "STOCKSCOPE_PUSH_KEY",
                 "VAPID_PRIVATE_KEY", "VAPID_PUBLIC_KEY"):
        for line in text.splitlines():
            if name in line:
                assert line.strip().startswith("#"), f"{name} must be comment-only"


def test_dockerfile_binds_port_and_drops_root():
    docker = (ROOT / "Dockerfile").read_text()
    entry = (ROOT / "docker-entrypoint.sh").read_text()
    assert "docker-entrypoint.sh" in docker
    assert "--host 0.0.0.0" in entry
    assert '"${PORT:-8080}"' in entry
    assert "--workers 1" in entry  # SQLite single-writer
    assert "runuser -u appuser" in entry
    assert "/api/health" in docker


def test_dockerignore_excludes_secrets_and_state():
    ignore = (ROOT / ".dockerignore").read_text().splitlines()
    for entry in (".env", "*.db", ".venv", "tests"):
        assert entry in ignore


def test_repo_root_fly_launch_config_matches_backend():
    """Fly Launch-from-GitHub builds from repo root: root fly.toml/Dockerfile
    must mirror the backend config and copy backend paths."""
    repo = ROOT.parents[1]  # StockScope-2.0.0/.. == repository root
    root_cfg = tomllib.loads((repo / "fly.toml").read_text())
    cfg = fly()
    for key in ("app", "primary_region", "env", "http_service", "mounts", "vm"):
        assert root_cfg[key] == cfg[key], key
    docker = (repo / "Dockerfile").read_text()
    assert "COPY StockScope-2.0.0/backend/requirements.txt" in docker
    assert "COPY StockScope-2.0.0/backend/app ./app" in docker
    assert "StockScope-2.0.0/backend/docker-entrypoint.sh" in docker
    ignore = (repo / ".dockerignore").read_text()
    assert "*.apk" in ignore and "*.zip" in ignore


def test_pwa_icons_ship_as_base64_text():
    """Binary PNGs cannot be pushed via the GitHub connector; base64 text
    copies must decode to real PNGs and the entrypoint must restore them."""
    import base64
    import hashlib

    for name in ("icon-192.png", "icon-512.png", "touch.png"):
        raw = base64.b64decode((ROOT / "app/web" / f"{name}.b64").read_text())
        assert raw.startswith(b"\x89PNG\r\n\x1a\n"), name
        png = ROOT / "app/web" / name
        if png.exists():
            assert hashlib.sha256(raw).hexdigest() == hashlib.sha256(
                png.read_bytes()).hexdigest(), name
    assert "*.png.b64" in (ROOT / "docker-entrypoint.sh").read_text()
