from __future__ import annotations

from sc2_improver.analysis import coach_player_replay, derive_family, discover_build_families


def action(name: str, seconds: int, supply: int) -> dict:
    return {
        "name": name,
        "loop": round(seconds * 22.4),
        "display_time": f"{seconds // 60}:{seconds % 60:02d}",
        "supply": supply,
        "is_worker": name == "SCV",
    }


def record(source: str, actions: list[dict]) -> dict:
    return {
        "source_name": source,
        "content_sha256": source,
        "status": "success",
        "metadata": {"matchup": "TvZ", "release": "5.0.16.97563", "map": "Test LE"},
        "players": [
            {"id": 1, "name": source, "actual_race": "Terran"},
            {"id": 2, "name": "Zerg", "actual_race": "Zerg"},
        ],
        "terran_execution": {"player_id": 1, "actions": actions, "benchmarks": []},
    }


def test_discovers_explainable_matchup_and_patch_specific_families() -> None:
    common = [
        action("SupplyDepot", 28, 10),
        action("Barracks", 55, 13),
        action("Refinery", 61, 13),
        action("Reaper", 104, 16),
        action("CommandCenter", 123, 17),
        action("Factory", 160, 21),
        action("Starport", 213, 26),
        action("Medivac", 250, 37),
        action("CommandCenter", 273, 46),
        action("Barracks", 304, 54),
        action("SiegeTank", 390, 79),
    ]
    families = discover_build_families(
        [record("ByuN", common), record("Cure", [{**item, "loop": item["loop"] + 45} for item in common])]
    )

    assert len(families) == 1
    assert families[0]["member_count"] == 2
    assert families[0]["matchup"] == "TvZ"
    assert families[0]["patch"] == "5.0.16.97563"
    assert families[0]["name"] == "Reaper Expand · Bio Tank · Third CC by 5:00 · Medivac first"
    assert families[0]["confidence"] == "developing"


def test_derives_a_real_representative_spine_with_exact_supply_cues() -> None:
    common = [
        action("SupplyDepot", 28, 10), action("Barracks", 55, 13), action("Refinery", 61, 13),
        action("Reaper", 104, 16), action("CommandCenter", 123, 17), action("Factory", 160, 21),
        action("Starport", 213, 26), action("Medivac", 250, 37), action("CommandCenter", 273, 46),
        action("Barracks", 304, 54), action("Stimpack", 318, 58), action("SiegeTank", 390, 79),
    ]
    executions = [
        record("Fast", [{**item, "loop": item["loop"] - 112} for item in common]),
        record("Middle", common),
        record("Slow", [{**item, "loop": item["loop"] + 112} for item in common]),
    ]
    family = derive_family(discover_build_families(executions)[0])

    assert family["representative"]["source_name"] == "Middle"
    factory = next(step for step in family["plan"] if step["name"] == "Factory")
    assert factory["supply"] == 21
    assert factory["timing_support"] == 3
    assert factory["time_low_loop"] < factory["loop"] < factory["time_high_loop"]
    assert family["plain_text"].splitlines()[0].startswith("Reaper Expand")
    assert "21 supply — Factory" in family["plain_text"]


def test_normalizes_parser_action_names_without_losing_human_display_names() -> None:
    build = [
        action("SupplyDepot", 28, 10), action("Barracks", 55, 13), action("CommandCenter", 123, 17),
        action("Factory", 160, 21), action("Barracks", 190, 24), action("Siege Tank", 310, 56),
    ]

    family = derive_family(discover_build_families([record("Pro", build)])[0])

    assert family["signature"]["transition"] == "Bio Tank"
    tank = next(step for step in family["plan"] if step["name"] == "SiegeTank")
    assert tank["display_name"] == "Siege Tank"


def test_derives_clock_and_milestone_benchmarks() -> None:
    actions = [
        action("SupplyDepot", 28, 10), action("Barracks", 55, 13), action("Refinery", 61, 13),
        action("Reaper", 104, 16), action("CommandCenter", 123, 17), action("Factory", 160, 21),
        action("Starport", 213, 26), action("Medivac", 250, 37), action("CommandCenter", 273, 46),
    ]
    replay = record("Benchmark", actions)
    replay["terran_execution"].update(
        {
            "lifecycle": [
                {"loop": item["loop"], "kind": "UnitBornEvent", "unit_id": index, "unit_type": item["name"]}
                for index, item in enumerate(actions, 1)
            ],
            "stats": [
                {"loop": 6_720, "food_used": 54, "workers_active_count": 33},
                {"loop": 8_064, "food_used": 69, "workers_active_count": 42},
                {"loop": 9_408, "food_used": 87, "workers_active_count": 50},
            ],
            "upgrades": [],
            "benchmarks": [],
        }
    )
    family = derive_family(discover_build_families([replay])[0])

    assert family["clock_benchmarks"][0]["label"] == "5:00"
    assert family["clock_benchmarks"][0]["workers"] == [33, 33]
    factory = next(item for item in family["milestone_benchmarks"] if item["name"] == "Factory starts")
    assert factory["support"] == 1
    assert factory["supply"] == [21, 21]


