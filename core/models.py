"""设备/监控点数据模型。"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field

BASIS_PLATFORM = "平台"
BASIS_DEVICE = "设备"
BASIS_OSD = "OSD"
BASIS_CUSTOM = "自定义"
BASIS_CHOICES = [BASIS_PLATFORM, BASIS_DEVICE, BASIS_OSD, BASIS_CUSTOM]


@dataclass
class DeviceRow:
    """一条监控点/通道数据，关联平台、设备与目标名称。"""

    rid: str = field(default_factory=lambda: uuid.uuid4().hex[:12])
    enabled: bool = True

    # 平台侧
    camera_index_code: str = ""
    camera_name: str = ""
    encode_dev_index_code: str = ""
    device_name: str = ""
    region_code: str = ""
    region_name: str = ""
    channel_no: str = "1"
    treaty_type: str = ""

    # 设备侧（ISAPI）
    device_ip: str = ""
    device_port: int = 80
    device_user: str = ""
    device_password: str = ""
    channel_name: str = ""
    osd_text: str = ""
    channel_id: str = ""
    device_kind: str = "auto"  # auto / ipc / nvr

    # 同步目标
    basis: str = BASIS_PLATFORM
    target_name: str = ""

    # 运行状态
    status: str = ""
    last_error: str = ""
    fetched: bool = False

    def display_region(self) -> str:
        return self.region_name or self.region_code

    def current_names(self) -> list[str]:
        return [n for n in (self.camera_name, self.channel_name, self.osd_text) if n]

    def names_inconsistent(self) -> bool:
        """平台名、设备通道名、OSD 三者是否存在不一致。"""
        names = set(self.current_names())
        return len(names) > 1

    def target_differs(self) -> bool:
        if not self.target_name:
            return False
        return any(
            name != self.target_name
            for name in (self.camera_name, self.channel_name, self.osd_text)
            if name
        )

    def platform_differs(self) -> bool:
        return bool(self.target_name) and self.camera_name != self.target_name

    def device_differs(self) -> bool:
        return bool(self.target_name) and self.channel_name != self.target_name

    def needs_attention(self) -> bool:
        return self.names_inconsistent() or self.target_differs() or bool(self.last_error)

    def apply_basis(self) -> None:
        """按基准名称填充目标名称。"""
        if self.basis == BASIS_PLATFORM:
            self.target_name = self.camera_name
        elif self.basis == BASIS_DEVICE:
            self.target_name = self.channel_name
        elif self.basis == BASIS_OSD:
            self.target_name = self.osd_text

    def summary(self) -> str:
        return self.camera_name or self.channel_name or self.camera_index_code or self.device_ip
