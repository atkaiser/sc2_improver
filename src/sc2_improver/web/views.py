from __future__ import annotations

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect, render

from sc2_improver.analysis import coach_player_replay
from sc2_improver.library import ReplayLibrary
from sc2_improver.jobs import ImportJobRunner, JobAlreadyRunning
from sc2_improver.workflow import rebuild_reference_analysis


def _library() -> ReplayLibrary:
    return ReplayLibrary(settings.SC2_IMPROVER_DATA_DIR)


def _rebuild(library: ReplayLibrary) -> None:
    rebuild_reference_analysis(library)


def library(request: HttpRequest) -> HttpResponse:
    store = _library()
    message = None
    if request.method == "POST":
        try:
            job_id = ImportJobRunner(store).start(
                request.POST.get("path", ""), kind=request.POST.get("kind", "reference")
            )
            return redirect(f"/?job={job_id}")
        except JobAlreadyRunning as error:
            message = str(error)
    job = store.get_job(int(request.GET["job"])) if request.GET.get("job", "").isdigit() else None
    return render(
        request, "library.html",
        {"replays": store.list_replays(), "message": message, "job": job},
    )


def job_status(request: HttpRequest, job_id: int) -> JsonResponse:
    job = _library().get_job(job_id)
    if not job:
        raise Http404
    return JsonResponse(job)


def families(request: HttpRequest) -> HttpResponse:
    return render(request, "families.html", {"families": _library().list_families()})


def family_detail(request: HttpRequest, key: str) -> HttpResponse:
    store = _library()
    family = store.get_family(key)
    if not family:
        raise Http404
    alternatives = [
        item for item in store.list_families()
        if item["key"] != key and (item["matchup"], item["patch"]) == (family["matchup"], family["patch"])
    ]
    return render(request, "family_detail.html", {"family": family, "alternatives": alternatives})


def correct_family(request: HttpRequest, key: str) -> HttpResponse:
    if request.method != "POST":
        raise Http404
    store = _library()
    family = store.get_family(key)
    if not family:
        raise Http404
    kind = request.POST.get("kind")
    if kind == "rename":
        payload = {"name": request.POST.get("name", "")}
    elif kind == "merge":
        payload = {"other_key": request.POST.get("other_key")}
    elif kind == "split":
        payload = {
            "member_execution_id": request.POST.getlist("member_execution_id"),
            "name": request.POST.get("name"),
        }
    else:
        raise Http404
    store.save_correction(kind, key, payload)
    rebuild_reference_analysis(
        store, partitions={(family["matchup"], family["patch"])}
    )
    return redirect("families")


def practice(request: HttpRequest) -> HttpResponse:
    store = _library()
    context = {
        "families": store.list_families(),
        "players": store.list_replays(kind="player"),
    }
    if request.method == "POST":
        family = store.get_family(request.POST["family_key"])
        if not family:
            raise Http404
        difficulty = request.POST.get("difficulty", "normal")
        replay_sha256 = request.POST.get("replay_sha256")
        execution_id = request.POST.get("execution_id")
        if replay_sha256 and execution_id:
            try:
                store.select_player_execution(replay_sha256, execution_id)
            except ValueError as error:
                raise Http404 from error
            replay = store.get_replay(replay_sha256)
        else:
            result = store.import_path(request.POST.get("path", ""), kind="player")
            replay = store.get_replay(result.content_sha256[0]) if result.content_sha256 else None
        if replay and replay.status == "success":
            selected = store.get_player_execution(replay.content_sha256)
            if selected is None:
                context.update(
                    {
                        "selection_replay": replay,
                        "selection_executions": [
                            item for item in store.list_executions(kind="player")
                            if item.replay_sha256 == replay.content_sha256
                        ],
                        "selected_family": family,
                        "selected_difficulty": difficulty,
                    }
                )
                return render(request, "practice.html", context)
            if (selected.matchup, selected.patch) != (family["matchup"], family["patch"]):
                context["message"] = (
                    f"The replay ({selected.matchup}, {selected.patch}) does not match "
                    f"the selected Build Family ({family['matchup']}, {family['patch']})."
                )
                return render(request, "practice.html", context, status=400)
            coaching = coach_player_replay(family, selected.record, difficulty=difficulty)
            analysis_id = store.save_analysis(
                replay.content_sha256, selected.execution_id,
                family["key"], difficulty, coaching,
            )
            return redirect("review", analysis_id=analysis_id)
    return render(request, "practice.html", context)


def review(request: HttpRequest, analysis_id: int) -> HttpResponse:
    store = _library()
    analysis = store.get_analysis(analysis_id)
    if not analysis:
        raise Http404
    family = store.get_family(analysis["family_key"])
    if request.method == "POST" and family:
        execution = (
            store.get_execution(analysis["execution_id"])
            if analysis.get("execution_id")
            else store.get_player_execution(analysis["replay_sha256"])
        )
        if not execution:
            raise Http404
        value = request.POST.get("adaptation", "automatic")
        override: int | str | None = None
        if value == "dismiss":
            override = "dismiss"
        elif value == "move":
            try:
                override = int(request.POST.get("event_loop", ""))
            except ValueError:
                return HttpResponse("Choose an observed event", status=400)
        try:
            result = coach_player_replay(
                family, execution.record, difficulty=analysis["difficulty"], adaptation_override=override
            )
        except ValueError as error:
            return HttpResponse(str(error), status=400)
        store.update_analysis(analysis_id, result)
        analysis = store.get_analysis(analysis_id)
    return render(request, "review.html", {"analysis": analysis, "result": analysis["result"], "family": family})