def test_coaches_the_earliest_supported_cause_instead_of_its_symptoms() -> None:
    reference = [
        action("SupplyDepot", 28, 10), action("Barracks", 55, 13), action("Refinery", 61, 13),
        action("Reaper", 104, 16), action("CommandCenter", 123, 17), action("Factory", 160, 21),
        action("Starport", 213, 26), action("Medivac", 250, 37), action("CommandCenter", 273, 46),
    ]
    family = derive_family(
        discover_build_families(
            [record("A", reference), record("B", reference), record("C", reference)]
        )[0]
    )
    player = record(
        "Player",
        [
            *reference[:5], action("Factory", 190, 21), action("Starport", 243, 26),
            action("Medivac", 282, 37), action("CommandCenter", 290, 46),
        ],
    )
    player["terran_execution"].update({"lifecycle": [], "commands": [], "stats": [], "upgrades": []})

    coaching = coach_player_replay(family, player, difficulty="normal")

    assert coaching["adaptation_point"] is None
    assert coaching["diagnosis"]["action"] == "Factory"
    assert coaching["diagnosis"]["confidence"] == "high"
    assert [item["action"] for item in coaching["diagnosis"]["causal_chain"]][:2] == ["Factory", "Starport"]
    starport = next(item for item in coaching["action_results"] if item["action"] == "Starport")
    assert starport["role"] == "symptom"


def test_stops_comparison_at_an_automatic_adaptation_point() -> None:
    reference = [
        action("SupplyDepot", 28, 10), action("Barracks", 55, 13), action("Refinery", 61, 13),
        action("Reaper", 104, 16), action("CommandCenter", 123, 17), action("Factory", 160, 21),
        action("Starport", 213, 26), action("Medivac", 250, 37),
    ]
    family = derive_family(discover_build_families([record("Pro", reference)])[0])
    player = record("Player", [*reference[:5], action("Factory", 190, 21), action("Starport", 250, 26)])
    player["metadata"]["duration_seconds"] = 600
    player["terran_execution"].update(
        {
            "commands": [], "stats": [], "upgrades": [],
            "lifecycle": [
                {"loop": round(seconds * 22.4), "kind": "UnitDiedEvent", "unit_id": index, "unit_type": "SCV"}
                for index, seconds in enumerate((150, 156, 162), 1)
            ],
        }
    )

    coaching = coach_player_replay(family, player)

    assert coaching["adaptation_point"]["time"] == "2:30"
    factory = next(item for item in coaching["action_results"] if item["action"] == "Factory")
    assert factory["status"] == "not_reliable"
    assert coaching["diagnosis"] is None


def test_uses_a_later_worker_benchmark_as_soft_economy_evidence() -> None:
    build = [
        action("SupplyDepot", 28, 10), action("Barracks", 55, 13), action("Refinery", 61, 13),
        action("Reaper", 104, 16), action("CommandCenter", 123, 17), action("Factory", 160, 21),
        action("Starport", 213, 26), action("Medivac", 250, 37),
    ]
    references = []
    for name in ("A", "B", "C"):
        item = record(name, build)
        item["terran_execution"].update(
            {"lifecycle": [], "upgrades": [], "benchmarks": [], "stats": [
                {"loop": 6_720, "food_used": 58, "food_made": 70, "workers_active_count": 35}
            ]}
        )
        references.append(item)
    family = derive_family(discover_build_families(references)[0])
    player_actions = [*build[:4], action("CommandCenter", 150, 17), *build[5:]]
    player = record("Player", player_actions)
    player["terran_execution"].update(
        {"lifecycle": [], "commands": [], "upgrades": [], "stats": [
            {"loop": 6_720, "food_used": 51, "food_made": 62, "workers_active_count": 27}
        ]}
    )

    coaching = coach_player_replay(family, player)

    assert coaching["benchmark_results"][0]["status"] == "fail"
    assert coaching["diagnosis"]["action"] == "CommandCenter"
    assert coaching["diagnosis"]["confidence"] == "medium"
