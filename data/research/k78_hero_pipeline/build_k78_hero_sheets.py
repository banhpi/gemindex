#!/usr/bin/env python3
"""Build compact Markdown reference sheets for all 149 K78 roster heroes.

Reads ``outputs/k78_heroes.json`` and writes one sheet per hero plus an index
into ``reference_sheets/``.  Each sheet states bio and stance data gaps at the
top, then uses a Timegate-like profile block, stance sections and compact skill
cards.  Missing local data is never mistaken for complete data.

Run from the project root:
    PYTHONDONTWRITEBYTECODE=1 python data/research/k78_hero_pipeline/build_k78_hero_sheets.py
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_INPUT = HERE / "outputs" / "k78_heroes.json"
DEFAULT_OUT = HERE / "reference_sheets"
DEFAULT_ICON_DIR = HERE.parents[2] / "static" / "images" / "characters" / "stances"
EXPECTED_HERO_COUNT = 149
SAFE_CODE_RE = re.compile(r"^[A-Z0-9_]+$")


def fmt_number(value) -> str:
    """Format a number compactly; floats are rounded to 3 decimals for display."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return f"{value:.3f}".rstrip("0").rstrip(".")
    return str(value)


def fmt_value(value) -> str:
    return "—" if value is None else fmt_number(value)


def fmt_cooldown(ms) -> str:
    """Format source milliseconds as compact seconds, e.g. 12500 -> 12.5s."""
    if not isinstance(ms, int) or isinstance(ms, bool):
        return "—"
    whole, frac = divmod(ms, 1000)
    if frac == 0:
        return f"{whole}s"
    return f"{whole}.{frac:03d}".rstrip("0") + "s"


def code_span(text: str) -> str:
    if "`" not in text:
        return f"`{text}`"
    fence = "``"
    while fence in text:
        fence += "`"
    return f"{fence} {text} {fence}"


def esc(value) -> str:
    return str(value).replace("\r", "").replace("\n", " ").replace("|", "\\|").strip()


def link_text(value: str) -> str:
    return value.replace("[", "\\[").replace("]", "\\]")


def stance_label(stance: dict) -> str:
    name = stance.get("name_en")
    if name:
        return f"{name} ({stance['stance_index']})"
    code = stance.get("stance_code") or "?"
    return f"Unnamed stance {code} ({stance['stance_index']})"


def load_stance_icons(icon_dir: Path | str | None) -> dict[str, str]:
    """Map lowercase stance code to a local PNG file name (read-only)."""
    icons: dict[str, str] = {}
    if not icon_dir:
        return icons
    icon_dir = Path(icon_dir)
    if not icon_dir.is_dir():
        print(
            f"WARNING: stance icon directory not found: {icon_dir}; local stance icons will show as missing.",
            file=sys.stderr,
        )
        return icons
    prefix = "SPR_Icon_Stance_"
    for path in sorted(icon_dir.glob(prefix + "*.webp")):
        icons[path.stem[len(prefix):].lower()] = path.name
    return icons


def local_stance_icon(stance: dict, icons_by_code: dict[str, str]) -> str | None:
    code = (stance.get("stance_code") or "").lower()
    return icons_by_code.get(code) if code else None


def stance_status(stance: dict, icons_by_code: dict[str, str]) -> dict:
    return {
        "has_desc": bool(stance.get("desc_en")),
        "icon_file": local_stance_icon(stance, icons_by_code),
        "has_resource": bool(stance.get("resources")),
        "has_name": bool(stance.get("name_en")),
    }


def role_ratings_line(stance: dict) -> str | None:
    ratings = stance.get("basic_status") or []
    if not ratings:
        return None
    r = ratings[0]
    return (
        f"- **Role ratings:** ATK {r.get('basic_atk')} · DEF {r.get('basic_def')} · "
        f"Range {r.get('basic_atkrange')} · Support {r.get('basic_supportability')} · "
        f"CC {r.get('basic_enemyccability')}"
    )


