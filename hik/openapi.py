"""海康 iSecure Center / 综合安防管理平台 OpenAPI 客户端（Artemis 签名）。"""
from __future__ import annotations

import base64
import hashlib
import hmac
import time
import uuid

import requests
import urllib3

from core.models import DeviceRow

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

ARTEMIS_PREFIX = "/artemis"


class HikError(Exception):
    def __init__(self, message: str, code: str | None = None, payload: dict | None = None):
        super().__init__(message)
        self.code = code
        self.payload = payload or {}


def _first(item: dict, *keys: str, default: str = "") -> str:
    for key in keys:
        value = item.get(key)
        if value is not None and str(value).strip() != "":
            return str(value).strip()
    return default


class OpenApiClient:
    def __init__(
        self,
        base_url: str,
        app_key: str,
        app_secret: str,
        verify_tls: bool = False,
        timeout: int = 15,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.app_key = app_key.strip()
        self.app_secret = app_secret.strip()
        self.timeout = timeout
        self.session = requests.Session()
        self.session.verify = verify_tls
        self.session.headers.update({"Accept": "*/*", "Content-Type": "application/json"})

    # ---------- 签名 ----------
    def _signature(self, method: str, sign_path: str) -> dict:
        nonce = str(uuid.uuid4())
        timestamp = str(int(round(time.time() * 1000)))
        header_block = (
            f"x-ca-key:{self.app_key}\n"
            f"x-ca-nonce:{nonce}\n"
            f"x-ca-timestamp:{timestamp}"
        )
        string_to_sign = (
            f"{method}\n"
            f"*/*\n"
            f"application/json\n"
            f"{header_block}\n"
            f"{sign_path}"
        )
        digest = hmac.new(
            self.app_secret.encode("utf-8"),
            string_to_sign.encode("utf-8"),
            digestmod=hashlib.sha256,
        ).digest()
        signature = base64.b64encode(digest).decode("utf-8")
        return {
            "x-ca-key": self.app_key,
            "x-ca-nonce": nonce,
            "x-ca-timestamp": timestamp,
            "x-ca-signature": signature,
            "x-ca-signature-headers": "x-ca-key,x-ca-nonce,x-ca-timestamp",
        }

    def request(self, api_path: str, payload: dict | None = None, method: str = "POST") -> dict:
        if not self.app_key or not self.app_secret:
            raise HikError("尚未填写 OpenAPI appKey/appSecret，请先在“连接配置”中填写")
        sign_path = ARTEMIS_PREFIX + api_path
        headers = self._signature(method, sign_path)
        url = self.base_url + sign_path
        body = payload if payload is not None else {}
        try:
            response = self.session.request(
                method, url, json=body, headers=headers, timeout=self.timeout
            )
        except requests.exceptions.SSLError as exc:
            raise HikError(f"TLS 证书校验失败，可在配置中关闭证书校验：{exc}") from exc
        except requests.exceptions.RequestException as exc:
            raise HikError(f"网络请求失败：{exc}") from exc

        text = response.text or ""
        try:
            data = response.json()
        except ValueError:
            raise HikError(
                f"接口返回非 JSON（HTTP {response.status_code}），请检查平台地址是否正确",
                payload={"raw": text[:500]},
            ) from None

        code = str(data.get("code", ""))
        if response.status_code >= 400:
            raise HikError(
                f"HTTP {response.status_code}：{data.get('msg') or text[:200]}",
                code=code,
                payload=data,
            )
        if code not in ("0", "0.0"):
            msg = data.get("msg") or "接口调用失败"
            hint = ""
            if code == "0x02401008":
                hint = "（应用未授权该接口，请在开放平台为应用勾选对应能力，如“资源目录”）"
            elif code.startswith("0x02401"):
                if "appkey" in msg.lower():
                    hint = "（appKey 不存在，请确认已在平台开放平台创建应用）"
                else:
                    hint = "（签名校验失败，请确认 appKey/appSecret 与服务器时间）"
            raise HikError(f"{msg}{hint}", code=code, payload=data)
        return data

    # ---------- 分页 ----------
    def _page_all(
        self,
        api_path: str,
        payload: dict | None = None,
        page_size: int = 500,
        max_pages: int = 200,
    ) -> list[dict]:
        results: list[dict] = []
        page_no = 1
        while page_no <= max_pages:
            body = dict(payload or {})
            body["pageNo"] = page_no
            body["pageSize"] = page_size
            data = self.request(api_path, body).get("data") or {}
            items = data.get("list") or data.get("rows") or []
            if not isinstance(items, list):
                break
            results.extend(items)
            total = int(data.get("total") or 0)
            if len(items) < page_size or (total and len(results) >= total):
                break
            page_no += 1
        return results

    # ---------- 业务接口 ----------
    def get_cameras(self, cfg: dict) -> list[dict]:
        page_size = int(cfg["openapi"].get("page_size") or 500)
        paths = cfg["openapi"]["paths"]
        preferred = str(cfg["openapi"].get("camera_api") or "v1")
        order = ["camera_v1", "camera_v2"] if preferred == "v1" else ["camera_v2", "camera_v1"]
        errors: list[str] = []
        for key in order:
            try:
                return self._page_all(paths[key], {}, page_size)
            except HikError as exc:
                errors.append(f"{key}: {exc}")
        raise HikError("无法获取监控点列表：" + "；".join(errors))

    def get_encode_devices(self, cfg: dict) -> list[dict]:
        page_size = int(cfg["openapi"].get("page_size") or 500)
        paths = cfg["openapi"]["paths"]
        errors: list[str] = []
        for key in ("encode_v2", "encode_v1"):
            try:
                return self._page_all(paths[key], {}, page_size)
            except HikError as exc:
                errors.append(f"{key}: {exc}")
        raise HikError("无法获取编码设备列表：" + "；".join(errors))

    def get_regions(self, cfg: dict) -> list[dict]:
        page_size = int(cfg["openapi"].get("page_size") or 500)
        path = cfg["openapi"]["paths"]["region_v2"]
        payload = {"resourceType": "region"}
        return self._page_all(path, payload, page_size)

    def test(self) -> str:
        data = self.request(
            "/api/resource/v1/cameras", {"pageNo": 1, "pageSize": 1}
        ).get("data") or {}
        total = data.get("total", "未知")
        return f"连接成功，监控点总数：{total}"

    # ---------- 清单组装 ----------
    def load_inventory(self, cfg: dict) -> tuple[list[DeviceRow], dict]:
        camera_items = self.get_cameras(cfg)
        try:
            device_items = self.get_encode_devices(cfg)
        except HikError:
            device_items = []
        region_error = ""
        try:
            region_items = self.get_regions(cfg)
        except HikError as exc:
            region_items = []
            region_error = str(exc)

        device_map: dict[str, dict] = {}
        for item in device_items:
            code = _first(item, "indexCode", "encodeDevIndexCode")
            if code:
                device_map[code] = {
                    "name": _first(item, "name", "deviceName"),
                    "ip": _first(item, "ip", "ipAddress"),
                    "region_name": _first(item, "regionName"),
                }

        region_map: dict[str, str] = {}
        for item in region_items:
            code = _first(item, "indexCode", "regionIndexCode")
            name = _first(item, "name", "regionName")
            if code and name:
                region_map[code] = name

        rows: list[DeviceRow] = []
        missing_ip = 0
        for item in camera_items:
            camera_code = _first(item, "cameraIndexCode", "indexCode")
            camera_name = _first(item, "cameraName", "name")
            dev_code = _first(item, "encodeDevIndexCode", "parentIndexCode")
            region_code = _first(item, "regionIndexCode")
            device = device_map.get(dev_code, {})
            region_name = (
                region_map.get(region_code)
                or device.get("region_name", "")
                or _first(item, "regionName", "regionPathName").strip("/").replace("/", " / ")
            )
            row = DeviceRow(
                camera_index_code=camera_code,
                camera_name=camera_name,
                encode_dev_index_code=dev_code,
                device_name=device.get("name", ""),
                region_code=region_code,
                region_name=region_name,
                channel_no=_first(item, "chanNum", "channelNo", default="1"),
                treaty_type=_first(item, "treatyType"),
                device_ip=device.get("ip", ""),
                device_port=int(cfg["isapi"].get("default_port") or 80),
                target_name=camera_name,
            )
            if not row.device_ip:
                missing_ip += 1
            rows.append(row)

        stats = {
            "cameras": len(camera_items),
            "devices": len(device_items),
            "regions": len(region_items),
            "missing_ip": missing_ip,
            "region_error": region_error,
        }
        return rows, stats
