"""weather-alert 契约测试：和风凭据 / 预警拉取与映射 / payload / 页眉备注 / 积木 / 健康 / 管理端接口。"""

from __future__ import annotations

import base64
import io
import json
import os
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import requests
from PIL import Image

from server import health_history, weather_warning
from server.aqi import AirQuality
from server.data import build_payload, data_fingerprint
from server.layout import DESIGN, SYSTEM_LABELS, SYSTEM_OPTIONS, SYSTEM_WIDGETS, block_options, system_options_catalog
from server.render import style
from server.render.pages import common, warning as warning_page
from server.render.placed import paint_system
from server.render.regions import Rect
from server.settings import defaults_from_config, normalize, validate
from server.weather import CurrentWeather, DailyForecast, HourlyPoint, WeatherData

PASSWORD = "test-only-not-a-secret"
DEPLOY = {"location_name": "北京", "latitude": 39.9042, "longitude": 116.4074, "timezone": "Asia/Shanghai"}
HOST = "h2a9cf3mhs.xy.qweatherapi.com"
KEY = "testkey1234567890"
NOW = datetime(2027, 1, 2, 12, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
FAKE_WEATHER = WeatherData(
    current=CurrentWeather(temperature=24.0, humidity=50, wind_speed=3.0, code=0, description="晴"),
    daily=[DailyForecast(date="2027-01-02", temp_max=26.0, temp_min=18.0, code=0, description="晴")],
    hourly=[HourlyPoint(time="2027-01-02T12:00", temperature=24.0, precipitation_probability=0, code=0)],
)
FAKE_AQI = AirQuality(us_aqi=42, level="优", cn_aqi=57, cn_level="良")


def _response(status: int = 200, data: object = None, content: bytes | None = None) -> requests.Response:
    resp = requests.Response()
    resp.status_code = status
    if content is not None:
        resp._content = content
    elif data is not None:
        resp._content = json.dumps(data, ensure_ascii=False).encode("utf-8")
    else:
        resp._content = b""
    return resp


def _wpayload(alerts: list, zero: bool = False) -> dict:
    return {"metadata": {"tag": "test", "zeroResult": zero, "attributions": []}, "alerts": alerts}


def _alert(
    id_: str = "a1",
    color: str | None = "blue",
    severity: str = "minor",
    event: str = "大风",
    headline: str | None = "大风蓝色预警",
    effective: str | None = "2027-01-02T10:00:00Z",
    onset: str | None = None,
    expire: str | None = "2027-01-03T10:00:00Z",
    issued: str | None = "2027-01-02T09:00:00Z",
    msg: str = "alert",
    sender: object = "北京市气象台",
    event_code: str = "1006",
    **extra,
) -> dict:
    item = {
        "id": id_,
        "senderName": sender,
        "issuedTime": issued,
        "messageType": {"code": msg, "supersedes": []},
        "eventType": {"name": event, "code": event_code},
        "severity": severity,
        "certainty": "likely",
        "icon": "1006",
        "color": {"code": color, "red": 0, "green": 0, "blue": 0, "alpha": 0} if color is not None else None,
        "effectiveTime": effective,
        "onsetTime": onset,
        "expireTime": expire,
        "headline": headline,
        "description": "正文不进入载荷",
        "criteria": "标准",
        "responseTypes": ["defend"],
        "instruction": "防御指南",
    }
    item.update(extra)
    return item


class FakeGet:
    """requests.get 替身：记录调用并委托 handler(url, kwargs)。"""

    def __init__(self, handler):
        self.handler = handler
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.handler(url, kwargs)

    def langs(self) -> list[str]:
        return [kwargs.get("params", {}).get("lang") for _url, kwargs in self.calls]


class CredentialValidationTests(unittest.TestCase):
    def test_host_normalization_and_whitelist(self):
        for raw, expected in (
            ("abcxyz.qweatherapi.com", "abcxyz.qweatherapi.com"),
            ("  HTTPS://H2A9CF3MHS.XY.QWEATHERAPI.COM. ", HOST),
            ("https://abcxyz.qweatherapi.com", "abcxyz.qweatherapi.com"),
            ("a.b.c.qweatherapi.com", "a.b.c.qweatherapi.com"),
        ):
            self.assertEqual(weather_warning._normalize_host(raw), expected, raw)
        for bad in (
            "http://abcxyz.qweatherapi.com",
            "qweatherapi.com",
            "abc.qweatherapi.com.evil.com",
            "evilqweatherapi.com",
            "a_b.qweatherapi.com",
            "127.0.0.1",
            "abc.qweatherapi.com:443",
            "abc.qweatherapi.com/path",
            "abc.qweatherapi.com?x=1",
            "user@abc.qweatherapi.com",
            "a..b.qweatherapi.com",
            "a.b.c.d.qweatherapi.com",
            ("a" * 64) + ".qweatherapi.com",
            None,
            123,
            "",
            "   ",
        ):
            self.assertIsNone(weather_warning._normalize_host(bad), bad)

    def test_key_rules(self):
        self.assertEqual(weather_warning._valid_key("  abcXYZ123-_  "), "abcXYZ123-_")
        self.assertEqual(weather_warning._valid_key("k" * 128), "k" * 128)
        for bad in ("", "   ", "a b", "a\nb", "a\tb", "中文KEY", "k" * 129, None, 123, ["k"]):
            self.assertIsNone(weather_warning._valid_key(bad), repr(bad))

    def test_validate_credentials_details(self):
        self.assertEqual(weather_warning.validate_credentials("goodkey", HOST, False), [])
        details = weather_warning.validate_credentials("", "http://evil.com", False)
        self.assertEqual({d["field"] for d in details}, {"key", "api_host"})
        self.assertTrue(all(d["code"] == "QWEATHER_CREDENTIAL_INVALID" for d in details))
        self.assertEqual(next(d["message"] for d in details if d["field"] == "key"), "KEY 须为 1–128 位可见字符")
        self.assertEqual(
            next(d["message"] for d in details if d["field"] == "api_host"),
            "API Host 须为和风专属域名（*.qweatherapi.com）",
        )
        # 已有保存 KEY 时留空保持原值，不校验既有 KEY；只校验 Host
        self.assertEqual(weather_warning.validate_credentials("", HOST, True), [])
        self.assertEqual(weather_warning.validate_credentials(None, HOST, True), [])
        self.assertEqual(weather_warning.validate_credentials("   ", HOST, True), [])
        only_host = weather_warning.validate_credentials("", "bad-host", True)
        self.assertEqual([d["field"] for d in only_host], ["api_host"])


class CredentialStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.path = self.dir / "settings.json"
        self.creds = self.dir / "qweather_credentials.json"
        self.env = patch.dict(
            os.environ,
            {"SETTINGS_PATH": str(self.path), "QWEATHER_KEY": "", "QWEATHER_API_HOST": ""},
        )
        self.env.start()
        weather_warning.init(self.creds)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_priority_saved_over_env_and_persistence(self):
        # 初始未配置
        self.assertEqual(weather_warning.credentials_status(), {
            "credential_source": "none", "auth_type": "", "api_host": "",
            "has_key": False, "has_private_key": False, "kid": "", "iss": "", "sub": "", "public_key": "",
        })
        self.assertIsNone(weather_warning.resolve_credentials())
        # 只有其一时按未配置
        os.environ["QWEATHER_KEY"] = KEY
        self.assertEqual(weather_warning.credentials_status()["credential_source"], "none")
        os.environ["QWEATHER_API_HOST"] = "  HTTPS://ABCX.YZ.QWEATHERAPI.COM. "
        os.environ.pop("QWEATHER_KEY")
        self.assertEqual(weather_warning.credentials_status()["credential_source"], "none")
        # 两者齐备：env 生效
        os.environ["QWEATHER_KEY"] = KEY
        status = weather_warning.credentials_status()
        self.assertEqual(status, {
            "credential_source": "env", "auth_type": "apikey", "api_host": "abcx.yz.qweatherapi.com",
            "has_key": True, "has_private_key": False, "kid": "", "iss": "", "sub": "", "public_key": "",
        })
        self.assertEqual(weather_warning.resolve_credentials(), {"auth_type": "apikey", "key": KEY, "api_host": "abcx.yz.qweatherapi.com"})
        # 保存后 saved 覆盖 env
        result = weather_warning.save_credentials("  saved-key-9  ", "HTTPS://" + HOST + ".")
        self.assertEqual(result, {
            "credential_source": "saved", "auth_type": "apikey", "api_host": HOST,
            "has_key": True, "has_private_key": False, "kid": "", "iss": "", "sub": "", "public_key": "",
        })
        self.assertEqual(weather_warning.resolve_credentials(), {"auth_type": "apikey", "key": "saved-key-9", "api_host": HOST})
        stored = json.loads(self.creds.read_text(encoding="utf-8"))
        self.assertEqual(stored, {"auth_type": "apikey", "key": "saved-key-9", "api_host": HOST})
        self.assertEqual(set(stored), {"auth_type", "key", "api_host"})
        # GET 状态永不回显 KEY
        self.assertNotIn("saved-key-9", json.dumps(weather_warning.credentials_status()))
        # 重新载入（模拟重启）仍生效
        weather_warning.init(self.creds)
        self.assertEqual(weather_warning.credentials_status()["credential_source"], "saved")
        self.assertEqual(weather_warning.resolve_credentials(), {"auth_type": "apikey", "key": "saved-key-9", "api_host": HOST})

    def test_blank_key_keeps_saved_key_but_not_env_key(self):
        weather_warning.save_credentials("keep-me", "abc.qweatherapi.com")
        for blank in ("", "   ", None):
            result = weather_warning.save_credentials(blank, "xyz.qweatherapi.com")
            self.assertEqual(result["api_host"], "xyz.qweatherapi.com")
            stored = json.loads(self.creds.read_text(encoding="utf-8"))
            self.assertEqual(stored["key"], "keep-me")
        # 幂等重复保存
        before = self.creds.read_bytes()
        self.assertEqual(weather_warning.save_credentials("", "xyz.qweatherapi.com")["credential_source"], "saved")
        self.assertEqual(json.loads(self.creds.read_text(encoding="utf-8")), json.loads(before))

    def test_env_key_not_copied_when_saved_file_has_no_key(self):
        os.environ["QWEATHER_KEY"] = KEY
        os.environ["QWEATHER_API_HOST"] = HOST
        with self.assertRaises(weather_warning.CredentialError) as ctx:
            weather_warning.save_credentials("", "abc.qweatherapi.com")
        self.assertEqual(ctx.exception.code, "QWEATHER_CREDENTIAL_INVALID")
        self.assertEqual([d["field"] for d in ctx.exception.details], ["key"])
        self.assertFalse(self.creds.exists())
        self.assertEqual(weather_warning.credentials_status()["credential_source"], "env")

    def test_invalid_save_keeps_old_file_and_memory(self):
        weather_warning.save_credentials("old-key", HOST)
        before = self.creds.read_bytes()
        with self.assertRaises(weather_warning.CredentialError) as ctx:
            weather_warning.save_credentials("包含中文", "bad host")
        self.assertEqual(ctx.exception.code, "QWEATHER_CREDENTIAL_INVALID")
        self.assertEqual({d["field"] for d in ctx.exception.details}, {"key", "api_host"})
        self.assertEqual(self.creds.read_bytes(), before)
        self.assertEqual(weather_warning.resolve_credentials(), {"auth_type": "apikey", "key": "old-key", "api_host": HOST})
        self.assertFalse(self.dir.joinpath("qweather_credentials.json.tmp").exists())

    def test_io_failure_keeps_old_state(self):
        weather_warning.save_credentials("old-key", HOST)
        before = self.creds.read_bytes()
        with patch("server.weather_warning.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(weather_warning.CredentialError) as ctx:
                weather_warning.save_credentials("new-key", "abc.qweatherapi.com")
        self.assertEqual(ctx.exception.code, "QWEATHER_CREDENTIAL_IO_FAILED")
        self.assertEqual(ctx.exception.message, "凭据写入失败，未改动")
        self.assertEqual(ctx.exception.details, [])
        self.assertEqual(self.creds.read_bytes(), before)
        self.assertEqual(weather_warning.resolve_credentials(), {"auth_type": "apikey", "key": "old-key", "api_host": HOST})
        self.assertFalse(self.dir.joinpath("qweather_credentials.json.tmp").exists())

    def test_corrupt_or_incomplete_file_treated_as_unsaved(self):
        for raw in (
            "{broken",
            json.dumps([1, 2]),
            json.dumps({"key": 123, "api_host": HOST}),
            json.dumps({"key": "", "api_host": HOST}),
            json.dumps({"key": "k", "api_host": "evil.com"}),
        ):
            self.creds.write_text(raw, encoding="utf-8")
            weather_warning.init(self.creds)
            self.assertEqual(weather_warning.credentials_status()["credential_source"], "none", raw)
            self.assertIsNone(weather_warning.resolve_credentials())
            # 保存可覆盖修复
            weather_warning.save_credentials("good-key", HOST)
            self.assertEqual(weather_warning.credentials_status()["credential_source"], "saved")

    def test_invalid_env_host_ignored(self):
        os.environ["QWEATHER_KEY"] = KEY
        os.environ["QWEATHER_API_HOST"] = "evil.example.com"
        self.assertEqual(weather_warning.credentials_status()["credential_source"], "none")
        os.environ["QWEATHER_API_HOST"] = HOST
        self.assertEqual(weather_warning.credentials_status()["credential_source"], "env")


def _ed25519_keypair():
    """生成 Ed25519 密钥对：返回 (private_key 对象, 私钥 PEM, 公钥对象)。"""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    private_key = Ed25519PrivateKey.generate()
    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")
    return private_key, private_pem, private_key.public_key()


class JwtCredentialTests(unittest.TestCase):
    KID = "cred-kid-01"
    ISS = "Q123456789"
    SUB = "proj-001"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.path = self.dir / "settings.json"
        self.creds = self.dir / "qweather_credentials.json"
        self.env = patch.dict(
            os.environ,
            {
                "SETTINGS_PATH": str(self.path),
                "QWEATHER_KEY": "",
                "QWEATHER_API_HOST": "",
                "QWEATHER_JWT_KID": "",
                "QWEATHER_JWT_ISS": "",
                "QWEATHER_JWT_SUB": "",
                "QWEATHER_JWT_PRIVATE_KEY": "",
            },
        )
        self.env.start()
        weather_warning.init(self.creds)
        self.private_key, self.private_pem, self.public_key = _ed25519_keypair()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_validate_jwt_credentials(self):
        self.assertEqual(
            weather_warning.validate_jwt_credentials(self.KID, self.ISS, self.SUB, self.private_pem, HOST, False), []
        )
        details = weather_warning.validate_jwt_credentials("", "bad-iss", "", "not-a-pem", "bad-host", False)
        self.assertEqual({d["field"] for d in details}, {"kid", "iss", "sub", "private_key", "api_host"})
        # 已有私钥：留空保持
        self.assertEqual(
            weather_warning.validate_jwt_credentials(self.KID, self.ISS, self.SUB, "", HOST, True), []
        )
        bad_key = "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----"
        self.assertEqual(
            [d["field"] for d in weather_warning.validate_jwt_credentials(self.KID, self.ISS, self.SUB, bad_key, HOST, False)],
            ["private_key"],
        )

    def test_save_jwt_and_status_no_private_key_echo(self):
        result = weather_warning.save_credentials(
            auth_type="jwt", kid=self.KID, iss=self.ISS, sub=self.SUB, private_key=self.private_pem, api_host="HTTPS://" + HOST
        )
        self.assertEqual(result, {
            "credential_source": "saved", "auth_type": "jwt", "api_host": HOST,
            "has_key": False, "has_private_key": True, "kid": self.KID, "iss": self.ISS, "sub": self.SUB,
            "public_key": weather_warning._derive_public_key(self.private_pem),
        })
        self.assertNotIn("PRIVATE KEY", json.dumps(result))
        keypair = json.loads((self.dir / "qweather_jwt_keypair.json").read_text(encoding="utf-8"))
        self.assertEqual(keypair["private_key"], self.private_pem.strip())
        self.assertEqual(keypair["public_key"], weather_warning._derive_public_key(self.private_pem))
        stored = json.loads(self.creds.read_text(encoding="utf-8"))
        self.assertEqual(stored["auth_type"], "jwt")
        self.assertEqual(stored["kid"], self.KID)
        self.assertEqual(stored["private_key"], self.private_pem.strip())
        resolved = weather_warning.resolve_credentials()
        self.assertEqual(resolved["auth_type"], "jwt")
        self.assertEqual(resolved["kid"], self.KID)
        # 重新载入（模拟重启）
        weather_warning.init(self.creds)
        self.assertEqual(weather_warning.resolve_credentials()["auth_type"], "jwt")
        # 修改其他字段时留空私钥保留旧值
        result = weather_warning.save_credentials(
            auth_type="jwt", kid=self.KID, iss=self.ISS, sub="proj-002", private_key="  ", api_host=HOST
        )
        self.assertEqual(result["sub"], "proj-002")
        stored = json.loads(self.creds.read_text(encoding="utf-8"))
        self.assertEqual(stored["private_key"], self.private_pem.strip())

    def test_switch_auth_types_requires_new_secret(self):
        weather_warning.save_credentials("some-key", HOST)
        with self.assertRaises(weather_warning.CredentialError) as ctx:
            weather_warning.save_credentials(
                auth_type="jwt", kid=self.KID, iss=self.ISS, sub=self.SUB, private_key="", api_host=HOST
            )
        self.assertEqual([d["field"] for d in ctx.exception.details], ["private_key"])
        weather_warning.save_credentials(
            auth_type="jwt", kid=self.KID, iss=self.ISS, sub=self.SUB, private_key=self.private_pem, api_host=HOST
        )
        # 切回 apikey 不能沿用 jwt 凭据，必须重新填 KEY
        with self.assertRaises(weather_warning.CredentialError) as ctx:
            weather_warning.save_credentials("", HOST)
        self.assertEqual([d["field"] for d in ctx.exception.details], ["key"])
        # auth_type 非法
        with self.assertRaises(weather_warning.CredentialError) as ctx:
            weather_warning.save_credentials("k", HOST, auth_type="magic")
        self.assertEqual([d["field"] for d in ctx.exception.details], ["auth_type"])

    def test_env_jwt_credentials(self):
        os.environ["QWEATHER_API_HOST"] = "envjwt.qweatherapi.com"
        os.environ["QWEATHER_JWT_KID"] = self.KID
        os.environ["QWEATHER_JWT_ISS"] = self.ISS
        os.environ["QWEATHER_JWT_SUB"] = self.SUB
        os.environ["QWEATHER_JWT_PRIVATE_KEY"] = self.private_pem.replace("\n", "\\n")
        status = weather_warning.credentials_status()
        self.assertEqual(status["credential_source"], "env")
        self.assertEqual(status["auth_type"], "jwt")
        self.assertEqual(status["kid"], self.KID)
        self.assertTrue(status["has_private_key"])
        resolved = weather_warning.resolve_credentials()
        self.assertEqual(resolved["auth_type"], "jwt")
        self.assertEqual(resolved["api_host"], "envjwt.qweatherapi.com")
        # 缺一项 → 未配置
        os.environ["QWEATHER_JWT_SUB"] = ""
        self.assertEqual(weather_warning.credentials_status()["credential_source"], "none")

    def test_jwt_token_structure_signature_and_cache(self):
        creds = {
            "auth_type": "jwt", "kid": self.KID, "iss": self.ISS, "sub": self.SUB,
            "private_key": self.private_pem, "api_host": HOST,
        }
        token = weather_warning._jwt_token(creds, now_ts=1700000000)
        self.assertIsNotNone(token)
        parts = token.split(".")
        self.assertEqual(len(parts), 3)

        def b64d(s):
            return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))

        header = json.loads(b64d(parts[0]))
        payload = json.loads(b64d(parts[1]))
        self.assertEqual(header, {"alg": "EdDSA", "kid": self.KID})
        self.assertEqual(payload["iss"], self.ISS)
        self.assertEqual(payload["sub"], self.SUB)
        self.assertEqual(payload["iat"], 1700000000 - 30)
        self.assertEqual(payload["exp"], 1700000000 + 900)
        self.public_key.verify(b64d(parts[2]), f"{parts[0]}.{parts[1]}".encode("ascii"))
        # 缓存：同一时刻复用
        self.assertEqual(weather_warning._jwt_token(creds, now_ts=1700000000), token)
        # 临近到期重签
        fresh = weather_warning._jwt_token(creds, now_ts=1700000000 + 900 - 30)
        self.assertNotEqual(fresh, token)

    def test_fetch_lang_uses_bearer_for_jwt(self):
        creds = {
            "auth_type": "jwt", "kid": self.KID, "iss": self.ISS, "sub": self.SUB,
            "private_key": self.private_pem, "api_host": HOST,
        }
        fake = FakeGet(lambda u, k: _response(200, _wpayload([])))
        with patch("server.weather_warning.requests.get", side_effect=fake):
            items, error = weather_warning._fetch_lang(creds, 39.9, 116.4, "Asia/Shanghai", "zh", 8.0, NOW)
        self.assertEqual((items, error), ([], ""))
        headers = fake.calls[0][1]["headers"]
        self.assertEqual(set(headers), {"Authorization"})
        self.assertTrue(headers["Authorization"].startswith("Bearer "))
        self.assertNotIn("X-QW-Api-Key", headers)
        # apikey 仍走 X-QW-Api-Key
        api_creds = {"auth_type": "apikey", "key": KEY, "api_host": HOST}
        fake2 = FakeGet(lambda u, k: _response(200, _wpayload([])))
        with patch("server.weather_warning.requests.get", side_effect=fake2):
            weather_warning._fetch_lang(api_creds, 39.9, 116.4, "Asia/Shanghai", "zh", 8.0, NOW)
        self.assertEqual(fake2.calls[0][1]["headers"], {"X-QW-Api-Key": KEY})

    def test_generate_keypair_and_blank_private_key_save(self):
        # 初始无公钥
        self.assertEqual(weather_warning.credentials_status()["public_key"], "")
        gen = weather_warning.generate_keypair()
        pub = gen["public_key"]
        self.assertIn("BEGIN PUBLIC KEY", pub)
        keypair = json.loads((self.dir / "qweather_jwt_keypair.json").read_text(encoding="utf-8"))
        self.assertEqual(keypair["public_key"], pub)
        self.assertEqual(keypair["private_key"], weather_warning._valid_pem(keypair["private_key"]))
        # 尚未配置凭据也显示当前公钥
        status = weather_warning.credentials_status()
        self.assertEqual(status["credential_source"], "none")
        self.assertEqual(status["public_key"], pub)
        # 不粘贴私钥直接保存 JWT → 使用服务器生成的密钥对
        result = weather_warning.save_credentials(
            auth_type="jwt", kid=self.KID, iss=self.ISS, sub=self.SUB, private_key="", api_host=HOST
        )
        self.assertEqual(result["credential_source"], "saved")
        self.assertEqual(result["public_key"], pub)
        self.assertEqual(weather_warning.resolve_credentials()["private_key"], keypair["private_key"])
        # 重新载入仍显示公钥
        weather_warning.init(self.creds)
        self.assertEqual(weather_warning.credentials_status()["public_key"], pub)
        # 无密钥对、无已保存私钥且留空 → 明确报错
        weather_warning.init(self.dir / "fresh_credentials.json")
        (self.dir / "qweather_jwt_keypair.json").unlink()
        with self.assertRaises(weather_warning.CredentialError) as ctx:
            weather_warning.save_credentials(
                auth_type="jwt", kid=self.KID, iss=self.ISS, sub=self.SUB, private_key="", api_host=HOST
            )
        self.assertEqual([d["field"] for d in ctx.exception.details], ["private_key"])
        self.assertEqual(ctx.exception.details[0]["message"], "请先生成密钥对或粘贴 Ed25519 私钥")