def stance_gaps(hero: dict, icons_by_code: dict[str, str] | None = None) -> dict:
    icons_by_code = icons_by_code or {}
    stances = hero.get("stances", [])
    statuses = [(st, stance_status(st, icons_by_code)) for st in stances]
    missing_desc = [st for st, status in statuses if not status["has_desc"]]
    missing_resource = [st for st, status in statuses if not status["has_resource"]]
    missing_icon = [st for st, status in statuses if not status["icon_file"]]
    missing_name = [st for st, status in statuses if not status["has_name"]]
    slots = [(sw.get("skill", {}) or {}) for st in stances for sw in st.get("skills", [])]
    missing_skill_names = [sk for sk in slots if not sk.get("name_en")]
    return {
        "stances": len(stances),
        "slots": len(slots),
        "passive_count": sum(1 for st in stances if st.get("passive_skill")),
        "missing_desc": missing_desc,
        "missing_resource": missing_resource,
        "missing_icon": missing_icon,
        "missing_name": missing_name,
        "missing_skill_names": missing_skill_names,
    }


def format_ability(ability: dict) -> str:
    code = ability.get("ability_code") or f"ability_{ability.get('ability_index', '?')}"
    values = []
    for i in range(1, 6):
        value = ability.get(f"ability_type_value_0{i}")
        if value not in (None, 0):
            values.append(f"v{i}={fmt_number(value)}")
    raw = "[" + ", ".join(values) + "]" if values else "[v1–v5=0]"
    hud = ability.get("ability_hud_name_en") or ""
    if hud:
        return f'{code} "{hud}" {raw}'
    return f"{code} {raw}"


def blockquote(text: str) -> str:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return "\n".join("> " + line if line.strip() else ">" for line in lines)


def hero_gap_callout(hero: dict, gaps: dict) -> list[str]:
    desc_en = hero.get("desc_en") or ""
    desc_key = hero.get("desc_strkey") or ""
    if desc_en:
        bio_line = "> **Bio:** present."
    elif desc_key:
        bio_line = f"> **Bio:** **missing** — no English text for `{desc_key}` in the TLV data."
    else:
        bio_line = "> **Bio:** **missing** — no English bio key or text in the TLV data."

    lines = [bio_line]
    if gaps["stances"] == 0:
        lines.append("> **Stances:** **missing** — no local stance or skill rows for this character code.")
        return lines

    missing_parts = []
    if gaps["missing_desc"]:
        labels = ", ".join(stance_label(st) for st in gaps["missing_desc"])
        missing_parts.append(
            f"{len(gaps['missing_desc'])} of {gaps['stances']} stance descriptions ({labels})"
        )
    if gaps["missing_icon"]:
        labels = ", ".join(stance_label(st) for st in gaps["missing_icon"])
        missing_parts.append(
            f"{len(gaps['missing_icon'])} of {gaps['stances']} local stance icons ({labels})"
        )
    if gaps["missing_resource"]:
        labels = ", ".join(stance_label(st) for st in gaps["missing_resource"])
        missing_parts.append(
            f"{len(gaps['missing_resource'])} of {gaps['stances']} raw stance resource rows ({labels})"
        )
    if gaps["missing_name"]:
        labels = ", ".join(stance_label(st) for st in gaps["missing_name"])
        missing_parts.append(
            f"{len(gaps['missing_name'])} of {gaps['stances']} stance names ({labels})"
        )
    if missing_parts:
        stance_line = (
            f"> **Stances:** present ({gaps['stances']}). **Missing:** "
            + "; ".join(missing_parts) + "."
        )
    else:
        stance_line = (
            f"> **Stances:** present ({gaps['stances']}); descriptions, local icons, names and "
            "raw resource rows present for all stances."
        )
    lines.append(stance_line)
    if gaps["missing_skill_names"]:
        lines.append(
            f"> **Skill names:** missing for {len(gaps['missing_skill_names'])} of "
            f"{gaps['slots']} active skill slots in the TLV data."
        )
    return lines


