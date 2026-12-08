"""平台 Web 端登录与内部接口调用。

OpenAPI 只读，监控点改名需要走平台登录态下的内部接口：
1. POST /portal/cas/login/submit 登录（验证码未开启时可为空）
2. POST /portal/front/user/getJwtToken 获取 JWT
3. 通过 portal 代理 /portal/front/common/transparent 或直连 /vms/api 调用内部接口
"""
from __future__ import annotations

import base64
import re

import requests
import urllib3
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import padding

from core.config import base_url

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)


def _normalize_public_key(text: str) -> str:
    key = (text or "").strip()
    if "BEGIN" in key:
        return key
    body = "".join(key.split())
    lines = [body[i:i + 64] for i in range(0, len(body), 64)]
    return "-----BEGIN PUBLIC KEY-----\n" + "\n".join(lines) + "\n-----END PUBLIC KEY-----"


def _rsa_encrypt(public_key: str, plain_text: str) -> str:
    """与门户前端一致：RSAES-PKCS1-v1_5 + Base64。"""
    key = serialization.load_pem_public_key(_normalize_public_key(public_key).encode("utf-8"))
    cipher = key.encrypt(plain_text.encode("utf-8"), padding.PKCS1v15())
    return base64.b64encode(cipher).decode("ascii")


def _pwd_level(password: str, username: str = "") -> int:
    if len(password) < 8 or len(password) > 20:
        return 0
    if username and (username in password or username[::-1] in password):
        return 0
    if any(token in password for token in ("123", "admin")):
        return 0
    classes = 0
    if re.search(r"[a-z]", password):
        classes += 1
    if re.search(r"[A-Z]", password):
        classes += 1
    if re.search(r"[0-9]", password):
        classes += 1
    if re.search(r"[`~!@#$%^&*()\-+=<>?:\"{}|,./;'\[\]·~！￥%……（）——《》？：“”【】、；‘，。、]", password):
        classes += 1
    return classes


class PortalError(Exception):
    pass