class ParseAlertsTests(unittest.TestCase):
    TZ = "Asia/Shanghai"

    def test_level_mapping_color_first_and_severity_fallback(self):
        cases = [
            ("blue", "extreme", "blue"),
            ("yellow", "extreme", "yellow"),
            ("amber", "minor", "yellow"),
            ("orange", "minor", "orange"),
            ("red", "unknown", "red"),
            ("green", "extreme", "red"),
            ("black", "severe", "orange"),
            ("white", "moderate", "yellow"),
            ("purple", "minor", "blue"),
            ("gray", "unknown", "blue"),
            ("unknown", None, "blue"),
            (None, "extreme", "red"),
            (None, "severe", "orange"),
            (None, "moderate", "yellow"),
            (None, "unknown", "blue"),
            (None, None, "blue"),
        ]
        for color, severity, expected in cases:
            alert = _alert(color=color, severity=severity)
            if severity is None:
                alert.pop("severity")
            out = weather_warning.parse_alerts(_wpayload([alert]), self.TZ, "zh", NOW)
            self.assertEqual(out[0]["level"], expected, (color, severity))
        # color 非对象 / code 非字符串时按 severity 回退
        alert = _alert(severity="severe")
        alert["color"] = "red"
        self.assertEqual(weather_warning.parse_alerts(_wpayload([alert]), self.TZ, "zh", NOW)[0]["level"], "orange")
        alert = _alert(severity="moderate")
        alert["color"] = {"code": 1}
        self.assertEqual(weather_warning.parse_alerts(_wpayload([alert]), self.TZ, "zh", NOW)[0]["level"], "yellow")

    def test_field_mapping_and_timezone(self):
        alerts = [
            _alert(
                id_="  a1  ",
                color="red",
                event="暴雨",
                headline="  暴雨红色预警  ",
                effective="2027-01-02T10:00:00Z",
                expire="2027-01-03T00:30:00Z",
                issued="2027-01-02T09:15:00+08:00",
                sender=" 中央气象台 ",
            ),
            _alert(id_="a2", event="", event_code="", headline=None, effective="bad", onset="2027-01-02T11:00:00+08:00", issued=None, sender=None),
            _alert(id_="a3", event="大雪", headline=None, effective=None, onset=None, issued=None, expire="bad"),
        ]
        out = weather_warning.parse_alerts(_wpayload(alerts), self.TZ, "zh", NOW)
        by_id = {item["id"]: item for item in out}
        self.assertEqual(set(by_id), {"a1", "a2", "a3"})
        item = by_id["a1"]
        self.assertEqual(
            list(item.keys()),
            ["id", "level", "type", "title", "start_at", "end_at", "sender", "issued_at"],
        )
        self.assertEqual(item["type"], "暴雨")
        self.assertEqual(item["title"], "暴雨红色预警")
        self.assertEqual(item["start_at"], "2027-01-02T18:00:00+08:00")
        self.assertEqual(item["end_at"], "2027-01-03T08:30:00+08:00")
        self.assertEqual(item["issued_at"], "2027-01-02T09:15:00+08:00")
        self.assertEqual(item["sender"], "中央气象台")
        # headline 缺失兜底：zh {type}{级别}预警；type 空用 气象...
        item2 = by_id["a2"]
        self.assertEqual(item2["type"], "")
        self.assertEqual(item2["title"], "气象蓝色预警")
        self.assertEqual(item2["start_at"], "2027-01-02T11:00:00+08:00")  # effective 非法回退 onsetTime
        self.assertEqual(item2["sender"], "")
        self.assertIsNone(item2["issued_at"])
        item3 = by_id["a3"]
        self.assertEqual(item3["title"], "大雪蓝色预警")
        self.assertIsNone(item3["start_at"])
        self.assertIsNone(item3["end_at"])
        # 英文兜底
        en = weather_warning.parse_alerts(_wpayload([_alert(id_="e1", color="red", event="", headline=None)]), self.TZ, "en", NOW)
        self.assertEqual(en[0]["title"], "Red warning")
        # eventType.name 空回退 code；均空 ""
        no_name = _alert(id_="e2", event=None)
        no_name["eventType"] = {"name": "  ", "code": "1009"}
        self.assertEqual(weather_warning.parse_alerts(_wpayload([no_name]), self.TZ, "zh", NOW)[0]["type"], "1009")
        no_event = _alert(id_="e3", headline="x")
        no_event["eventType"] = {"name": "", "code": ""}
        self.assertEqual(weather_warning.parse_alerts(_wpayload([no_event]), self.TZ, "zh", NOW)[0]["type"], "")

    def test_discard_bad_id_cancel_dedupe_expired(self):
        alerts = [
            _alert(id_="   "),  # 空 id 丢弃
            _alert(id_=None),
            _alert(id_="ok1", msg="cancel"),
            _alert(id_="dup", headline="旧"),
            _alert(id_="dup", headline="新"),
            _alert(id_="expired", expire="2027-01-02T04:00:00Z"),  # 12:00+08 == now，≤ now 剔除
            _alert(id_="forever", expire=None),
        ]
        out = weather_warning.parse_alerts(_wpayload(alerts), self.TZ, "zh", NOW)
        ids = [item["id"] for item in out]
        self.assertEqual(ids, ["dup", "forever"])
        self.assertEqual(next(i for i in out if i["id"] == "dup")["title"], "新")
        self.assertIsNone(next(i for i in out if i["id"] == "forever")["end_at"])

    def test_sort_order_and_truncation(self):
        alerts = [
            _alert(id_="b-blue", color="blue", effective="2027-01-02T10:00:00Z"),
            _alert(id_="a-red-null", color="red", effective=None, onset=None, issued=None),
            _alert(id_="z-red-early", color="red", effective="2027-01-02T08:00:00Z"),
            _alert(id_="c-yellow", color="yellow", effective="2027-01-02T09:00:00Z"),
            _alert(id_="d-orange", color="orange", effective="2027-01-02T09:00:00Z"),
            _alert(id_="a-red-early", color="red", effective="2027-01-02T08:00:00Z"),
        ]
        out = weather_warning.parse_alerts(_wpayload(alerts), self.TZ, "zh", NOW)
        self.assertEqual(
            [item["id"] for item in out],
            ["a-red-early", "z-red-early", "a-red-null", "d-orange", "c-yellow", "b-blue"],
        )
        many = [_alert(id_=f"id-{i:02d}", color="blue", effective=f"2027-01-02T{10+i:02d}:00:00Z") for i in range(12)]
        out = weather_warning.parse_alerts(_wpayload(many), self.TZ, "zh", NOW)
        self.assertEqual(len(out), 10)


class FetchRefreshTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.creds = self.dir / "qweather_credentials.json"
        self.env = patch.dict(
            os.environ,
            {"SETTINGS_PATH": str(self.dir / "settings.json"), "QWEATHER_KEY": "", "QWEATHER_API_HOST": ""},
        )
        self.env.start()
        weather_warning.init(self.creds)
        weather_warning.save_credentials(KEY, HOST)

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_request_contract(self):
        fake = FakeGet(lambda url, kw: _response(200, _wpayload([_alert(id_="a1")])))
        with patch("server.weather_warning.requests.get", side_effect=fake):
            result = weather_warning.refresh(39.9042, 116.4074, "Asia/Shanghai", ["zh"])
        self.assertEqual(result, {"ok": True, "error": "", "configured": True})
        url, kwargs = fake.calls[0]
        self.assertEqual(url, f"https://{HOST}/weatheralert/v1/current/39.90/116.41")
        self.assertNotIn(KEY, url)
        self.assertEqual(kwargs["params"], {"lang": "zh-hans"})
        self.assertEqual(kwargs["headers"], {"X-QW-Api-Key": KEY})
        self.assertEqual(kwargs["timeout"], 8.0)
        self.assertIs(kwargs["allow_redirects"], False)
        health = weather_warning.health()
        self.assertTrue(health["enabled"])
        self.assertTrue(health["ok"])
        self.assertEqual(health["error"], "")
        self.assertTrue(health["at"].endswith("+00:00"))
        # en 桶用 lang=en
        fake2 = FakeGet(lambda url, kw: _response(200, _wpayload([_alert(id_="en1")])))
        with patch("server.weather_warning.requests.get", side_effect=fake2):
            weather_warning.refresh(39.9042, 116.4074, "Asia/Shanghai", ["en"], timeout=3.0)
        self.assertEqual(fake2.calls[0][1]["params"], {"lang": "en"})
        self.assertEqual(fake2.calls[0][1]["timeout"], 3.0)

    def test_failure_classification_and_health(self):
        cases = [
            (_response(401), "和风凭据无效，请检查 KEY / JWT 凭据与 API Host"),
            (_response(403), "和风凭据无效，请检查 KEY / JWT 凭据与 API Host"),
            (_response(429), "和风接口请求过于频繁"),
            (_response(500), "和风预警接口返回 500"),
            (_response(302), "和风预警接口返回 302"),
            (_response(200, content=b"{not json"), "和风预警数据解析失败"),
            (_response(200, {"metadata": {}, "alerts": "nope"}), "和风预警数据解析失败"),
            (_response(200, {"metadata": {}, "noalerts": []}), "和风预警数据解析失败"),
            (_response(200, {"alerts": []}), "和风预警数据解析失败"),
            (_response(200, [1, 2]), "和风预警数据解析失败"),
        ]
        for resp, expected in cases:
            fake = FakeGet(lambda url, kw, r=resp: r)
            with patch("server.weather_warning.requests.get", side_effect=fake):
                result = weather_warning.refresh(39.9, 116.4, "Asia/Shanghai", ["zh"])
            self.assertFalse(result["ok"], expected)
            self.assertEqual(result["error"], expected)
            health = weather_warning.health()
            self.assertFalse(health["ok"])
            self.assertTrue(health["enabled"])
            self.assertEqual(health["error"], expected)
            self.assertTrue(health["at"])
            self.assertNotIn(KEY, json.dumps(result))
            self.assertNotIn(KEY, json.dumps(health))
        for exc in (
            requests.exceptions.ConnectTimeout("slow"),
            requests.exceptions.ConnectionError("down"),
        ):
            fake = FakeGet(lambda url, kw, e=exc: (_ for _ in ()).throw(e))
            with patch("server.weather_warning.requests.get", side_effect=fake):
                result = weather_warning.refresh(39.9, 116.4, "Asia/Shanghai", ["zh"])
            self.assertEqual(result["error"], "和风预警接口连接失败")
            self.assertNotIn(KEY, json.dumps(result))

    def test_failure_keeps_old_data_and_zero_result_clears(self):
        alert = _alert(id_="old", color="orange", effective="2027-01-02T10:00:00Z")
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(lambda u, k: _response(200, _wpayload([alert])))):
            weather_warning.refresh(39.9, 116.4, "Asia/Shanghai", ["zh"])
        self.assertEqual([i["id"] for i in weather_warning.current("zh", NOW)], ["old"])
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(lambda u, k: _response(500))):
            result = weather_warning.refresh(39.9, 116.4, "Asia/Shanghai", ["zh"])
        self.assertFalse(result["ok"])
        self.assertEqual([i["id"] for i in weather_warning.current("zh", NOW)], ["old"])  # 失败保旧
        self.assertFalse(weather_warning.health()["ok"])
        # zeroResult 视为成功清空
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(lambda u, k: _response(200, _wpayload([], zero=True)))):
            result = weather_warning.refresh(39.9, 116.4, "Asia/Shanghai", ["zh"])
        self.assertTrue(result["ok"])
        self.assertEqual(weather_warning.current("zh", NOW), [])
        self.assertTrue(weather_warning.health()["ok"])
        self.assertEqual(weather_warning.health()["error"], "")
        # 旧数据全部过期 → 空列表（不展示过期预警）
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(lambda u, k: _response(200, _wpayload([alert])))):
            weather_warning.refresh(39.9, 116.4, "Asia/Shanghai", ["zh"])
        self.assertEqual([i["id"] for i in weather_warning.current("zh", NOW)], ["old"])
        later = datetime(2027, 1, 4, 12, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
        self.assertEqual(weather_warning.current("zh", later), [])

    def test_unconfigured_no_request(self):
        weather_warning.init(self.dir / "fresh_credentials.json")
        fake = FakeGet(lambda u, k: _response(500))
        with patch("server.weather_warning.requests.get", side_effect=fake):
            result = weather_warning.refresh(39.9, 116.4, "Asia/Shanghai", ["zh"])
        self.assertEqual(fake.calls, [])
        self.assertEqual(result, {"ok": False, "error": "", "configured": False})
        self.assertEqual(weather_warning.health(), {"ok": False, "at": None, "error": "", "enabled": False})
        self.assertEqual(weather_warning.current("zh", NOW), [])
        self.assertEqual(weather_warning.credentials_status()["credential_source"], "none")

    def test_tampered_host_blocks_request(self):
        weather_warning._saved = {"key": KEY, "api_host": "evil.example.com"}
        fake = FakeGet(lambda u, k: _response(200, _wpayload([])))
        with patch("server.weather_warning.requests.get", side_effect=fake):
            result = weather_warning.refresh(39.9, 116.4, "Asia/Shanghai", ["zh"])
        self.assertEqual(fake.calls, [])
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "和风 API Host 无效")
        self.assertEqual(weather_warning.health()["error"], "和风 API Host 无效")

    def test_language_buckets_and_fallback(self):
        zh_alerts = [_alert(id_="zh1", color="orange", event="大风", headline="大风橙色预警", effective="2027-01-02T10:00:00Z")]
        en_alerts = [_alert(id_="en1", color="blue", event="Gale", headline="Gale blue warning", effective="2027-01-02T10:00:00Z")]
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(lambda u, k: _response(200, _wpayload(zh_alerts)))):
            weather_warning.refresh(39.9, 116.4, "Asia/Shanghai", ["zh"])
        self.assertEqual([i["id"] for i in weather_warning.current("zh", NOW)], ["zh1"])
        # en 从未成功 → 回退 zh 原文
        self.assertEqual([i["id"] for i in weather_warning.current("en", NOW)], ["zh1"])
        self.assertFalse(weather_warning.english_requested())
        self.assertTrue(weather_warning.note_language_requested("en"))
        self.assertFalse(weather_warning.note_language_requested("en"))
        self.assertFalse(weather_warning.note_language_requested("zh"))
        self.assertTrue(weather_warning.english_requested())
        # en 首次失败仍回退 zh
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(lambda u, k: _response(500))):
            weather_warning.refresh(39.9, 116.4, "Asia/Shanghai", ["en"], timeout=3.0)
        self.assertEqual([i["id"] for i in weather_warning.current("en", NOW)], ["zh1"])
        self.assertTrue(weather_warning.health()["ok"])  # 健康以 zh 为准
        # en 成功后热替换
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(lambda u, k: _response(200, _wpayload(en_alerts)))):
            weather_warning.refresh(39.9, 116.4, "Asia/Shanghai", ["en"])
        self.assertEqual([i["id"] for i in weather_warning.current("en", NOW)], ["en1"])
        self.assertEqual([i["id"] for i in weather_warning.current("zh", NOW)], ["zh1"])
        # en 成功为空列表 → 不误回退 zh
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(lambda u, k: _response(200, _wpayload([])))):
            weather_warning.refresh(39.9, 116.4, "Asia/Shanghai", ["en"])
        self.assertEqual(weather_warning.current("en", NOW), [])

    def test_reset_city_clears_buckets_keeps_requested(self):
        zh_alerts = [_alert(id_="zh1", effective="2027-01-02T10:00:00Z")]
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(lambda u, k: _response(200, _wpayload(zh_alerts)))):
            weather_warning.refresh(39.9, 116.4, "Asia/Shanghai", ["zh"])
        weather_warning.note_language_requested("en")
        weather_warning.reset_city()
        self.assertEqual(weather_warning.current("zh", NOW), [])
        self.assertEqual(weather_warning.health(), {"ok": False, "at": None, "error": "", "enabled": True})
        self.assertTrue(weather_warning.english_requested())
        self.assertFalse(weather_warning.note_language_requested("en"))
        # 以新坐标重拉；失败则为空（不沿用旧城市）
        fake = FakeGet(lambda u, k: _response(500))
        with patch("server.weather_warning.requests.get", side_effect=fake):
            weather_warning.refresh(31.23, 121.47, "Asia/Shanghai", ["zh"])
        self.assertEqual(fake.calls[0][0], f"https://{HOST}/weatheralert/v1/current/31.23/121.47")
        self.assertEqual(weather_warning.current("zh", NOW), [])


class ServiceIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.env = patch.dict(
            os.environ,
            {"SETTINGS_PATH": str(self.dir / "settings.json"), "QWEATHER_KEY": "", "QWEATHER_API_HOST": ""},
        )
        self.env.start()
        self.patches = [
            patch("server.service.fetch_weather", return_value=FAKE_WEATHER),
            patch("server.service.fetch_aqi", return_value=FAKE_AQI),
            patch("server.ics.refresh", return_value=None),
            patch("server.quotes.refresh_if_stale", return_value=None),
        ]
        for item in self.patches:
            item.start()
        from server.service import DashboardService

        config = {
            "location_name": "北京",
            "latitude": 39.9042,
            "longitude": 116.4074,
            "timezone": "Asia/Shanghai",
            "font_path": "",
            "screen": {"width": 758, "height": 1024},
        }
        weather_warning.init(self.dir / "qweather_credentials.json")
        weather_warning.save_credentials(KEY, HOST)
        self.service = DashboardService(config)

    def tearDown(self):
        for item in self.patches:
            item.stop()
        self.env.stop()
        self.tmp.cleanup()

    def _zh_handler(self, alerts):
        return lambda url, kw: _response(200, _wpayload(alerts)) if kw["params"]["lang"] == "zh-hans" else _response(200, _wpayload([]))

    def test_unconfigured_service_no_requests_and_en_noop(self):
        weather_warning.init(self.dir / "fresh_credentials.json")
        fake = FakeGet(lambda u, k: _response(500))
        with patch("server.weather_warning.requests.get", side_effect=fake):
            self.service._refresh_weather()
            payload_en = self.service.get_payload("en")
        self.assertEqual(fake.calls, [])
        self.assertEqual(payload_en["weather_warning"], [])
        warning = self.service.sources_health()["sources"][-1]
        self.assertEqual(warning, {"id": "warning", "ok": False, "at": None, "error": "", "enabled": False})

    def test_refresh_weather_triggers_warning_and_payload_fingerprint(self):
        alerts = [_alert(id_="a1", color="blue", event="大风", headline="大风蓝色预警", effective="2027-01-02T10:00:00Z")]
        fake = FakeGet(self._zh_handler(alerts))
        with patch("server.weather_warning.requests.get", side_effect=fake):
            self.service._refresh_weather()
        self.assertEqual(fake.langs(), ["zh-hans"])
        payload = self.service.get_payload("zh")
        self.assertEqual([i["id"] for i in payload["weather_warning"]], ["a1"])
        self.assertEqual(payload["weather_warning"][0]["level"], "blue")
        self.assertIn("weather_alerts", payload)
        first_fp = data_fingerprint(payload)
        self.assertIn("weather_warning", payload)
        # 预警变化 → 指纹变化
        upgraded = [_alert(id_="a1", color="red", event="大风", headline="大风红色预警", effective="2027-01-02T10:00:00Z")]
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(self._zh_handler(upgraded))):
            self.service.refresh_weather_warning(timeout=6.0)
        payload2 = self.service.get_payload("zh")
        self.assertEqual(payload2["weather_warning"][0]["level"], "red")
        self.assertNotEqual(first_fp, data_fingerprint(payload2))
        # 无预警时字段存在且为空列表
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(self._zh_handler([]))):
            self.service.refresh_weather_warning()
        payload3 = self.service.get_payload("zh")
        self.assertEqual(payload3["weather_warning"], [])

    def test_weather_failure_skips_warning_refresh(self):
        with patch("server.service.fetch_weather", side_effect=RuntimeError("weather down")):
            fake = FakeGet(lambda u, k: _response(200, _wpayload([])))
            with patch("server.weather_warning.requests.get", side_effect=fake):
                self.service._refresh_weather()
        self.assertEqual(fake.calls, [])

    def test_health_five_sources_and_history(self):
        ids = [item["id"] for item in self.service.sources_health()["sources"]]
        self.assertEqual(ids, ["weather", "aqi", "quote", "ics", "warning"])
        sources = self.service.sources_health()["sources"]
        warning = sources[-1]
        self.assertEqual(set(warning), {"id", "ok", "at", "error", "enabled"})
        self.assertEqual((warning["ok"], warning["at"], warning["error"], warning["enabled"]), (False, None, "", True))
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(self._zh_handler([_alert(id_="h1")]))):
            self.service._refresh_weather()
        sources = self.service.sources_health()["sources"]
        warning = sources[-1]
        self.assertEqual(warning["id"], "warning")
        self.assertTrue(warning["ok"] and warning["enabled"] and warning["at"] and warning["error"] == "")
        history = self.service.sources_history()
        self.assertEqual(history["units"], {"temp": "c", "aqi": "us"})
        self.assertIn("warning", history["sources"])
        last = history["sources"]["warning"][-1]
        self.assertEqual((last["ok"], last["error"], last["enabled"]), (True, "", True))
        self.assertNotIn("value", last)

    def test_city_change_resets_and_refetches(self):
        alerts = [_alert(id_="old-city", effective="2027-01-02T10:00:00Z")]
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(self._zh_handler(alerts))):
            self.service._refresh_weather()
        self.assertEqual([i["id"] for i in self.service.get_payload("zh")["weather_warning"]], ["old-city"])
        # 城市变更 + 预警重拉失败 → 旧城市不残留（空态）
        settings = self.service._settings_now()
        settings["location"] = {"name": "上海", "latitude": 31.2304, "longitude": 121.4737, "timezone": "Asia/Shanghai"}
        fake = FakeGet(lambda u, k: _response(500))
        with patch("server.weather_warning.requests.get", side_effect=fake):
            self.service.apply_settings(settings, True)
        self.assertEqual(fake.calls[0][0], f"https://{HOST}/weatheralert/v1/current/31.23/121.47")
        self.assertEqual(self.service.get_payload("zh")["weather_warning"], [])
        # 新坐标重拉成功
        new_alerts = [_alert(id_="new-city", color="yellow", effective="2027-01-02T10:00:00Z")]
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(self._zh_handler(new_alerts))):
            self.service.apply_settings(settings, True)
        self.assertEqual([i["id"] for i in self.service.get_payload("zh")["weather_warning"]], ["new-city"])

    def test_english_lazy_fetch_fallback_and_payload(self):
        zh_alerts = [_alert(id_="zh1", color="orange", event="大风", headline="大风橙色预警", effective="2027-01-02T10:00:00Z")]
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(self._zh_handler(zh_alerts))):
            self.service._refresh_weather()
        # 首次英文请求：即时拉取 en（超时 3s），失败回退 zh 原文
        failing = FakeGet(lambda u, k: (_ for _ in ()).throw(requests.exceptions.ConnectTimeout("slow")))
        with patch("server.weather_warning.requests.get", side_effect=failing):
            en_payload = self.service.get_payload("en")
        self.assertEqual(failing.calls[0][1]["params"], {"lang": "en"})
        self.assertEqual(failing.calls[0][1]["timeout"], 3.0)
        self.assertEqual(en_payload["ui_lang"], "en")
        self.assertEqual([i["id"] for i in en_payload["weather_warning"]], ["zh1"])
        self.assertEqual(en_payload["weather_warning"][0]["title"], "大风橙色预警")  # 保留原文
        # 后续节拍纳入 en；成功则热替换
        en_alerts = [_alert(id_="en1", color="orange", event="Gale", headline="Orange gale warning", effective="2027-01-02T10:00:00Z")]
        beat = FakeGet(lambda u, k: _response(200, _wpayload(en_alerts)) if k["params"]["lang"] == "en" else _response(200, _wpayload(zh_alerts)))
        with patch("server.weather_warning.requests.get", side_effect=beat):
            self.service._refresh_weather()
        self.assertEqual(sorted(beat.langs()), ["en", "zh-hans"])
        en_payload2 = self.service.get_payload("en")
        self.assertEqual([i["id"] for i in en_payload2["weather_warning"]], ["en1"])
        self.assertEqual(en_payload2["weather_warning"][0]["title"], "Orange gale warning")
        # zh 不进 localize_payload 改写
        zh_payload = self.service.get_payload("zh")
        self.assertEqual([i["id"] for i in zh_payload["weather_warning"]], ["zh1"])


