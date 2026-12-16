import importlib.util
import os
import warnings
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI

MAIN_PATH = Path(__file__).resolve().parents[2] / "app" / "main.py"


def load_app(enabled: bool) -> FastAPI:
    """Executes a private copy of app/main.py with GANTT_ENABLED set."""
    module_name = f"_gantt_main_{'on' if enabled else 'off'}"
    spec = importlib.util.spec_from_file_location(module_name, MAIN_PATH)
    module = importlib.util.module_from_spec(spec)
    with (
        patch.dict(os.environ, {"GANTT_ENABLED": "true" if enabled else "false"}),
        warnings.catch_warnings(),
    ):
        warnings.filterwarnings("ignore", r"\s*on_event is deprecated", DeprecationWarning)
        spec.loader.exec_module(module)
    return module.app


def gantt_contexts(app: FastAPI) -> list:
    found = []
    for route in app.routes:
        contexts = (
            route.effective_route_contexts()
            if hasattr(route, "effective_route_contexts")
            else [route]
        )
        found.extend(c for c in contexts if (getattr(c, "path", None) or "").startswith("/gantt"))
    return found


def gantt_routes(app: FastAPI) -> list[tuple[str, str]]:
    return [
        (context.path, method)
        for context in gantt_contexts(app)
        for method in sorted(set(getattr(context, "methods", None) or ()) - {"HEAD", "OPTIONS"})
    ]


def _depends_on(dependant, target) -> bool:
    return any(d.call is target or _depends_on(d, target) for d in dependant.dependencies)


def unguarded_routes(app: FastAPI, guard) -> list[str]:
    return [
        c.path
        for c in gantt_contexts(app)
        if getattr(c, "dependant", None) is None or not _depends_on(c.dependant, guard)
    ]
