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


def record(source: str, actions: list[dict], matchup: str = "TvZ") -> dict:
    return {
        "source_name": source,
        "content_sha256": source,
        "status": "success",
        "metadata": {"matchup": matchup, "release": "5.0.16.97563", "map": "Test LE"},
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


def test_compares_player_state_at_clock_and_milestone_benchmarks() -> None:
    build = [
        action("SupplyDepot", 28, 10), action("Barracks", 55, 13),
        action("CommandCenter", 123, 17), action("Factory", 160, 21),
    ]
    reference = record("Pro", build)
    reference["terran_execution"].update({
        "lifecycle": [
            {"loop": build[1]["loop"], "kind": "UnitBornEvent", "unit_id": 1, "unit_type": "Barracks"},
            {"loop": build[3]["loop"], "kind": "UnitInitEvent", "unit_id": 2, "unit_type": "Factory"},
        ],
        "stats": [{"loop": build[3]["loop"], "food_used": 21, "workers_active_count": 20}],
        "upgrades": [{"loop": build[3]["loop"], "name": "Stimpack"}],
        "benchmarks": [],
    })
    family = derive_family(discover_build_families([reference])[0])
    player = record("Player", build)
    player["terran_execution"].update({
        "lifecycle": [
            {"loop": build[1]["loop"], "kind": "UnitBornEvent", "unit_id": 1, "unit_type": "Barracks"},
            {"loop": build[3]["loop"], "kind": "UnitInitEvent", "unit_id": 2, "unit_type": "Factory"},
        ],
        "commands": [],
        "stats": [{"loop": build[3]["loop"], "food_used": 21, "workers_active_count": 20}],
        "upgrades": [{"loop": build[3]["loop"], "name": "Stimpack"}],
    })

    coaching = coach_player_replay(family, player)

    factory = next(item for item in coaching["milestone_benchmark_results"] if item["action_name"] == "Factory")
    assert factory["status"] == "pass"
    assert factory["observed"]["completed"] == {"Barracks": 1}
    assert factory["observed"]["in_progress"] == {"Factory": 1}
    assert factory["observed"]["upgrades"] == ["Stimpack"]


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
                {"loop": round(145 * 22.4), "kind": "UnitDiedEvent", "unit_id": 99, "unit_type": "Reaper"},
                *[
                {"loop": round(seconds * 22.4), "kind": "UnitDiedEvent", "unit_id": index, "unit_type": "SCV"}
                for index, seconds in enumerate((150, 156, 162), 1)
                ],
            ],
        }
    )

    coaching = coach_player_replay(family, player)

    assert coaching["adaptation_point"]["time"] == "2:30"
    factory = next(item for item in coaching["action_results"] if item["action"] == "Factory")
    assert factory["status"] == "not_reliable"
    factory_benchmark = next(
        item for item in coaching["milestone_benchmark_results"]
        if item["action_name"] == "Factory"
    )
    assert factory_benchmark["status"] == "not_reliable"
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
    assert coaching["benchmark_results"][0]["misses"][0] == (
        "27 workers, below the observed value of 35"
    )
    assert coaching["diagnosis"]["action"] == "CommandCenter"
    assert coaching["diagnosis"]["confidence"] == "medium"


def test_discovers_the_accepted_tvp_conditional_pressure_package() -> None:
    build = [
        action("SupplyDepot", 28, 10), action("Barracks", 55, 13),
        action("Refinery", 61, 13), action("Reaper", 104, 16),
        action("CommandCenter", 123, 17), action("Factory", 160, 21),
        action("Starport", 213, 26), action("Widow Mine", 220, 29),
        action("Medivac", 250, 37), action("CommandCenter", 300, 48),
    ]

    family = discover_build_families([record("TvP Pro", build, "TvP")])[0]

    assert family["name"] == "Reaper Expand · Widow Mine Drop into Bio · Fast 3CC"
    assert family["signature"]["factory_support"] == "WidowMine"
    assert family["signature"]["first_air"] == "Medivac first"


def test_discovers_the_accepted_tvt_factory_air_control_package() -> None:
    build = [
        action("Refinery", 45, 12), action("Barracks", 58, 13),
        action("Reaper", 105, 16), action("CommandCenter", 130, 18),
        action("Factory", 155, 20), action("Cyclone", 220, 30),
        action("Starport", 205, 26), action("Raven", 245, 36),
        action("CommandCenter", 235, 40),
    ]

    family = discover_build_families([record("TvT Pro", build, "TvT")])[0]

    assert family["name"] == "Gas First Expand · Raven Cyclone Pressure · Fast 3CC"
    assert family["signature"]["transition"] == "Follow-up unrevealed"
    assert family["signature"]["factory_support"] == "Cyclone"


