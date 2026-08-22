"""Application workflow for analyzing one selected Practice Replay execution."""

from __future__ import annotations

from dataclasses import dataclass

from .analysis import coach_player_replay
from .library import ReplayLibrary


class PracticeAnalysisError(RuntimeError):
    pass


@dataclass(frozen=True)
class PracticeAnalysis:
    analysis_id: int

    @property
    def review_url(self) -> str:
        return f"/review/{self.analysis_id}/"


def analyze_selected_replay(
    library: ReplayLibrary,
    *,
    replay_sha256: str,
    family_key: str,
    difficulty: str,
) -> PracticeAnalysis:
    """Analyze the selected Terran execution and persist its coaching result."""
    family = library.get_family(family_key)
    replay = library.get_replay(replay_sha256)
    selected = library.get_player_execution(replay_sha256)
    if family is None:
        raise PracticeAnalysisError("The selected Build Family no longer exists.")
    if replay is None or selected is None:
        raise PracticeAnalysisError("The selected Terran execution is unavailable.")
    if selected.patch != family["patch"]:
        raise PracticeAnalysisError(
            f"The replay patch ({selected.patch}) does not match "
            f"the selected Build Family patch ({family['patch']})."
        )
    try:
        coaching = coach_player_replay(family, selected.record, difficulty=difficulty)
        analysis_id = library.save_analysis(
            replay.content_sha256,
            selected.execution_id,
            family["key"],
            difficulty,
            coaching,
        )
    except Exception as error:
        raise PracticeAnalysisError(str(error) or type(error).__name__) from error
    return PracticeAnalysis(analysis_id)
