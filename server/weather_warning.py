"""天气预警（和风天气统一源）：凭据管理、出站 ACL 映射、语言分桶缓存与健康状态。

- 凭据：管理端保存值（data/qweather_credentials.json）> 环境变量 > 未配置（qweather_credential_source 枚举）。
  认证方式二选一（qweather_auth_type）：apikey（X-QW-Api-Key 请求头；env QWEATHER_KEY + QWEATHER_API_HOST）
  或 jwt（Ed25519 签发 Authorization: Bearer；env QWEATHER_JWT_KID/QWEATHER_JWT_ISS/QWEATHER_JWT_SUB/
  QWEATHER_JWT_PRIVATE_KEY + QWEATHER_API_HOST）。
- 出站：URL 只由已校验 Host + 固定路径 + 数值坐标 + 枚举 lang 拼装，https 且不跟随重定向，
  凭据只放请求头，不进 URL/日志/异常信息。
- 缓存：按语言 zh / en 分桶（内存态），成功整份替换、失败保旧；en 懒启用，未成功前回退 zh 原文。
- 健康：以 zh 桶为准；未配置 enabled=false，不发起请求。
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import requests

log = logging.getLogger(__name__)

CREDENTIAL_FILENAME = "qweather_credentials.json"
KEYPAIR_FILENAME = "qweather_jwt_keypair.json"
HOST_RE = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.){1,3}qweatherapi\.com$")
KEY_MAX = 128
HOST_MAX = 253
MAX_ITEMS = 10
DEFAULT_TIMEOUT_S = 8.0

AUTH_APIKEY = "apikey"
AUTH_JWT = "jwt"
AUTH_TYPES = (AUTH_APIKEY, AUTH_JWT)
KID_MAX = 64
SUB_MAX = 64
ISS_RE = re.compile(r"^Q[A-Za-z0-9]{9}$")
JWT_TTL_S = 900  # token 有效期（秒），远小于和风上限 24h
JWT_SKEW_S = 30  # iat 提前量
JWT_RENEW_MARGIN_S = 60  # 到期前多少秒开始重签

LEVEL_ZH = {"blue": "蓝色", "yellow": "黄色", "orange": "橙色", "red": "红色"}  # 标题/页眉色名（「大风橙色预警」）
LEVEL_EN = {"blue": "Blue", "yellow": "Yellow", "orange": "Orange", "red": "Red"}
LEVEL_RANK = {"blue": 0, "yellow": 1, "orange": 2, "red": 3}
_LANG_PARAM = {"zh": "zh-hans", "en": "en"}

ERR_AUTH = "和风凭据无效，请检查 KEY / JWT 凭据与 API Host"
ERR_RATE = "和风接口请求过于频繁"
ERR_CONN = "和风预警接口连接失败"
ERR_PARSE = "和风预警数据解析失败"
ERR_HOST = "和风 API Host 无效"
MSG_KEY_INVALID = "KEY 须为 1–128 位可见字符"
MSG_HOST_INVALID = "API Host 须为和风专属域名（*.qweatherapi.com）"
MSG_BODY_INVALID = "请求体须为不超过 2048 字节的 JSON 对象"
MSG_AUTH_TYPE_INVALID = "认证方式须为 API KEY 或 JWT"
MSG_KID_INVALID = "凭据 ID 须为 1–64 位可见字符"
MSG_ISS_INVALID = "开发者 ID 须为 Q 开头的 10 位字符"
MSG_SUB_INVALID = "项目 ID 须为 1–64 位可见字符"
MSG_PRIVATE_KEY_INVALID = "私钥须为 Ed25519 PEM 私钥"
MSG_PRIVATE_KEY_MISSING = "请先生成密钥对或粘贴 Ed25519 私钥"


class CredentialError(Exception):
    """凭据保存失败（校验失败 400 / 落盘失败 500）。消息与 details 不含 KEY。"""

    def __init__(self, code: str, message: str, details: list[dict] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or []


def _detail(field: str, message: str) -> dict:
    return {"field": field, "code": "QWEATHER_CREDENTIAL_INVALID", "message": message}


def _empty_bucket() -> dict:
    return {"items": [], "ok": False, "attempted": False, "at": None, "error": "", "succeeded": False}


_lock = threading.Lock()
_path: Path | None = None
_saved: dict | None = None
_buckets: dict[str, dict] = {"zh": _empty_bucket(), "en": _empty_bucket()}
_requested_langs: set[str] = set()
_env_warned_host: str = ""


def _reset_buckets_locked() -> None:
    _buckets["zh"] = _empty_bucket()
    _buckets["en"] = _empty_bucket()


def _credential_path() -> Path:
    if _path is not None:
        return _path
    from server.settings import settings_path

    return settings_path().with_name(CREDENTIAL_FILENAME)


def _keypair_path() -> Path:
    return _credential_path().with_name(KEYPAIR_FILENAME)


def _derive_public_key(private_pem: str) -> str | None:
    """由 Ed25519 私钥 PEM 推导公钥 PEM（给和风控制台上传用）。"""
    try:
        from cryptography.hazmat.primitives import serialization

        key = serialization.load_pem_private_key(private_pem.encode("utf-8"), password=None)
        public_pem = key.public_key().public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        return public_pem.decode("ascii").strip()
    except Exception:
        return None


def _load_keypair() -> dict | None:
    """读取当前 JWT 密钥对文件（不存在/损坏返回 None）。"""
    try:
        raw = json.loads(_keypair_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict):
        return None
    pem = _valid_pem(raw.get("private_key"))
    if not pem:
        return None
    public_pem = _derive_public_key(pem)
    if not public_pem:
        return None
    return {"private_key": pem, "public_key": public_pem}


def _write_keypair(private_pem: str) -> dict:
    public_pem = _derive_public_key(private_pem)
    if not public_pem:
        raise CredentialError("QWEATHER_CREDENTIAL_INVALID", "凭据校验失败", [_detail("private_key", MSG_PRIVATE_KEY_INVALID)])
    path = _keypair_path()
    raw = (json.dumps({"private_key": private_pem, "public_key": public_pem}, ensure_ascii=False) + "\n").encode("utf-8")
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(raw)
        os.replace(tmp, path)
    except Exception as exc:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        log.warning("和风 JWT 密钥写入失败: %s", type(exc).__name__)
        raise CredentialError("QWEATHER_CREDENTIAL_IO_FAILED", "凭据写入失败，未改动", []) from exc
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return {"private_key": private_pem, "public_key": public_pem}


def generate_keypair() -> dict:
    """生成新的 Ed25519 密钥对并落盘（私钥留服务器；返回公钥供复制到和风控制台）。"""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    private_key = Ed25519PrivateKey.generate()
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii").strip()
    with _lock:
        pair = _write_keypair(private_pem)
    return {"public_key": pair["public_key"]}


def _normalize_host(raw: object) -> str | None:
    """规范化裸主机名并校验和风专属域：去空白、去 https:// 前缀、转小写、去末尾点、≤253 且匹配正则。"""
    if not isinstance(raw, str):
        return None
    host = raw.strip()
    if host[:8].lower() == "https://":
        host = host[8:]
    host = host.lower().rstrip(".")
    if not host or len(host) > HOST_MAX or not HOST_RE.match(host):
        return None
    return host


