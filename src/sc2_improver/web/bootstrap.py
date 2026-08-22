from __future__ import annotations

import os
from pathlib import Path


def configure_django(data_root: str | Path, *, migrate: bool = False) -> None:
    """Configure Django for callers that do not use the management command."""
    root = Path(data_root).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    os.environ["SC2_IMPROVER_DATA_DIR"] = str(root)
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sc2_improver.web.settings")
    import django

    from django.conf import settings

    if settings.configured:
        settings.SC2_IMPROVER_DATA_DIR = root
    django.setup()
    if migrate:
        from sc2_improver.library import ReplayLibrary

        ReplayLibrary(root)
