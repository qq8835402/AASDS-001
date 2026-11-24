from pathlib import PurePath


def is_allowed_extension(filename: str, allowed_exts: list[str]) -> bool:
    """Return whether filename has an extension listed in allowed_exts."""
    suffix = PurePath(filename).suffix
    if not suffix:
        return False
    normalized_suffix = suffix.casefold()
    return any(
        (ext if ext.startswith(".") else f".{ext}").casefold() == normalized_suffix
        for ext in allowed_exts
    )