def test_keeps_matchups_partitioned_when_the_action_sequence_is_identical() -> None:
    build = [
        action("Barracks", 55, 13), action("Reaper", 104, 16),
        action("CommandCenter", 123, 17), action("Factory", 160, 21),
        action("Starport", 213, 26), action("Cyclone", 225, 30), action("Raven", 250, 38),
    ]

    families = discover_build_families([
        record("Protoss opponent", build, "TvP"),
        record("Terran opponent", build, "TvT"),
    ])

    assert {family["matchup"] for family in families} == {"TvP", "TvT"}
    assert len({family["key"] for family in families}) == 2


def test_derives_matchup_milestones_horizons_and_learned_response_rarity() -> None:
    build = [
        action("Barracks", 55, 13), action("Refinery", 61, 13),
        action("Reaper", 104, 16), action("CommandCenter", 123, 17),
        action("Factory", 160, 21), action("Starport", 205, 26),
        action("Cyclone", 220, 30), action("Raven", 245, 36),
    ]
    references = [record(name, build, "TvT") for name in ("A", "B", "C")]

    family = derive_family(discover_build_families(references)[0])

    milestone_names = {item["name"] for item in family["milestone_benchmarks"]}
    assert {"First Cyclone starts", "First Raven starts"} <= milestone_names
    assert family["horizon_time"] == "7:30"
    assert family["response_rarity"]["Bunker"] == 0.0

    player = record("Player", [*build, action("Bunker", 260, 40), action("Bunker", 270, 42)], "TvT")
    player["terran_execution"].update(
        {"lifecycle": [], "commands": [], "stats": [], "upgrades": []}
    )
    coaching = coach_player_replay(family, player)

    assert coaching["adaptation_point"] is None


def test_uncommon_response_requires_a_downstream_plan_or_economy_effect() -> None:
    build = [
        action("Barracks", 55, 13), action("Refinery", 61, 13),
        action("Reaper", 104, 16), action("CommandCenter", 123, 17),
        action("Factory", 160, 21), action("Starport", 205, 26),
        action("Cyclone", 220, 30), action("Raven", 245, 36),
    ]
    family = derive_family(discover_build_families([
        record(name, build, "TvT") for name in ("A", "B", "C")
    ])[0])
    player = record(
        "Player",
        [*build[:6], action("Bunker", 210, 28), action("Bunker", 220, 30)],
        "TvT",
    )
    player["terran_execution"].update(
        {"lifecycle": [], "commands": [], "stats": [], "upgrades": []}
    )

    coaching = coach_player_replay(family, player)

    assert coaching["adaptation_point"]["time"] == "3:30"
    assert "Cyclone" in coaching["adaptation_point"]["reasons"][0]


def test_player_can_move_adaptation_only_to_an_observed_event() -> None:
    build = [
        action("Barracks", 55, 13), action("CommandCenter", 123, 17),
        action("Factory", 160, 21), action("Starport", 205, 26),
        action("Raven", 245, 36),
    ]
    family = derive_family(discover_build_families([record("Pro", build, "TvT")])[0])
    player = record(
        "Player", [*build[:-1], action("Bunker", 210, 28), action("Bunker", 220, 30)], "TvT"
    )
    player["terran_execution"].update(
        {"lifecycle": [], "commands": [], "stats": [], "upgrades": []}
    )
    event_loop = action("Bunker", 210, 28)["loop"]

    coaching = coach_player_replay(family, player, adaptation_override=event_loop)

    assert coaching["adaptation_point"]["reasons"] == ["Bunker started"]
    assert coaching["adaptation_candidates"][0]["loop"] == event_loop

    try:
        coach_player_replay(family, player, adaptation_override=12345)
    except ValueError as error:
        assert "observed event" in str(error)
    else:
        raise AssertionError("arbitrary timestamps must be rejected")


def test_routine_single_unit_loss_is_not_an_adaptation_candidate() -> None:
    build = [action("Barracks", 55, 13), action("CommandCenter", 123, 17)]
    family = derive_family(discover_build_families([record("Pro", build)])[0])
    player = record("Player", build)
    player["terran_execution"].update({
        "commands": [], "stats": [], "upgrades": [],
        "lifecycle": [{
            "loop": action("Reaper", 150, 20)["loop"], "kind": "UnitDiedEvent",
            "unit_id": 1, "unit_type": "Reaper",
        }],
    })

    coaching = coach_player_replay(family, player)

    assert coaching["adaptation_candidates"] == []


def test_technology_addon_loss_is_a_direct_forcing_event() -> None:
    build = [action("Barracks", 55, 13), action("CommandCenter", 123, 17)]
    family = derive_family(discover_build_families([record("Pro", build)])[0])
    player = record("Player", build)
    loss_loop = action("StarportTechLab", 180, 25)["loop"]
    player["terran_execution"].update({
        "commands": [], "stats": [], "upgrades": [],
        "lifecycle": [{
            "loop": loss_loop, "kind": "UnitDiedEvent", "unit_id": 1,
            "unit_type": "StarportTechLab",
        }],
    })

    coaching = coach_player_replay(family, player)

    assert coaching["adaptation_point"]["loop"] == loss_loop
    assert coaching["adaptation_candidates"][0]["loop"] == loss_loop


