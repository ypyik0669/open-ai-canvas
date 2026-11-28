"""Render portable copies of the configured Mac services without reading credentials."""

import argparse
import json
from pathlib import Path
import plistlib
from uuid import UUID


def render(studio, home, dest, tunnel_id):
    current = studio / "deployment/current"
    common = {"PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"}
    team = dict(common, FRAMEHOUSE_DATA=str(studio / "team"), FRAMEHOUSE_LOCAL_MODEL_PORT="48789",
                FRAMEHOUSE_PROVIDER_DIR=str(studio / "providers"), PYTHONDONTWRITEBYTECODE="1")
    canvas = dict(common, HOME=str(home), CANVAS_BACKEND_ADDR="127.0.0.1:48786",
                  CANVAS_BACKEND_DATA_DIR=str(studio / "canvas-data"), CANVAS_CORS_ORIGINS="https://studio.psycioxyxs.my",
                  CANVAS_PI_RUNTIME_DIR=str(current / "backend/agent-runtime/pi"),
                  CANVAS_REGISTRATION_ENABLED="false", GIN_MODE="release")
    gateway = dict(common, HOME=str(home), FRAMEHOUSE_CANVAS_DIST=str(current / "web"))
    definitions = {
        "canvas": ([current / "yingce-server"], current / "backend", canvas, studio / "canvas.log"),
        "team": (["/usr/bin/python3", "-B", current / "app/team_server.py"], current / "app", team, studio / "logs/team.log"),
        "gateway": ([studio / "bin/caddy", "run", "--config", current / "Caddyfile", "--adapter", "caddyfile"],
                    studio, gateway, studio / "gateway.log"),
        "tunnel": ([studio / "ingress/cloudflared", "--no-autoupdate", "tunnel", "--config",
                   studio / "ingress/config.yml", "run"], studio / "app", team, studio / "logs/tunnel.log"),
    }
    dest.mkdir(parents=True, exist_ok=True)
    for service, (args, cwd, env, log) in definitions.items():
        label = "my.psycioxyxs.framehouse." + service
        config = dict(Label=label, ProgramArguments=list(map(str, args)), WorkingDirectory=str(cwd),
                      EnvironmentVariables=env, KeepAlive=True, RunAtLoad=True,
                      StandardOutPath=str(log), StandardErrorPath=str(log))
        if service in ("team", "tunnel"):
            config["ThrottleInterval"] = 12
        (dest / (label + ".plist")).write_bytes(plistlib.dumps(config))
    (dest / "config.yml").write_text(
        f"tunnel: {tunnel_id}\ncredentials-file: {json.dumps(str(studio / 'ingress/tunnel.json'), ensure_ascii=False)}\n"
        "protocol: http2\ningress:\n  - hostname: studio.psycioxyxs.my\n"
        "    service: http://127.0.0.1:48780\n  - service: http_status:404\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="Directory for rendered files")
    parser.add_argument("--home", type=Path, default=Path.home(), help="Home directory of the macOS service account")
    parser.add_argument("--tunnel-id", type=UUID, help="Cloudflare Tunnel ID for the restored Mac")
    args = parser.parse_args()
    render(args.home / "Library/Application Support/FramehouseStudio", args.home,
           args.output, args.tunnel_id or "REPLACE_WITH_TUNNEL_UUID")