def render_hero_sheet(hero: dict, prev_hero: dict | None, next_hero: dict | None,
                      icons_by_code: dict[str, str] | None = None) -> str:
    code = hero["code"]
    name = hero["name"]
    category = hero.get("category_label_en") or hero.get("category") or ""
    roster_number = hero.get("roster_number")
    icons_by_code = icons_by_code or {}
    gaps = stance_gaps(hero, icons_by_code)

    if roster_number is not None:
        title_suffix = f"#{roster_number:03d} {category}"
        roster_line = f"#{roster_number:03d} {category}; visible in screenshot tiles #001–#117"
    else:
        title_suffix = f"Hidden {category}"
        roster_line = f"{category}; hidden from screenshot tiles #001–#117 (no roster number in evidence)"

    def enum_name(obj):
        return obj.get("name") if isinstance(obj, dict) and obj.get("name") else "—"

    job = enum_name(hero.get("job"))
    attack = enum_name(hero.get("attack_type"))
    gender = enum_name(hero.get("gender"))
    create_level = hero.get("create_level")
    collections = "; ".join(hero.get("collection_sources") or []) or "—"

    progression = hero.get("progression")
    if progression:
        max_levels = [str(row.get("MAX_LEVEL")) for row in progression.get("promotion", [])]
        prog_txt = "tier max levels " + " / ".join(max_levels) if max_levels else "present"
        if progression.get("awakening_group"):
            prog_txt += f"; awakening group {progression['awakening_group']}"
    else:
        prog_txt = "— (no basic row)"

    stances = hero.get("stances", [])
    if gaps["stances"]:
        stance_word = "stance" if gaps["stances"] == 1 else "stances"
        slot_word = "slot" if gaps["slots"] == 1 else "slots"
        totals = f"{gaps['stances']} {stance_word} · {gaps['slots']} active skill {slot_word}"
        if gaps["passive_count"]:
            passive_word = "passive skill" if gaps["passive_count"] == 1 else "passive skills"
            totals += f" · {gaps['passive_count']} {passive_word}"
    else:
        totals = "0 stances · 0 active skill slots"

    if job != "—" or attack != "—" or create_level is not None:
        unlock_phrase = (
            f"unlocks at character level {create_level}"
            if create_level is not None
            else "unlock **missing** (no basic row)"
        )
        lede = f"**{job} · {attack}** · {unlock_phrase}"
    else:
        lede = (
            "**No basic profile row.** Job, attack, gender and unlock are "
            "**missing** from the local data."
        )

    lines = [f"# {name} — {title_suffix}", "", f"Coded `{code}`.", ""]
    for gap_index, gap_line in enumerate(hero_gap_callout(hero, gaps)):
        if gap_index:
            lines.append(">")
        lines.append(gap_line)
    lines.extend([
        "",
        "## Profile",
        "",
        lede,
        "",
        "| Job | Attack | Gender |",
        "|---|---|---|",
        f"| {esc(job)} | {esc(attack)} | {esc(gender)} |",
        "",
    ])
    if hero.get("desc_en"):
        lines.append(blockquote(hero["desc_en"]))
    else:
        key_note = f" (`{hero['desc_strkey']}`)" if hero.get("desc_strkey") else ""
        lines.append(f"**Missing bio:** no English character description text{key_note} in the TLV data.")
    lines.extend([
        "",
        f"- **Roster:** {roster_line}",
        f"- **Collection source:** {collections}",
        f"- **Progression:** {prog_txt}",
        f"- **Totals:** {totals}",
        "",
        "## Stances and skills",
        "",
    ])
    if not stances:
        lines.extend([
            "**No local stance or skill rows.** No stance was invented or force-joined for this character.",
            "",
        ])
    else:
        level_counts = sorted({
            len(sw["skill"].get("levels", []))
            for st in stances for sw in st.get("skills", [])
            if sw.get("skill")
        })
        if level_counts == [15]:
            level_note = "Each skill has 15 levels."
        elif level_counts:
            level_note = "Skill level counts: " + ", ".join(str(n) for n in level_counts) + "."
        else:
            level_note = ""
        intro = (
            "Skill cards show level-1 gate, SP, range, targets and raw ability values; "
            "cooldowns are shown in seconds."
        )
        if level_note:
            intro = level_note + " " + intro
        lines.extend([intro, ""])

        for number, stance in enumerate(stances, 1):
            stance_name = stance.get("name_en") or f"Unnamed stance ({stance.get('stance_code') or '?'})"
            lines.extend([
                f"### {number}. {stance_name} ({stance['stance_index']})",
                "",
                f"Range **{fmt_value(stance.get('attack_range'))}** · "
                f"ASPD **{fmt_value(stance.get('aspd'))}** · "
                f"MSPD **{fmt_value(stance.get('mspd'))}** · "
                f"stance cooldown **{fmt_value(stance.get('cool_time'))}**",
                "",
            ])
            status = stance_status(stance, icons_by_code)
            if status["has_desc"]:
                lines.append(f"- **Description:** {esc(stance['desc_en'])}")
            elif stance.get("desc_strkey"):
                lines.append(
                    f"- **Description:** **missing** — `{stance['desc_strkey']}` text is absent from local TLV data."
                )
            else:
                lines.append("- **Description:** **missing** — no stance description key or text in local TLV data.")
            icon_file = status["icon_file"]
            if icon_file:
                lines.append(f"- **Local icon:** present (`{icon_file}`).")
            else:
                lines.append(
                    "- **Local icon:** **missing** — no local `SPR_Icon_Stance_<code>.webp` file matches this stance."
                )
            resource_icon = stance.get("icon_assetkey") or ""
            if status["has_resource"]:
                lines.append(
                    "- **Resource row:** present"
                    + (f" (icon key `{resource_icon}`)" if resource_icon else "")
                    + "."
                )
            else:
                lines.append("- **Resource row:** **missing** — no `cStanceResourceTable` row for this stance.")
            ratings_line = role_ratings_line(stance)
            if ratings_line:
                lines.append(ratings_line)

            passive = stance.get("passive_skill")
            if isinstance(passive, dict):
                passive_name = passive.get("name_en") or passive.get("skill_code") or "Unnamed passive"
                passive_id = passive.get("skill_index")
                lines.append(f"- **Passive skill:** {passive_name}" + (f" ({passive_id})" if passive_id else ""))

            lines.append("")
            for skill_wrapper in stance.get("skills", []):
                skill = skill_wrapper.get("skill") or {}
                levels = skill.get("levels") or []
                level = levels[0] if levels else {}
                skill_id = skill.get("skill_index", "?")
                skill_name = skill.get("name_en")
                if skill_name:
                    skill_title = f"{skill_name} ({skill_id})"
                else:
                    fallback = skill.get("skill_code") or skill.get("skill_index") or "?"
                    skill_title = f"Unnamed skill — {fallback} ({skill_id})"
                abilities = "; ".join(format_ability(a) for a in level.get("abilities", []))
                raw_cell = code_span(abilities) if abilities else "—"
                lines.extend([
                    f"#### {skill_wrapper.get('slot', '—')} · {skill_title}",
                    "",
                    f"Cooldown **{fmt_cooldown(skill.get('cooldown'))}** · "
                    f"SP **{fmt_value(level.get('spend_sp'))}** · "
                    f"Range **{fmt_value(level.get('skill_use_distance'))}** · "
                    f"Targets **{fmt_value(level.get('skill_target_count'))}** · "
                    f"Gate Lv **{fmt_value(level.get('require_character_level'))}**",
                    "",
                    f"Raw Lv1: {raw_cell}",
                    "",
                ])

    nav = ["[Index](README.md)"]
    if prev_hero is not None:
        nav.append(f"[Previous: {link_text(prev_hero['name'])}]({prev_hero['code']}.md)")
    if next_hero is not None:
        nav.append(f"[Next: {link_text(next_hero['name'])}]({next_hero['code']}.md)")
    lines.extend([
        "---",
        f"Source: `../outputs/k78_heroes.json` (code `{code}`). Floats are shown to 3 decimals; exact raw values (including cooldown milliseconds) and all skill levels are in the JSON.",
        "",
        " · ".join(nav),
        "",
    ])
    return "\n".join(lines)


