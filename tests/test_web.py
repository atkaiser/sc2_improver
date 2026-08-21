from __future__ import annotations

from pathlib import Path

from django.test import Client

from sc2_improver.web.bootstrap import configure_django


def test_four_stage_local_workflow_is_navigable(tmp_path: Path) -> None:
    configure_django(tmp_path / "data", migrate=True)
    client = Client()

    library = client.get("/")
    families = client.get("/families/")
    practice = client.get("/practice/")

    assert library.status_code == 200
    assert b"Replay Library" in library.content
    assert b"1" in library.content and b"Import" in library.content
    assert families.status_code == 200
    assert b"Choose a Build Family" in families.content
    assert practice.status_code == 200
    assert b"Prepare a Practice Replay" in practice.content
