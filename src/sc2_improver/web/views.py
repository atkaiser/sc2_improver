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
    if not store.get_family(key):
        raise Http404
    kind = request.POST.get("kind")
    if kind == "rename":
        payload = {"name": request.POST.get("name", "")}
    elif kind == "merge":
        payload = {"other_key": request.POST.get("other_key")}
    elif kind == "split":
        payload = {"member_sha256": request.POST.getlist("member_sha256"), "name": request.POST.get("name")}
    else:
        raise Http404
    store.save_correction(kind, key, payload)
    rebuild_reference_analysis(store)
    return redirect("families")


def practice(request: HttpRequest) -> HttpResponse:
    store = _library()
    if request.method == "POST":
        family = store.get_family(request.POST["family_key"])
        if not family:
            raise Http404
        result = store.import_path(request.POST["path"], kind="player")
        replay = store.get_replay(result.content_sha256[0]) if result.content_sha256 else None
        if replay and replay.status == "success":
            difficulty = request.POST.get("difficulty", "normal")
            coaching = coach_player_replay(family, replay.record, difficulty=difficulty)
            analysis_id = store.save_analysis(replay.content_sha256, family["key"], difficulty, coaching)
            return redirect("review", analysis_id=analysis_id)
    return render(
        request,
        "practice.html",
        {"families": store.list_families(), "players": store.list_replays(kind="player")},
    )


def review(request: HttpRequest, analysis_id: int) -> HttpResponse:
    store = _library()
    analysis = store.get_analysis(analysis_id)
    if not analysis:
        raise Http404
    family = store.get_family(analysis["family_key"])
    if request.method == "POST" and family:
        replay = store.get_replay(analysis["replay_sha256"])
        if not replay:
            raise Http404
        value = request.POST.get("adaptation", "automatic")
        override: int | str | None = None
        if value == "dismiss":
            override = "dismiss"
        elif value == "move":
            minutes, seconds = request.POST.get("time", "0:00").split(":", 1)
            override = round((int(minutes) * 60 + int(seconds)) * 22.4)
        result = coach_player_replay(
            family, replay.record, difficulty=analysis["difficulty"], adaptation_override=override
        )
        store.update_analysis(analysis_id, result)
        analysis = store.get_analysis(analysis_id)
    return render(request, "review.html", {"analysis": analysis, "result": analysis["result"], "family": family})