def _valid_visible(raw: object, max_len: int) -> str | None:
    """去首尾空白后 1..max_len 字符且仅可见 ASCII（\x21-\x7e，禁空白/换行/控制字符）。"""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not 1 <= len(text) <= max_len:
        return None
    if any(not (0x21 <= ord(ch) <= 0x7E) for ch in text):
        return None
    return text


def _valid_key(raw: object) -> str | None:
    return _valid_visible(raw, KEY_MAX)


def _valid_kid(raw: object) -> str | None:
    return _valid_visible(raw, KID_MAX)


def _valid_sub(raw: object) -> str | None:
    return _valid_visible(raw, SUB_MAX)


def _valid_iss(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    return text if ISS_RE.match(text) else None


def _valid_pem(raw: object) -> str | None:
    """校验 Ed25519 私钥 PEM；返回去首尾空白的 PEM 文本（失败 None）。"""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if "BEGIN" not in text or "END" not in text:
        return None
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

        key = serialization.load_pem_private_key(text.encode("utf-8"), password=None)
    except Exception:
        return None
    if not isinstance(key, Ed25519PrivateKey):
        return None
    return text


def _load_saved(path: Path) -> dict | None:
    try:
        raw_text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        log.warning("和风凭据文件不可读，按未配置处理: %s", type(exc).__name__)
        return None
    try:
        raw = json.loads(raw_text)
    except ValueError:
        log.warning("和风凭据文件损坏，按未配置处理: %s", path.name)
        return None
    if not isinstance(raw, dict):
        log.warning("和风凭据文件结构异常，按未配置处理: %s", path.name)
        return None
    auth_type = raw.get("auth_type")
    if auth_type in (None, ""):
        auth_type = AUTH_APIKEY  # 旧文件无 auth_type → 按 API KEY
    clean_host = _normalize_host(raw.get("api_host"))
    if auth_type == AUTH_JWT:
        clean_kid = _valid_kid(raw.get("kid"))
        clean_iss = _valid_iss(raw.get("iss"))
        clean_sub = _valid_sub(raw.get("sub"))
        clean_pem = _valid_pem(raw.get("private_key"))
        if not (clean_host and clean_kid and clean_iss and clean_sub and clean_pem):
            log.warning("和风 JWT 凭据文件不完整或无效，按未配置处理: %s", path.name)
            return None
        return {
            "auth_type": AUTH_JWT,
            "kid": clean_kid,
            "iss": clean_iss,
            "sub": clean_sub,
            "private_key": clean_pem,
            "api_host": clean_host,
        }
    if auth_type != AUTH_APIKEY:
        log.warning("和风凭据文件认证方式未知，按未配置处理: %s", path.name)
        return None
    key = raw.get("key")
    if not isinstance(key, str) or not isinstance(raw.get("api_host"), str):
        log.warning("和风凭据文件字段类型异常，按未配置处理: %s", path.name)
        return None
    clean_key = key.strip()
    if not clean_key or not clean_host:
        log.warning("和风凭据文件内容不完整或 Host 无效，按未配置处理: %s", path.name)
        return None
    return {"auth_type": AUTH_APIKEY, "key": clean_key, "api_host": clean_host}


def _env_jwt_credentials(host: str) -> dict | None:
    kid = _valid_kid(os.environ.get("QWEATHER_JWT_KID", ""))
    iss = _valid_iss(os.environ.get("QWEATHER_JWT_ISS", ""))
    sub = _valid_sub(os.environ.get("QWEATHER_JWT_SUB", ""))
    raw_pem = os.environ.get("QWEATHER_JWT_PRIVATE_KEY", "")
    pem = _valid_pem(raw_pem.replace("\\n", "\n")) if raw_pem else None
    if not (kid and iss and sub and pem):
        return None
    return {"auth_type": AUTH_JWT, "kid": kid, "iss": iss, "sub": sub, "private_key": pem, "api_host": host}


def _env_credentials() -> dict | None:
    global _env_warned_host
    host_raw = os.environ.get("QWEATHER_API_HOST", "").strip()
    if not host_raw:
        return None
    host = _normalize_host(host_raw)
    if not host:
        if _env_warned_host != host_raw:
            _env_warned_host = host_raw
            log.warning("环境变量 QWEATHER_API_HOST 无效，按未配置处理")
        return None
    key = os.environ.get("QWEATHER_KEY", "").strip()
    if key:
        return {"auth_type": AUTH_APIKEY, "key": key, "api_host": host}
    return _env_jwt_credentials(host)


def init(path: Path) -> None:
    """注入凭据文件路径并尝试载入（坏文件即弃、记日志）；同时清空语言桶与请求标记。"""
    global _path, _saved, _env_warned_host
    with _lock:
        _path = Path(path)
        _saved = _load_saved(_path)
        _reset_buckets_locked()
        _requested_langs.clear()
        _env_warned_host = ""


def _has_complete_saved(saved: dict | None) -> bool:
    if not saved or not saved.get("api_host"):
        return False
    if saved.get("auth_type") == AUTH_JWT:
        return bool(saved.get("kid") and saved.get("iss") and saved.get("sub") and saved.get("private_key"))
    return bool(saved.get("key"))


def resolve_credentials() -> dict | None:
    """按 saved > env 返回凭据 dict（含 auth_type / api_host / key 或 kid+iss+sub+private_key）。"""
    with _lock:
        saved = dict(_saved) if _saved else None
    if _has_complete_saved(saved):
        return saved
    return _env_credentials()


def _status_of(creds: dict | None, source: str) -> dict:
    status = {
        "credential_source": source,
        "auth_type": "",
        "api_host": "",
        "has_key": False,
        "has_private_key": False,
        "kid": "",
        "iss": "",
        "sub": "",
        "public_key": "",
    }
    if creds:
        status["auth_type"] = creds.get("auth_type") or AUTH_APIKEY
        status["api_host"] = creds.get("api_host") or ""
        if status["auth_type"] == AUTH_JWT:
            status["has_private_key"] = bool(creds.get("private_key"))
            status["kid"] = creds.get("kid") or ""
            status["iss"] = creds.get("iss") or ""
            status["sub"] = creds.get("sub") or ""
        else:
            status["has_key"] = bool(creds.get("key"))
    keypair = _load_keypair()
    if keypair:
        status["public_key"] = keypair["public_key"]
    elif creds and creds.get("auth_type") == AUTH_JWT and creds.get("private_key"):
        status["public_key"] = _derive_public_key(creds["private_key"]) or ""
    return status


def credentials_status() -> dict:
    """凭据状态（不回显 KEY / 私钥）；credential_source 取 qweather_credential_source 枚举。"""
    with _lock:
        saved = dict(_saved) if _saved else None
    if _has_complete_saved(saved):
        return _status_of(saved, "saved")
    env = _env_credentials()
    if env:
        return _status_of(env, "env")
    return _status_of(None, "none")


def validate_credentials(key: object, api_host: object, has_saved_key: bool) -> list[dict]:
    """API KEY 纯校验：返回 details 列表（空列表=通过）；不落盘、不改内存。"""
    details: list[dict] = []
    keep_key = bool(has_saved_key) and (key is None or (isinstance(key, str) and key.strip() == ""))
    if not keep_key and _valid_key(key) is None:
        details.append(_detail("key", MSG_KEY_INVALID))
    if _normalize_host(api_host) is None:
        details.append(_detail("api_host", MSG_HOST_INVALID))
    return details


def validate_jwt_credentials(
    kid: object,
    iss: object,
    sub: object,
    private_key: object,
    api_host: object,
    has_saved_private_key: bool,
) -> list[dict]:
    """JWT 纯校验：kid/iss/sub 必填（非机密，回显预填）；私钥留空且已有可用私钥（已保存或已生成密钥对）时沿用。"""
    details: list[dict] = []
    if _valid_kid(kid) is None:
        details.append(_detail("kid", MSG_KID_INVALID))
    if _valid_iss(iss) is None:
        details.append(_detail("iss", MSG_ISS_INVALID))
    if _valid_sub(sub) is None:
        details.append(_detail("sub", MSG_SUB_INVALID))
    blank = private_key is None or (isinstance(private_key, str) and private_key.strip() == "")
    keep_pem = bool(has_saved_private_key) and blank
    if not keep_pem and _valid_pem(private_key) is None:
        details.append(_detail("private_key", MSG_PRIVATE_KEY_MISSING if blank else MSG_PRIVATE_KEY_INVALID))
    if _normalize_host(api_host) is None:
        details.append(_detail("api_host", MSG_HOST_INVALID))
    return details


def _normalize_auth_type(raw: object) -> str | None:
    if raw is None or (isinstance(raw, str) and raw.strip() == ""):
        return AUTH_APIKEY
    if isinstance(raw, str):
        value = raw.strip().lower()
        if value in AUTH_TYPES:
            return value
    return None


def save_credentials(
    key: object = None,
    api_host: object = None,
    *,
    auth_type: object = None,
    kid: object = None,
    iss: object = None,
    sub: object = None,
    private_key: object = None,
) -> dict:
    """校验 → 规范化 → 原子写凭据文件 → 热替换内存；返回 credentials_status()。"""
    global _saved
    with _lock:
        auth = _normalize_auth_type(auth_type)
        if auth is None:
            raise CredentialError("QWEATHER_CREDENTIAL_INVALID", "凭据校验失败", [_detail("auth_type", MSG_AUTH_TYPE_INVALID)])
        if auth == AUTH_JWT:
            saved_jwt_pem = _saved["private_key"] if (_saved and _saved.get("auth_type") == AUTH_JWT and _saved.get("private_key")) else ""
            keypair = _load_keypair()
            fallback_pem = keypair["private_key"] if keypair else saved_jwt_pem
            details = validate_jwt_credentials(kid, iss, sub, private_key, api_host, bool(fallback_pem))
            if details:
                raise CredentialError("QWEATHER_CREDENTIAL_INVALID", "凭据校验失败", details)
            blank = private_key is None or (isinstance(private_key, str) and private_key.strip() == "")
            new_pem = fallback_pem if blank else (_valid_pem(private_key) or "")
            if not new_pem:
                raise CredentialError("QWEATHER_CREDENTIAL_INVALID", "凭据校验失败", [_detail("private_key", MSG_PRIVATE_KEY_MISSING)])
            # 让「显示的公钥」始终与本次将保存的私钥一致（生成密钥对 → 填 kid/iss/sub → 保存）
            if not keypair or keypair.get("private_key") != new_pem:
                _write_keypair(new_pem)
            new_saved = {
                "auth_type": AUTH_JWT,
                "kid": _valid_kid(kid) or "",
                "iss": _valid_iss(iss) or "",
                "sub": _valid_sub(sub) or "",
                "private_key": new_pem,
                "api_host": _normalize_host(api_host) or "",
            }
        else:
            has_saved_key = bool(_saved and _saved.get("auth_type") != AUTH_JWT and _saved.get("key"))
            details = validate_credentials(key, api_host, has_saved_key)
            if details:
                raise CredentialError("QWEATHER_CREDENTIAL_INVALID", "凭据校验失败", details)
            if key is None or (isinstance(key, str) and key.strip() == ""):
                new_key = _saved["key"] if has_saved_key and _saved else ""
            else:
                new_key = _valid_key(key) or ""
            new_saved = {"auth_type": AUTH_APIKEY, "key": new_key, "api_host": _normalize_host(api_host) or ""}
        path = _credential_path()
        raw = (json.dumps(new_saved, ensure_ascii=False) + "\n").encode("utf-8")
        tmp = path.with_name(path.name + ".tmp")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_bytes(raw)
            os.replace(tmp, path)
        except Exception as exc:
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass
            log.warning("和风凭据写入失败: %s", type(exc).__name__)
            raise CredentialError("QWEATHER_CREDENTIAL_IO_FAILED", "凭据写入失败，未改动", []) from exc
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        _saved = new_saved
    return credentials_status()


def health() -> dict:
    """预警源健康状态：未配置 enabled=false；已配置以 zh 桶为准。"""
    if resolve_credentials() is None:
        return {"ok": False, "at": None, "error": "", "enabled": False}
    with _lock:
        zh = _buckets["zh"]
        ok = bool(zh["ok"])
        at = zh["at"]
        error = zh["error"] if not ok else ""
    return {"ok": ok, "at": at, "error": error, "enabled": True}


def reset_city() -> None:
    """城市变更：清空全部语言桶与成功标记（保留已请求语言集合）。"""
    with _lock:
        _reset_buckets_locked()


def note_language_requested(lang: str) -> bool:
    """记录进程内出现过的请求语言；返回是否首次请求（仅 en 有意义，zh 恒 False）。"""
    normalized = "en" if lang == "en" else "zh"
    with _lock:
        first = normalized not in _requested_langs
        _requested_langs.add(normalized)
        return bool(normalized == "en" and first)


def english_requested() -> bool:
    with _lock:
        return "en" in _requested_langs


def _parse_time(value: object, tz: ZoneInfo) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    try:
        return dt.astimezone(tz).isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return None


def _map_level(alert: dict) -> str:
    color = alert.get("color")
    code = color.get("code") if isinstance(color, dict) else None
    if isinstance(code, str):
        normalized = code.strip().lower()
        if normalized == "blue":
            return "blue"
        if normalized in ("yellow", "amber"):
            return "yellow"
        if normalized == "orange":
            return "orange"
        if normalized == "red":
            return "red"
    severity = alert.get("severity")
    level = severity.strip().lower() if isinstance(severity, str) else ""
    if level == "extreme":
        return "red"
    if level == "severe":
        return "orange"
    if level == "moderate":
        return "yellow"
    return "blue"


def parse_alerts(payload: object, tz_name: str, lang: str, now: datetime) -> list[dict]:
    """和风 alerts → 规范预警列表（映射/过滤/排序/截断）；纯函数，单测入口。"""
    english = lang == "en"
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = timezone.utc
    if now.tzinfo is None:
        now = now.replace(tzinfo=tz)
    alerts = payload.get("alerts") if isinstance(payload, dict) else None
    if not isinstance(alerts, list):
        return []
    merged: dict[str, dict] = {}
    for raw in alerts:
        if not isinstance(raw, dict):
            continue
        message = raw.get("messageType")
        if isinstance(message, dict):
            mcode = message.get("code")
            if isinstance(mcode, str) and mcode.strip().lower() == "cancel":
                continue
        raw_id = raw.get("id")
        if not isinstance(raw_id, str):
            continue
        alert_id = raw_id.strip()
        if not alert_id:
            continue
        level = _map_level(raw)
        event = raw.get("eventType")
        event_type = ""
        if isinstance(event, dict):
            name = event.get("name")
            code = event.get("code")
            if isinstance(name, str) and name.strip():
                event_type = name.strip()
            elif isinstance(code, str) and code.strip():
                event_type = code.strip()
        headline = raw.get("headline")
        title = headline.strip() if isinstance(headline, str) else ""
        if not title:
            if english:
                title = f"{LEVEL_EN[level]} warning"
            elif event_type:
                title = f"{event_type}{LEVEL_ZH[level]}预警"
            else:
                title = f"气象{LEVEL_ZH[level]}预警"
        start_at = None
        for field in ("effectiveTime", "onsetTime", "issuedTime"):
            start_at = _parse_time(raw.get(field), tz)
            if start_at is not None:
                break
        end_at = _parse_time(raw.get("expireTime"), tz)
        issued_at = _parse_time(raw.get("issuedTime"), tz)
        sender_name = raw.get("senderName")
        sender = sender_name.strip() if isinstance(sender_name, str) else ""
        merged[alert_id] = {
            "id": alert_id,
            "level": level,
            "type": event_type,
            "title": title,
            "start_at": start_at,
            "end_at": end_at,
            "sender": sender,
            "issued_at": issued_at,
        }
    items: list[dict] = []
    for item in merged.values():
        end_at = item["end_at"]
        if end_at is not None:
            try:
                if datetime.fromisoformat(end_at) <= now:
                    continue
            except ValueError:
                pass
        items.append(item)
    items.sort(
        key=lambda item: (
            -LEVEL_RANK[item["level"]],
            0 if item["start_at"] is not None else 1,
            item["start_at"] or "",
            item["id"],
        )
    )
    return items[:MAX_ITEMS]


_jwt_lock = threading.Lock()
_jwt_cache: dict = {"fingerprint": "", "token": "", "exp": 0}


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _jwt_fingerprint(creds: dict) -> str:
    material = "\n".join(str(creds.get(k) or "") for k in ("kid", "iss", "sub", "private_key"))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _sign_jwt(creds: dict, now_ts: float | None = None) -> tuple[str, int]:
    """Ed25519 签发 JWT：header {alg: EdDSA, kid}；payload {sub, iss, iat, exp}。返回 (token, exp)。"""
    from cryptography.hazmat.primitives import serialization

    private_key = serialization.load_pem_private_key(creds["private_key"].encode("utf-8"), password=None)
    now = int(now_ts if now_ts is not None else time.time())
    iat = now - JWT_SKEW_S
    exp = now + JWT_TTL_S
    header = {"alg": "EdDSA", "kid": creds["kid"]}
    payload = {"sub": creds["sub"], "iss": creds["iss"], "iat": iat, "exp": exp}
    head_b64 = _b64url(json.dumps(header, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    body_b64 = _b64url(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    signing_input = f"{head_b64}.{body_b64}".encode("ascii")
    signature = private_key.sign(signing_input)
    return f"{head_b64}.{body_b64}.{_b64url(signature)}", exp


def _jwt_token(creds: dict, now_ts: float | None = None) -> str | None:
    """带缓存的 JWT：同凭据在到期前复用；签发失败返回 None（调用方按凭据无效处理）。"""
    now = now_ts if now_ts is not None else time.time()
    fingerprint = _jwt_fingerprint(creds)
    with _jwt_lock:
        if _jwt_cache["fingerprint"] == fingerprint and _jwt_cache["exp"] - JWT_RENEW_MARGIN_S > now:
            return _jwt_cache["token"]
    try:
        token, exp = _sign_jwt(creds, now)
    except Exception as exc:
        log.warning("和风 JWT 签发失败: %s", type(exc).__name__)
        return None
    with _jwt_lock:
        _jwt_cache.update(fingerprint=fingerprint, token=token, exp=exp)
    return token


def _auth_headers(creds: dict, now_ts: float | None = None) -> dict | None:
    """认证凭据只放请求头：JWT → Authorization: Bearer；API KEY → X-QW-Api-Key。"""
    if creds.get("auth_type") == AUTH_JWT:
        token = _jwt_token(creds, now_ts)
        if not token:
            return None
        return {"Authorization": f"Bearer {token}"}
    return {"X-QW-Api-Key": str(creds.get("key") or "")}


def _fetch_lang(
    creds: dict,
    latitude: float,
    longitude: float,
    tz_name: str,
    lang: str,
    timeout: float,
    now: datetime,
) -> tuple[list[dict] | None, str]:
    """单次拉取单个语言桶：成功返回 (items, "")，失败返回 (None, 人话错误)。"""
    host = str(creds.get("api_host") or "")
    try:
        url = f"https://{host}/weatheralert/v1/current/{float(latitude):.2f}/{float(longitude):.2f}"
    except (TypeError, ValueError):
        return None, ERR_HOST
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != host or parts.port is not None or not HOST_RE.match(host):
        return None, ERR_HOST
    headers = _auth_headers(creds)
    if headers is None:
        return None, ERR_AUTH
    try:
        resp = requests.get(
            url,
            params={"lang": _LANG_PARAM.get(lang, "zh-hans")},
            headers=headers,
            timeout=timeout,
            allow_redirects=False,
        )
    except requests.RequestException as exc:
        log.warning("和风预警拉取连接失败 host=%s type=%s", host, type(exc).__name__)
        return None, ERR_CONN
    except Exception as exc:
        log.warning("和风预警拉取出错 host=%s type=%s", host, type(exc).__name__)
        return None, ERR_CONN
    status = getattr(resp, "status_code", 0)
    if status in (401, 403):
        log.warning("和风预警凭据被拒 host=%s status=%s", host, status)
        return None, ERR_AUTH
    if status == 429:
        log.warning("和风预警限流 host=%s status=%s", host, status)
        return None, ERR_RATE
    if not (200 <= status < 300):
        log.warning("和风预警接口返回异常 host=%s status=%s", host, status)
        return None, f"和风预警接口返回 {status}"
    try:
        data = resp.json()
    except Exception:
        log.warning("和风预警数据解析失败 host=%s", host)
        return None, ERR_PARSE
    if not isinstance(data, dict) or not isinstance(data.get("metadata"), dict) or not isinstance(data.get("alerts"), list):
        log.warning("和风预警数据解析失败 host=%s", host)
        return None, ERR_PARSE
    if data["metadata"].get("zeroResult") is True or data["alerts"] == []:
        return [], ""
    try:
        return parse_alerts(data, tz_name, lang, now), ""
    except Exception:
        log.warning("和风预警数据解析失败 host=%s", host)
        return None, ERR_PARSE


def refresh(latitude: float, longitude: float, tz_name: str, langs: list[str], timeout: float = DEFAULT_TIMEOUT_S) -> dict:
    """按语言桶拉取：成功整份替换该桶并清 error，失败保留旧桶并记 error；不持有网络锁。"""
    creds = resolve_credentials()
    if creds is None:
        with _lock:
            _reset_buckets_locked()
        return {"ok": False, "error": "", "configured": False}
    wanted = [lang for lang in ("zh", "en") if lang in (langs or [])]
    if not wanted:
        wanted = ["zh"]
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = timezone.utc
    results: dict[str, dict] = {}
    for lang in wanted:
        now = datetime.now(tz)
        items, error = _fetch_lang(creds, latitude, longitude, tz_name, lang, timeout, now)
        at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with _lock:
            bucket = _buckets[lang]
            bucket["attempted"] = True
            bucket["at"] = at
            if error:
                bucket["ok"] = False
                bucket["error"] = error
            else:
                bucket["items"] = items or []
                bucket["ok"] = True
                bucket["error"] = ""
                bucket["succeeded"] = True
        results[lang] = {"ok": not error, "error": error}
    primary = results.get("zh") or results.get(wanted[0])
    return {"ok": bool(primary["ok"]), "error": primary["error"], "configured": True}


def current(lang: str, now: datetime) -> list[dict]:
    """取该语言桶并做过期过滤；en 未成功前回退 zh 桶；未配置返回空列表。"""
    if resolve_credentials() is None:
        return []
    normalized = "en" if lang == "en" else "zh"
    with _lock:
        bucket = _buckets[normalized]
        if normalized == "en" and not bucket["succeeded"]:
            bucket = _buckets["zh"]
        items = list(bucket["items"])
    out: list[dict] = []
    for item in items:
        end_at = item.get("end_at")
        if end_at is not None:
            try:
                expiry = datetime.fromisoformat(end_at)
                reference = now if now.tzinfo is not None else now.replace(tzinfo=expiry.tzinfo)
                if expiry <= reference:
                    continue
            except (TypeError, ValueError):
                pass
        out.append(dict(item))
    return out
