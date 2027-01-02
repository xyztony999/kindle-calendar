"""Web 管理端：口令会话、配置读写、城市搜索与设备状态。"""

from __future__ import annotations

import hashlib
import hmac
import io
import json
import logging
import os
import threading
import time
import zipfile
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import requests
from flask import Blueprint, Response, jsonify, render_template, request, session

from server.catalog import fetch_center_items
from server.layout import DESIGN, FIELD_DEFS, SYSTEM_WIDGETS, data_style_catalog, field_group, field_groups_catalog, field_kind, field_label, system_label, system_options_catalog
from server.locale import LANG_COOKIE, LANG_MAX_AGE, THEME_COOKIE, admin_ui, explicit_lang, translate_message, web_lang, web_theme
from server.settings import ACCEPTED_SCHEMAS, SETTINGS_MAX_BYTES, SettingsError, env_int, limits, settings_path
from server.storage import AssetError
from server import storage
from server import weather_warning

log = logging.getLogger(__name__)

CSRF_HEADER = "kindle-admin"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
GEOCODE_HOSTS = {"geocoding-api.open-meteo.com"}
GEOCODE_TIMEOUT_S = 6
GEOCODE_COUNT = 10


class GeocodeError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class LoginLimiter:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: dict[str, dict] = {}

    def retry_after(self, ip: str) -> int | None:
        with self._lock:
            return self._locked_for(ip)

    def fail(self, ip: str) -> int | None:
        threshold = max(1, env_int("ADMIN_LOCK_THRESHOLD", 5))
        seconds = max(1, env_int("ADMIN_LOCK_SECONDS", 900))
        with self._lock:
            locked = self._locked_for(ip)
            if locked is not None:
                return locked
            state = self._state.setdefault(ip, {"fails": 0, "until": 0.0})
            state["fails"] += 1
            if state["fails"] >= threshold:
                state["fails"] = 0
                state["until"] = time.time() + seconds
                return seconds
            return None

    def success(self, ip: str) -> None:
        with self._lock:
            self._state.pop(ip, None)

    def _locked_for(self, ip: str) -> int | None:
        state = self._state.get(ip)
        if not state:
            return None
        remain = state.get("until", 0.0) - time.time()
        if remain > 0:
            return max(1, int(remain + 0.999))
        return None


def _password() -> str:
    return os.environ.get("ADMIN_PASSWORD", "")


def _password_ok(given: str, expected: str) -> bool:
    actual = hashlib.sha256(given.encode("utf-8")).digest()
    wanted = hashlib.sha256(expected.encode("utf-8")).digest()
    return hmac.compare_digest(actual, wanted)


def _client_ip() -> str:
    return request.remote_addr or "unknown"


def _api_ok(data: dict, status: int = 200):
    resp = jsonify({"ok": True, "data": data})
    resp.status_code = status
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _request_lang() -> str:
    return web_lang(request.args.get("lang"), request.cookies.get(LANG_COOKIE), request.headers.get("Accept-Language"))


def _api_error(code: str, message: str, status: int, details: list | None = None):
    lang = _request_lang()
    localized = []
    for item in details or []:
        if isinstance(item, dict) and "message" in item:
            localized.append({**item, "message": translate_message(lang, str(item["message"]))})
        else:
            localized.append(item)
    resp = jsonify(
        {"ok": False, "error": {"code": code, "message": translate_message(lang, message), "details": localized}}
    )
    resp.status_code = status
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _csrf_ok() -> bool:
    return request.headers.get("X-Requested-With") == CSRF_HEADER


