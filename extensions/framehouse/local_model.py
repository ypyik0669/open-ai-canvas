"""On-demand, offline Qwen GGUF for a single Framehouse workstation."""

import argparse
import contextlib
import functools
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import build_opener, ProxyHandler
from uuid import uuid4

from store import DATA, Problem


DIRECTORY = (
    Path(os.environ.get("FRAMEHOUSE_LOCAL_MODEL_DIR", DATA / "models"))
    .expanduser()
    .resolve()
)
NAME = "qwen2.5-1.5b-instruct-q4_k_m.gguf"
MODEL = "framehouse-qwen2.5-1.5b"
COMMIT = "91cad51170dc346986eccefdc2dd33a9da36ead9"
SOURCE = f"https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/{COMMIT}"
SHA256 = "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"
SIZE = 1117320736
IDLE_SECONDS = 120
PORT = int(os.environ.get("FRAMEHOUSE_LOCAL_MODEL_PORT", "48769"))
BASE = f"http://127.0.0.1:{PORT}/v1"
weight = DIRECTORY / NAME
receipt = DIRECTORY / "llama-run.json"
_started = {}
direct_http = build_opener(ProxyHandler({}))


def executable(name):
    for candidate in (
        shutil.which(name),
        "/opt/homebrew/bin/" + name,
        "/usr/local/bin/" + name,
    ):
        if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return ""


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(4 * 1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()


@functools.lru_cache(maxsize=2)
def _verified(inode, modified_ns, changed_ns):
    return digest(weight) == SHA256


def verified():
    try:
        st = weight.stat()
        return st.st_size == SIZE and _verified(
            st.st_ino, st.st_mtime_ns, st.st_ctime_ns
        )
    except OSError:
        return False


@contextlib.contextmanager
def locked():
    try:
        import fcntl
    except ImportError:
        raise Problem("本机 GGUF 服务需要 macOS 或 Linux。", 409)
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    with (DIRECTORY / ".llama.lock").open("a+") as file:
        fcntl.flock(file, fcntl.LOCK_EX)
        yield


def state():
    try:
        value = json.loads(receipt.read_text())
        if (
            isinstance(value, dict)
            and isinstance(value.get("pid"), int)
            and value["pid"] > 1
        ):
            return value
    except (OSError, ValueError):
        pass
    return {}


def owns(r):
    """PID alone is insufficient when the workstation or app has restarted."""
    token = r.get("owner", "")
    if (
        not isinstance(token, str)
        or len(token) != 32
        or not all(c in "0123456789abcdef" for c in token)
    ):
        return False
    child = _started.get(r["pid"])
    if child is not None and child.poll() is not None:
        _started.pop(r["pid"], None)
        return False
    proc = subprocess.run(
        ["ps", "-ww", "-p", str(r["pid"]), "-o", "command="],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    return (
        proc.returncode == 0
        and MODEL + ",fh-owner-" + token in proc.stdout
        and str(weight) in proc.stdout
    )


def info():
    runtime = executable("llama-server")
    ok = verified()
    run = state()
    return {
        "installed": bool(runtime and ok),
        "active": bool(run.get("ready") and owns(run)),
        "model": MODEL,
        "url": BASE,
        "label": "Qwen2.5 1.5B Instruct · Q4_K_M",
        "verified": ok,
        "runtime": bool(runtime),
        "bytes": SIZE,
        "idleSeconds": IDLE_SECONDS,
    }


def _fetch(resource, destination):
    subprocess.run(
        [
            "curl",
            "-fLsS",
            "--retry",
            "2",
            "--connect-timeout",
            "15",
            "--max-time",
            "1800",
            "-o",
            str(destination),
            SOURCE + "/" + resource,
        ],
        check=True,
    )


def install():
    with locked():
        if not executable("llama-server"):
            brew = executable("brew")
            if not brew:
                raise Problem("请先安装 llama.cpp 并把 llama-server 加入 PATH。", 409)
            subprocess.run(
                [brew, "install", "llama.cpp"],
                check=True,
                env={
                    **os.environ,
                    "HOMEBREW_NO_INSTALL_CLEANUP": "1",
                    "HOMEBREW_NO_AUTO_UPDATE": "1",
                },
            )
        if not verified():
            partial = DIRECTORY / (NAME + ".partial")
            try:
                print("正在下载 Qwen 官方权重（1.12 GB）并校验 SHA-256…", flush=True)
                _fetch(NAME, partial)
                if partial.stat().st_size != SIZE or digest(partial) != SHA256:
                    raise Problem("模型权重摘要校验失败，请重新安装。")
                os.replace(partial, weight)
            finally:
                partial.unlink(missing_ok=True)
        license_path = DIRECTORY / "LICENSE.Qwen"
        if not license_path.exists():
            partial = DIRECTORY / "LICENSE.Qwen.partial"
            try:
                _fetch("LICENSE", partial)
                os.replace(partial, license_path)
            finally:
                partial.unlink(missing_ok=True)
        return info()


def _ready(run):
    try:
        with direct_http.open(BASE + "/models", timeout=1.2) as response:
            rows = json.loads(response.read(131072)).get("data", [])
        owner = "fh-owner-" + run["owner"]
        return any(
            {owner, MODEL} <= {row.get("id"), *row.get("aliases", [])} for row in rows
        )
    except (ValueError, URLError, OSError, TypeError):
        return False


def _terminate(r):
    if not owns(r):
        return
    try:
        os.kill(r["pid"], signal.SIGTERM)
    except ProcessLookupError:
        return
    for _ in range(50):
        if not owns(r):
            return
        time.sleep(0.1)
    raise Problem("模型服务仍在退出，可稍后再点关闭。", 409)


def start():
    with locked():
        runtime = executable("llama-server")
        if not runtime or not verified():
            raise Problem(
                "本机模型尚未安装或校验未通过，请运行《本机模型.command》。", 409
            )
        previous = state()
        if owns(previous):
            if previous.get("ready") or _ready(previous):
                if not previous.get("ready"):
                    previous["ready"] = True
                    tmp = receipt.with_suffix(".tmp")
                    tmp.write_text(json.dumps(previous))
                    os.replace(tmp, receipt)
                return info()
            _terminate(previous)
        owner = uuid4().hex
        args = [
            runtime,
            "--model",
            str(weight),
            "--alias",
            MODEL + ",fh-owner-" + owner,
            "--host",
            "127.0.0.1",
            "--port",
            str(PORT),
            "--ctx-size",
            "8192",
            "--parallel",
            "1",
            "--no-webui",
            "--offline",
            "--cors-origins",
            "localhost",
            "--sleep-idle-seconds",
            str(IDLE_SECONDS),
        ]
        env = {
            k: os.environ[k]
            for k in ("HOME", "PATH", "TMPDIR", "LANG", "LC_ALL")
            if k in os.environ
        }
        with (DIRECTORY / "llama-server.log").open("wb") as log:
            proc = subprocess.Popen(
                args,
                cwd=DIRECTORY,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                start_new_session=True,
            )
        _started[proc.pid] = proc
        run = {"pid": proc.pid, "owner": owner}
        tmp = receipt.with_suffix(".tmp")
        try:
            tmp.write_text(json.dumps(run))
            os.replace(tmp, receipt)
            for _ in range(240):
                if proc.poll() is not None:
                    raise Problem(
                        "本机模型启动失败，请检查端口是否被占用以及 models/llama-server.log。",
                        503,
                    )
                if _ready(run) and owns(run):
                    run["ready"] = True
                    tmp.write_text(json.dumps(run))
                    os.replace(tmp, receipt)
                    return info()
                time.sleep(0.25)
            raise Problem("本机模型启动超时，请查看 models/llama-server.log。", 503)
        except BaseException:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            receipt.unlink(missing_ok=True)
            raise
        finally:
            tmp.unlink(missing_ok=True)


def stop():
    with locked():
        run = state()
        _terminate(run)
        receipt.unlink(missing_ok=True)
        return info()


def _structured(system, inputs, schema, budget, send):
    from engine.providers import ProviderError

    user = inputs if isinstance(inputs, str) else json.dumps(inputs, ensure_ascii=False)
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    result = send(
        {
            "model": MODEL,
            "messages": messages,
            "temperature": 0.25,
            "seed": 143,
            "max_tokens": budget,
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "framehouse", "strict": True, "schema": schema},
            },
        }
    )
    try:
        value = json.loads(result["choices"][0]["message"]["content"])
        if not isinstance(value, dict):
            raise ValueError()
        return value
    except (ValueError, TypeError, IndexError, KeyError):
        raise ProviderError(
            "本机模型本轮未完成结构化输出，请缩短输入后重试。"
        ) from None


