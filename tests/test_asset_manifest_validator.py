import pytest

from scripts.asset_manifest_validator import validate_asset_manifest

HASH = "a" * 64


def item(**changes):
    value = {"asset_id": "IMG-001", "asset_type": "image", "media_type": "image/jpeg", "locator": "asset://IMG-001", "sha256": HASH, "rights_status": "authorized", "usage_scope": ["digital"], "attribution": "摄影来源"}
    value.update(changes)
    return value


def test_valid_image_offline_injected_inspector():
    result = validate_asset_manifest({"assets": [item()]}, lambda _: {"sha256": HASH, "media_type": "image/jpeg"})
    assert result == {"valid": True, "errors": [], "stats": {"assets": 1, "assets_checked": 1, "authorized_assets": 1}}


def test_valid_svg():
    svg = item(asset_id="SVG-1", asset_type="svg", media_type="image/svg+xml", locator="asset://SVG-1")
    assert validate_asset_manifest({"assets": [svg]}, lambda _: {"sha256": HASH, "media_type": "image/svg+xml"})["valid"]


def test_invalid_hash_and_pending_rights():
    result = validate_asset_manifest({"assets": [item(sha256="bad"), item(asset_id="IMG-2", rights_status="pending")]}, lambda _: None)
    codes = {e["code"] for e in result["errors"]}
    assert {"INVALID_HASH", "RIGHTS_NOT_CLEARED"} <= codes


def test_hash_mismatch_and_missing_asset():
    result = validate_asset_manifest({"assets": [item()]}, lambda _: {"sha256": "b" * 64, "media_type": "image/jpeg"})
    assert "HASH_MISMATCH" in {e["code"] for e in result["errors"]}
    missing = validate_asset_manifest({"assets": [item()]}, lambda _: None)
    assert "ASSET_NOT_FOUND" in {e["code"] for e in missing["errors"]}


def test_callback_error_has_asset_context():
    with pytest.raises(RuntimeError, match="IMG-001"):
        validate_asset_manifest({"assets": [item()]}, lambda _: 1 / 0)
