"""Offline validation for publication asset manifests."""
import re
from collections.abc import Callable, Mapping
from typing import Any


def validate_asset_manifest(manifest: Mapping[str, Any], inspect_asset: Callable[[str], Mapping[str, Any] | None]) -> dict[str, Any]:
    if not isinstance(manifest, Mapping) or not callable(inspect_asset):
        raise TypeError("manifest must be a Mapping and inspect_asset must be callable")
    errors: list[dict[str, str]] = []
    assets = manifest.get("assets")
    if not isinstance(assets, list):
        raise TypeError("manifest.assets must be a list")
    stats = {"assets": len(assets), "assets_checked": 0, "authorized_assets": 0}

    def error(code: str, path: str, message: str) -> None:
        errors.append({"code": code, "path": path, "message": message})

    seen: set[str] = set()
    allowed = {"authorized", "public_domain", "licensed", "pending", "prohibited"}
    for i, asset in enumerate(assets):
        base = f"assets[{i}]"
        if not isinstance(asset, Mapping):
            error("INVALID_FIELD", base, "素材项必须为对象")
            continue
        for field in ("asset_id", "sha256", "media_type"):
            if not asset.get(field):
                error("MISSING_FIELD", f"{base}.{field}", "必需字段缺失")
        asset_id = asset.get("asset_id")
        if asset_id:
            if asset_id in seen:
                error("DUPLICATE_ID", f"{base}.asset_id", "素材编号重复")
            seen.add(asset_id)
        digest = asset.get("sha256")
        if digest and (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest)):
            error("INVALID_HASH", f"{base}.sha256", "SHA256 必须为 64 位十六进制字符串")
        status = asset.get("rights_status")
        if status not in allowed:
            error("INVALID_FIELD", f"{base}.rights_status", "授权状态无效")
        elif status in {"pending", "prohibited"}:
            error("RIGHTS_NOT_CLEARED", f"{base}.rights_status", "素材尚未获得使用授权")
        else:
            stats["authorized_assets"] += 1
        scope = asset.get("usage_scope")
        if not isinstance(scope, (list, tuple)) or not scope:
            error("MISSING_USAGE_SCOPE", f"{base}.usage_scope", "使用范围不能为空")
        if not asset_id or not digest or not asset.get("media_type") or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
            continue
        stats["assets_checked"] += 1
        try:
            actual = inspect_asset(str(asset.get("locator", "")))
        except Exception as exc:
            raise RuntimeError(f"asset inspection failed for {asset_id}") from exc
        if actual is None:
            error("ASSET_NOT_FOUND", f"{base}.locator", "素材不存在")
        elif actual.get("sha256") != digest:
            error("HASH_MISMATCH", f"{base}.sha256", "素材哈希与登记值不一致")
        if actual is not None and actual.get("media_type") != asset.get("media_type"):
            error("MEDIA_TYPE_MISMATCH", f"{base}.media_type", "素材媒体类型与登记值不一致")
    return {"valid": not errors, "errors": errors, "stats": stats}