def _revisions(system, inputs, send):
    ids = [shot["id"] for shot in inputs["shots"]]
    options = []
    for names, after in (
        (["duration"], {"type": "number", "minimum": 0.1, "maximum": 600}),
        (["title", "description", "camera", "prompt", "voiceover"], {"type": "string"}),
    ):
        fields = {
            "shotId": {"type": "string", "enum": ids},
            "field": {"type": "string", "enum": names},
            "after": after,
        }
        options.append(
            {
                "type": "object",
                "properties": fields,
                "required": list(fields),
                "additionalProperties": False,
            }
        )
    changes = {"type": "array", "items": {"anyOf": options}, "maxItems": len(ids) * 6}
    schema = {
        "type": "object",
        "properties": {"changes": changes},
        "required": ["changes"],
        "additionalProperties": False,
    }
    context = {k: v for k, v in inputs.items() if k != "instruction"}
    user = (
        "现有分镜供对照：\n"
        + json.dumps(context, ensure_ascii=False)
        + "\n\n导演最新修改要求："
        + inputs["instruction"]
        + "\n为所要求的字段写成最终可替换的内容，体现上面要求的新细节。"
    )
    return _structured(system, user, schema, min(5600, 350 + 250 * len(ids)), send)


def storyboard_json(system, inputs, send):
    """Guide the small local model with a schema; preserve the provider's actual text."""
    from engine.providers import ProviderError

    if "instruction" in inputs and "shots" in inputs:
        return _revisions(system, inputs, send)
    count = inputs["shot_count"]
    shooting = "total_seconds" in inputs
    text = {"type": "string", "minLength": 1}
    shot_fields = {key: text for key in ("title", "description", "camera", "prompt")}
    shot_fields.update(
        voiceover={"type": "string"}, duration={"type": "number", "exclusiveMinimum": 0}
    )
    shot = {
        "type": "object",
        "properties": shot_fields,
        "required": list(shot_fields),
        "additionalProperties": False,
    }
    title = "shots" if shooting else "beats"
    answer = []
    for start_at in range(0, count, 6 if shooting else count):
        size = min(6, count - start_at) if shooting else count
        segment = dict(inputs, shot_count=size)
        if shooting and count > size:
            segment.update(
                full_shot_count=count,
                first_shot=start_at + 1,
                total_seconds=inputs["total_seconds"] * size / count,
            )
            if "approved_outline" in segment:
                outline = segment["approved_outline"]
                segment["approved_outline"] = dict(
                    outline, beats=outline["beats"][start_at : start_at + size]
                )
            if answer:
                segment["previous_shot"] = answer[-1]
        array = {
            "type": "array",
            "items": shot if shooting else text,
            "minItems": size,
            "maxItems": size,
        }
        fields = (
            {title: array}
            if shooting
            else {"treatment": text, "continuity": text, "beats": array}
        )
        schema = {
            "type": "object",
            "properties": fields,
            "required": list(fields),
            "additionalProperties": False,
        }
        guidance = " 每个文字字段按用户指定的语言写一句简洁的话，默认使用中文。"
        if shooting:
            guidance += "标题概括具体画面。每镜只选一个明确景别；镜头从开端向结尾递进。"
        value = _structured(
            system + guidance, segment, schema, min(5600, 400 + 230 * size), send
        )
        items = value.get(title)
        if not isinstance(items, list) or len(items) != size:
            raise ProviderError("本机模型返回的镜头数与指定数量不符。")
        if not shooting:
            return value
        for number, item in enumerate(items, start_at + 1):
            title_text = item.get("title", "")
            if re.fullmatch(
                r"(?:镜头|分镜|shot|scene)\s*[#第]?\s*[0-9一二三四五六七八九十]+",
                title_text,
                re.I,
            ):
                subject = item["description"].split("。", 1)[0].strip()[:20]
                item["title"] = f"{number:02d} · {subject}"
        answer.extend(items)
    return {"shots": answer}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Framehouse 离线模型")
    parser.add_argument("action", choices=["install", "status", "start", "stop"])
    try:
        action = parser.parse_args().action
        result = {"install": install, "start": start, "stop": stop, "status": info}[
            action
        ]()
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (Problem, OSError, subprocess.SubprocessError) as exc:
        sys.exit(str(exc))