class PayloadTests(unittest.TestCase):
    def test_build_payload_warning_param_and_fingerprint(self):
        with patch("server.quotes.get_quote", return_value={"text": "测试", "from": "单测"}):
            base = build_payload(DEPLOY, FAKE_WEATHER, NOW)
            empty = build_payload(DEPLOY, FAKE_WEATHER, NOW, warning=[])
            empty_default = build_payload(DEPLOY, FAKE_WEATHER, NOW, warning=None)
            items = [{"id": "w1", "level": "red", "type": "暴雨", "title": "暴雨红色预警", "start_at": None, "end_at": None, "sender": "", "issued_at": None}]
            with_warning = build_payload(DEPLOY, FAKE_WEATHER, NOW, warning=items)
        self.assertEqual(base["weather_warning"], [])
        self.assertEqual(empty["weather_warning"], [])
        self.assertEqual(empty_default["weather_warning"], [])
        self.assertEqual(with_warning["weather_warning"], items)
        self.assertEqual(data_fingerprint(base), data_fingerprint(empty))
        self.assertNotEqual(data_fingerprint(base), data_fingerprint(with_warning))


class HeaderNotesTests(unittest.TestCase):
    def _payload(self, **extra) -> dict:
        with patch("server.quotes.get_quote", return_value={"text": "测试一言", "from": "单测"}):
            return build_payload(DEPLOY, FAKE_WEATHER, NOW, **extra)

    def test_warning_note_text(self):
        payload = {"weather_warning": [{"id": "w1", "level": "orange", "type": "大风", "title": "x"}]}
        self.assertEqual(common.header_warning_note(payload, False), "大风橙色预警")
        self.assertEqual(common.header_warning_note(payload, True), "Orange warning")
        self.assertEqual(common.header_warning_note({"weather_warning": [{"id": "w2", "level": "red", "type": ""}]}, False), "气象红色预警")
        # 非法条目跳过，取首条合法
        mixed = {"weather_warning": [None, {"level": "purple"}, {"level": "blue", "type": "寒潮"}]}
        self.assertEqual(common.header_warning_note(mixed, False), "寒潮蓝色预警")
        for empty in ({}, {"weather_warning": []}, {"weather_warning": None}, {"weather_warning": [{"level": "nope"}]}):
            self.assertEqual(common.header_warning_note(empty, False), "")

    def test_notes_line_priority_and_compat(self):
        img = Image.new("L", (600, 80), style.PAPER)
        from PIL import ImageDraw

        draw = ImageDraw.Draw(img)
        font = style.get_font(20, "")
        # 无预警：与旧 notes[:2] 完全一致（含突变提醒）
        notes = ["春节", "国庆节休", "较昨日降 6℃"]
        self.assertEqual(
            common.header_notes_line("星期六", notes, "", draw, font, 600),
            "星期六 · 春节 · 国庆节休",
        )
        # 有预警：预警置顶 + 原备注池首条
        self.assertEqual(
            common.header_notes_line("星期六", notes, "大风橙色预警", draw, font, 600),
            "星期六 · 大风橙色预警 · 春节",
        )
        # 原备注池为空：仅预警备注
        self.assertEqual(
            common.header_notes_line("星期六", [], "大风橙色预警", draw, font, 600),
            "星期六 · 大风橙色预警",
        )
        # 超宽：只截断预警备注加「…」，其他备注项不改
        long_note = "特大范围强降雨伴强对流天气" * 4 + "预警"
        line = common.header_notes_line("星期六", ["春节"], long_note, draw, font, 240)
        self.assertIn("… · 春节", line)
        self.assertTrue(line.startswith("星期六 · "))
        self.assertLessEqual(style.tracked_width(draw, line, font), 240)

    def test_render_header_warning_priority_and_show_notes(self):
        rect = Rect(0, 0, 646, 78)
        plain = self._payload()
        warned = self._payload(warning=[{"id": "w1", "level": "red", "type": "大风", "title": "大风红色预警"}])
        full = common.render_header(warned, rect, "", page="today")
        plain_bytes = common.render_header(plain, rect, "", page="today").tobytes()
        self.assertNotEqual(full.tobytes(), plain_bytes)
        off = common.render_header(warned, rect, "", page="today", options={"show_notes": False})
        self.assertLess(self._ink(off, (0, 30, 400, 78)), self._ink(full, (0, 30, 400, 78)))
        # 无预警：加 weather_warning=[] 与不带该键逐字节一致
        empty_warned = self._payload(warning=[])
        self.assertEqual(common.render_header(empty_warned, rect, "", page="today").tobytes(), plain_bytes)
        en_payload = self._payload(warning=[{"id": "w1", "level": "red", "type": "Gale", "title": "Red warning"}])
        from server.locale import localize_payload

        en = localize_payload(en_payload, "library", None, NOW)
        en_img = common.render_header(en, rect, "", page="today")
        self.assertNotEqual(en_img.tobytes(), full.tobytes())

    @staticmethod
    def _ink(img, box) -> int:
        px = img.load()
        x0, y0, x1, y1 = box
        return sum(1 for y in range(y0, min(y1, img.height)) for x in range(x0, min(x1, img.width)) if px[x, y] < 128)


class WidgetRegistryTests(unittest.TestCase):
    def test_registration_sync(self):
        self.assertEqual(SYSTEM_WIDGETS[-1], "weather_warning")
        self.assertEqual(len(SYSTEM_WIDGETS), 17)
        self.assertEqual(DESIGN["weather_warning"], (646, 132))
        self.assertEqual(SYSTEM_LABELS["weather_warning"], ("天气预警", "Weather alerts"))
        self.assertEqual(SYSTEM_OPTIONS["weather_warning"], {"border": ("显示边框", "Show border", "bool", False, None)})
        self.assertEqual([o["key"] for o in system_options_catalog("weather_warning", "zh")], ["border"])
        self.assertEqual(block_options("weather_warning", {"border": True, "bogus": 1}), {"border": True})
        self.assertEqual(block_options("weather_warning", {}), {"border": False})
        self.assertEqual(block_options("weather_warning", None), {})

    def test_validate_and_normalize_whitelist(self):
        block = {"widget": "weather_warning", "id": "weather_warning", "x": 56, "y": 800, "w": 646, "h": 132, "z": 3, "options": {"border": True}}
        raw = defaults_from_config(DEPLOY)
        raw["pages"][0]["layout"] = [block]
        self.assertEqual(validate(raw), [])
        out = normalize(raw)
        self.assertEqual(out["pages"][0]["layout"][0]["widget"], "weather_warning")
        self.assertEqual(out["pages"][0]["layout"][0]["id"], "weather_warning")
        self.assertEqual(out["pages"][0]["layout"][0]["options"], {"border": True})
        # 低于最小尺寸（40% → 258×52）被拒
        small = dict(block, w=200, h=52)
        raw["pages"][0]["layout"] = [small]
        self.assertTrue(any(d["message"] == "积木尺寸过小" for d in validate(raw)))
        # 未知外观选项被拒
        bad_opts = dict(block, options={"show": True})
        raw["pages"][0]["layout"] = [bad_opts]
        self.assertTrue(any(".options.show" in d["field"] for d in validate(raw)))
        # 每页最多一块
        raw["pages"][0]["layout"] = [block, dict(block, id="weather_warning", x=0)]
        self.assertTrue(any(d["message"] == "同一页每种系统积木只能有一块" for d in validate(raw)))

    def test_placed_dispatch_and_region_keys(self):
        from server.render.placed import render_placed

        page = {
            "page_id": "today",
            "layout": [{"widget": "weather_warning", "id": "weather_warning", "x": 56, "y": 800, "w": 646, "h": 132, "z": 0}],
        }
        payload = {"weather_warning": [{"id": "w1", "level": "orange", "type": "大风", "title": "大风橙色预警", "start_at": "2027-01-02T10:00:00+08:00", "end_at": "2027-01-03T10:00:00+08:00"}]}
        out = render_placed(page, payload, 758, 1024, "", {}, {})
        self.assertIn("weather_warning", out)
        self.assertEqual(out["weather_warning"].size, (646, 132))
        from server.layout import draw_region_keys, http_region_names

        self.assertIn("weather_warning", draw_region_keys(page))
        self.assertIn("weather_warning", http_region_names(page))

    def test_region_regex_allows_underscore(self):
        from server.app import _REGION_RE

        self.assertTrue(_REGION_RE.match("weather_warning"))
        self.assertTrue(_REGION_RE.match("no-such"))
        self.assertFalse(_REGION_RE.match("Weather_Warning"))
        self.assertFalse(_REGION_RE.match("a.b"))


