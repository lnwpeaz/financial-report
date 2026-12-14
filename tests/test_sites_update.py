from unittest.mock import patch

from PIL import Image
import pytest

from slipreport.extract import detect_site
from slipreport.model import Slip
from slipreport.ocr import file_hash, pixel_hash
from slipreport.service import scan
from slipreport.site_catalog import DEFAULT_SITES, ORIGINAL_SITES, SITE_ADDITIONS_1_4_1
from slipreport.storage import (
    all_drafts, append_report, db, initialize, read_sites, save_draft, save_sites,
)


def legacy_workspace(root, rules):
    (root / "data").mkdir()
    (root / ".slipreport").mkdir()
    (root / ".slipreport" / "sites-v13-initialized").touch()
    save_sites(root, rules)
    with db(root) as conn:
        conn.execute("CREATE TABLE drafts (hash TEXT PRIMARY KEY, payload TEXT NOT NULL)")


def test_new_workspace_has_all_nine_sites(tmp_path):
    initialize(tmp_path)
    assert [r["name"] for r in read_sites(tmp_path)] == [
        "สยาม", "นนท์", "หัวหิน", "แค้มป์", "ตึก", "หนองแขม",
        "รรประชาบำรุง", "วิเชียร", "ห้วยขวาง",
    ]


def test_upgrade_preserves_custom_rules_workbook_and_drafts(tmp_path):
    custom = [*ORIGINAL_SITES, {"name": "ไซต์ของฉัน", "aliases": ["CUSTOM"]}]
    legacy_workspace(tmp_path, custom)
    old_sites = (tmp_path / "sites.json").read_bytes()
    slip = Slip(file_hash="old-file", pixel_hash="old-pixels", source="data/old.jpg",
                site="ไซต์ของฉัน", amount="100.00", note="แก้เองไว้แล้ว", manual_fields=["site", "note"])
    save_draft(tmp_path, slip)
    append_report(tmp_path, [slip], allow_unreviewed=True)
    old_book = (tmp_path / "report.xlsx").read_bytes()
    initialize(tmp_path)
    rules = read_sites(tmp_path)
    assert rules[:len(custom)] == custom
    assert rules[len(custom):] == SITE_ADDITIONS_1_4_1
    assert (tmp_path / "report.xlsx").read_bytes() == old_book
    assert all_drafts(tmp_path)[0].to_dict() == slip.to_dict()
    backups = list((tmp_path / ".slipreport" / "sites-backups").glob("*.json"))
    assert len(backups) == 1 and backups[0].read_bytes() == old_sites
    initialize(tmp_path)
    assert read_sites(tmp_path) == rules
    assert len(list(backups[0].parent.glob("*.json"))) == 1


def test_upgrade_keeps_existing_names_and_alias_ownership(tmp_path):
    custom = [
        {"name": "แค้มป์", "aliases": ["CAMP-CUSTOM"]},
        {"name": "ไซต์โรงเรียนของฉัน", "aliases": ["โรงเรียน ประชาบำรุง"]},
    ]
    legacy_workspace(tmp_path, custom)
    initialize(tmp_path)
    rules = read_sites(tmp_path)
    assert rules[:2] == custom
    assert len([r for r in rules if r["name"] == "แค้มป์"]) == 1
    assert not any(r["name"] == "รรประชาบำรุง" for r in rules)
    assert detect_site("บันทึกความจำ: ซื้อสี โรงเรียนประชาบำรุง", rules)[0] == "ไซต์โรงเรียนของฉัน"


def test_preview_upgrades_only_the_typo_once(tmp_path):
    custom = {"name": "ไซต์พิเศษ", "aliases": ["XYZ"]}
    legacy_workspace(tmp_path, [custom, {"name": "ตุก", "aliases": []}])
    (tmp_path / ".slipreport" / "sites-v141-initialized").touch()
    initialize(tmp_path)
    assert read_sites(tmp_path) == [custom, {"name": "ตึก", "aliases": []}]
    save_sites(tmp_path, [custom])
    initialize(tmp_path)
    assert read_sites(tmp_path) == [custom]


def test_preview_respects_an_existing_alias_for_building(tmp_path):
    custom = {"name": "โครงการ A", "aliases": ["ตึก"]}
    legacy_workspace(tmp_path, [custom, {"name": "ตุก", "aliases": []}])
    (tmp_path / ".slipreport" / "sites-v141-initialized").touch()
    initialize(tmp_path)
    assert read_sites(tmp_path) == [custom]
    assert detect_site("บันทึกความจำ: ซื้อสี ตึก", read_sites(tmp_path))[0] == "โครงการ A"


def test_user_can_remove_sites_after_upgrade(tmp_path):
    initialize(tmp_path)
    save_sites(tmp_path, [])
    initialize(tmp_path)
    assert read_sites(tmp_path) == []


def test_failed_settings_save_can_retry_without_losing_original(tmp_path):
    legacy_workspace(tmp_path, ORIGINAL_SITES)
    previous = (tmp_path / "sites.json").read_bytes()
    with patch("slipreport.storage.save_sites", side_effect=PermissionError("read only")):
        with pytest.raises(PermissionError):
            initialize(tmp_path)
    assert (tmp_path / "sites.json").read_bytes() == previous
    assert not (tmp_path / ".slipreport" / "sites-v141-final-initialized").exists()
    initialize(tmp_path)
    assert read_sites(tmp_path) == DEFAULT_SITES


@pytest.mark.parametrize("text, expected", [
    ("ผู้รับ: นาย วิเชียร\nบันทึกความจำ: ซื้อวัสดุ", ""),
    ("ผู้รับ: นาย วิเชียร\nบันทึกความจำ: ซื้อวัสดุ ห้วยขวาง", "ห้วยขวาง"),
    ("บันทึกความจำ: จ่ายคุณ วิเชียร", ""),
    ("บันทึกความจำ: จ่ายคุณซื้อสีวิเชียร", ""),
    ("บันทึกความจำ: วิเชียรบุรี", ""),
    ("บันทึกความจำ: แค้มป์ และ หนองแขม", ""),
    ("บันทึกความจำ: ตุก", ""),
    ("ผู้รับ: นาย ตึก\nบันทึกความจำ: ค่าขนส่ง", ""),
])
def test_new_site_names_do_not_override_people_or_ambiguous_notes(text, expected):
    assert detect_site(text, DEFAULT_SITES)[0] == expected


@pytest.mark.parametrize("manual", [False, True])
def test_new_sites_match_cached_notes_but_keep_intentionally_blank_sites(tmp_path, manual):
    initialize(tmp_path)
    path = tmp_path / "data" / "cached.png"
    with Image.new("RGB", (40, 50), "white") as im:
        im.save(path)
        pixels = pixel_hash(im)
    slip = Slip(file_hash=file_hash(path), pixel_hash=pixels, source="data/cached.png",
                raw_text="บันทึกความจำ: ซื้อสีหนองแขม", amount="100.00",
                manual_fields=["site"] if manual else [])
    save_draft(tmp_path, slip)
    def unexpected_ocr(*_):
        raise AssertionError("Cached site matching should not rerun OCR")
    assert scan(tmp_path, reader=unexpected_ocr).cached == 1
    assert all_drafts(tmp_path)[0].site == ("" if manual else "หนองแขม")