class PortalClient:
    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.base = base_url(cfg)
        self.timeout = int(cfg["platform"].get("timeout") or 15)
        self.session = requests.Session()
        self.session.verify = bool(cfg["platform"].get("verify_tls", False))
        self.jwt = ""
        self.logged_in = False
        self.username = ""

    # ---------- 基础 ----------
    def _referer(self) -> str:
        return self.base + "/portal/ui/"

    def _headers(self, json_body: bool = True) -> dict:
        headers = {
            "X-Requested-With": "XMLHttpRequest",
            "Referer": self._referer(),
        }
        if json_body:
            headers["Content-Type"] = "application/json"
        return headers

    @staticmethod
    def _json(response: requests.Response) -> dict:
        if "text/html" in response.headers.get("Content-Type", ""):
            raise PortalError(
                f"接口返回了 HTML 页面（HTTP {response.status_code}），通常表示登录态失效"
            )
        try:
            return response.json()
        except ValueError:
            raise PortalError(f"接口返回非 JSON（HTTP {response.status_code}）") from None

    # ---------- 登录 ----------
    def login(
        self,
        username: str,
        password: str,
        verify_code: str = "",
        verify_code_id: str = "",
    ) -> str:
        if not username or not password:
            raise PortalError("请先填写平台账号和密码")
        paths = self.cfg["portal"]["paths"]
        try:
            self.session.get(
                self.base + "/portal/ui/login",
                timeout=self.timeout,
                headers={"Referer": self.base + "/"},
            )
        except requests.exceptions.RequestException as exc:
            raise PortalError(f"无法访问平台登录页：{exc}") from exc

        try:
            public_key = self._fetch_public_key()
        except PortalError:
            # 部分旧版本门户没有公钥接口，按明文提交
            public_key = ""
        user_value, pass_value = username, password
        if public_key:
            try:
                user_value = _rsa_encrypt(public_key, username)
                pass_value = _rsa_encrypt(public_key, password)
            except Exception as exc:  # noqa: BLE001
                raise PortalError(f"登录公钥加密失败：{exc}") from exc

        payload = {
            "serviceUrl": self.base + "/portal/ui/",
            "language": "zh_CN",
            "publicKey": public_key,
            "userName": user_value,
            "password": pass_value,
            "verifyCode": verify_code,
            "verifyCodeId": verify_code_id,
            "remember": True,
            "pwdLevel": _pwd_level(password, username),
        }
        try:
            response = self.session.post(
                self.base + paths["login"],
                json=payload,
                headers=self._headers(),
                timeout=self.timeout,
            )
        except requests.exceptions.RequestException as exc:
            raise PortalError(f"登录请求失败：{exc}") from exc

        data = self._json(response)
        code = str(data.get("code", ""))
        if code not in ("0", "0.0"):
            msg = data.get("msg") or "登录失败"
            raise PortalError(msg)

        redirect_url = data.get("data")
        if isinstance(redirect_url, dict):
            redirect_url = (
                redirect_url.get("url")
                or redirect_url.get("redirectUrl")
                or redirect_url.get("redirectURL")
                or ""
            )
        if redirect_url:
            # CAS 登录成功后返回带 service ticket 的 SSO 地址，必须跟进以建立门户会话
            try:
                self.session.get(
                    str(redirect_url),
                    timeout=self.timeout,
                    headers={"Referer": self.base + "/portal/ui/login"},
                )
            except requests.exceptions.RequestException as exc:
                raise PortalError(f"登录成功但 SSO 会话建立失败：{exc}") from exc

        self.username = username
        self.logged_in = self.is_logged_in() or bool(redirect_url)
        try:
            self.jwt = self._fetch_jwt()
        except PortalError:
            # 门户代理模式只依赖登录态 Cookie，JWT 获取失败不阻断登录
            self.jwt = ""
        return self.jwt

    def _fetch_public_key(self) -> str:
        try:
            response = self.session.get(
                self.base + "/portal/front/public/key",
                headers=self._headers(False),
                timeout=self.timeout,
            )
        except requests.exceptions.RequestException as exc:
            raise PortalError(f"获取登录公钥失败：{exc}") from exc
        data = self._json(response)
        if str(data.get("code", "")) not in ("0", "0.0"):
            raise PortalError(data.get("msg") or "获取登录公钥失败")
        payload = data.get("data")
        key = payload.get("publicKey") if isinstance(payload, dict) else payload
        return str(key or "")

    def _fetch_jwt(self) -> str:
        paths = self.cfg["portal"]["paths"]
        try:
            response = self.session.post(
                self.base + paths["jwt"],
                json={},
                headers=self._headers(),
                timeout=self.timeout,
            )
        except requests.exceptions.RequestException as exc:
            raise PortalError(f"获取 JWT 失败：{exc}") from exc
        data = self._json(response)
        if str(data.get("code", "")) not in ("0", "0.0"):
            raise PortalError(data.get("msg") or data.get("errorCode") or "获取 JWT 失败")
        token = data.get("data")
        if not token:
            raise PortalError("平台未返回 JWT，可能账号无门户访问权限")
        return str(token)

    def is_logged_in(self) -> bool:
        try:
            response = self.session.get(
                self.base + "/portal/front/common/isLogin",
                headers=self._headers(False),
                timeout=self.timeout,
            )
            data = self._json(response)
            return str(data.get("code")) in ("0", "0.0") and bool(data.get("data"))
        except Exception:
            return False

    def ensure_login(self) -> None:
        mode = str(self.cfg["portal"].get("write_mode") or "transparent")
        if self.logged_in:
            if mode == "vms" and not self.jwt:
                self.jwt = self._fetch_jwt()
            return
        cfg = self.cfg["portal"]
        self.login(
            cfg.get("username", ""),
            cfg.get("password", ""),
            cfg.get("verify_code", ""),
        )

    # ---------- 内部接口 ----------
    def invoke(self, url_path: str, payload: dict | None = None, method: str = "post") -> dict:
        """调用 VMS 内部接口，返回 data 字段。

        write_mode=transparent 时通过 portal 代理转发（推荐，自动带登录态）；
        write_mode=vms 时直连 /vms/api，使用 JWT。
        """
        self.ensure_login()
        payload = payload or {}
        portal_cfg = self.cfg["portal"]
        mode = str(portal_cfg.get("write_mode") or "transparent")
        if mode == "transparent":
            return self._via_transparent(url_path, payload, method)
        return self._via_vms(url_path, payload, method)

    def _via_transparent(self, url_path: str, payload: dict, method: str) -> dict:
        paths = self.cfg["portal"]["paths"]
        portal_cfg = self.cfg["portal"]
        body = {
            "componentId": portal_cfg.get("component_id") or "vms",
            "serviceType": portal_cfg.get("service_type") or "vmsweb",
            "url": url_path,
            "requestType": method.lower(),
            "requestBody": payload,
        }
        try:
            response = self.session.post(
                self.base + paths["transparent"],
                json=body,
                headers=self._headers(),
                timeout=self.timeout,
            )
        except requests.exceptions.RequestException as exc:
            raise PortalError(f"平台代理请求失败：{exc}") from exc

        data = self._json(response)
        if "status" in data and "body" in data:
            status = data.get("status")
            inner = data.get("body") or {}
            if isinstance(inner, str):
                raise PortalError(f"平台返回异常内容：{inner[:200]}")
            code = str(inner.get("code", ""))
            if str(status) != "200" or code not in ("0", "0.0"):
                raise PortalError(inner.get("msg") or f"平台代理返回 HTTP {status}")
            return inner.get("data") or {}
        code = str(data.get("code", ""))
        if code not in ("0", "0.0"):
            raise PortalError(data.get("msg") or "平台代理调用失败")
        return data.get("data") or {}

    def _via_vms(self, url_path: str, payload: dict, method: str) -> dict:
        if not self.jwt:
            raise PortalError(
                "未获取到 JWT，无法直连 VMS API；请在高级配置中改用“门户代理”写入方式"
            )
        prefix = str(self.cfg["portal"]["paths"].get("vms_prefix") or "/vms").rstrip("/")
        url = self.base + prefix + url_path
        token_header = str(self.cfg["portal"].get("token_header") or "Token")
        headers = self._headers()
        headers[token_header] = self.jwt
        try:
            if method.lower() == "get":
                response = self.session.get(
                    url, params=payload, headers=headers, timeout=self.timeout
                )
            else:
                response = self.session.post(
                    url, json=payload, headers=headers, timeout=self.timeout
                )
        except requests.exceptions.RequestException as exc:
            raise PortalError(f"VMS 接口请求失败：{exc}") from exc

        data = self._json(response)
        code = str(data.get("code", ""))
        if code not in ("0", "0.0"):
            raise PortalError(data.get("msg") or "VMS 接口调用失败")
        return data.get("data") or {}

    # ---------- 平台设备管理接口（sdmc） ----------
    def _sdmc(
        self,
        method: str,
        path: str,
        params: dict | None = None,
        json_body: dict | None = None,
        form_body: dict | None = None,
    ) -> dict:
        self.ensure_login()
        headers = self._headers(json_body is not None)
        headers["Referer"] = self.base + "/sdmc/vms/monitoringAids"

        def once() -> requests.Response:
            if method.upper() == "GET":
                return self.session.get(
                    self.base + path, params=params, headers=headers, timeout=self.timeout
                )
            if form_body is not None:
                return self.session.post(
                    self.base + path, data=form_body, headers=headers, timeout=self.timeout
                )
            return self.session.post(
                self.base + path, json=json_body, headers=headers, timeout=self.timeout
            )

        response = once()
        data = self._json(response)
        if isinstance(data, dict) and data.get("errorCode") == "pleaseRefreshByHeader":
            refresh = response.headers.get("refresh-url")
            if not refresh:
                raise PortalError("平台会话已失效，且未返回刷新地址")
            try:
                self.session.get(
                    refresh, headers={"Referer": self.base + "/portal/ui/"}, timeout=self.timeout
                )
            except requests.exceptions.RequestException as exc:
                raise PortalError(f"刷新平台会话失败：{exc}") from exc
            response = once()
            data = self._json(response)

        code = str(data.get("code", ""))
        if code not in ("0", "0.0"):
            raise PortalError(data.get("msg") or f"平台接口返回 {code}")
        return data.get("data") or {}

    def fetch_sync_cameras(self, camera_codes: list[str]) -> list[dict]:
        codes = ",".join(str(c) for c in camera_codes if c)
        if not codes:
            return []
        path = self.cfg["portal"]["paths"].get("sync_list") or "/sdmc/ui/vms/camera/fetchSyncCameraList"
        data = self._sdmc("POST", path, json_body={"cameraIndexCodes": codes})
        return data.get("syncStatusList") or []

    def fetch_pic_para(self, camera_code: str) -> dict:
        path = self.cfg["portal"]["paths"].get("osd_read") or "/sdmc/ui/vms/camera/fetchPicPara"
        net_protocol = "https" if self.base.lower().startswith("https") else "http"
        return self._sdmc(
            "GET", path, params={"indexCode": camera_code, "netProtocol": net_protocol}
        )

    def set_osd_name(
        self, camera_code: str, new_name: str, enable_overlay: bool | None = None
    ) -> dict:
        """设置设备通道名称/OSD 名称。enable_overlay=True 同时开启通道名称叠加。"""
        if not camera_code:
            raise PortalError("缺少监控点编码，无法设置 OSD")
        para = dict(self.fetch_pic_para(camera_code))
        para["channelIndexCode"] = camera_code
        para["channelName"] = new_name
        if enable_overlay is not None:
            para["isShowChanName"] = 1 if enable_overlay else 0
        for key in ("isShowChanName", "isShowOSD", "isShowWeek"):
            if key in para:
                para[key] = 1 if para[key] else 0
        path = self.cfg["portal"]["paths"].get("osd_update") or "/sdmc/ui/vms/camera/modifyPicPara"
        self._sdmc("POST", path, json_body=para)
        return para

    # ---------- 业务封装 ----------
    def update_camera_name(self, camera_index_code: str, camera_name: str) -> dict:
        if not camera_index_code:
            raise PortalError("缺少监控点编码，无法改平台名称")
        if not camera_name:
            raise PortalError("目标名称为空")
        path = self.cfg["portal"]["paths"].get("camera_update") or "/sdmc/ui/vms/camera/modifySingleCameraName"
        if path.startswith("/sdmc/"):
            return self._sdmc(
                "POST", path,
                form_body={"cameraIndexCode": camera_index_code, "newName": camera_name},
            )
        return self.invoke(
            path,
            {"cameraIndexCode": camera_index_code, "cameraName": camera_name},
            "post",
        )

    def probe(self, url_path: str, payload: dict | None = None, method: str = "post") -> dict:
        """调试入口：原样调用并返回平台结果，便于在设置页验证内部接口。"""
        self.ensure_login()
        payload = payload or {}
        if url_path.startswith("/sdmc/"):
            if method.lower() == "get":
                return self._sdmc("GET", url_path, params=payload)
            return self._sdmc("POST", url_path, json_body=payload)
        if str(self.cfg["portal"].get("write_mode")) == "vms":
            return self._via_vms(url_path, payload, method)
        return self._via_transparent(url_path, payload, method)
