#!/usr/bin/python
"""Check if all translation keys are included for all languages."""

import json
from pathlib import Path
from typing import Any


def key_mapping(nested_dict: dict[str, Any]) -> dict[str, dict[str, Any] | None]:
    """Recursively walks all keys to build a map of existing keys at all levels."""
    return {
        k: None if isinstance(v, str) else key_mapping(v)
        for k, v in nested_dict.items()
    }


def assert_all_keys(
    nested_dict: dict[str, Any],
    expected_keys: dict[str, Any],
    *,
    dot_path: list[str] | None = None,
    file_path: str | None = None,
) -> None:
    for k, v in expected_keys.items():
        current_path = (dot_path or []) + [k]
        if v is None:
            assert k in nested_dict, (
                f"Expected key '{'.'.join(current_path)}' is missing {f'from {file_path}' if isinstance(file_path, str) else ''}"
            )
            assert isinstance(nested_dict[k], str), (
                f"Expected key '{'.'.join(current_path)}' to be a leaf {f'from {file_path}' if isinstance(file_path, str) else ''}"
            )
        else:
            assert k in nested_dict, (
                f"Expected key '{'.'.join(current_path)}' is missing {f'from {file_path}' if isinstance(file_path, str) else ''}"
            )
            assert isinstance(nested_dict[k], dict), (
                f"Expected key '{'.'.join(current_path)}' to be a nested dict {f'from {file_path}' if isinstance(file_path, str) else ''}"
            )
            assert_all_keys(
                nested_dict[k], v, dot_path=current_path, file_path=file_path
            )


if __name__ == "__main__":
    primary_lang: dict[str, Any]
    translations_dir = (
        Path.cwd() / "custom_components" / "gtfs_realtime" / "translations"
    )
    primary_lang_path = translations_dir / "en.json"
    with open(primary_lang_path) as f:
        primary_lang = json.load(f)

    expected = key_mapping(primary_lang)

    for file_path in translations_dir.rglob("*.json"):
        if file_path != primary_lang_path:
            with open(file_path) as f:
                other_lang = json.load(f)
                assert_all_keys(other_lang, expected, file_path=str(file_path))
