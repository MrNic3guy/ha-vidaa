"""Consistency and parity tests for the localized website/ portal and docs/i18n/."""

from __future__ import annotations

import ast
import importlib.util
import json
import re
import tempfile
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
WEBSITE_DIR = REPO_ROOT / "website"
LOCALES_DIR = WEBSITE_DIR / "src" / "locales"
PAGES_DIR = WEBSITE_DIR / "src" / "pages"
DIST_DIR = WEBSITE_DIR / "dist"
BUILD_SCRIPT = WEBSITE_DIR / "scripts" / "build_vidaa.py"
GEN_SCRIPT = WEBSITE_DIR / "scripts" / "generate_subpages_i18n.py"
DOCS_I18N_DIR = REPO_ROOT / "docs" / "i18n"

_MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)]+)\)")


def _assert_json_shape_matches(en_val: Any, loc_val: Any, path: str, locale: str) -> None:
    """Recursively verify dict keys and non-empty list item shapes match en.json."""
    assert type(en_val) is type(loc_val), f"{locale} type mismatch at {path}"
    if isinstance(en_val, dict):
        if path.startswith("root.docs.cards["):
            assert {"title", "url", "icon"} <= set(loc_val), f"{locale} missing card keys at {path}"
            assert set(loc_val) <= set(en_val), f"{locale} extra card keys at {path}"
        else:
            assert set(en_val) == set(loc_val), f"{locale} key mismatch at {path}: {set(en_val) ^ set(loc_val)}"
        for key in loc_val:
            _assert_json_shape_matches(en_val[key], loc_val[key], f"{path}.{key}", locale)
    elif isinstance(en_val, list):
        assert len(loc_val) > 0, f"{locale} empty list at {path}"
        if en_val:
            for idx, loc_item in enumerate(loc_val):
                _assert_json_shape_matches(en_val[0], loc_item, f"{path}[{idx}]", locale)


def _load_build_module() -> Any:
    spec = importlib.util.spec_from_file_location("vidaa_build_website", BUILD_SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_website_scripts_parse_cleanly() -> None:
    """Website generator and compiler scripts must be valid Python syntax."""
    for script in (BUILD_SCRIPT, GEN_SCRIPT):
        ast.parse(script.read_text(encoding="utf-8"), filename=str(script))


def test_website_locale_json_parity() -> None:
    """All website/src/locales/*.json files must match en.json structure."""
    en_data = json.loads((LOCALES_DIR / "en.json").read_text(encoding="utf-8"))
    locale_files = sorted(LOCALES_DIR.glob("*.json"))
    assert len(locale_files) >= 13
    for locale_path in locale_files:
        data = json.loads(locale_path.read_text(encoding="utf-8"))
        _assert_json_shape_matches(en_data, data, "root", locale_path.name)


def test_website_build_config_pages_and_dist_parity(monkeypatch: pytest.MonkeyPatch) -> None:
    """LOCALES_CONFIG, I18N_DOCS, src/pages/, and compiled output must stay synchronized."""
    mod = _load_build_module()
    locales_cfg: list[dict[str, str]] = mod.LOCALES_CONFIG
    i18n_docs: dict[str, Any] = mod.I18N_DOCS
    pages_order: list[str] = mod.DOC_PAGES_ORDER
    pages_meta: dict[str, dict[str, Any]] = mod.DOC_PAGES_META

    configured_codes = {item["code"] for item in locales_cfg}
    locale_file_codes = {p.stem for p in LOCALES_DIR.glob("*.json")}
    assert configured_codes == locale_file_codes
    assert configured_codes <= set(i18n_docs)

    en_ui_keys = set(i18n_docs["en"]["ui"])
    with tempfile.TemporaryDirectory(dir=WEBSITE_DIR) as tmp_dir:
        out_base = Path(tmp_dir)
        monkeypatch.setattr(mod, "OUT_BASE", out_base)
        mod.build_all()

        assert (out_base / "CNAME").is_file()
        for item in locales_cfg:
            code = item["code"]
            subpath = item["subpath"]
            assert set(i18n_docs[code]["ui"]) == en_ui_keys, f"{code} I18N_DOCS ui keys mismatch"
            assert set(i18n_docs[code]["pages"]) == set(pages_order), f"{code} I18N_DOCS pages mismatch"

            dist_root = out_base / subpath if subpath else out_base
            assert (dist_root / "index.html").is_file(), f"Missing built landing page for {code}"
            for slug in pages_order:
                src_html = PAGES_DIR / code / pages_meta[slug]["file"]
                assert src_html.is_file(), f"Missing source subpage {src_html}"
                assert (dist_root / slug / "index.html").is_file(), f"Missing built subpage {code}/{slug}"


def test_docs_i18n_readmes_have_valid_relative_links() -> None:
    """All docs/i18n/README.*.md files must have valid relative doc links."""
    readmes = sorted(DOCS_I18N_DIR.glob("README.*.md"))
    assert len(readmes) >= 12
    for readme in readmes:
        text = readme.read_text(encoding="utf-8")
        for target in _MD_LINK_RE.findall(text):
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            rel_target = target.split("#", 1)[0]
            if not rel_target:
                continue
            resolved = (readme.parent / rel_target).resolve()
            assert resolved.exists(), f"{readme.name} has broken relative link: {target}"
