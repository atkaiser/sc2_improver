from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect, render

from sc2_improver.analysis import coach_player_replay
from sc2_improver.library import ReplayLibrary
from sc2_improver.jobs import ImportJobRunner, JobAlreadyRunning
from sc2_improver.practice import PracticeAnalysisError, analyze_selected_replay
from sc2_improver.watch import (
    ReplayWatchAlreadyActive,
    replay_watch_registry,
    standard_replay_dirs,
)
from sc2_improver.workflow import rebuild_reference_analysis


def _library() -> ReplayLibrary:
    return ReplayLibrary(settings.SC2_IMPROVER_DATA_DIR)


def _rebuild(library: ReplayLibrary) -> None:
    rebuild_reference_analysis(library)


def _practice_context(store: ReplayLibrary) -> dict:
    watch = replay_watch_registry.get(store.root)
    watch_state = watch.snapshot() if watch else None
    if watch_state:
        family = store.get_family(watch_state["family_key"])
        watch_state["family_name"] = family["name"] if family else "Unavailable family"
    return {
        "families": store.list_families(),
        "players": store.list_replays(kind="player"),
        "watch": watch_state,
    }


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
    return render(request, "family_detail.html", {
        "family": family,
        "family_replays": store.list_family_replays(key),
        "alternatives": alternatives,
    })


def download_family_replay(
    request: HttpRequest, key: str, content_sha256: str
) -> HttpResponse:
    if request.method != "GET":
        raise Http404
    replay = next(
        (
            item for item in _library().list_family_replays(key)
            if item.content_sha256 == content_sha256
        ),
        None,
    )
    if not replay or not replay.available or replay.managed_path is None:
        raise Http404
    return FileResponse(
        replay.managed_path.open("rb"),
        as_attachment=True,
        filename=Path(replay.source_name).name,
        content_type="application/octet-stream",
    )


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
    context = _practice_context(store)
    watch = replay_watch_registry.get(store.root)
    watched_replay_sha = request.GET.get("watch_replay")
    if request.method == "GET" and watch and watched_replay_sha:
        state = watch.snapshot()
        queued = next(
            (
                item for item in state["queue"]
                if item.get("replay_sha256") == watched_replay_sha
                and item["status"] == "choose-participant"
            ),
            None,
        )
        replay = store.get_replay(watched_replay_sha) if queued else None
        family = store.get_family(state["family_key"])
        if replay and family:
            context.update({
                "selection_replay": replay,
                "selection_executions": [
                    item for item in store.list_executions(kind="player")
                    if item.replay_sha256 == replay.content_sha256
                ],
                "selected_family": family,
                "selected_difficulty": state["difficulty"],
            })
            return render(request, "practice.html", context)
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
            try:
                analysis = analyze_selected_replay(
                    store,
                    replay_sha256=replay.content_sha256,
                    family_key=family["key"],
                    difficulty=difficulty,
                )
            except PracticeAnalysisError as error:
                message = str(error)
                context["message"] = message
                if watch:
                    watch.fail_participant_selection(replay.content_sha256, message)
                return render(request, "practice.html", context, status=400)
            if watch:
                watch.complete_participant_selection(
                    replay.content_sha256, analysis.review_url
                )
            return redirect("review", analysis_id=analysis.analysis_id)
    return render(request, "practice.html", context)


def start_replay_watch(request: HttpRequest) -> HttpResponse:
    if request.method != "POST":
        raise Http404
    store = _library()
    context = _practice_context(store)
    family_key = request.POST.get("family_key", "")
    if not store.get_family(family_key):
        raise Http404
    replay_dirs = [
        Path(path) for path in getattr(settings, "SC2_IMPROVER_REPLAY_DIRS", [])
    ] or standard_replay_dirs()
    if not replay_dirs:
        context["message"] = "No standard StarCraft II replay folders were found."
        return render(request, "practice.html", context, status=400)
    try:
        replay_watch_registry.start(
            store,
            replay_dirs=replay_dirs,
            family_key=family_key,
            difficulty=request.POST.get("difficulty", "normal"),
            mode=request.POST.get("mode", "one-shot"),
            poll_interval=getattr(settings, "SC2_IMPROVER_WATCH_POLL_INTERVAL", 1.0),
        )
    except ReplayWatchAlreadyActive as error:
        context["message"] = str(error)
        return render(request, "practice.html", context, status=409)
    return redirect("practice")


def stop_replay_watch(request: HttpRequest) -> HttpResponse:
    if request.method != "POST":
        raise Http404
    replay_watch_registry.stop(settings.SC2_IMPROVER_DATA_DIR)
    return redirect("practice")


def replay_watch_status(request: HttpRequest) -> JsonResponse:
    watch = replay_watch_registry.get(settings.SC2_IMPROVER_DATA_DIR)
    if not watch:
        return JsonResponse({"active": False, "queue_size": 0, "next_url": None})
    state = watch.snapshot()
    next_url = None
    if state["mode"] == "one-shot" and not state["active"] and state["queue"]:
        latest = state["queue"][-1]
        next_url = latest.get("review_url") or latest.get("selection_url")
    return JsonResponse({
        "active": state["active"],
        "queue_size": len(state["queue"]),
        "next_url": next_url,
    })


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
