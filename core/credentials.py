"""设备 ISAPI 凭据解析：支持多套密码按顺序尝试，并按设备 IP 缓存成功凭据。"""
from __future__ import annotations

from hik.isapi import IsapiAuthError

Credential = tuple[str, str, str]  # (user, password, label)


class CredentialResolver:
    def __init__(self, cfg: dict) -> None:
        self.cfg = cfg
        self.cache: dict[str, Credential] = {}
        self.failed: set[str] = set()

    @staticmethod
    def key(ip: str, port: int) -> str:
        return f"{ip}:{int(port or 80)}"

    def profiles(self) -> list[Credential]:
        result: list[Credential] = []
        for item in self.cfg["isapi"].get("credentials") or []:
            user = str(item.get("user") or "").strip()
            password = str(item.get("password") or "")
            if user and password:
                result.append((user, password, str(item.get("note") or "").strip()))
        if not result:
            user = str(self.cfg["isapi"].get("default_user") or "").strip()
            password = str(self.cfg["isapi"].get("default_password") or "")
            if user and password:
                result.append((user, password, "默认凭据"))
        return result

    def candidates(self, row) -> list[Credential]:
        if row.device_user or row.device_password:
            profiles = self.profiles()
            user = row.device_user or (profiles[0][0] if profiles else "")
            password = row.device_password or (profiles[0][1] if profiles else "")
            if user and password:
                return [(user, password, "设备单独配置")]
            return []

        items: list[Credential] = []
        cached = self.cache.get(self.key(row.device_ip, row.device_port))
        if cached:
            items.append(cached)
        items.extend(self.profiles())

        deduped: list[Credential] = []
        seen: set[tuple[str, str]] = set()
        for user, password, label in items:
            if (user, password) in seen:
                continue
            seen.add((user, password))
            deduped.append((user, password, label))
        return deduped

    def is_failed(self, ip: str, port: int) -> bool:
        return self.key(ip, port) in self.failed

    def remember(self, ip: str, port: int, user: str, password: str, label: str) -> None:
        key = self.key(ip, port)
        self.cache[key] = (user, password, label)
        self.failed.discard(key)

    def mark_failed(self, ip: str, port: int) -> None:
        self.failed.add(self.key(ip, port))

    def reset_failures(self) -> None:
        """每次批量任务开始时清空失败标记，成功凭据缓存保留。"""
        self.failed.clear()


def call_with_credentials(client, row, resolver: CredentialResolver, fn):
    """依次用候选凭据执行 fn(user, password)，认证失败自动换下一套。

    非认证类错误（网络、接口不支持等）直接抛出，不切换凭据。
    返回 (fn 结果, user, password, 凭据标签)。
    """
    if resolver.is_failed(row.device_ip, row.device_port):
        raise IsapiAuthError(
            f"设备 {row.device_ip} 本次任务中所有凭据均已失败，已跳过"
        )
    candidates = resolver.candidates(row)
    if not candidates:
        raise IsapiAuthError("未配置设备 ISAPI 凭据")

    tried: list[str] = []
    for user, password, label in candidates:
        try:
            result = fn(user, password)
        except IsapiAuthError:
            tried.append(label or user)
            continue
        resolver.remember(row.device_ip, row.device_port, user, password, label)
        return result, user, password, label

    resolver.mark_failed(row.device_ip, row.device_port)
    raise IsapiAuthError(
        f"设备 {row.device_ip} 认证失败，已尝试：{'、'.join(tried) or '无可用凭据'}"
    )
