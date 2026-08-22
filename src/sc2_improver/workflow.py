"""Application workflows that join replay storage and pure analysis."""

from __future__ import annotations

import hashlib
from copy import deepcopy

from .analysis import analyze_reference_collection, derive_family, discover_build_families
from .library import ReplayLibrary


ANALYSIS_VERSION = 2


def rebuild_reference_analysis(
    library: ReplayLibrary,
    *,
    discovered: list[dict] | None = None,
    partitions: set[tuple[str, str]] | None = None,
) -> list[dict]:
    """Build current results, then reapply compatible Player intent."""
    prederived = discovered is not None and all("plan" in family for family in discovered)
    if discovered is None:
        records = [execution.record for execution in library.list_executions(kind="reference")]
        if partitions is not None:
            records = [
                record for record in records
                if (
                    record.get("metadata", {}).get("matchup"),
                    record.get("metadata", {}).get("release"),
                ) in partitions
            ]
        families = discover_build_families(records)
    else:
        families = deepcopy(discovered)

    by_key = {family["key"]: family for family in families}
    prior_partition_keys = {
        family["key"] for family in library.list_families()
        if partitions is not None and (family["matchup"], family["patch"]) in partitions
    }
    pending_renames: list[tuple[dict, dict]] = []
    for correction in library.list_corrections():
        target = by_key.get(correction["target_key"])
        if (
            partitions is not None and target is None
            and correction["target_key"] not in prior_partition_keys
        ):
            continue
        payload = correction["payload"]
        if correction["kind"] == "rename" and target and payload.get("name", "").strip():
            pending_renames.append((correction, target))
            library.set_correction_status(correction["id"], "active")
        elif correction["kind"] == "merge" and target:
            other = by_key.get(payload.get("other_key"))
            if other and (target["matchup"], target["patch"]) == (other["matchup"], other["patch"]):
                target["members"] = target.get("members", []) + other.get("members", [])
                target["member_count"] = len(target["members"])
                target["confidence"] = _confidence(target["member_count"])
                families.remove(other)
                del by_key[other["key"]]
                library.set_correction_status(correction["id"], "active")
            else:
                library.set_correction_status(correction["id"], "review")
        elif correction["kind"] == "split" and target:
            selected_identities = set(
                payload.get("member_execution_id", payload.get("member_sha256", []))
            )
            selected = [
                member for member in target.get("members", [])
                if (member.get("execution_id") or member.get("content_sha256"))
                in selected_identities
            ]
            remaining = [member for member in target.get("members", []) if member not in selected]
            if selected and remaining:
                target["members"] = remaining
                target["member_count"] = len(remaining)
                target["confidence"] = _confidence(len(remaining))
                child = deepcopy(target)
                seed = target["key"] + "|" + "|".join(sorted(selected_identities))
                child["key"] = hashlib.sha256(seed.encode()).hexdigest()[:16]
                child["members"] = selected
                child["member_count"] = len(selected)
                child["confidence"] = _confidence(len(selected))
                child["name"] = payload.get("name") or f"{target['name']} · split"
                families.append(child)
                by_key[child["key"]] = child
                library.set_correction_status(correction["id"], "active")
            else:
                library.set_correction_status(correction["id"], "review")
        else:
            # A stale correction must be visible; it is never silently discarded.
            library.set_correction_status(correction["id"], "review")
    if not prederived:
        # If corrections did not change membership, the public collection entrypoint
        # supplies same-patch priors. Changed families are derived from their real
        # corrected members without inventing history.
        untouched = discovered is None and not any(
            item["kind"] in {"merge", "split"} and item["status"] == "active"
            for item in library.list_corrections()
        )
        if untouched:
            corrected_names = {family["key"]: family["name"] for family in families}
            families = analyze_reference_collection(records)
            for family in families:
                family["name"] = corrected_names.get(family["key"], family["name"])
        else:
            families = [derive_family(family) for family in families]
        by_key = {family["key"]: family for family in families}
    for correction, _old_target in pending_renames:
        if target := by_key.get(correction["target_key"]):
            target["name"] = correction["payload"]["name"].strip()
    if partitions is None:
        library.replace_families(families, analysis_version=ANALYSIS_VERSION)
    else:
        library.replace_family_partitions(
            families, partitions=partitions, analysis_version=ANALYSIS_VERSION
        )
    return families


def _confidence(member_count: int) -> str:
    return "provisional" if member_count == 1 else "developing" if member_count < 5 else "established"
