"""Built-in site names and conservative, one-time catalogue additions."""
import re


ORIGINAL_SITES = [
    {"name": "สยาม", "aliases": ["SI"]},
    {"name": "นนท์", "aliases": []},
    {"name": "หัวหิน", "aliases": []},
]

SITE_ADDITIONS_1_4_1 = [
    {"name": "แค้มป์", "aliases": ["แคมป์"]},
    {"name": "ตึก", "aliases": []},
    {"name": "หนองแขม", "aliases": []},
    {"name": "รรประชาบำรุง", "aliases": ["รร.ประชาบำรุง", "ร.ร.ประชาบำรุง", "โรงเรียนประชาบำรุง"]},
    {"name": "วิเชียร", "aliases": []},
    {"name": "ห้วยขวาง", "aliases": []},
]

DEFAULT_SITES = ORIGINAL_SITES + SITE_ADDITIONS_1_4_1


def correct_preview_site(rules):
    """Repair only the unmodified default shipped in the 1.4.1 preview."""
    already_mapped = any(
        re.sub(r"\s+", "", value) == "ตึก"
        for rule in rules for value in [rule["name"], *rule.get("aliases", [])]
    )
    updated = []
    for rule in rules:
        if rule == {"name": "ตุก", "aliases": []}:
            if not already_mapped:
                updated.append({"name": "ตึก", "aliases": []})
        else:
            updated.append(rule)
    return updated


def add_missing_sites(rules):
    """Preserve existing names/aliases, including a custom name for a new site."""
    def key(value):
        return re.sub(r"\s+", "", value).casefold()

    updated = list(rules)
    owned = {key(value) for rule in rules for value in [rule["name"], *rule.get("aliases", [])]}
    for addition in SITE_ADDITIONS_1_4_1:
        terms = {key(value) for value in [addition["name"], *addition["aliases"]]}
        if owned & terms:
            continue
        updated.append({"name": addition["name"], "aliases": list(addition["aliases"])})
        owned.update(terms)
    return updated
