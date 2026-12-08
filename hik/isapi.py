"""海康设备 ISAPI 客户端：读取/修改通道名称与 OSD 叠加。"""
from __future__ import annotations

import re
from xml.sax.saxutils import escape

import requests
import urllib3
from requests.auth import HTTPBasicAuth, HTTPDigestAuth

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

IPC_CHANNELS = "/ISAPI/System/Video/inputs/channels"
NVR_CHANNELS = "/ISAPI/ContentMgmt/InputProxy/channels"
_OVERLAY_SUFFIX = "/overlays"


class IsapiError(Exception):
    pass


class IsapiAuthError(IsapiError):
    """设备账号密码错误或认证被拒绝。"""


def _status_code(xml_text: str) -> str:
    match = re.search(r"<statusCode>\s*(\d+)\s*</statusCode>", xml_text)
    return match.group(1) if match else ""


def _status_string(xml_text: str) -> str:
    match = re.search(r"<statusString>(.*?)</statusString>", xml_text, re.S)
    return (match.group(1).strip() if match else "")


def _check_status(xml_text: str, action: str) -> None:
    code = _status_code(xml_text)
    if code and code not in ("1", "2"):
        message = _status_string(xml_text) or f"statusCode={code}"
        raise IsapiError(f"{action}失败：{message}（statusCode={code}）")


def _channel_blocks(xml_text: str, tag: str) -> list[str]:
    pattern = re.compile(rf"<{tag}>(.*?)</{tag}>", re.S)
    return pattern.findall(xml_text)


class IsapiClient:
    def __init__(self, scheme: str = "http", timeout: int = 8, auth_mode: str = "digest") -> None:
        self.scheme = scheme or "http"
        self.timeout = timeout
        self.auth_mode = auth_mode or "digest"
        self.session = requests.Session()
        self.session.verify = False
        self.session.headers.update({
            "Accept": "application/xml",
            "Content-Type": "application/xml",
        })

    def _base(self, ip: str, port: int) -> str:
        return f"{self.scheme}://{ip}:{int(port or 80)}"

    def _request(
        self,
        method: str,
        ip: str,
        port: int,
        path: str,
        user: str,
        password: str,
        body: str | None = None,
        allow_status: bool = False,
    ) -> str:
        url = self._base(ip, port) + path
        if self.auth_mode == "basic":
            attempts = [HTTPBasicAuth(user, password)]
        elif self.auth_mode == "auto":
            attempts = [HTTPDigestAuth(user, password), HTTPBasicAuth(user, password)]
        else:
            attempts = [HTTPDigestAuth(user, password)]
        last_error = ""
        for auth in attempts:
            try:
                response = self.session.request(
                    method,
                    url,
                    data=body.encode("utf-8") if body is not None else None,
                    auth=auth,
                    timeout=self.timeout,
                )
            except requests.exceptions.RequestException as exc:
                raise IsapiError(f"设备 {ip}:{port} 连接失败：{exc}") from exc
            if response.status_code == 401:
                last_error = "认证失败（用户名或密码错误）"
                continue
            text = response.text or ""
            if response.status_code >= 400:
                _check_status(text, "设备请求")
                raise IsapiError(
                    f"设备返回 HTTP {response.status_code}：{_status_string(text) or text[:120]}"
                )
            if not allow_status:
                _check_status(text, "设备请求")
            return text
        if last_error:
            raise IsapiAuthError(f"设备 {ip}:{port} {last_error}")
        raise IsapiError(f"设备 {ip}:{port} 请求失败")

    # ---------- 设备信息 ----------
    def get_device_info(self, ip: str, port: int, user: str, password: str) -> dict:
        text = self._request("GET", ip, port, "/ISAPI/System/deviceInfo", user, password)
        info = {}
        for key in ("deviceName", "model", "serialNumber", "firmwareVersion", "deviceType"):
            match = re.search(rf"<{key}>(.*?)</{key}>", text, re.S)
            info[key] = match.group(1).strip() if match else ""
        return info

    def test(self, ip: str, port: int, user: str, password: str) -> str:
        info = self.get_device_info(ip, port, user, password)
        name = info.get("deviceName") or "未命名设备"
        model = info.get("model") or info.get("deviceType") or "未知型号"
        return f"连接成功：{name}（{model}）"

    # ---------- 通道 ----------
    def get_channels(self, ip: str, port: int, user: str, password: str) -> tuple[str, list[dict]]:
        """返回 (ipc|nvr, [{id,name}])，优先按 IPC 探测。"""
        try:
            text = self._request("GET", ip, port, IPC_CHANNELS, user, password)
            items = self._parse_channels(text, "VideoInputChannel")
            if items:
                return "ipc", items
        except IsapiAuthError:
            raise
        except IsapiError:
            pass
        try:
            text = self._request("GET", ip, port, NVR_CHANNELS, user, password)
            items = self._parse_channels(text, "InputProxyChannel")
            if items:
                return "nvr", items
        except IsapiAuthError:
            raise
        except IsapiError as exc:
            raise IsapiError(f"无法读取设备通道列表：{exc}") from exc
        raise IsapiError("设备未返回任何通道")

    @staticmethod
    def _parse_channels(text: str, tag: str) -> list[dict]:
        items: list[dict] = []
        for block in _channel_blocks(text, tag):
            id_match = re.search(r"<id>\s*(\d+)\s*</id>", block)
            name_match = re.search(r"<name>(.*?)</name>", block, re.S)
            if id_match:
                items.append({
                    "id": id_match.group(1),
                    "name": (name_match.group(1).strip() if name_match else ""),
                })
        return items

    def get_channel_name(
        self,
        ip: str,
        port: int,
        user: str,
        password: str,
        channel_no: str,
        kind: str = "auto",
    ) -> tuple[str, str, str]:
        """返回 (kind, 通道号, 通道名称)。"""
        detected, items = self.get_channels(ip, port, user, password)
        used_kind = kind if kind in ("ipc", "nvr") else detected
        target = str(channel_no or "1")
        chosen = next((c for c in items if c["id"] == target), items[0] if items else None)
        if chosen is None:
            raise IsapiError("未找到匹配通道")
        return used_kind, chosen["id"], chosen.get("name", "")

    def set_channel_name(
        self,
        ip: str,
        port: int,
        user: str,
        password: str,
        channel_no: str,
        new_name: str,
        kind: str = "auto",
    ) -> tuple[str, str, str]:
        """修改通道名称，返回 (kind, 通道号, 原名称)。"""
        used_kind, items = self.get_channels(ip, port, user, password)
        if kind in ("ipc", "nvr"):
            used_kind = kind
        target = str(channel_no or "1")
        chosen = next((c for c in items if c["id"] == target), items[0] if items else None)
        if chosen is None:
            raise IsapiError("未找到匹配通道")

        base_path = IPC_CHANNELS if used_kind == "ipc" else NVR_CHANNELS
        path = f"{base_path}/{chosen['id']}"
        xml_text = self._request("GET", ip, port, path, user, password)
        old_name = chosen.get("name", "")
        updated = _replace_name(xml_text, new_name)
        if updated == xml_text:
            raise IsapiError("未能定位通道名称字段，设备可能不支持该接口")
        self._request("PUT", ip, port, path, user, password, body=updated)
        return used_kind, chosen["id"], old_name

    # ---------- OSD ----------
    @staticmethod
    def _overlay_path(channel_id: str) -> str:
        return f"{IPC_CHANNELS}/{channel_id}{_OVERLAY_SUFFIX}"

    def get_osd(
        self, ip: str, port: int, user: str, password: str, channel_no: str
    ) -> dict:
        path = self._overlay_path(str(channel_no or "1"))
        text = self._request("GET", ip, port, path, user, password)
        enabled_match = re.search(
            r"<ChannelNameOverlay>.*?<enabled>(true|false)</enabled>", text, re.S | re.I
        )
        text_match = re.search(r"<displayText>(.*?)</displayText>", text, re.S)
        return {
            "enabled": bool(enabled_match and enabled_match.group(1).lower() == "true"),
            "text": text_match.group(1).strip() if text_match else "",
        }

    def set_osd(
        self,
        ip: str,
        port: int,
        user: str,
        password: str,
        channel_no: str,
        new_text: str | None = None,
        enable_overlay: bool = True,
    ) -> str:
        """开启通道名称 OSD，并可选同步叠加文字。返回更新后的 OSD 说明。"""
        path = self._overlay_path(str(channel_no or "1"))
        text = self._request("GET", ip, port, path, user, password)
        updated = text
        if enable_overlay:
            updated = _enable_channel_name_overlay(updated)
        if new_text:
            updated = _set_text_overlay(updated, new_text)
        if updated == text:
            return "设备未提供可修改的 OSD 字段，已跳过"
        self._request("PUT", ip, port, path, user, password, body=updated)
        return "OSD 已更新"


