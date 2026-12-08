"""命名规则渲染与 Excel 名称匹配。"""
from __future__ import annotations

from .models import BASIS_CUSTOM, DeviceRow


def render_template(template: str, row: DeviceRow, seq: int) -> str:
    """支持变量：{region} {region_code} {device} {device_code} {camera}
    {channel} {ip} {index} {seq} {old}"""
    old = row.camera_name or row.channel_name or ""
    mapping = {
        "region": row.region_name or row.region_code,
        "region_code": row.region_code,
        "device": row.device_name,
        "device_code": row.encode_dev_index_code,
        "camera": row.camera_name,
        "channel": row.channel_no,
        "ip": row.device_ip,
        "index": row.camera_index_code,
        "seq": str(seq),
        "old": old,
    }
    text = template or ""
    for key, value in mapping.items():
        text = text.replace("{" + key + "}", str(value or ""))
    return " ".join(text.split()).strip(" -_")


def fill_targets(
    rows: list[DeviceRow],
    template: str,
    seq_start: int = 1,
    seq_step: int = 1,
) -> int:
    seq = seq_start
    count = 0
    for row in rows:
        name = render_template(template, row, seq)
        if name:
            row.target_name = name
            row.basis = BASIS_CUSTOM
            count += 1
        seq += seq_step
    return count


def match_import(rows: list[DeviceRow], records: list[dict]) -> tuple[int, list[dict]]:
    """按 监控点编码 → 设备编码+通道 → IP+通道 的优先级匹配。

    返回 (匹配数量, 未匹配记录列表)。
    """
    by_camera = {r.camera_index_code: r for r in rows if r.camera_index_code}
    by_device_channel = {}
    by_ip_channel = {}
    for row in rows:
        if row.encode_dev_index_code:
            key = (row.encode_dev_index_code, str(row.channel_no or "1"))
            by_device_channel.setdefault(key, row)
        if row.device_ip:
            key = (row.device_ip, str(row.channel_no or "1"))
            by_ip_channel.setdefault(key, row)

    matched = 0
    unmatched: list[dict] = []
    for rec in records:
        new_name = str(rec.get("new_name") or "").strip()
        if not new_name:
            continue
        camera_code = str(rec.get("camera_code") or "").strip()
        device_code = str(rec.get("device_code") or "").strip()
        ip = str(rec.get("ip") or "").strip()
        channel = str(rec.get("channel") or "1").strip() or "1"

        row = None
        if camera_code:
            row = by_camera.get(camera_code)
        if row is None and device_code:
            row = by_device_channel.get((device_code, channel))
        if row is None and ip:
            row = by_ip_channel.get((ip, channel))
        if row is None:
            rec = dict(rec)
            rec["reason"] = "未找到匹配的监控点"
            unmatched.append(rec)
            continue

        row.target_name = new_name
        row.basis = BASIS_CUSTOM
        if ip and not row.device_ip:
            row.device_ip = ip
        if rec.get("user"):
            row.device_user = str(rec["user"]).strip()
        if rec.get("password"):
            row.device_password = str(rec["password"]).strip()
        matched += 1
    return matched, unmatched
