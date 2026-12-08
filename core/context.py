"""应用上下文：配置、客户端、设备清单、日志。"""
from __future__ import annotations

from core.config import load_config
from core.credentials import CredentialResolver
from core.models import DeviceRow
from core.oplog import OpLog
from hik.isapi import IsapiClient
from hik.openapi import OpenApiClient
from hik.portal import PortalClient


class AppContext:
    def __init__(self) -> None:
        self.cfg = load_config()
        self.oplog = OpLog()
        self.rows: list[DeviceRow] = []
        self.portal = PortalClient(self.cfg)
        self.credentials = CredentialResolver(self.cfg)
        self.isapi = IsapiClient(
            self.cfg["isapi"].get("scheme", "http"),
            int(self.cfg["isapi"].get("timeout") or 8),
            self.cfg["isapi"].get("auth_mode", "digest"),
        )

    def reload_clients(self) -> None:
        self.portal.cfg = self.cfg
        self.portal.base = str(self.cfg["platform"]["base_url"]).rstrip("/")
        self.portal.timeout = int(self.cfg["platform"].get("timeout") or 15)
        self.portal.session.verify = bool(self.cfg["platform"].get("verify_tls", False))
        self.credentials = CredentialResolver(self.cfg)
        self.isapi.scheme = self.cfg["isapi"].get("scheme", "http")
        self.isapi.timeout = int(self.cfg["isapi"].get("timeout") or 8)
        self.isapi.auth_mode = self.cfg["isapi"].get("auth_mode", "digest")

    def openapi(self) -> OpenApiClient:
        return OpenApiClient(
            str(self.cfg["platform"]["base_url"]),
            self.cfg["openapi"].get("app_key", ""),
            self.cfg["openapi"].get("app_secret", ""),
            bool(self.cfg["platform"].get("verify_tls", False)),
            int(self.cfg["platform"].get("timeout") or 15),
        )
