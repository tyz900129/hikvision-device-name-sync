"""全局配置读写。

配置文件位于项目 data/config.json，仅保存在本机。
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = APP_DIR / "data"
LOG_DIR = DATA_DIR / "logs"
CONFIG_PATH = DATA_DIR / "config.json"

DEFAULTS: dict = {
    "config_version": 2,
    "platform": {
        "base_url": "https://192.66.0.2",
        "verify_tls": False,
        "timeout": 15,
    },
    "openapi": {
        "app_key": "",
        "app_secret": "",
        "page_size": 500,
        # v1 接口通常带设备编码/通道号，v2 字段更全但不含 IP
        "camera_api": "v1",
        "paths": {
            "camera_v1": "/api/resource/v1/cameras",
            "camera_v2": "/api/resource/v2/camera/search",
            "encode_v1": "/api/resource/v1/encodeDevices",
            "encode_v2": "/api/resource/v2/encodeDevice/search",
            "region_v2": "/api/irds/v2/region/nodesByParams",
        },
    },
    "portal": {
        "username": "",
        "password": "",
        "verify_code": "",
        "token_header": "Token",
        "write_mode": "sdmc",  # sdmc: 平台设备管理接口；transparent/vms 为旧通道
        "component_id": "vms",
        "service_type": "vmsweb",
        "paths": {
            "login": "/portal/cas/login/submit",
            "jwt": "/portal/front/user/getJwtToken",
            "transparent": "/portal/front/common/transparent",
            "vms_prefix": "/vms",
            "camera_update": "/sdmc/ui/vms/camera/modifySingleCameraName",
            "osd_read": "/sdmc/ui/vms/camera/fetchPicPara",
            "osd_update": "/sdmc/ui/vms/camera/modifyPicPara",
            "sync_list": "/sdmc/ui/vms/camera/fetchSyncCameraList",
        },
    },
    "isapi": {
        "scheme": "http",
        "default_port": 80,
        "default_user": "admin",
        "default_password": "",
        "credentials": [],
        "auth_mode": "digest",
        "timeout": 8,
        "osd_overlay": True,
    },
    "naming": {
        "template": "{region}-{device}-{channel}",
        "seq_start": 1,
        "seq_step": 1,
    },
    "ui": {
        "last_page": 0,
    },
}


def _merge(base: dict, override: dict) -> dict:
    result = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = value
    return result


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)


def load_config() -> dict:
    ensure_dirs()
    if not CONFIG_PATH.exists():
        return copy.deepcopy(DEFAULTS)
    try:
        raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return copy.deepcopy(DEFAULTS)
    merged = _merge(DEFAULTS, raw)
    if int(raw.get("config_version") or 1) < 2:
        merged["config_version"] = 2
        portal = merged.setdefault("portal", {})
        portal["write_mode"] = "sdmc"
        paths = portal.setdefault("paths", {})
        for key in ("camera_update", "osd_read", "osd_update", "sync_list"):
            paths[key] = DEFAULTS["portal"]["paths"][key]
        try:
            save_config(merged)
        except Exception:
            pass
    return merged


def save_config(cfg: dict) -> None:
    ensure_dirs()
    CONFIG_PATH.write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def base_url(cfg: dict) -> str:
    return str(cfg["platform"]["base_url"]).rstrip("/")