def search_places(query: str, lang: str = "zh") -> list[dict]:
    text = query.strip()
    if not text or len(text) > 50:
        raise GeocodeError("GEOCODE_QUERY_INVALID", "查询须为 1–50 字")
    parts = urlsplit(GEOCODE_URL)
    if parts.scheme != "https" or parts.hostname not in GEOCODE_HOSTS:
        raise GeocodeError("GEOCODE_UPSTREAM_FAILED", "搜索服务暂不可用，请手动填写")
    try:
        resp = requests.get(
            GEOCODE_URL,
            params={"name": text, "count": GEOCODE_COUNT, "language": "en" if lang == "en" else "zh", "format": "json"},
            timeout=GEOCODE_TIMEOUT_S,
            allow_redirects=False,
        )
        if resp.is_redirect or resp.status_code != 200:
            raise GeocodeError("GEOCODE_UPSTREAM_FAILED", "搜索服务暂不可用，请手动填写")
        payload = resp.json()
    except GeocodeError:
        raise
    except Exception as exc:
        log.warning("geocoding 失败: %s", exc)
        raise GeocodeError("GEOCODE_UPSTREAM_FAILED", "搜索服务暂不可用，请手动填写") from exc

    candidates = []
    for item in (payload.get("results") or [])[:GEOCODE_COUNT]:
        if not isinstance(item, dict):
            continue
        try:
            latitude = round(float(item["latitude"]), 4)
            longitude = round(float(item["longitude"]), 4)
        except (KeyError, TypeError, ValueError):
            continue
        candidates.append(
            {
                "name": item.get("name") or "",
                "admin1": item.get("admin1") or "",
                "country": item.get("country") or "",
                "latitude": latitude,
                "longitude": longitude,
                "timezone": item.get("timezone") or "",
            }
        )
    return candidates


