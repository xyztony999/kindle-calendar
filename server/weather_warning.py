"""天气预警（和风天气统一源）：凭据管理、出站 ACL 映射、语言分桶缓存与健康状态。

- 凭据：管理端保存值（data/qweather_credentials.json）> 环境变量 QWEATHER_KEY /
  QWEATHER_API_HOST > 未配置（qweather_credential_source 枚举）。
- 出站：URL 只由已校验 Host + 固定路径 + 数值坐标 + 枚举 lang 拼装，https 且不跟随重定向，
  KEY 只放请求头 X-QW-Api-Key，不进 URL/日志/异常信息。
- 缓存：按语言 zh / en 分桶（内存态），成功整份替换、失败保旧；en 懒启用，未成功前回退 zh 原文。
- 健康：以 zh 桶为准；未配置 enabled=false，不发起请求。
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import requests

log = logging.getLogger(__name__)

CREDENTIAL_FILENAME = "qweather_credentials.json"
HOST_RE = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.){1,3}qweatherapi\.com$")
KEY_MAX = 128
HOST_MAX = 253
MAX_ITEMS = 10
DEFAULT_TIMEOUT_S = 8.0

LEVEL_ZH = {"blue": "蓝色", "yellow": "黄色", "orange": "橙色", "red": "红色"}  # 标题/页眉色名（「大风橙色预警」）
LEVEL_EN = {"blue": "Blue", "yellow": "Yellow", "orange": "Orange", "red": "Red"}
LEVEL_RANK = {"blue": 0, "yellow": 1, "orange": 2, "red": 3}
_LANG_PARAM = {"zh": "zh-hans", "en": "en"}

ERR_AUTH = "和风凭据无效，请检查 KEY 与 API Host"
ERR_RATE = "和风接口请求过于频繁"
ERR_CONN = "和风预警接口连接失败"
ERR_PARSE = "和风预警数据解析失败"
ERR_HOST = "和风 API Host 无效"
MSG_KEY_INVALID = "KEY 须为 1–128 位可见字符"
MSG_HOST_INVALID = "API Host 须为和风专属域名（*.qweatherapi.com）"
MSG_BODY_INVALID = "请求体须为不超过 2048 字节的 JSON 对象"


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


def _valid_key(raw: object) -> str | None:
    """KEY 去首尾空白后 1–128 字符且仅可见 ASCII（\x21-\x7e，禁空白/换行/控制字符）。"""
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not 1 <= len(text) <= KEY_MAX:
        return None
    if any(not (0x21 <= ord(ch) <= 0x7E) for ch in text):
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
    key = raw.get("key")
    host = raw.get("api_host")
    if not isinstance(key, str) or not isinstance(host, str):
        log.warning("和风凭据文件字段类型异常，按未配置处理: %s", path.name)
        return None
    clean_key = key.strip()
    clean_host = _normalize_host(host)
    if not clean_key or not clean_host:
        log.warning("和风凭据文件内容不完整或 Host 无效，按未配置处理: %s", path.name)
        return None
    return {"key": clean_key, "api_host": clean_host}


def _env_credentials() -> dict | None:
    global _env_warned_host
    key = os.environ.get("QWEATHER_KEY", "").strip()
    host_raw = os.environ.get("QWEATHER_API_HOST", "").strip()
    if not key or not host_raw:
        return None
    host = _normalize_host(host_raw)
    if not host:
        if _env_warned_host != host_raw:
            _env_warned_host = host_raw
            log.warning("环境变量 QWEATHER_API_HOST 无效，按未配置处理")
        return None
    return {"key": key, "api_host": host}


def init(path: Path) -> None:
    """注入凭据文件路径并尝试载入（坏文件即弃、记日志）；同时清空语言桶与请求标记。"""
    global _path, _saved, _env_warned_host
    with _lock:
        _path = Path(path)
        _saved = _load_saved(_path)
        _reset_buckets_locked()
        _requested_langs.clear()
        _env_warned_host = ""


def resolve_credentials() -> tuple[str, str] | None:
    """按 saved > env 返回 (key, api_host)；两者须齐备且 Host 通过校验，否则 None。"""
    with _lock:
        saved = dict(_saved) if _saved else None
    if saved and saved.get("key") and saved.get("api_host"):
        return saved["key"], saved["api_host"]
    env = _env_credentials()
    if env:
        return env["key"], env["api_host"]
    return None


def credentials_status() -> dict:
    """凭据状态（不回显 KEY）；credential_source 取 qweather_credential_source 枚举。"""
    with _lock:
        saved = dict(_saved) if _saved else None
    if saved and saved.get("key") and saved.get("api_host"):
        return {"credential_source": "saved", "has_key": True, "api_host": saved["api_host"]}
    env = _env_credentials()
    if env:
        return {"credential_source": "env", "has_key": True, "api_host": env["api_host"]}
    return {"credential_source": "none", "has_key": False, "api_host": ""}


def validate_credentials(key: object, api_host: object, has_saved_key: bool) -> list[dict]:
    """纯校验：返回 details 列表（空列表=通过）；不落盘、不改内存。"""
    details: list[dict] = []
    keep_key = bool(has_saved_key) and (key is None or (isinstance(key, str) and key.strip() == ""))
    if not keep_key and _valid_key(key) is None:
        details.append(_detail("key", MSG_KEY_INVALID))
    if _normalize_host(api_host) is None:
        details.append(_detail("api_host", MSG_HOST_INVALID))
    return details


def save_credentials(key: object, api_host: object) -> dict:
    """校验 → 规范化 → 原子写凭据文件 → 热替换内存；返回 credentials_status()。"""
    global _saved
    with _lock:
        has_saved_key = bool(_saved and _saved.get("key"))
        details = validate_credentials(key, api_host, has_saved_key)
        if details:
            raise CredentialError("QWEATHER_CREDENTIAL_INVALID", "凭据校验失败", details)
        if key is None or (isinstance(key, str) and key.strip() == ""):
            new_key = _saved["key"] if _saved else ""
        else:
            new_key = _valid_key(key) or ""
        new_host = _normalize_host(api_host) or ""
        path = _credential_path()
        raw = (json.dumps({"key": new_key, "api_host": new_host}, ensure_ascii=False) + "\n").encode("utf-8")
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
        _saved = {"key": new_key, "api_host": new_host}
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


def _fetch_lang(
    key: str,
    host: str,
    latitude: float,
    longitude: float,
    tz_name: str,
    lang: str,
    timeout: float,
    now: datetime,
) -> tuple[list[dict] | None, str]:
    """单次拉取单个语言桶：成功返回 (items, "")，失败返回 (None, 人话错误)。"""
    try:
        url = f"https://{host}/weatheralert/v1/current/{float(latitude):.2f}/{float(longitude):.2f}"
    except (TypeError, ValueError):
        return None, ERR_HOST
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != host or parts.port is not None or not HOST_RE.match(host):
        return None, ERR_HOST
    try:
        resp = requests.get(
            url,
            params={"lang": _LANG_PARAM.get(lang, "zh-hans")},
            headers={"X-QW-Api-Key": key},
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
    key, host = creds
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
        items, error = _fetch_lang(key, host, latitude, longitude, tz_name, lang, timeout, now)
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