def test_missing_package_evidence_lowers_family_confidence() -> None:
    build = [
        action("Barracks", 55, 13), action("CommandCenter", 123, 17),
        action("Factory", 160, 21), action("Cyclone", 220, 30),
    ]

    family = discover_build_families([
        record("A", build, "TvT"), record("B", build, "TvT")
    ])[0]

    assert "air unrevealed" in family["name"]
    assert family["confidence"] == "low"


def test_shared_meaningful_divergence_diagnosis_runs_for_tvp_and_tvt() -> None:
    reference = [
        action("SupplyDepot", 28, 10), action("Barracks", 55, 13),
        action("Refinery", 61, 13), action("Reaper", 104, 16),
        action("CommandCenter", 123, 17), action("Factory", 160, 21),
        action("Starport", 205, 26), action("Cyclone", 220, 30),
        action("Raven", 245, 36),
    ]
    for matchup in ("TvP", "TvT"):
        family = derive_family(discover_build_families([
            record("A", reference, matchup), record("B", reference, matchup),
            record("C", reference, matchup),
        ])[0])
        delayed = [
            *reference[:5], action("Factory", 190, 21),
            action("Starport", 235, 26), action("Cyclone", 250, 30),
            action("Raven", 275, 36),
        ]
        player = record("Player", delayed, matchup)
        player["terran_execution"].update(
            {"lifecycle": [], "commands": [], "stats": [], "upgrades": []}
        )

        coaching = coach_player_replay(family, player)

        assert coaching["diagnosis"]["action"] == "Factory"
        assert coaching["diagnosis"]["causal_chain"][1]["action"] == "Starport"


def test_supply_cap_evidence_links_a_depot_miss_to_later_actions() -> None:
    build = [
        action("SupplyDepot", 28, 10), action("Barracks", 55, 13),
        action("Refinery", 61, 13), action("CommandCenter", 123, 17),
    ]
    family = derive_family(discover_build_families([
        record(name, build) for name in ("A", "B", "C")
    ])[0])
    player = record("Player", [
        action("SupplyDepot", 55, 10), action("Barracks", 82, 13),
        action("Refinery", 88, 13), action("CommandCenter", 150, 17),
    ])
    player["terran_execution"].update({
        "lifecycle": [], "commands": [], "upgrades": [],
        "stats": [{"loop": action("SupplyDepot", 45, 10)["loop"], "food_used": 15, "food_made": 15}],
    })

    coaching = coach_player_replay(family, player)

    assert coaching["diagnosis"]["action"] == "SupplyDepot"
    assert "supply cap" in coaching["diagnosis"]["causal_chain"][1]["reason"]


def test_production_capability_links_a_structure_miss_to_unit_output() -> None:
    build = [
        action("Barracks", 55, 13), action("CommandCenter", 123, 17),
        action("Factory", 160, 21), action("Hellion", 190, 25),
    ]
    family = derive_family(discover_build_families([
        record(name, build) for name in ("A", "B", "C")
    ])[0])
    player = record("Player", [
        action("Barracks", 55, 13), action("CommandCenter", 123, 17),
        action("Factory", 190, 21), action("Hellion", 220, 25),
    ])
    player["terran_execution"].update(
        {"lifecycle": [], "commands": [], "stats": [], "upgrades": []}
    )

    coaching = coach_player_replay(family, player)

    assert coaching["diagnosis"]["action"] == "Factory"
    assert "production capability" in coaching["diagnosis"]["causal_chain"][1]["reason"]


def test_gas_economy_links_a_refinery_miss_to_later_technology() -> None:
    build = [
        action("Barracks", 55, 13), action("Refinery", 61, 13),
        action("CommandCenter", 123, 17), action("Factory", 160, 21),
    ]
    family = derive_family(discover_build_families([
        record(name, build) for name in ("A", "B", "C")
    ])[0])
    player = record("Player", [
        action("Barracks", 55, 13), action("Refinery", 91, 13),
        action("CommandCenter", 123, 17), action("Factory", 190, 21),
    ])
    player["terran_execution"].update(
        {"lifecycle": [], "commands": [], "stats": [], "upgrades": []}
    )

    coaching = coach_player_replay(family, player)

    assert coaching["diagnosis"]["action"] == "Refinery"
    assert coaching["diagnosis"]["confidence"] == "medium"
    assert "gas economy" in coaching["diagnosis"]["causal_chain"][1]["reason"]