def create_admin_blueprint(service) -> Blueprint:
    bp = Blueprint("admin", __name__, template_folder="templates")
    limiter = LoginLimiter()

    def enabled() -> bool:
        return bool(_password())

    def require_session():
        if not enabled():
            return _api_error("ADMIN_DISABLED", "管理端未启用，请设置 ADMIN_PASSWORD", 503)
        if not session.get("admin"):
            return _api_error("ADMIN_AUTH_REQUIRED", "请先登录", 401)
        return None

    def require_write():
        if not enabled():
            return _api_error("ADMIN_DISABLED", "管理端未启用，请设置 ADMIN_PASSWORD", 503)
        if not _csrf_ok():
            return _api_error("ADMIN_CSRF_REJECTED", "缺少防护头", 403)
        if not session.get("admin"):
            return _api_error("ADMIN_AUTH_REQUIRED", "请先登录", 401)
        return None

    def save_body(payload: dict, *, gc_assets: bool = True):
        current, _degraded, _version = service.store.current()
        old_keys = {item.get("key") for item in current.get("assets") or [] if item.get("key")}
        try:
            saved, version, changed, refreshed = service.store.save(payload, gc_assets=gc_assets)
        except SettingsError as exc:
            status = 500 if exc.code == "SETTINGS_IO_FAILED" else 400
            return _api_error(exc.code, exc.message, status, exc.details)
        if gc_assets:
            new_keys = {item.get("key") for item in saved.get("assets") or [] if item.get("key")}
            for key in old_keys - new_keys:
                storage.delete_object(key)
        return _api_ok(
            {
                "settings": saved,
                "settings_version": version,
                "location_changed": changed,
                "weather_refreshed": refreshed,
            }
        )

    @bp.get("/admin")
    def admin_page():
        if not enabled():
            boot = {"view": "disabled"}
            status = 503
        elif session.get("admin"):
            boot = {"view": "settings"}
            status = 200
        else:
            boot = {"view": "login"}
            status = 200
        lang = _request_lang()
        html = render_template("admin.html", boot=boot, ui=admin_ui(lang, web_theme(request.cookies.get(THEME_COOKIE))))
        resp = Response(html, status=status, mimetype="text/html; charset=utf-8")
        resp.headers["Cache-Control"] = "no-store"
        chosen = explicit_lang(request.args.get("lang"))
        if chosen:
            resp.set_cookie(
                LANG_COOKIE,
                chosen,
                max_age=LANG_MAX_AGE,
                path="/",
                samesite="Lax",
                httponly=True,
                secure=request.is_secure,
            )
        return resp

    @bp.post("/admin/api/login")
    def login():
        if not enabled():
            return _api_error("ADMIN_DISABLED", "管理端未启用，请设置 ADMIN_PASSWORD", 503)
        if not _csrf_ok():
            return _api_error("ADMIN_CSRF_REJECTED", "缺少防护头", 403)
        ip = _client_ip()
        locked = limiter.retry_after(ip)
        if locked is not None:
            return _api_error(
                "ADMIN_AUTH_LOCKED",
                "失败次数过多，请稍后再试",
                429,
                [{"retry_after_s": locked}],
            )
        body = request.get_json(silent=True) or {}
        password = body.get("password") if isinstance(body, dict) else None
        if not isinstance(password, str) or not _password_ok(password, _password()):
            retry = limiter.fail(ip)
            log.info("管理端登录失败 ip=%s", ip)
            if retry is not None:
                return _api_error(
                    "ADMIN_AUTH_LOCKED",
                    "失败次数过多，请稍后再试",
                    429,
                    [{"retry_after_s": retry}],
                )
            return _api_error("ADMIN_AUTH_INVALID", "口令错误", 401)
        limiter.success(ip)
        session.clear()
        session["admin"] = True
        session.permanent = True
        days = max(1, env_int("ADMIN_SESSION_DAYS", 7))
        expires = datetime.now(timezone.utc) + timedelta(days=days)
        log.info("管理端登录成功 ip=%s", ip)
        return _api_ok({"expires_at": expires.isoformat(timespec="seconds")})

    @bp.post("/admin/api/logout")
    def logout():
        blocked = require_write()
        if blocked:
            return blocked
        session.clear()
        return _api_ok({"ok": True})

    @bp.get("/admin/api/settings")
    def get_settings():
        blocked = require_session()
        if blocked:
            return blocked
        current, degraded, version = service.store.current()
        return _api_ok(
            {
                "settings": current,
                "settings_version": version,
                "degraded": degraded,
                "defaults": service.store.defaults(),
                "limits": limits(),
            }
        )

    @bp.post("/admin/api/settings/save")
    def save_settings():
        blocked = require_write()
        if blocked:
            return blocked
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return _api_error(
                "SETTINGS_VALIDATION_FAILED",
                "请求体须为 JSON 对象",
                400,
                [{"field": "", "code": "PAGES_SET_INVALID", "message": "请求体须为 JSON 对象"}],
            )
        return save_body(body)

    @bp.post("/admin/api/settings/reset")
    def reset_settings():
        blocked = require_write()
        if blocked:
            return blocked
        return save_body(service.store.defaults())

    @bp.get("/admin/api/settings/export")
    def export_settings():
        blocked = require_session()
        if blocked:
            return blocked
        current, _degraded, _version = service.store.current()
        try:
            day = datetime.now(ZoneInfo(current["location"]["timezone"])).strftime("%Y%m%d")
        except Exception:
            day = datetime.now(timezone.utc).strftime("%Y%m%d")
        raw = json.dumps(current, ensure_ascii=False, indent=2) + "\n"
        resp = Response(raw, mimetype="application/json; charset=utf-8")
        resp.headers["Content-Disposition"] = f'attachment; filename="kindle-calendar-settings-{day}.json"'
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @bp.post("/admin/api/settings/import")
    def import_settings():
        blocked = require_write()
        if blocked:
            return blocked
        upload = request.files.get("file")
        if upload is not None:
            raw = upload.read()
        else:
            raw = request.get_data(cache=False) or b""
        if len(raw) > SETTINGS_MAX_BYTES:
            return _api_error("SETTINGS_IMPORT_INVALID", "导入文件过大或不是受支持的配置", 400)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            return _api_error("SETTINGS_IMPORT_INVALID", "导入文件不是有效的 JSON", 400)
        if not isinstance(payload, dict) or payload.get("schema_version") not in ACCEPTED_SCHEMAS:
            return _api_error("SETTINGS_IMPORT_INVALID", "导入文件的 schema_version 不受支持", 400)
        return save_body(payload)

    @bp.get("/admin/api/geocode")
    def geocode():
        blocked = require_session()
        if blocked:
            return blocked
        try:
            candidates = search_places(request.args.get("q") or "", _request_lang())
        except GeocodeError as exc:
            status = 400 if exc.code == "GEOCODE_QUERY_INVALID" else 502
            return _api_error(exc.code, exc.message, status)
        return _api_ok({"candidates": candidates})

    @bp.get("/admin/api/device")
    def device_status():
        blocked = require_session()
        if blocked:
            return blocked
        return _api_ok(service.device_status())

    @bp.get("/admin/api/sources")
    def sources_health():
        blocked = require_session()
        if blocked:
            return blocked
        return _api_ok(service.sources_health())

    @bp.get("/admin/api/sources/history")
    def sources_history():
        blocked = require_session()
        if blocked:
            return blocked
        return _api_ok(service.sources_history())

    @bp.get("/admin/api/qweather-credentials")
    def qweather_credentials_get():
        blocked = require_session()
        if blocked:
            return blocked
        return _api_ok(weather_warning.credentials_status())

    @bp.post("/admin/api/qweather-credentials/keypair")
    def qweather_keypair_generate():
        blocked = require_write()
        if blocked:
            return blocked
        try:
            result = weather_warning.generate_keypair()
        except weather_warning.CredentialError as exc:
            status_code = 500 if exc.code == "QWEATHER_CREDENTIAL_IO_FAILED" else 400
            return _api_error(exc.code, exc.message, status_code, exc.details)
        return _api_ok(result)

    @bp.post("/admin/api/qweather-credentials")
    def qweather_credentials_save():
        blocked = require_write()
        if blocked:
            return blocked
        raw = request.get_data(cache=True) or b""
        body = None
        if len(raw) <= 2048:
            try:
                body = json.loads(raw.decode("utf-8"))
            except Exception:
                body = None
        if not isinstance(body, dict):
            return _api_error(
                "QWEATHER_CREDENTIAL_INVALID",
                weather_warning.MSG_BODY_INVALID,
                400,
                [{"field": "", "code": "QWEATHER_CREDENTIAL_INVALID", "message": weather_warning.MSG_BODY_INVALID}],
            )
        try:
            status = weather_warning.save_credentials(
                body.get("key"),
                body.get("api_host"),
                auth_type=body.get("auth_type"),
                kid=body.get("kid"),
                iss=body.get("iss"),
                sub=body.get("sub"),
                private_key=body.get("private_key"),
            )
        except weather_warning.CredentialError as exc:
            status_code = 500 if exc.code == "QWEATHER_CREDENTIAL_IO_FAILED" else 400
            return _api_error(exc.code, exc.message, status_code, exc.details)
        # 保存即生效：即时拉取（独立 try，失败不回滚保存）
        refreshed = False
        try:
            result = service.refresh_weather_warning(timeout=6.0)
            refreshed = bool(result.get("ok"))
        except Exception:
            log.warning("凭据保存后即时拉取天气预警失败")
        data = dict(status)
        data["refreshed"] = refreshed
        data["warning"] = weather_warning.health()
        return _api_ok(data)

    @bp.get("/admin/api/backup")
    def backup_download():
        blocked = require_session()
        if blocked:
            return blocked
        current, _degraded, _version = service.store.current()
        day = datetime.now(timezone.utc).strftime("%Y%m%d")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("settings.json", json.dumps(current, ensure_ascii=False, indent=2) + "\n")
            for name in ("quotes_library.json", "quotes_meta.json", "quotes_personal.json"):
                try:
                    zf.writestr(name, (settings_path().parent / name).read_bytes())
                except OSError:
                    pass  # 可选成员缺失时跳过（语料可用刷新重建，个人库可重传）
        resp = Response(buf.getvalue(), mimetype="application/zip")
        resp.headers["Content-Disposition"] = f'attachment; filename="kindle-calendar-backup-{day}.zip"'
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @bp.post("/admin/api/backup/restore")
    def backup_restore():
        blocked = require_write()
        if blocked:
            return blocked
        upload = request.files.get("file")
        if upload is None:
            return _api_error("BACKUP_INVALID", "未收到备份文件", 400)
        try:
            zf = zipfile.ZipFile(io.BytesIO(upload.read()))
            bad = zf.testzip()
            if bad is not None:
                raise ValueError(bad)
            names = set(zf.namelist())
        except Exception:
            return _api_error("BACKUP_INVALID", "备份文件不是有效的 zip", 400)
        allowed = {"settings.json", "quotes_library.json", "quotes_meta.json", "quotes_personal.json"}
        if not names <= allowed or "settings.json" not in names:
            return _api_error("BACKUP_INVALID", "备份成员不符（需含 settings.json，仅支持白名单成员）", 400)
        try:
            payload = json.loads(zf.read("settings.json").decode("utf-8"))
        except Exception:
            return _api_error("BACKUP_INVALID", "settings.json 不是有效的 JSON", 400)
        if not isinstance(payload, dict) or payload.get("schema_version") not in ACCEPTED_SCHEMAS:
            return _api_error("BACKUP_INVALID", "备份的 schema_version 不受支持", 400)
        from server import quotes as quotes_mod

        personal_cleaned = None
        if "quotes_personal.json" in names:
            # 与上传同一校验（V1–V6）；先验后写，非法成员不破坏任何现有文件
            try:
                personal_raw = json.loads(zf.read("quotes_personal.json").decode("utf-8"))
            except Exception:
                return _api_error("BACKUP_INVALID", "quotes_personal.json 不是有效的 JSON", 400)
            personal_details = quotes_mod.validate_personal(personal_raw)
            if personal_details:
                return _api_error("BACKUP_INVALID", "备份中的个人语录库不合规范", 400, personal_details)
            personal_cleaned = [
                {"text": str(item.get("text") or "").strip(), "from": str(item.get("from") or "").strip()}
                for item in personal_raw["quotes"]
            ]
        if "quotes_library.json" in names:
            try:
                library = json.loads(zf.read("quotes_library.json").decode("utf-8"))
                sentences = [s for s in (library.get("sentences") or []) if isinstance(s, dict) and (s.get("hitokoto") or "").strip()]
            except Exception:
                return _api_error("BACKUP_INVALID", "quotes_library.json 不是有效的 JSON", 400)
            if len(sentences) < 100:
                return _api_error("BACKUP_INVALID", "备份中的语料库条目过少，疑似损坏", 400)
            data_dir = settings_path().parent
            data_dir.mkdir(parents=True, exist_ok=True)
            tmp = data_dir / "quotes_library.json.tmp"
            tmp.write_bytes(zf.read("quotes_library.json"))
            os.replace(tmp, data_dir / "quotes_library.json")
            quotes_mod._library_sentences = None  # 下次选句重读 data/ 库
        if personal_cleaned is not None:
            try:
                quotes_mod.save_personal(personal_cleaned, datetime.now(timezone.utc).isoformat(timespec="seconds"))
            except OSError:
                return _api_error("BACKUP_INVALID", "个人语录库写入失败，未改动", 500)
        # 素材本体在 OSS（settings 仅存 id/key/content_type，key 原样恢复）；
        # gc_assets=False 防止恢复瞬间 presets 引用外的素材被 GC 连带删除 OSS 对象
        response = save_body(payload, gc_assets=False)
        if response.status_code != 200:
            return response
        body = response.get_json()
        if body and isinstance(body.get("data"), dict):
            body["data"]["restored_quotes"] = "quotes_library.json" in names
            body["data"]["restored_personal"] = personal_cleaned is not None
        return jsonify(body)

    @bp.post("/admin/api/quotes-refresh")
    def quotes_refresh():
        blocked = require_write()
        if blocked:
            return blocked
        from server import quotes as quotes_mod
        from threading import Thread

        if quotes_mod._library_refreshing.is_set():
            return _api_ok({"started": False, "running": True})

        def run() -> None:
            try:
                result = quotes_mod.refresh_library(force=True)
                if result.get("ok"):
                    log.info("语料库手动刷新完成: %d 条", result["count"])
                else:
                    log.warning("语料库手动刷新失败: %s", result.get("error"))
            except Exception as exc:
                log.warning("语料库手动刷新异常: %s", exc)

        Thread(target=run, daemon=True, name="quotes-library-refresh").start()
        return _api_ok({"started": True, "running": True})

    @bp.post("/admin/api/quotes-personal")
    def quotes_personal_upload():
        """个人语录库整份上传替换：V1–V6 整份校验逐条报错 → 原子写 + 热替换；不改 settings、不切 mode。"""
        blocked = require_write()
        if blocked:
            return blocked
        upload = request.files.get("file")
        if upload is None or not upload.filename:
            return _api_error("QUOTES_PERSONAL_INVALID", "未收到语录库文件", 400)
        from server import quotes as quotes_mod

        try:
            payload = json.loads(upload.read().decode("utf-8"))
        except Exception:
            return _api_error(
                "QUOTES_PERSONAL_INVALID",
                "个人语录库校验失败",
                400,
                [{"index": None, "field": "", "code": "QUOTES_PERSONAL_INVALID", "message": "文件不是有效的 JSON"}],
            )
        details = quotes_mod.validate_personal(payload)
        if details:
            return _api_error("QUOTES_PERSONAL_INVALID", "个人语录库校验失败", 400, details)
        cleaned = [
            {"text": str(item.get("text") or "").strip(), "from": str(item.get("from") or "").strip()}
            for item in payload["quotes"]
        ]
        uploaded_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        try:
            quotes_mod.save_personal(cleaned, uploaded_at)
        except OSError:
            return _api_error("QUOTES_PERSONAL_IO_FAILED", "个人语录库写入失败，未改动", 500)
        return _api_ok({"count": len(cleaned), "uploaded_at": uploaded_at})

    @bp.get("/admin/api/widget-catalog")
    def widget_catalog():
        blocked = require_session()
        if blocked:
            return blocked
        lang = _request_lang()
        current, _degraded, _version = service.store.current()
        system = [
            {
                "id": widget,
                "kind": "system",
                "source": "system",
                "review": "approved",
                "name": system_label(widget, lang),
                "w": DESIGN[widget][0],
                "h": DESIGN[widget][1],
                "placeable": True,
                "options": system_options_catalog(widget, lang),
            }
            for widget in SYSTEM_WIDGETS
        ]
        mine = []
        for item in current.get("widget_defs") or []:
            mine.append(
                {
                    "id": item["id"],
                    "kind": "data",
                    "source": "local",
                    "review": "approved",
                    "name": item["name"],
                    "style": item["style"],
                    "fields": item["fields"],
                    "placeable": True,
                }
            )
        for asset in current.get("assets") or []:
            mine.append(
                {
                    "id": asset["id"],
                    "kind": "image",
                    "source": "local",
                    "review": "approved",
                    "name": asset["id"],
                    "placeable": True,
                }
            )
        center = []
        for item in fetch_center_items():
            copied = dict(item)
            copied["source"] = "center"
            center.append(copied)
        fields = [
            {"id": field_id, "label": field_label(field_id, lang), "kind": field_kind(field_id), "group": field_group(field_id)}
            for field_id, _zh, _en in FIELD_DEFS
        ]
        return _api_ok({
            "system": system,
            "mine": mine,
            "center": center,
            "fields": fields,
            "field_groups": field_groups_catalog(lang),
            "data_styles": data_style_catalog(lang),
            "storage": {"type": "oss", "configured": storage.configured()},
        })

    @bp.post("/admin/api/assets")
    def upload_asset():
        blocked = require_write()
        if blocked:
            return blocked
        upload = request.files.get("file")
        if upload is None or not upload.filename:
            return _api_error("ASSET_EMPTY", "未收到图片文件", 400)
        raw = upload.read()
        try:
            asset = storage.put_image(raw)
        except AssetError as exc:
            status = 400 if exc.code != "ASSET_STORE_FAILED" else 502
            return _api_error(exc.code, exc.message, status)
        current, _degraded, _version = service.store.current()
        current.setdefault("assets", []).append(asset)
        response = save_body(current, gc_assets=False)
        if response.status_code != 200:
            return response
        body = response.get_json()
        body["data"]["asset"] = asset
        return jsonify(body)

    @bp.post("/admin/api/layout-preview")
    def layout_preview():
        blocked = require_write()
        if blocked:
            return blocked
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return _api_error("LAYOUT_INVALID", "请求体须为 JSON 对象", 400)
        page_id = body.get("page_id")
        layout = body.get("layout")
        if not isinstance(page_id, str) or not isinstance(layout, list):
            return _api_error("LAYOUT_INVALID", "预览需要页面和布局", 400)
        from server.settings import normalize, validate

        current, _degraded, _version = service.store.current()
        draft = json.loads(json.dumps(current))
        if isinstance(body.get("widget_defs"), list):
            draft["widget_defs"] = body["widget_defs"]
        pages = draft.get("pages") or []
        target = None
        for page in pages:
            if page.get("page_id") == page_id:
                page["layout"] = layout
                if isinstance(body.get("name"), str) and page_id.startswith("c"):
                    page["name"] = body["name"]
                target = page
                break
        if target is None:
            name = body.get("name") if isinstance(body.get("name"), str) else "自定义"
            target = {"page_id": page_id, "name": name, "enabled": True, "dwell_s": 30, "layout": layout}
            pages.append(target)
            draft["pages"] = pages
        details = validate(draft)
        if details:
            return _api_error("SETTINGS_VALIDATION_FAILED", "配置校验失败", 400, details)
        normalized = normalize(draft)
        page = next(item for item in normalized["pages"] if item["page_id"] == page_id)
        lang = _request_lang()
        try:
            payload = service.get_payload(lang)
            image = service.render_page_image(
                page,
                payload,
                service._definitions(normalized),
                service._asset_images_for(normalized),
            )
        except Exception:
            log.exception("布局预览失败")
            return _api_error("LAYOUT_INVALID", "预览暂时画不出来", 500)
        buf = __import__("io").BytesIO()
        image.save(buf, format="PNG")
        resp = Response(buf.getvalue(), mimetype="image/png")
        resp.headers["Cache-Control"] = "no-store"
        return resp

    return bp