def render_index(heroes: list[dict], gaps_by_code: dict) -> str:
    def hero_link(hero: dict) -> str:
        label = link_text(hero["name"])
        return f"[{label}]({hero['code']}.md)"

    def full_label(hero: dict) -> str:
        number = f"#{hero['roster_number']:03d}" if hero.get("roster_number") is not None else "hidden"
        return f"{hero_link(hero)} ({number})"

    def listed_heroes(items: list[dict]) -> str:
        return ", ".join(full_label(h) for h in items) if items else "(none)"

    no_stance = [h for h in heroes if gaps_by_code[h["code"]]["stances"] == 0]
    no_bio = [h for h in heroes if not h.get("desc_en")]
    missing_desc = [h for h in heroes if gaps_by_code[h["code"]]["missing_desc"]]
    missing_icon = [h for h in heroes if gaps_by_code[h["code"]]["missing_icon"]]
    missing_resource = [h for h in heroes if gaps_by_code[h["code"]]["missing_resource"]]
    missing_name = [h for h in heroes if gaps_by_code[h["code"]]["missing_name"]]
    missing_skill_names = [h for h in heroes if gaps_by_code[h["code"]]["missing_skill_names"]]
    total_slots = sum(gaps_by_code[h["code"]]["slots"] for h in heroes)
    total_missing_skill_names = sum(len(gaps_by_code[h["code"]]["missing_skill_names"]) for h in heroes)

    lines = [
        "# K78 Hero Reference Sheets",
        "",
        f"Compact sheets for all {len(heroes)} roster heroes, generated by `../build_k78_hero_sheets.py` from `../outputs/k78_heroes.json`.",
        "Each hero name links to its sheet. Each sheet starts with explicit **Bio** and **Stances** missing-data notes, then gives a profile block, stance sections and skill cards. Do not edit these files by hand.",
        "",
        "## Missing data at a glance",
        "",
        f"- **No local stance/skill rows ({len(no_stance)}):** {listed_heroes(no_stance)}.",
        f"- **No English bio text ({len(no_bio)}):** {listed_heroes(no_bio)}.",
        f"- **At least one stance description missing:** {len(missing_desc)} heroes.",
        f"- **At least one local stance icon missing:** {len(missing_icon)} heroes.",
        f"- **At least one raw stance resource row missing:** {len(missing_resource)} heroes.",
        f"- **At least one stance name missing:** {len(missing_name)} heroes.",
        f"- **At least one skill name missing:** {len(missing_skill_names)} heroes ({total_missing_skill_names:,} of {total_slots:,} active skill slots).",
        "",
        "A missing item means it is absent from this local data file or local asset set. It does not prove the game has no such text or icon.",
        "",
        "## Browse",
        "",
    ]

    sections = [
        ("Starter (#001–#010)", [h for h in heroes if h["category"] == "starter"]),
        ("Recruit (#011–#073)", [h for h in heroes if h["category"] == "recruit"]),
        (
            "Scout — visible (#074–#117)",
            [h for h in heroes if h["category"] == "scout" and h.get("in_screenshot_visible_roster")],
        ),
        (
            "Scout — hidden from screenshot (no roster number)",
            [h for h in heroes if h["category"] == "scout" and not h.get("in_screenshot_visible_roster")],
        ),
    ]
    expected_counts = [10, 63, 44, 32]
    actual_counts = [len(items) for _, items in sections]
    if actual_counts != expected_counts:
        raise ValueError(f"Unexpected roster section counts: {actual_counts} != {expected_counts}")

    lines.extend([
        "Gap columns show counts of stances missing descriptions / local icon PNG / names (`desc / icon / name`). Raw resource rows are noted on each stance.",
        "",
    ])
    for heading, items in sections:
        lines.extend([
            f"### {heading} ({len(items)})",
            "",
            "| # | Hero | Code | Bio | Stances | Stance gaps (desc/icon/name) |",
            "|---:|---|---|---|---:|---|",
        ])
        for hero in items:
            gaps = gaps_by_code[hero["code"]]
            number = f"{hero['roster_number']:03d}" if hero.get("roster_number") is not None else "—"
            bio_cell = "OK" if hero.get("desc_en") else "**Missing**"
            if gaps["stances"] == 0:
                stance_cell = "**None**"
                gap_cell = "No stance rows"
            else:
                stance_cell = str(gaps["stances"])
                gap_cell = (
                    f"{len(gaps['missing_desc'])} / {len(gaps['missing_icon'])} / "
                    f"{len(gaps['missing_name'])}"
                )
            row = [
                number,
                hero_link(hero),
                f"`{hero['code']}`",
                bio_cell,
                stance_cell,
                gap_cell,
            ]
            lines.append("| " + " | ".join(esc(cell) for cell in row) + " |")
        lines.append("")
    return "\n".join(lines)


