"""Start or reopen the local studio without creating duplicate processes."""

from pathlib import Path
import json
import os
import socket
import subprocess
import sys
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import webbrowser

root = Path(__file__).resolve().parent
data = (
    Path(os.getenv("FRAMEHOUSE_DATA", str(root / "studio-data"))).expanduser().resolve()
)
port = int(os.getenv("FRAMEHOUSE_PORT", "48765"))
address = "http://127.0.0.1:" + str(port)


def ready():
    try:
        with urlopen(address + "/api/status", timeout=1) as response:
            return json.load(response).get("app") == "framehouse"
    except (OSError, ValueError):
        return False


def main():
    if "--stop" in sys.argv:
        if not ready():
            print("工作台未运行。")
            return
        request = Request(
            address + "/api/shutdown",
            data=b'{"service":"framehouse"}',
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=15) as response:
                json.load(response)
        except HTTPError as exc:
            sys.exit(json.load(exc).get("error", "工作台暂时无法停止。"))
        print("工作台已收到停止请求。")
        return
    if not ready():
        with socket.socket() as sock:
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                sys.exit(
                    f"端口 {port} 已被其他服务使用。可设置 FRAMEHOUSE_PORT 选择其他端口。"
                )
        data.mkdir(parents=True, exist_ok=True)
        env = dict(
            os.environ,
            PYTHONDONTWRITEBYTECODE="1",
            PATH=os.environ.get("PATH", "") + ":/opt/homebrew/bin:/usr/local/bin",
        )
        with (data / "server.log").open("ab") as out:
            child = subprocess.Popen(
                [sys.executable, "-B", str(root / "server.py"), "--port", str(port)],
                cwd=str(root),
                env=env,
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=out,
            )
        for attempt in range(70):
            if ready():
                break
            if child.poll() is not None:
                sys.exit("服务启动失败，详情见 " + str(data / "server.log"))
            time.sleep(0.15)
        else:
            sys.exit("启动仍未就绪。日志位于 " + str(data / "server.log"))
    print("Framehouse 已就绪　" + address)
    if "--no-browser" not in sys.argv:
        webbrowser.open(address)


if __name__ == "__main__":
    main()
