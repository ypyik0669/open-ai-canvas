"""Server-side configuration and a narrow image generation adapter."""

import base64
import binascii
import ipaddress
import json
import os
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
import threading
from store import DATA, Problem


FIELDS = {
    "modelBase": "FRAMEHOUSE_MODEL_BASE_URL",
    "modelName": "FRAMEHOUSE_MODEL_NAME",
    "modelKey": "FRAMEHOUSE_MODEL_API_KEY",
    "imageBase": "FRAMEHOUSE_IMAGE_BASE_URL",
    "imageName": "FRAMEHOUSE_IMAGE_MODEL",
    "imageKey": "FRAMEHOUSE_IMAGE_API_KEY",
    "libtvKey": "LIBTV_ACCESS_KEY",
}
config_lock = threading.RLock()
inherited = {v: os.getenv(v, "") for v in FIELDS.values()}


def local(url):
    host = urlsplit(url).hostname
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host or "").is_loopback
    except ValueError:
        return False


def check_base(value):
    try:
        u = urlsplit(value)
        _ = u.port
        if (
            u.hostname
            and not (u.username or u.password or u.query or u.fragment)
            and (u.scheme == "https" or (u.scheme == "http" and local(value)))
        ):
            return value.rstrip("/")
    except ValueError:
        pass
    raise Problem("模型地址须为 HTTPS 地址，或本机的 HTTP 地址。")


def read_saved():
    path = DATA / "settings.json"
    return json.loads(path.read_text()) if path.exists() else {}


def apply(values):
    for field, env in FIELDS.items():
        val = values.get(field, inherited[env])
        if val:
            os.environ[env] = val
        else:
            os.environ.pop(env, None)

    if values.get("localMode"):
        from local_model import info

        sidecar = info()
        for field, v in (
            ("modelBase", sidecar.get("url", "")),
            ("modelName", sidecar.get("model", "")),
            ("modelKey", ""),
        ):
            os.environ[FIELDS[field]] = v if sidecar.get("active") else ""


def persist(values):
    with tempfile.NamedTemporaryFile(
        mode="w", dir=DATA, delete=False, encoding="utf8"
    ) as file:
        json.dump(values, file)
        tmp = file.name
    os.chmod(tmp, 0o600)
    os.replace(tmp, DATA / "settings.json")


def local_mode(enable):
    import local_model

    with config_lock:
        if enable:
            local_model.start()
        else:
            local_model.stop()
        values = read_saved()
        values["localMode"] = enable
        persist(values)
        apply(values)
    return status()


def configure(payload):
    with config_lock:
        values = read_saved()
        for family in ("model", "image"):
            k = family + "Base"
            if (
                k in payload
                and str(payload[k]).rstrip("/")
                != values.get(k, inherited[FIELDS[k]]).rstrip("/")
                and not payload.get(family + "Key")
            ):
                values[family + "Key"] = ""
        for field, env in FIELDS.items():
            if field not in payload:
                continue
            value = str(payload[field] or "").strip()
            if len(value) > 3000:
                raise Problem("设置字段过长。")
            if field.endswith("Base") and value:
                value = check_base(value)
            values[field] = value
        persist(values)
        apply(values)


def status():
    import engine, shutil

    b = os.getenv("FRAMEHOUSE_IMAGE_BASE_URL", "")
    ready = bool(
        b
        and os.getenv("FRAMEHOUSE_IMAGE_MODEL")
        and (os.getenv("FRAMEHOUSE_IMAGE_API_KEY") or local(b))
    )
    values = read_saved()
    config = {
        k: bool(values.get(k, inherited[v]))
        if k.endswith("Key")
        else values.get(k, inherited[v])
        for k, v in FIELDS.items()
    }
    import local_model

    sidecar = local_model.info()
    sidecar["selected"] = bool(values.get("localMode"))
    return dict(
        localModel=sidecar,
        model=engine.model_ready() and (not sidecar["selected"] or sidecar["active"]),
        image=ready,
        libtv=engine.libtv_ready(),
        ffmpeg=bool(shutil.which("ffmpeg") and shutil.which("ffprobe")),
        config=config,
    )


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def generate_image(prompt):
    from media import ingest

    if not status()["image"]:
        raise Problem("请先在模型设置中配置图像接口与模型名称。", 409)
    with config_lock:
        base = os.environ["FRAMEHOUSE_IMAGE_BASE_URL"]
        model = os.environ["FRAMEHOUSE_IMAGE_MODEL"]
        key = os.getenv("FRAMEHOUSE_IMAGE_API_KEY", "")
    body = dict(model=model, prompt=prompt, n=1, size="1024x1024")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    req = Request(
        check_base(base) + "/images/generations",
        data=json.dumps(body).encode(),
        headers=headers,
    )
    try:
        with build_opener(NoRedirect()).open(req, timeout=210) as res:
            raw = res.read(45 * 1024 * 1024 + 1)
            if len(raw) > 45 * 1024 * 1024:
                raise Problem("图像响应过大。", 502)
            item = json.loads(raw)["data"][0]
        if not item.get("b64_json"):
            raise Problem(
                "图像接口需要返回 b64_json 格式，请检查供应商的输出设置。", 502
            )
        blob = base64.b64decode(item["b64_json"], validate=True)
        ext = (
            "jpg"
            if blob.startswith(b"\xff\xd8")
            else ("webp" if blob.startswith(b"RIFF") else "png")
        )
        return ingest("生成分镜." + ext, blob, "模型生成")
    except HTTPError as e:
        raise Problem(f"图像服务返回 HTTP {e.code}，请检查模型配置、密钥及额度。", 502)
    except (URLError, TimeoutError, ValueError, KeyError, IndexError, binascii.Error):
        raise Problem("图像接口未返回可读取的图片。", 502)


def import_result(url):
    """Import only an official output already returned for this project."""
    from pathlib import Path
    from media import FORMATS, ingest

    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc != "libtv-res.liblib.art":
        raise Problem("生成物地址不在官方素材域名下。")
    suffix = Path(parsed.path).suffix.lower().lstrip(".")
    if suffix not in FORMATS:
        raise Problem("生成物格式暂不支持。")
    limit = 128 * 1024 * 1024
    try:
        with build_opener(NoRedirect()).open(
            Request(url, headers={"Accept": "*/*"}), timeout=90
        ) as response:
            blob = response.read(limit + 1)
        if len(blob) > limit:
            raise Problem("单个远端生成物最多可导入 128 MB。")
        return ingest("LibTV 生成物." + suffix, blob, "LibTV 会话")
    except (HTTPError, URLError, TimeoutError):
        raise Problem("官方生成物暂时无法下载，请重新查询作品链接。", 502)