def _replace_name(xml_text: str, new_name: str) -> str:
    if not new_name:
        return xml_text
    replacement = f"<name>{escape(new_name)}</name>"
    return re.sub(r"<name>.*?</name>", replacement, xml_text, count=1, flags=re.S)


def _enable_channel_name_overlay(xml_text: str) -> str:
    block_match = re.search(
        r"(<ChannelNameOverlay>)(.*?)(</ChannelNameOverlay>)", xml_text, re.S | re.I
    )
    if not block_match:
        return xml_text
    block = block_match.group(0)
    if re.search(r"<enabled>\s*false\s*</enabled>", block, re.I):
        block_new = re.sub(
            r"<enabled>\s*false\s*</enabled>", "<enabled>true</enabled>", block,
            count=1, flags=re.I,
        )
        return xml_text.replace(block, block_new, 1)
    if not re.search(r"<enabled>", block, re.I):
        block_new = re.sub(
            r"(<ChannelNameOverlay>)", r"\1<enabled>true</enabled>", block,
            count=1, flags=re.I,
        )
        return xml_text.replace(block, block_new, 1)
    return xml_text


def _set_text_overlay(xml_text: str, new_text: str) -> str:
    block_match = re.search(r"(<TextOverlay>)(.*?)(</TextOverlay>)", xml_text, re.S | re.I)
    if not block_match:
        return xml_text
    block = block_match.group(0)
    if re.search(r"<displayText>.*?</displayText>", block, re.S | re.I):
        block_new = re.sub(
            r"<displayText>.*?</displayText>",
            f"<displayText>{escape(new_text)}</displayText>",
            block,
            count=1,
            flags=re.S | re.I,
        )
    else:
        block_new = block.replace(
            "</TextOverlay>",
            f"<displayText>{escape(new_text)}</displayText></TextOverlay>",
        )
    block_new = re.sub(
        r"<enabled>\s*false\s*</enabled>", "<enabled>true</enabled>", block_new,
        count=1, flags=re.I,
    )
    return xml_text.replace(block, block_new, 1)
