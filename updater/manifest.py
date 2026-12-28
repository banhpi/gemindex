"""Declarative content registry for the standalone GemMiner updater.

Each ``Step`` runs one existing project pipeline against the staged
``PatchTable_latest.bin`` and writes candidate files into the staging tree at
the same relative paths as the live project.  Only paths listed in ``outputs``
are compared and can be applied.

To add or alter a feature later:
  1. Add or edit the pipeline script and outputs in the owning research folder.
  2. Update the matching Step below (id, script, args, outputs, input_maps).
  3. Add a comparator in ``updater/diffs.py`` and register file paths there.
  4. Add/adjust tests in ``tests/test_updater_app.py`` and the manifest checks.
  5. Document the change in ``docs/CONTENT_UPDATER_GUIDE.md``.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Domain:
    id: str
    label: str
    description: str


@dataclass(frozen=True)
class Step:
    id: str
    domain: str
    script: str
    args: tuple[str, ...]
    outputs: tuple[str, ...]
    input_maps: dict[str, dict[str, str]] = field(default_factory=dict)


@dataclass(frozen=True)
class Manifest:
    version: str
    patchtable_path: str
    reference_sha256: str
    reference_bytes: int
    expected_magic_hex: str | None  # legacy fixed-header check (None in production)
    default_client: str
    extract_script: str
    rollback_dir: str
    domains: tuple[Domain, ...]
    steps: tuple[Step, ...]
    tlv_first_key: str = ""  # when set, validate count + key length + first key

    def outputs(self) -> dict[str, str]:
        """Return relative output path -> domain id for every managed file."""
        result: dict[str, str] = {}
        for step in self.steps:
            for rel in step.outputs:
                if rel in result:
                    raise ValueError(f"Duplicate updater output declaration: {rel}")
                result[rel] = step.domain
        return result


def _files(folder: str, names: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(f"{folder}/{name}" for name in names)


K78_HERO_OUT = "data/research/k78_hero_pipeline/outputs"
K78_HERO_WEB = "data/research/k78_hero_pipeline/web/k78_heroes_web.json"
K79_OUT = "data/research/k78_crafting_pipeline/outputs"
K79_WEB = "data/research/k78_crafting_pipeline/web/k78_crafting_web.json"
K81_OUT = "data/research/k81_equipment_sets_pipeline/outputs"
K81_WEB = "data/research/k81_equipment_sets_pipeline/web/k81_equipment_sets_web.json"
K82_OUT = "data/research/k82_equipment_base_stats_pipeline/outputs"
K82_WEB = "data/research/k82_equipment_base_stats_pipeline/web/k82_equipment_base_stats_web.json"
K83_OUT = "data/research/k83_monster_profiles_pipeline/outputs"
K83_WEB = "data/research/k83_monster_profiles_pipeline/web/k83_monster_profiles_web.json"
K84_OUT = "data/research/k84_hero_details_pipeline/outputs"
K84_WEB = "data/research/k84_hero_details_pipeline/web/k84_hero_details_web.json"
K85_OUT = "data/research/k85_enhancement_pipeline/outputs"
K85_WEB = "data/research/k85_enhancement_pipeline/web/k85_enhancement_web.json"
K77_DIR = "data/research/k77_monster_map_pipeline"
K87_OUT = "data/research/k87_farm_finder_pipeline/outputs"
K87_WEB = "data/research/k87_farm_finder_pipeline/web/k87_farm_finder_web.json"
K88_OUT = "data/research/k88_field_bosses_pipeline/outputs"
K88_WEB = "data/research/k88_field_bosses_pipeline/web/k88_field_bosses_web.json"
K89_OUT = "data/research/k89_crafted_items_pipeline/outputs"
K89_WEB = "data/research/k89_crafted_items_pipeline/web/k89_crafted_items_web.json"


DOMAINS = (
    Domain(
        "heroes",
        "Heroes",
        "Hero rows, progression, base stats, growth and skills (K78 + K84).",
    ),
    Domain(
        "items",
        "Items",
        "Crafting, equipment sets, base stats, enhancement ladders and "
        "crafted-item indexes (K79, K81, K82, K83 item audit, K85, K89).",
    ),
    Domain(
        "monsters",
        "Monsters",
        "Native monster profiles, stats, drops index fields and behaviour (K83).",
    ),
    Domain(
        "maps_spawns",
        "Maps & spawns",
        "Native maps, spawn points, spawn lists, projected regions, map exits "
        "and zone points, and map-derived views (K77, map_spawn_regions, "
        "map_locations, K87, K88).",
    ),
)


STEPS = (
    Step(
        id="k78_heroes",
        domain="heroes",
        script="data/research/k78_hero_pipeline/build_k78_hero_pipeline.py",
        args=(
            "--input", "{stage}/PatchTable_latest.bin",
            "--out-dir", "{stage}/" + K78_HERO_OUT,
            "--allow-content-drift",
        ),
        outputs=_files(
            K78_HERO_OUT,
            (
                "k78_heroes.csv", "k78_heroes.json", "k78_localization_hero.json",
                "k78_non_roster_characters.json", "k78_persuasion_keys.json",
                "k78_progression.json", "k78_skill_levels.csv", "k78_skills.csv",
                "k78_stances.csv", "validation_k78.json",
            ),
        ),
    ),
    Step(
        id="k78_hero_web",
        domain="heroes",
        script="data/research/k78_hero_pipeline/build_k78_hero_web.py",
        args=(
            "--input", f"{{stage}}/{K78_HERO_OUT}/k78_heroes.json",
            "--out", f"{{stage}}/{K78_HERO_WEB}",
        ),
        outputs=(K78_HERO_WEB,),
    ),
    Step(
        id="k79_crafting",
        domain="items",
        script="data/research/k78_crafting_pipeline/build_k78_crafting_pipeline.py",
        args=(
            "--input", "{stage}/PatchTable_latest.bin",
            "--out-dir", "{stage}/" + K79_OUT,
        ),
        outputs=_files(
            K79_OUT,
            (
                "k78_crafting.json", "k78_crafting_materials.csv",
                "k78_crafting_recipes.csv", "k78_crafting_results.csv",
                "validation_k78_crafting.json",
            ),
        ),
    ),
    Step(
        id="k79_crafting_web",
        domain="items",
        script="data/research/k78_crafting_pipeline/build_k78_crafting_web.py",
        args=(
            "--source", f"{{stage}}/{K79_OUT}/k78_crafting.json",
            "--out", f"{{stage}}/{K79_WEB}",
        ),
        outputs=(K79_WEB,),
    ),
    Step(
        id="k81_sets",
        domain="items",
        script="data/research/k81_equipment_sets_pipeline/build_k81_equipment_sets.py",
        args=(
            "--input", "{stage}/PatchTable_latest.bin",
            "--out-dir", "{stage}/" + K81_OUT,
            "--allow-content-drift",
        ),
        outputs=_files(
            K81_OUT,
            (
                "k81_equipment_set_bonuses.csv", "k81_equipment_set_pieces.csv",
                "k81_equipment_sets.csv", "k81_equipment_sets.json",
                "validation_k81_equipment_sets.json",
            ),
        ),
    ),
    Step(
        id="k81_sets_web",
        domain="items",
        script="data/research/k81_equipment_sets_pipeline/build_k81_sets_web.py",
        args=(
            "--source", f"{{stage}}/{K81_OUT}/k81_equipment_sets.json",
            "--out", f"{{stage}}/{K81_WEB}",
        ),
        outputs=(K81_WEB,),
    ),
    Step(
        id="k82_base_stats",
        domain="items",
        script="data/research/k82_equipment_base_stats_pipeline/build_k82_equipment_base_stats.py",
        args=(
            "--input", "{stage}/PatchTable_latest.bin",
            "--out-dir", "{stage}/" + K82_OUT,
            "--k81-source", f"{{stage}}/{K81_OUT}/k81_equipment_sets.json",
            "--allow-content-drift",
        ),
        outputs=_files(
            K82_OUT,
            (
                "k82_equipment_base_stat_lines.csv", "k82_equipment_base_stats.csv",
                "k82_equipment_base_stats.json",
                "k82_equipment_set_pieces_base_stats.csv",
                "validation_k82_equipment_base_stats.json",
            ),
        ),
    ),
    Step(
        id="k82_base_stats_web",
        domain="items",
        script="data/research/k82_equipment_base_stats_pipeline/build_k82_base_stats_web.py",
        args=(
            "--source", f"{{stage}}/{K82_OUT}/k82_equipment_base_stats.json",
            "--out", f"{{stage}}/{K82_WEB}",
        ),
        outputs=(K82_WEB,),
    ),
    Step(
        id="k83_monsters",
        domain="monsters",
        script="data/research/k83_monster_profiles_pipeline/build_k83_monster_profiles.py",
        args=(
            "--input", "{stage}/PatchTable_latest.bin",
            "--out-dir", "{stage}/" + K83_OUT,
            "--k82-web", f"{{stage}}/{K82_WEB}",
            "--k82-validation", f"{{stage}}/{K82_OUT}/validation_k82_equipment_base_stats.json",
            "--k81-source", f"{{stage}}/{K81_OUT}/k81_equipment_sets.json",
            "--allow-content-drift",
        ),
        outputs=_files(
            K83_OUT,
            (
                "k83_equipment_audit.json", "k83_item_audit.json",
                "k83_item_descriptions.csv", "k83_monster_profiles.json",
                "k83_monster_profiles_validation.json", "k83_monster_stats.csv",
            ),
        ),
    ),
    Step(
        id="k83_monsters_web",
        domain="monsters",
        script="data/research/k83_monster_profiles_pipeline/build_k83_web.py",
        args=(
            "--out-dir", "{stage}/" + K83_OUT,
            "--out", f"{{stage}}/{K83_WEB}",
        ),
        outputs=(K83_WEB,),
    ),
    Step(
        id="k84_hero_details",
        domain="heroes",
        script="data/research/k84_hero_details_pipeline/build_k84_hero_details.py",
        args=(
            "--input", "{stage}/PatchTable_latest.bin",
            "--out-dir", "{stage}/" + K84_OUT,
            "--k78-dir", f"{{stage}}/{K78_HERO_OUT}",
            "--allow-content-drift",
        ),
        outputs=_files(
            K84_OUT,
            (
                "k84_hero_details.json", "k84_hero_stats.csv",
                "k84_skill_readability_audit.json", "k84_skill_values.csv",
                "k84_validation.json",
            ),
        ),
    ),
    Step(
        id="k84_hero_details_web",
        domain="heroes",
        script="data/research/k84_hero_details_pipeline/build_k84_web.py",
        args=(
            "--out-dir", "{stage}/" + K84_OUT,
            "--out", f"{{stage}}/{K84_WEB}",
        ),
        outputs=(K84_WEB,),
    ),
    Step(
        id="k85_enhancement",
        domain="items",
        script="data/research/k85_enhancement_pipeline/build_k85_enhancement.py",
        args=(
            "--input", "{stage}/PatchTable_latest.bin",
            "--out-dir", "{stage}/" + K85_OUT,
            "--k82-source", f"{{stage}}/{K82_OUT}/k82_equipment_base_stats.json",
            "--allow-content-drift",
        ),
        outputs=_files(
            K85_OUT,
            (
                "k85_enhancement.json", "k85_equipment_links.csv",
                "k85_rein_pro.csv", "k85_rein_steps.csv", "k85_upgrades.csv",
                "k85_validation.json",
            ),
        ),
    ),
    Step(
        id="k85_enhancement_web",
        domain="items",
        script="data/research/k85_enhancement_pipeline/build_k85_web.py",
        args=(
            "--out-dir", "{stage}/" + K85_OUT,
            "--out", f"{{stage}}/{K85_WEB}",
        ),
        outputs=(K85_WEB,),
    ),
    Step(
        id="k77_maps_spawns",
        domain="maps_spawns",
        script="data/research/k77_monster_map_pipeline/build_k77_pipeline.py",
        args=(
            "--input", "{stage}/PatchTable_latest.bin",
            "--out-dir", "{stage}/" + K77_DIR,
            "--allow-content-drift",
        ),
        outputs=_files(
            K77_DIR,
            (
                "all_map_spawn_points_k77.csv", "map46_land_of_the_dead_k77.json",
                "map46_spawn_points_k77.csv", "map46_zone_overlay_k77.png",
                "monster_map_membership_k77.csv", "monster_map_roster_k77.json",
                "monster_maps_k77.csv", "validation_k77.json",
            ),
        ),
    ),
    Step(
        id="map_spawn_regions",
        domain="maps_spawns",
        script="tools/build_map_spawn_regions.py",
        args=(
            "--roster", f"{{stage}}/{K77_DIR}/monster_map_roster_k77.json",
            "--out-regions", "{stage}/data/map_spawn_regions.json",
            "--out-audit", "{stage}/data/map_monster_spawn_audit.json",
            "--skip-zone-writes",
        ),
        outputs=(
            "data/map_spawn_regions.json",
            "data/map_monster_spawn_audit.json",
        ),
    ),
    Step(
        id="map_locations",
        domain="maps_spawns",
        script="tools/build_map_locations.py",
        args=(
            "--input", "{stage}/PatchTable_latest.bin",
            "--out", "{stage}/data/map_locations.json",
        ),
        outputs=("data/map_locations.json",),
    ),
    Step(
        id="weekly_dungeons",
        domain="maps_spawns",
        script="tools/build_weekly_dungeons.py",
        args=(
            "--input", "{stage}/PatchTable_latest.bin",
            "--heroes", f"{{stage}}/{K78_HERO_OUT}/k78_heroes.json",
            "--out", "{stage}/data/weekly_dungeons.json",
        ),
        outputs=("data/weekly_dungeons.json",),
    ),
    Step(
        id="rion_dungeon_audit",
        domain="maps_spawns",
        script="tools/build_rion_dungeon_audit.py",
        args=(
            "--roster", f"{{stage}}/{K77_DIR}/monster_map_roster_k77.json",
            "--roster-label", f"{K77_DIR}/monster_map_roster_k77.json",
            "--native", "{root}/data/research/native_drop_pipeline/native_drop_records.json",
            "--strings", "{root}/data/probes/patchtable_full_keys.json",
            "--app-data", "{root}/data/gem_loot_finder.json",
            "--complete", "{root}/data/monster_map_complete.json",
            "--patchtable", "{stage}/PatchTable_latest.bin",
            "--out", "{stage}/data/rion_dungeon_audit.json",
            "--allow-content-drift",
        ),
        outputs=("data/rion_dungeon_audit.json",),
    ),
    Step(
        id="map_pvp_tags",
        domain="maps_spawns",
        script="tools/build_map_pvp_tags.py",
        args=(
            "--input", "{stage}/PatchTable_latest.bin",
            "--strings", "{root}/data/probes/patchtable_full_keys.json",
            "--gem", "{root}/data/gem_loot_finder.json",
            "--regions", "{stage}/data/map_spawn_regions.json",
            "--rion-audit", "{stage}/data/rion_dungeon_audit.json",
            "--out", "{stage}/data/map_pvp_tags.json",
        ),
        outputs=("data/map_pvp_tags.json",),
    ),
    Step(
        id="k87_farm_finder",
        domain="maps_spawns",
        script="data/research/k87_farm_finder_pipeline/build_k87_farm_finder.py",
        args=(
            "--out-dir", "{stage}/" + K87_OUT,
            "--inputs-json", "{run}/k87_inputs.json",
            "--allow-content-drift",
        ),
        input_maps={
            "k87_inputs.json": {
                "dataset": "{root}/data/gem_loot_finder.json",
                "k83_profiles_web": f"{{stage}}/{K83_WEB}",
                "map_spawn_regions": "{stage}/data/map_spawn_regions.json",
                "monster_map_complete": "{root}/data/monster_map_complete.json",
            },
        },
        outputs=_files(K87_OUT, ("k87_farm_finder.json", "k87_validation.json")),
    ),
    Step(
        id="k87_farm_finder_web",
        domain="maps_spawns",
        script="data/research/k87_farm_finder_pipeline/build_k87_web.py",
        args=(
            "--out-dir", "{stage}/" + K87_OUT,
            "--out", f"{{stage}}/{K87_WEB}",
        ),
        outputs=(K87_WEB,),
    ),
    Step(
        id="k88_field_bosses",
        domain="maps_spawns",
        script="data/research/k88_field_bosses_pipeline/build_k88_field_bosses.py",
        args=(
            "--out-dir", "{stage}/" + K88_OUT,
            "--inputs-json", "{run}/k88_inputs.json",
            "--allow-content-drift",
        ),
        input_maps={
            "k88_inputs.json": {
                "k83_profiles_web": f"{{stage}}/{K83_WEB}",
                "dataset": "{root}/data/gem_loot_finder.json",
                "map_spawn_regions": "{stage}/data/map_spawn_regions.json",
                "monster_map_complete": "{root}/data/monster_map_complete.json",
                "immunity_enum": (
                    "{root}/assetdump/ExportedProject/Assets/Scripts/"
                    "Assembly-CSharp/GEM/eNetMezImmunityType.cs"
                ),
            },
        },
        outputs=_files(K88_OUT, ("k88_field_bosses.json", "k88_validation.json")),
    ),
    Step(
        id="k88_field_bosses_web",
        domain="maps_spawns",
        script="data/research/k88_field_bosses_pipeline/build_k88_web.py",
        args=(
            "--out-dir", "{stage}/" + K88_OUT,
            "--out", f"{{stage}}/{K88_WEB}",
        ),
        outputs=(K88_WEB,),
    ),
    Step(
        id="k89_crafted_items",
        domain="items",
        script="data/research/k89_crafted_items_pipeline/build_k89_crafted_items.py",
        args=(
            "--out-dir", "{stage}/" + K89_OUT,
            "--inputs-json", "{run}/k89_inputs.json",
            "--allow-content-drift",
        ),
        input_maps={
            "k89_inputs.json": {
                "k78_crafting_web": f"{{stage}}/{K79_WEB}",
                "k82_web": f"{{stage}}/{K82_WEB}",
                "dataset": "{root}/data/gem_loot_finder.json",
                "k83_equipment_audit": f"{{stage}}/{K83_OUT}/k83_equipment_audit.json",
                "gem_loot_guide": "{root}/gem_loot_guide.json",
                "k81_sets_web": f"{{stage}}/{K81_WEB}",
            },
        },
        outputs=_files(
            K89_OUT,
            (
                "k89_crafted_items.json", "k89_equipment_gap_audit.json",
                "k89_validation.json",
            ),
        ),
    ),
    Step(
        id="k89_crafted_items_web",
        domain="items",
        script="data/research/k89_crafted_items_pipeline/build_k89_web.py",
        args=(
            "--out-dir", "{stage}/" + K89_OUT,
            "--out", f"{{stage}}/{K89_WEB}",
        ),
        outputs=(K89_WEB,),
    ),
    Step(
        id="collection_data",
        domain="items",
        script="tools/build_collection_data.py",
        args=(
            "--input", "{stage}/PatchTable_latest.bin",
            "--out", "{stage}/data/collection_data.json",
            "--icons", "{root}/static/images/pets",
            "--gem", "{root}/data/gem_loot_finder.json",
            "--k78-heroes-out", f"{{stage}}/{K78_HERO_OUT}/k78_heroes.json",
            "--k78-heroes-web", f"{{stage}}/{K78_HERO_WEB}",
            "--k78-crafting", f"{{stage}}/{K79_WEB}",
            "--k82", f"{{stage}}/{K82_WEB}",
            "--k89", f"{{stage}}/{K89_WEB}",
        ),
        outputs=("data/collection_data.json",),
    ),
)


def production_manifest() -> Manifest:
    return Manifest(
        version="1.1.1",
        patchtable_path="PatchTable_latest.bin",
        reference_sha256="d37ebf8a3c9af1bc25e901eea70602a86b3f521faea891382b236ebed37a3959",
        reference_bytes=53_619_518,
        expected_magic_hex=None,
        default_client=r"C:\Program Files (x86)\Hanbitsoft\Granado Espada M - Sword2\DownloadDatas",
        extract_script="extract_patch_table.py",
        rollback_dir="updater/rollbacks",
        domains=DOMAINS,
        steps=STEPS,
        tlv_first_key="PLAY_CHARACTER_SIGHT_RANGE",
    )
