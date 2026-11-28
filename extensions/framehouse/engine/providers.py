"""Optional server-side adapters. Credentials come from environment variables."""
import ipaddress
import json
import os
import re
from urllib import error, parse, request


class ProviderError(ValueError):
    pass


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _base(value):
    url = parse.urlsplit(value.strip())
    host = url.hostname or ""
    try:
        local = ipaddress.ip_address(host).is_loopback
    except ValueError:
        local = host.lower() == "localhost"
    if (url.scheme != "https" and not (url.scheme == "http" and local)) or not host:
        raise ProviderError("服务地址需要 HTTPS，本机回环服务也支持 HTTP。")
    if url.username or url.password or url.query or url.fragment:
        raise ProviderError("服务地址请只填写协议、主机与路径。")
    return value.strip().rstrip("/"), local


def _json_call(url, token, payload=None, timeout=60):
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = request.Request(url, data=data, headers=headers)
    try:
        with request.build_opener(_NoRedirect()).open(req, timeout=timeout) as response:
            raw = response.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ProviderError("上游返回结果过大。")
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ProviderError("上游响应缺少 JSON 对象。")
        return result
    except error.HTTPError as exc:
        raise ProviderError("上游服务返回 HTTP %d，请核对服务地址、权限、模型和余额。" % exc.code) from None
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ProviderError("无法读取上游服务响应（%s）。" % type(exc).__name__) from None


def model_settings():
    name = os.environ.get("FRAMEHOUSE_MODEL_NAME", "").strip()
    endpoint = os.environ.get("FRAMEHOUSE_MODEL_BASE_URL", "").strip()
    token = os.environ.get("FRAMEHOUSE_MODEL_API_KEY", "").strip()
    if not name or not endpoint:
        raise ProviderError("请设置 FRAMEHOUSE_MODEL_BASE_URL 和 FRAMEHOUSE_MODEL_NAME 后重启服务。")
    base, local = _base(endpoint)
    if not local and not token:
        raise ProviderError("联网模型需要服务端环境变量 FRAMEHOUSE_MODEL_API_KEY。")
    return base, name, token


def _model_json(system, inputs):
    base, name, token = model_settings()
    if name == "framehouse-qwen2.5-1.5b":
        import local_model
        if base == local_model.BASE:
            return local_model.storyboard_json(system, inputs,
                lambda payload: _json_call(base + "/chat/completions", token, payload, timeout=180))
    result = _json_call(base + "/chat/completions", token, {
        "model": name,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": json.dumps(inputs, ensure_ascii=False)}],
    }, timeout=120)
    try:
        body = result["choices"][0]["message"]["content"]
        if isinstance(body, list):
            body = "".join(p.get("text", "") for p in body if isinstance(p, dict))
        raw = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", body, flags=re.I)
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError()
        return value
    except (KeyError, IndexError, TypeError, ValueError):
        raise ProviderError("模型输出无法解析为 JSON 对象，请重试或更换模型。") from None


def model_outline(brief, count, duration, style):
    system = ("你是制片策划。阅读导演简报，明确叙事线、跨镜连续性约束与具体节拍。"
              "用一个 JSON 对象返回 treatment（总体拍法）、continuity（主体、光线、动作方向锁定规则）"
              "两个字符串和 beats（按顺序的具体画面字符串数组，长度等于镜头数）。"
              "保留委托中的事实，不随意增加演员或场景。")
    data = _model_json(system, {"brief": brief, "shot_count": count, "seconds": duration, "style": style})
    if not all(isinstance(data.get(k), str) and data[k].strip() for k in ("treatment", "continuity")):
        raise ProviderError("策划阶段缺少拍法或连续性说明。")
    beats = data.get("beats")
    if not isinstance(beats, list) or len(beats) != count or not all(isinstance(b, str) and b.strip() for b in beats):
        raise ProviderError("策划阶段返回的节拍数量或内容与简报不符。")
    return {"treatment": data["treatment"][:4000], "continuity": data["continuity"][:4000],
            "beats": [b[:2000] for b in beats]}


def model_shots(brief, count, duration, style, outline=None):
    directions = (
        "你是影视分镜导演。按用户简报输出一个 JSON 对象，其中 shots 数组含指定数量的镜头。"
        "每个镜头必须包含字符串 title、description（可见动作与构图）、camera（景别、焦段或运镜）、"
        "voiceover（旁白，无则空字符串）、prompt（独立可交给视频模型的调度提示）以及数值 duration（秒）。"
        "镜头须递进，保持人、物和空间的连续性，时长合计为指定片长。按简报使用中文或用户指定语言。"
    )
    inputs = {"brief": brief, "style": style, "shot_count": count, "total_seconds": duration}
    if outline:
        directions += "制片策划已给出拍法、连续性规则和逐镜节拍。将其落实到具体的动作、机位和提示词里。"
        inputs["approved_outline"] = outline
    shots = _model_json(directions, inputs).get("shots")
    if not isinstance(shots, list) or len(shots) != count:
        raise ProviderError("模型返回镜头数量不符合简报，请重试。")
    return shots


def libtv_available():
    return bool(os.environ.get("LIBTV_ACCESS_KEY", "").strip())


def libtv(path, payload=None):
    key = os.environ.get("LIBTV_ACCESS_KEY", "").strip()
    if not key:
        raise ProviderError("尚未设置 LIBTV_ACCESS_KEY。请在启动工作台的环境中配置后重启。")
    base, _ = _base(os.environ.get("FRAMEHOUSE_LIBTV_BASE_URL", "https://im.liblib.tv"))
    result = _json_call(base + path, key, payload, timeout=60)
    if not isinstance(result.get("data"), dict):
        raise ProviderError("LibTV 未返回预期的会话数据。请核对授权和项目状态。")
    return result["data"]


def libtv_submit(message, session_id=""):
    message = message.strip()
    if not message or len(message) > 32000:
        raise ProviderError("请提供 1 至 32000 字的生成要求。")
    payload = {"message": message}
    if session_id:
        payload["sessionId"] = _session_id(session_id)
    data = libtv("/openapi/session", payload)
    sid = data.get("sessionId")
    if not isinstance(sid, str) or not sid:
        raise ProviderError("LibTV 未提供会话编号，请先在平台确认作业，避免重复提交。")
    project_id = str(data.get("projectUuid") or "")
    project_url = "https://www.liblib.tv/canvas?projectId=" + parse.quote(project_id, safe="") if project_id else ""
    return {"sessionId": sid, "projectUuid": project_id, "projectUrl": project_url}


def _session_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", value):
        raise ProviderError("请填写 LibTV 返回的会话编号。")
    return value


def libtv_query(session_id, after=0):
    sid = _session_id(session_id)
    path = "/openapi/session/" + sid
    if after:
        path += "?afterSeq=" + str(max(0, int(after)))
    data = libtv(path)
    messages = data.get("messages")
    if not isinstance(messages, list):
        raise ProviderError("LibTV 会话响应缺少消息记录。")
    latest = ""
    results = []
    for item in messages:
        if not isinstance(item, dict) or item.get("role") != "assistant":
            continue
        content = item.get("content", "")
        latest = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
        for link in re.findall(r'https://libtv-res\.liblib\.art/[^\s"<>\]\[()]+', latest):
            link = link.rstrip(".,，。'")
            if link not in results:
                results.append(link)
    return {"sessionId": sid, "messageCount": len(messages), "latest": latest, "media": results}