def build(input_path: Path | str = DEFAULT_INPUT, out_dir: Path | str = DEFAULT_OUT,
          icon_dir: Path | str | None = DEFAULT_ICON_DIR) -> dict:
    input_path = Path(input_path)
    out_dir = Path(out_dir)
    icons_by_code = load_stance_icons(icon_dir)
    data = json.loads(input_path.read_text(encoding="utf-8"))
    heroes = data.get("heroes", [])
    if len(heroes) != EXPECTED_HERO_COUNT:
        raise ValueError(f"Expected {EXPECTED_HERO_COUNT} roster heroes, found {len(heroes)}")
    seen = set()
    for hero in heroes:
        code = hero.get("code", "")
        if not SAFE_CODE_RE.match(code):
            raise ValueError(f"Unsafe hero code for filename: {code!r}")
        if code in seen:
            raise ValueError(f"Duplicate hero code: {code!r}")
        seen.add(code)

    gaps_by_code = {hero["code"]: stance_gaps(hero, icons_by_code) for hero in heroes}
    out_dir.mkdir(parents=True, exist_ok=True)
    for index, hero in enumerate(heroes):
        prev_hero = heroes[index - 1] if index > 0 else None
        next_hero = heroes[index + 1] if index + 1 < len(heroes) else None
        content = render_hero_sheet(hero, prev_hero, next_hero, icons_by_code)
        (out_dir / f"{hero['code']}.md").write_text(content, encoding="utf-8", newline="\n")

    index_content = render_index(heroes, gaps_by_code)
    (out_dir / "README.md").write_text(index_content, encoding="utf-8", newline="\n")
    return {
        "hero_sheets": len(heroes),
        "index": str(out_dir / "README.md"),
        "heroes_without_stances": sum(1 for h in heroes if gaps_by_code[h["code"]]["stances"] == 0),
        "heroes_without_bio": sum(1 for h in heroes if not h.get("desc_en")),
        "heroes_missing_stance_description": sum(1 for h in heroes if gaps_by_code[h["code"]]["missing_desc"]),
        "stances_missing_local_icon": sum(len(gaps_by_code[h["code"]]["missing_icon"]) for h in heroes),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="Path to k78_heroes.json")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT, help="Directory for generated sheets")
    parser.add_argument("--icon-dir", type=Path, default=DEFAULT_ICON_DIR, help="Directory with local SPR_Icon_Stance_*.webp files")
    args = parser.parse_args()
    summary = build(args.input, args.out_dir, args.icon_dir)
    print(f"hero reference sheets: {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
