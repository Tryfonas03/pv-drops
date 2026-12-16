"""HTTP API (Starlette). Σερβίρει και το web UI από τον φάκελο web/.

Endpoints (όλα επιστρέφουν JSON). Οι δορυφορικές εικόνες δεν περνούν από εδώ: ο browser
τις φέρνει απευθείας από EUMETSAT / NASA GIBS και τις κρατά στη δική του cache.
    GET  /api/regions                     κατάλογος περιοχών και πηγών
    POST /api/csv/preview                 {content_b64} → στήλες του CSV
    POST /api/load                        {region, start, end, api_key?, csv?} → dataset_id, στήλες
    POST /api/drops                       {dataset_id, pv_cols, threshold, method, max_window,
                                           min_elev, top_n, weather} → πτώσεις, πίνακας, σύνοψη
    POST /api/day                         {dataset_id, index} → ανάλυση μίας πτώσης
    GET  /api/runs?limit=50               αποθηκευμένες εκτελέσεις (βάση SQLite)

Γλώσσα μηνυμάτων: κεφαλίδα X-Lang: el | en (ή ?lang=). Προεπιλογή ελληνικά.
"""
from __future__ import annotations

import logging

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import db, i18n, service
from .config import WEB_DIR

log = logging.getLogger("pvdrops")


def _lang(request: Request) -> str:
    return i18n.norm_lang(request.headers.get("x-lang") or request.query_params.get("lang"))


def _error(msg: str, status: int, **extra) -> JSONResponse:
    return JSONResponse({"error": msg, **extra}, status_code=status)


def _in_lang(lang: str, fn, *args, **kwargs):
    """Τρέχει τη fn με ορισμένη τη γλώσσα του αιτήματος (για τα μηνύματα του tr())."""
    token = i18n.LANG.set(lang)
    try:
        return fn(*args, **kwargs)
    finally:
        i18n.LANG.reset(token)


async def _call(request: Request, fn, *args, **kwargs) -> Response:
    """Τρέχει τη (μπλοκάρουσα) δουλειά σε thread και μετατρέπει τα λάθη σε JSON."""
    lang = _lang(request)
    try:
        return JSONResponse(service.to_json(await run_in_threadpool(_in_lang, lang, fn, *args, **kwargs)))
    except service.NotFound as e:
        return _error(str(e), 404, code="dataset_missing")
    except service.UserError as e:
        return _error(str(e), 400)
    except RuntimeError as e:          # αποτυχία εξωτερικής πηγής
        return _error(str(e), 502)
    except Exception as e:             # pragma: no cover
        log.exception("Σφάλμα στο API")
        return _error(i18n.tr("server_error", lang, err=f"{type(e).__name__}: {e}"), 500)


async def _body(request: Request) -> dict | None:
    try:
        data = await request.json()
    except Exception:
        data = None
    return data if isinstance(data, dict) else None


def _bad_json(request: Request) -> JSONResponse:
    return _error(i18n.tr("expected_json", _lang(request)), 400)


async def regions(request: Request) -> Response:
    return await _call(request, service.catalog)


async def csv_preview(request: Request) -> Response:
    b = await _body(request)
    if b is None:
        return _bad_json(request)
    return await _call(request, service.csv_preview, b.get("content_b64", ""))


async def load(request: Request) -> Response:
    b = await _body(request)
    if b is None:
        return _bad_json(request)
    return await _call(request, service.load_dataset, b.get("region", ""), b.get("start", ""), b.get("end", ""),
                       api_key=b.get("api_key", "") or "", csv=b.get("csv"))


async def drops(request: Request) -> Response:
    b = await _body(request)
    if b is None:
        return _bad_json(request)
    return await _call(request, service.run_detection, b.get("dataset_id", ""), b.get("pv_cols") or [],
                       threshold=b.get("threshold", 30), method=b.get("method", "normalized"),
                       max_window=b.get("max_window", 2.0), min_elev=b.get("min_elev", 15),
                       top_n=b.get("top_n", 10), weather=bool(b.get("weather", True)))


async def day(request: Request) -> Response:
    b = await _body(request)
    if b is None:
        return _bad_json(request)
    try:
        index = int(b.get("index", 0))
    except (TypeError, ValueError):
        return _error(i18n.tr("bad_drop", _lang(request)), 400)
    return await _call(request, service.day_detail, b.get("dataset_id", ""), index)


async def runs(request: Request) -> Response:
    try:
        limit = int(request.query_params.get("limit", 50))
    except ValueError:
        limit = 50
    return await _call(request, db.list_runs, max(1, min(limit, 500)))


app = Starlette(routes=[
    Route("/api/regions", regions),
    Route("/api/csv/preview", csv_preview, methods=["POST"]),
    Route("/api/load", load, methods=["POST"]),
    Route("/api/drops", drops, methods=["POST"]),
    Route("/api/day", day, methods=["POST"]),
    Route("/api/runs", runs),
    Mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web"),
])