class WarningRenderTests(unittest.TestCase):
    def _payload(self, level="blue", **overrides) -> dict:
        item = {
            "id": "w1",
            "level": level,
            "type": "大风",
            "title": "大风蓝色预警信号",
            "start_at": "2027-01-02T10:00:00+08:00",
            "end_at": "2027-01-03T10:00:00+08:00",
            "sender": "北京市气象台",
            "issued_at": "2027-01-02T09:00:00+08:00",
        }
        item.update(overrides)
        return {"date": {"iso": "2027-01-02"}, "weather_warning": [item]}

    def _ink(self, img, box=None) -> int:
        px = img.load()
        if box is None:
            box = (0, 0, img.width, img.height)
        x0, y0, x1, y1 = box
        return sum(1 for y in range(y0, min(y1, img.height)) for x in range(x0, min(x1, img.width)) if px[x, y] < 128)

    def test_empty_state_zh_en_and_missing_key(self):
        rect = Rect(0, 0, 646, 132)
        for payload in ({}, {"weather_warning": []}, {"weather_warning": None}, {"weather_warning": [{"level": "purple"}]}):
            img = warning_page.render_warning(payload, rect, "")
            self.assertEqual(img.size, (646, 132))
            self.assertGreater(self._ink(img), 0)  # 居中灰字
            self.assertLess(self._ink(img), 1500)
        zh = warning_page.render_warning({"weather_warning": []}, rect, "")
        en = warning_page.render_warning({"ui_lang": "en", "weather_warning": []}, rect, "")
        self.assertNotEqual(zh.tobytes(), en.tobytes())
        # 空态居中：左右边距无墨
        self.assertEqual(self._ink(zh, (0, 0, 646, 40)), 0)
        self.assertEqual(self._ink(zh, (0, 95, 646, 132)), 0)

    def test_rows_hairline_and_overflow(self):
        rect = Rect(0, 0, 646, 132)
        p1 = self._payload()
        img1 = warning_page.render_warning(p1, rect, "")
        self.assertGreater(self._ink(img1), self._ink(warning_page.render_warning({}, rect, "")))
        # 一条：无行间发丝线（y=66 中部保持纸色或内容，不强制）
        p2 = {"date": {"iso": "2027-01-02"}, "weather_warning": [self._payload()["weather_warning"][0], self._payload(level="red")["weather_warning"][0]]}
        img2 = warning_page.render_warning(p2, rect, "")
        # 两行间发丝线在 y=66
        self.assertEqual(img2.getpixel((300, 66)), style.RULE)
        # 第三条 → 右下角「另 1 条」追加墨量
        third = self._payload(level="yellow", id="w3")["weather_warning"][0]
        p3 = {"date": {"iso": "2027-01-02"}, "weather_warning": p2["weather_warning"] + [third]}
        img3 = warning_page.render_warning(p3, rect, "")
        self.assertGreater(self._ink(img3, (500, 70, 646, 132)), self._ink(img2, (500, 70, 646, 132)))
        # 英文界面词（+N more）
        p3en = {**p3, "ui_lang": "en"}
        img3en = warning_page.render_warning(p3en, rect, "")
        self.assertNotEqual(img3.tobytes(), img3en.tobytes())

    def test_level_badges_four_tiers(self):
        rect = Rect(0, 0, 646, 132)
        images = {}
        for level in ("blue", "yellow", "orange", "red"):
            img = warning_page.render_warning(self._payload(level=level), rect, "")
            images[level] = img
            # 徽标盒 (6, 40) 起 52 见方
            interior = img.getpixel((6 + 10, 40 + 10))
            if level in ("orange", "red"):
                self.assertEqual(interior, style.INK, level)  # 实心底
            else:
                self.assertEqual(interior, style.PAPER, level)  # 描边内部留白
        self.assertEqual(len({img.tobytes() for img in images.values()}), 4)
        # 英文徽标渲染正常且与中文不同
        en = warning_page.render_warning({**self._payload("orange"), "ui_lang": "en"}, rect, "")
        self.assertNotEqual(en.tobytes(), images["orange"].tobytes())

    def test_title_composition_and_time_formats(self):
        self.assertEqual(warning_page._title_line({"type": "大风", "title": "暴雨红色预警"}), "大风 · 暴雨红色预警")
        self.assertEqual(warning_page._title_line({"type": "大风", "title": "大风橙色预警"}), "大风橙色预警")
        self.assertEqual(warning_page._title_line({"type": "", "title": "降温预警"}), "降温预警")
        self.assertEqual(warning_page._title_line({"type": "寒潮", "title": ""}), "寒潮")
        self.assertEqual(warning_page._title_line({}), "")
        # 时效：至 / 起 / 跨年 / 空
        item = {"start_at": "2027-01-02T10:00:00+08:00", "end_at": "2027-01-03T08:30:00+08:00"}
        self.assertEqual(warning_page._time_line(item, False, 2027), "至 01-03 08:30")
        self.assertEqual(warning_page._time_line(item, True, 2027), "Until 01-03 08:30")
        self.assertEqual(warning_page._time_line(item, False, 2028), "至 2027-01-03 08:30")
        self.assertEqual(warning_page._time_line({"start_at": "2027-01-02T10:00:00+08:00"}, False, 2027), "01-02 10:00 起")
        self.assertEqual(warning_page._time_line({"start_at": "2027-01-02T10:00:00+08:00"}, True, 2027), "From 01-02 10:00")
        self.assertEqual(warning_page._time_line({}, False, 2027), "")
        self.assertEqual(warning_page._time_line({"end_at": "bad", "start_at": "also-bad"}, False, 2027), "")

    def test_long_title_shrinks_then_ellipsizes(self):
        rect = Rect(0, 0, 646, 132)
        long_item = self._payload(type="特大范围强降雨伴强对流天气", title="特大范围强降雨伴强对流天气预警信号" * 6)
        img = warning_page.render_warning(long_item, rect, "")
        self.assertEqual(img.size, (646, 132))
        self.assertGreater(self._ink(img), 0)
        from PIL import ImageDraw

        draw = ImageDraw.Draw(Image.new("L", (400, 80), 255))
        font, text = warning_page._fit_line(draw, "很长的标题" * 80, "", 1.0, 26, 17, 300)
        self.assertTrue(text.endswith("…"))
        self.assertLessEqual(style.tracked_width(draw, text, font), 300)

    def test_paint_system_scales_and_border(self):
        payload = self._payload()
        rect = Rect(0, 0, 320, 66)
        img = paint_system("weather_warning", payload, rect, "", "today")
        self.assertEqual(img.size, (320, 66))
        bordered = paint_system("weather_warning", payload, rect, "", "today", options={"border": True})
        self.assertGreater(self._ink(bordered), self._ink(img))


class TranslationTests(unittest.TestCase):
    def test_validation_and_health_messages_en(self):
        from server.locale import admin_ui, translate_message

        self.assertEqual(translate_message("en", "KEY 须为 1–128 位可见字符"), "The KEY must be 1–128 visible characters")
        self.assertEqual(
            translate_message("en", "API Host 须为和风专属域名（*.qweatherapi.com）"),
            "API Host must be a QWeather host (*.qweatherapi.com)",
        )
        self.assertEqual(
            translate_message("en", "请求体须为不超过 2048 字节的 JSON 对象"),
            "Request must be a JSON object of at most 2048 bytes",
        )
        self.assertEqual(translate_message("en", "凭据写入失败，未改动"), "Could not save credentials. Nothing was changed")
        self.assertEqual(
            translate_message("en", "和风凭据无效，请检查 KEY / JWT 凭据与 API Host"),
            "QWeather credentials are invalid. Check the KEY / JWT credential and API Host.",
        )
        self.assertEqual(
            translate_message("en", "认证方式须为 API KEY 或 JWT"),
            "Authentication must be API KEY or JWT",
        )
        self.assertEqual(
            translate_message("en", "私钥须为 Ed25519 PEM 私钥"),
            "Private key must be an Ed25519 PEM key",
        )
        self.assertEqual(translate_message("en", "和风接口请求过于频繁"), "QWeather rate limit reached. Try again later.")
        self.assertEqual(translate_message("en", "和风预警接口返回 503"), "QWeather alert API returned 503")
        self.assertEqual(translate_message("en", "和风预警接口连接失败"), "Could not reach the QWeather alert API")
        self.assertEqual(translate_message("en", "和风预警数据解析失败"), "Could not parse the QWeather alert response")
        self.assertEqual(translate_message("en", "和风 API Host 无效"), "QWeather API Host is invalid")
        self.assertEqual(translate_message("zh", "凭据写入失败，未改动"), "凭据写入失败，未改动")
        for lang in ("zh", "en"):
            ui = admin_ui(lang)
            for key in (
                "source_warning", "warning_cred_h3", "warning_cred_source_saved", "warning_cred_source_env",
                "warning_cred_source_none", "warning_cred_guide", "warning_cred_env_hint", "warning_cred_key",
                "warning_cred_key_ph", "warning_cred_key_saved_ph", "warning_cred_host", "warning_cred_host_ph",
                "warning_cred_save", "warning_cred_saving", "warning_cred_edit", "warning_cred_close",
                "warning_cred_saved_refreshed", "warning_cred_saved_failed", "warning_history_off",
                "warning_err_auth", "warning_err_rate", "warning_err_status", "warning_err_net",
                "warning_err_parse", "warning_err_host",
            ):
                self.assertTrue(ui.get(key), (lang, key))
        self.assertEqual(admin_ui("zh")["source_warning"], "天气预警")
        self.assertEqual(admin_ui("en")["source_warning"], "Weather alerts")
        self.assertEqual(admin_ui("zh")["warning_cred_saved_failed"], "凭据已保存，天气预警暂未拉到")
        self.assertEqual(admin_ui("en")["warning_cred_saved_failed"], "Credentials saved, but weather alerts could not be fetched yet.")


class HealthHistoryWarningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "health_history.json"
        health_history.init(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_record_enabled_and_series_shape(self):
        health_history.record({"sources": [
            {"id": "weather", "ok": True, "error": "", "value": 20},
            {"id": "aqi", "ok": True, "error": "", "value": 42, "cn_value": 57},
            {"id": "quote", "ok": False, "error": "x"},
            {"id": "ics", "ok": True, "error": "", "enabled": False},
            {"id": "warning", "ok": False, "error": "", "enabled": False},
        ]})
        health_history.record({"sources": [
            {"id": "warning", "ok": True, "error": "", "enabled": True},
            {"id": "ics", "ok": True, "error": "", "enabled": "nope"},
        ]})
        series = health_history.series()["sources"]
        self.assertEqual(list(series.keys()), ["weather", "aqi", "quote", "ics", "warning"])
        first = series["warning"][0]
        self.assertEqual((first["ok"], first["error"], first["enabled"]), (False, "", False))
        self.assertNotIn("value", first)
        second = series["warning"][1]
        self.assertEqual((second["ok"], second["enabled"]), (True, True))
        self.assertEqual(series["ics"][0]["enabled"], False)
        self.assertNotIn("enabled", series["ics"][1])  # 非 bool 不存
        self.assertNotIn("enabled", series["weather"][0])
        stored = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertNotIn("enabled", stored["points"][1]["sources"]["ics"])

    def test_old_history_file_without_enabled_or_warning(self):
        old_at = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds")
        self.path.write_text(
            json.dumps({"points": [{"at": old_at, "sources": {"weather": {"ok": True, "error": ""}, "aqi": {"ok": False, "error": "x"}}}]}),
            encoding="utf-8",
        )
        health_history.init(self.path)
        series = health_history.series()["sources"]
        self.assertEqual(series["warning"], [])
        self.assertNotIn("enabled", series["weather"][0])
        self.assertFalse(series["aqi"][0]["ok"])


class AdminApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.env = patch.dict(
            os.environ,
            {
                "SETTINGS_PATH": str(self.dir / "settings.json"),
                "ADMIN_PASSWORD": PASSWORD,
                "SECRET_KEY": "unit-test-secret",
                "QWEATHER_KEY": "",
                "QWEATHER_API_HOST": "",
            },
        )
        self.env.start()
        os.environ.pop("WIDGET_CENTER_URL", None)
        self.patches = [
            patch("server.service.fetch_weather", return_value=FAKE_WEATHER),
            patch("server.service.fetch_aqi", return_value=FAKE_AQI),
            patch("server.ics.refresh", return_value=None),
            patch("server.quotes.refresh_if_stale", return_value=None),
        ]
        for item in self.patches:
            item.start()
        from server.app import create_app

        self.app = create_app()
        self.client = self.app.test_client()
        self.client.post("/admin/api/login", json={"password": PASSWORD}, headers=self._headers())

    def tearDown(self):
        for item in self.patches:
            item.stop()
        self.env.stop()
        self.tmp.cleanup()

    def _headers(self):
        return {"X-Requested-With": "kindle-admin"}

    def _get_creds(self, client=None, query=""):
        return (client or self.client).get("/admin/api/qweather-credentials" + query, headers=self._headers())

    def _post_creds(self, body, client=None, query=""):
        return (client or self.client).post(
            "/admin/api/qweather-credentials" + query,
            data=json.dumps(body) if not isinstance(body, (bytes, str)) else body,
            headers={**self._headers(), "Content-Type": "application/json"},
        )

    def test_get_guards_shape_and_no_key_echo(self):
        fresh = self.app.test_client()
        self.assertEqual(self._get_creds(fresh).status_code, 401)
        res = self._get_creds()
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.headers.get("Cache-Control"), "no-store")
        self.assertEqual(res.get_json(), {"ok": True, "data": {
            "credential_source": "none", "auth_type": "", "api_host": "",
            "has_key": False, "has_private_key": False, "kid": "", "iss": "", "sub": "", "public_key": "",
        }})
        # 保存后 GET 不回显 KEY（明文/掩码均无）
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(lambda u, k: _response(200, _wpayload([])))):
            saved = self._post_creds({"key": "super-secret-key", "api_host": "HTTPS://ABCXYZ.QWEATHERAPI.COM."})
        self.assertEqual(saved.status_code, 200, saved.get_data(as_text=True))
        body = self._get_creds()
        data = body.get_json()["data"]
        self.assertEqual(data, {
            "credential_source": "saved", "auth_type": "apikey", "api_host": "abcxyz.qweatherapi.com",
            "has_key": True, "has_private_key": False, "kid": "", "iss": "", "sub": "", "public_key": "",
        })
        self.assertNotIn("super-secret-key", body.get_data(as_text=True))
        self.assertIn("api_host", data)
        # 管理端 HTML 不含凭据
        html = self.client.get("/admin", headers=self._headers()).get_data(as_text=True)
        self.assertNotIn("super-secret-key", html)

    def test_post_guards(self):
        fresh = self.app.test_client()
        anon = fresh.post(
            "/admin/api/qweather-credentials",
            data=json.dumps({"key": KEY, "api_host": HOST}),
            headers={**self._headers(), "Content-Type": "application/json"},
        )
        self.assertEqual(anon.status_code, 401)
        no_csrf = self.client.post(
            "/admin/api/qweather-credentials",
            data=json.dumps({"key": KEY, "api_host": HOST}),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(no_csrf.status_code, 403)
        with patch.dict(os.environ, {"ADMIN_PASSWORD": ""}):
            disabled = self._post_creds({"key": KEY, "api_host": HOST})
        self.assertEqual(disabled.status_code, 503)
        self.assertEqual(disabled.get_json()["error"]["code"], "ADMIN_DISABLED")

    def test_post_body_and_field_validation(self):
        fake = FakeGet(lambda u, k: _response(500))
        with patch("server.weather_warning.requests.get", side_effect=fake):
            bad_body = self._post_creds(b"[1,2,3]")
            too_big = self._post_creds(b'{"key":"' + b"a" * 2100 + b'","api_host":"x"}')
            bad_fields = self._post_creds({"key": "has space", "api_host": "http://evil.com/path"})
            bad_fields_en = self._post_creds({"key": "", "api_host": "evil.com"}, query="?lang=en")
        for res in (bad_body, too_big):
            self.assertEqual(res.status_code, 400)
            err = res.get_json()["error"]
            self.assertEqual(err["code"], "QWEATHER_CREDENTIAL_INVALID")
            self.assertIn("2048", err["message"])
        self.assertEqual(fake.calls, [])  # 校验不通过不触发拉取
        self.assertFalse((self.dir / "qweather_credentials.json").exists())
        res = bad_fields
        self.assertEqual(res.status_code, 400)
        err = res.get_json()["error"]
        self.assertEqual(err["code"], "QWEATHER_CREDENTIAL_INVALID")
        self.assertEqual({d["field"] for d in err["details"]}, {"key", "api_host"})
        self.assertIn("KEY 须为 1–128 位可见字符", json.dumps(err, ensure_ascii=False))
        self.assertIn("API Host 须为和风专属域名（*.qweatherapi.com）", json.dumps(err, ensure_ascii=False))
        self.assertEqual(self._get_creds().get_json()["data"]["credential_source"], "none")
        # 英文错误本地化
        en_err = bad_fields_en.get_json()["error"]
        self.assertEqual(en_err["code"], "QWEATHER_CREDENTIAL_INVALID")
        self.assertTrue(any("The KEY must be 1–128 visible characters" in d["message"] for d in en_err["details"]))

    def test_save_success_immediate_refresh_and_payload(self):
        alerts = [_alert(id_="p1", color="orange", event="大风", headline="大风橙色预警", effective="2027-01-02T10:00:00Z")]
        fake = FakeGet(lambda u, k: _response(200, _wpayload(alerts)))
        with patch("server.weather_warning.requests.get", side_effect=fake):
            res = self._post_creds({"key": KEY, "api_host": "HTTPS://" + HOST})
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        data = res.get_json()["data"]
        self.assertEqual(data["credential_source"], "saved")
        self.assertTrue(data["has_key"])
        self.assertEqual(data["api_host"], HOST)
        self.assertTrue(data["refreshed"])
        self.assertEqual(set(data["warning"]), {"ok", "at", "error", "enabled"})
        self.assertTrue(data["warning"]["ok"] and data["warning"]["enabled"] and data["warning"]["error"] == "")
        self.assertNotIn(KEY, res.get_data(as_text=True))
        self.assertEqual(fake.calls[0][1]["timeout"], 6.0)  # 保存即时拉取 6s 预算
        self.assertEqual(fake.calls[0][1]["headers"], {"X-QW-Api-Key": KEY})
        self.assertNotIn(KEY, fake.calls[0][0])
        self.assertTrue((self.dir / "qweather_credentials.json").exists())
        # 回到今日页时立即使用新预警（无需等节拍）
        dash = self.client.get("/api/v1/dashboard.json").get_json()
        self.assertEqual([i["id"] for i in dash["weather_warning"]], ["p1"])
        self.assertEqual(dash["weather_warning"][0]["level"], "orange")

    def test_save_jwt_credentials_via_api(self):
        _, private_pem, _ = _ed25519_keypair()
        fake = FakeGet(lambda u, k: _response(200, _wpayload([])))
        body = {
            "auth_type": "jwt",
            "kid": "cred-kid-01",
            "iss": "Q123456789",
            "sub": "proj-001",
            "private_key": private_pem,
            "api_host": HOST,
        }
        with patch("server.weather_warning.requests.get", side_effect=fake):
            res = self._post_creds(body)
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        data = res.get_json()["data"]
        self.assertEqual(data["auth_type"], "jwt")
        self.assertTrue(data["has_private_key"])
        self.assertEqual(data["kid"], "cred-kid-01")
        self.assertNotIn("PRIVATE KEY", res.get_data(as_text=True))
        self.assertEqual(set(fake.calls[0][1]["headers"]), {"Authorization"})
        self.assertTrue(fake.calls[0][1]["headers"]["Authorization"].startswith("Bearer "))
        # GET 不回显私钥
        got = self._get_creds()
        self.assertNotIn("PRIVATE KEY", got.get_data(as_text=True))
        self.assertEqual(got.get_json()["data"]["auth_type"], "jwt")
        # 非法 JWT 字段 → 400 逐字段
        bad = self._post_creds({
            "auth_type": "jwt", "kid": "", "iss": "bad", "sub": "", "private_key": "x", "api_host": HOST,
        })
        self.assertEqual(bad.status_code, 400)
        fields = {d["field"] for d in bad.get_json()["error"]["details"]}
        self.assertEqual(fields, {"kid", "iss", "sub", "private_key"})

    def test_keypair_generate_endpoint(self):
        fresh = self.app.test_client()
        anon = fresh.post("/admin/api/qweather-credentials/keypair", headers=self._headers())
        self.assertEqual(anon.status_code, 401)
        no_csrf = self.client.post("/admin/api/qweather-credentials/keypair")
        self.assertEqual(no_csrf.status_code, 403)
        res = self.client.post("/admin/api/qweather-credentials/keypair", headers=self._headers())
        self.assertEqual(res.status_code, 200)
        data = res.get_json()["data"]
        self.assertIn("BEGIN PUBLIC KEY", data["public_key"])
        self.assertNotIn("PRIVATE KEY", res.get_data(as_text=True))
        got = self._get_creds().get_json()["data"]
        self.assertEqual(got["public_key"], data["public_key"])
        self.assertEqual(got["credential_source"], "none")
        # 生成后无需粘贴私钥即可保存 JWT
        fake = FakeGet(lambda u, k: _response(200, _wpayload([])))
        with patch("server.weather_warning.requests.get", side_effect=fake):
            saved = self._post_creds({
                "auth_type": "jwt", "kid": "cred-kid-01", "iss": "Q123456789", "sub": "proj-001", "api_host": HOST,
            })
        self.assertEqual(saved.status_code, 200, saved.get_data(as_text=True))
        saved_data = saved.get_json()["data"]
        self.assertEqual(saved_data["public_key"], data["public_key"])
        self.assertEqual(saved_data["auth_type"], "jwt")
        self.assertTrue(saved_data["has_private_key"])

    def test_save_succeeds_even_when_refresh_fails(self):
        fake = FakeGet(lambda u, k: (_ for _ in ()).throw(requests.exceptions.ConnectTimeout("slow")))
        with patch("server.weather_warning.requests.get", side_effect=fake):
            res = self._post_creds({"key": KEY, "api_host": HOST})
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        data = res.get_json()["data"]
        self.assertFalse(data["refreshed"])
        self.assertEqual(data["credential_source"], "saved")
        self.assertFalse(data["warning"]["ok"])
        self.assertTrue(data["warning"]["enabled"])
        self.assertEqual(data["warning"]["error"], "和风预警接口连接失败")
        # 凭据已落盘不回滚
        self.assertEqual(self._get_creds().get_json()["data"]["credential_source"], "saved")
        sources = self.client.get("/admin/api/sources", headers=self._headers()).get_json()["data"]["sources"]
        warning = next(s for s in sources if s["id"] == "warning")
        self.assertEqual((warning["enabled"], warning["ok"], warning["error"]), (True, False, "和风预警接口连接失败"))

    def test_post_io_failure_returns_500(self):
        with patch("server.weather_warning.os.replace", side_effect=OSError("disk full")):
            res = self._post_creds({"key": KEY, "api_host": HOST})
        self.assertEqual(res.status_code, 500)
        err = res.get_json()["error"]
        self.assertEqual(err["code"], "QWEATHER_CREDENTIAL_IO_FAILED")
        self.assertEqual(err["message"], "凭据写入失败，未改动")
        with patch("server.weather_warning.os.replace", side_effect=OSError("disk full")):
            en = self._post_creds({"key": KEY, "api_host": HOST}, query="?lang=en")
        self.assertEqual(en.get_json()["error"]["message"], "Could not save credentials. Nothing was changed")
        self.assertEqual(self._get_creds().get_json()["data"]["credential_source"], "none")

    def test_blank_key_keeps_saved_and_env_source_requires_key(self):
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(lambda u, k: _response(200, _wpayload([])))):
            self.assertEqual(self._post_creds({"key": "first-key", "api_host": HOST}).status_code, 200)
            res = self._post_creds({"key": "", "api_host": "abc.qweatherapi.com"})
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.get_json()["data"]["api_host"], "abc.qweatherapi.com")
            again = self._post_creds({"api_host": "abc.qweatherapi.com"})
            self.assertEqual(again.status_code, 200)
        stored = json.loads((self.dir / "qweather_credentials.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["key"], "first-key")
        # env 来源：留空 key 不会复制 env key → 400
        weather_warning.init(self.dir / "fresh_credentials.json")
        with patch.dict(os.environ, {"QWEATHER_KEY": "env-key", "QWEATHER_API_HOST": "env.qweatherapi.com"}):
            status = self._get_creds().get_json()["data"]
            self.assertEqual(status, {
                "credential_source": "env", "auth_type": "apikey", "api_host": "env.qweatherapi.com",
                "has_key": True, "has_private_key": False, "kid": "", "iss": "", "sub": "", "public_key": "",
            })
            bad = self._post_creds({"key": "", "api_host": "abc.qweatherapi.com"})
        self.assertEqual(bad.status_code, 400)
        self.assertTrue(any(d["field"] == "key" for d in bad.get_json()["error"]["details"]))

    def test_backup_export_reset_and_import_exclude_credentials(self):
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(lambda u, k: _response(200, _wpayload([])))):
            self.assertEqual(self._post_creds({"key": "secret-key-7", "api_host": HOST}).status_code, 200)
        cred_file = self.dir / "qweather_credentials.json"
        before = cred_file.read_bytes()
        # settings / 导出不含凭据
        settings_res = self.client.get("/admin/api/settings", headers=self._headers())
        self.assertNotIn("secret-key-7", settings_res.get_data(as_text=True))
        self.assertNotIn(HOST, settings_res.get_data(as_text=True))
        export = self.client.get("/admin/api/settings/export", headers=self._headers())
        self.assertNotIn("secret-key-7", export.get_data(as_text=True))
        self.assertNotIn("qweather", export.get_data(as_text=True))
        # 备份 zip 白名单不含凭据
        backup = self.client.get("/admin/api/backup", headers=self._headers())
        self.assertEqual(backup.status_code, 200)
        zf = zipfile.ZipFile(io.BytesIO(backup.get_data()))
        self.assertNotIn("qweather_credentials.json", zf.namelist())
        self.assertIn("settings.json", zf.namelist())
        # 偷带凭据文件的恢复请求被白名单拒绝（400 不落盘），原凭据不受影响
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as bad:
            bad.writestr("settings.json", zf.read("settings.json"))
            bad.writestr("qweather_credentials.json", json.dumps({"key": "evil", "api_host": HOST}))
        restored = self.client.post(
            "/admin/api/backup/restore",
            data={"file": (io.BytesIO(buf.getvalue()), "bad.zip")},
            headers=self._headers(),
            content_type="multipart/form-data",
        )
        self.assertEqual(restored.status_code, 400)
        self.assertEqual(restored.get_json()["error"]["code"], "BACKUP_INVALID")
        self.assertEqual(cred_file.read_bytes(), before)
        # 恢复默认 / 导入不改动凭据
        reset = self.client.post("/admin/api/settings/reset", headers=self._headers())
        self.assertEqual(reset.status_code, 200)
        self.assertEqual(cred_file.read_bytes(), before)
        self.assertEqual(self._get_creds().get_json()["data"]["credential_source"], "saved")
        # 重启（重新加载）后凭据仍生效
        weather_warning.init(cred_file)
        self.assertEqual(weather_warning.resolve_credentials(), {"auth_type": "apikey", "key": "secret-key-7", "api_host": HOST})

    def test_sources_history_warning_and_unconfigured_gray(self):
        sources = self.client.get("/admin/api/sources", headers=self._headers()).get_json()["data"]["sources"]
        self.assertEqual([s["id"] for s in sources], ["weather", "aqi", "quote", "ics", "warning"])
        warning = sources[-1]
        self.assertEqual(set(warning), {"id", "ok", "at", "error", "enabled"})
        self.assertEqual((warning["ok"], warning["at"], warning["error"], warning["enabled"]), (False, None, "", False))
        # 触发一次天气刷新 → 快照一拍（未配置拍 enabled=false 且无 value）
        self.client.get("/api/v1/dashboard.json")
        history = self.client.get("/admin/api/sources/history", headers=self._headers()).get_json()["data"]
        self.assertEqual(history["units"], {"temp": "c", "aqi": "us"})
        self.assertIn("warning", history["sources"])
        point = history["sources"]["warning"][-1]
        self.assertEqual((point["ok"], point["error"], point["enabled"]), (False, "", False))
        self.assertNotIn("value", point)
        # 配置凭据并刷新成功后再拍 → enabled true / ok true
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(lambda u, k: _response(200, _wpayload([_alert(id_="s1")])))):
            self.assertEqual(self._post_creds({"key": KEY, "api_host": HOST}).status_code, 200)
        sources = self.client.get("/admin/api/sources", headers=self._headers()).get_json()["data"]["sources"]
        warning = next(s for s in sources if s["id"] == "warning")
        self.assertEqual((warning["enabled"], warning["ok"], warning["error"]), (True, True, ""))

    def test_widget_catalog_contains_weather_warning(self):
        catalog = self.client.get("/admin/api/widget-catalog", headers=self._headers()).get_json()["data"]
        system = {item["id"]: item for item in catalog["system"]}
        self.assertIn("weather_warning", system)
        item = system["weather_warning"]
        self.assertEqual((item["w"], item["h"]), (646, 132))
        self.assertEqual(item["name"], "天气预警")
        self.assertEqual([opt["key"] for opt in item["options"]], ["border"])
        en = self.client.get("/admin/api/widget-catalog?lang=en", headers=self._headers()).get_json()["data"]
        self.assertEqual(next(i for i in en["system"] if i["id"] == "weather_warning")["name"], "Weather alerts")

    def test_layout_save_region_env_and_etag(self):
        settings = self.client.get("/admin/api/settings", headers=self._headers()).get_json()["data"]["settings"]
        page = settings["pages"][0]
        page["layout"] = [b for b in page["layout"] if b["widget"] != "scene"]
        page["layout"].append(
            {"widget": "weather_warning", "id": "weather_warning", "x": 56, "y": 800, "w": 646, "h": 132, "z": 9, "options": {"border": True}}
        )
        saved = self.client.post("/admin/api/settings/save", json=settings, headers=self._headers())
        self.assertEqual(saved.status_code, 200, saved.get_data(as_text=True))
        after = self.client.get("/admin/api/settings", headers=self._headers()).get_json()["data"]["settings"]
        block = next(b for b in after["pages"][0]["layout"] if b["widget"] == "weather_warning")
        self.assertEqual(block["id"], "weather_warning")
        self.assertEqual(block["options"], {"border": True})
        env = self.client.get("/api/v1/dashboard.env").get_data(as_text=True)
        self.assertIn("R_TODAY_WEATHER_WARNING_X=56", env)
        self.assertIn("R_TODAY_WEATHER_WARNING_Y=800", env)
        self.assertIn("R_TODAY_WEATHER_WARNING_W=646", env)
        self.assertIn("R_TODAY_WEATHER_WARNING_H=132", env)
        self.assertIn('R_TODAY_WEATHER_WARNING_URL="', env)
        self.assertIn('R_TODAY_WEATHER_WARNING_ETAG="', env)
        self.assertIn("WEATHER_WARNING", env.split('R_TODAY_REGIONS="')[1].split('"')[0])
        empty = self.client.get("/r/today/weather_warning.png")
        self.assertEqual(empty.status_code, 200)
        self.assertEqual(empty.mimetype, "image/png")
        self.assertEqual(empty.get_data()[:8], b"\x89PNG\r\n\x1a\n")
        empty_etag = empty.headers["ETag"]
        # 预警出现 → ETag 变化
        alerts = [_alert(id_="et1", color="red", event="暴雨", headline="暴雨红色预警", effective="2027-01-02T10:00:00Z")]
        with patch("server.weather_warning.requests.get", side_effect=FakeGet(lambda u, k: _response(200, _wpayload(alerts)))):
            self.assertEqual(self._post_creds({"key": KEY, "api_host": HOST}).status_code, 200)
        changed = self.client.get("/r/today/weather_warning.png")
        self.assertEqual(changed.status_code, 200)
        self.assertNotEqual(changed.headers["ETag"], empty_etag)
        dash = self.client.get("/api/v1/dashboard.json").get_json()
        self.assertEqual([i["id"] for i in dash["weather_warning"]], ["et1"])
        # 非法区域名仍 404
        self.assertEqual(self.client.get("/r/today/no-such.png").status_code, 404)
        self.assertEqual(self.client.get("/r/today/bad.name.png").status_code, 404)


if __name__ == "__main__":
    unittest.main()
