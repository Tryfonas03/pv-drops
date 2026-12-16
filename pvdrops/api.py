"""HTTP API (Starlette). Σερβίρει και το web UI από τον φάκελο web/.

Endpoints (όλα επιστρέφουν JSON, εκτός από την εικόνα):
    GET  /api/regions                     κατάλογος περιοχών και πηγών
    POST /api/csv/preview                 {content_b64} → στήλες του CSV
    POST /api/load                        {region, start, end, api_key?, csv?} → dataset_id, στήλες
    POST /api/drops                       {dataset_id, pv_cols, threshold, method, max_window,
                                           min_elev, top_n, weather} → πτώσεις, πίνακας, σύνοψη
    POST /api/day                         {dataset_id, index} → ανάλυση μίας πτώσης
    GET  /api/image?region=&layer=&t=     δορυφορική εικόνα (PNG) ή 404
    GET  /api/runs?limit=50               αποθηκευμένες εκτελέσεις (βάση SQLite)
"""
from __future__ import annotations

import logging

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from . import db, service
from .config import WEB_DIR

log = logging.getLogger("pvdrops")


def _ok(data) -> JSONResponse:
    return JSONResponse(service.to_json(data))


async def _call(fn, *args, **kwargs) -> Response:
    """Τρέχει τη (μπλοκάρουσα) δουλειά σε thread και μετατρέπει τα λάθη σε JSON."""
    try:
        return _ok(await run_in_threadpool(fn, *args, **kwargs))
    except service.NotFound as e:
        return JSONResponse({"error": str(e), "code": "dataset_missing"}, status_code=404)
    except service.UserError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    except RuntimeError as e:          # αποτυχία εξωτερικής πηγής
        return JSONResponse({"error": str(e)}, status_code=502)
    except Exception as e:             # pragma: no cover
        log.exception("Σφάλμα στο API")
        return JSONResponse({"error": f"{type(e).__name__}: {e}"}, status_code=500)


async def _body(request: Request) -> dict:
    try:
        data = await request.json()
    except Exception:
        data = None
    if not isinstance(data, dict):
        raise service.UserError("Αναμενόταν JSON αντικείμενο.")
    return data


async def regions(request: Request) -> Response:
    return await _call(service.catalog)


async def csv_preview(request: Request) -> Response:
    try:
        body = await _body(request)
    except service.UserError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return await _call(service.csv_preview, body.get("content_b64", ""))


async def load(request: Request) -> Response:
    try:
        b = await _body(request)
    except service.UserError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return await _call(service.load_dataset, b.get("region", ""), b.get("start", ""), b.get("end", ""),
                       api_key=b.get("api_key", "") or "", csv=b.get("csv"))


async def drops(request: Request) -> Response:
    try:
        b = await _body(request)
    except service.UserError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return await _call(service.run_detection, b.get("dataset_id", ""), b.get("pv_cols") or [],
                       threshold=b.get("threshold", 30), method=b.get("method", "normalized"),
                       max_window=b.get("max_window", 2.0), min_elev=b.get("min_elev", 15),
                       top_n=b.get("top_n", 10), weather=bool(b.get("weather", True)))


async def day(request: Request) -> Response:
    try:
        b = await _body(request)
        index = int(b.get("index", 0))
    except (service.UserError, TypeError, ValueError) as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    return await _call(service.day_detail, b.get("dataset_id", ""), index)


async def runs(request: Request) -> Response:
    try:
        limit = int(request.query_params.get("limit", 50))
    except ValueError:
        limit = 50
    return await _call(db.list_runs, max(1, min(limit, 500)))


async def image(request: Request) -> Response:
    q = request.query_params
    try:
        png = await run_in_threadpool(service.satellite_png, q.get("region", ""), q.get("layer", ""), q.get("t", ""))
    except service.UserError as e:
        return JSONResponse({"error": str(e)}, status_code=400)
    if png is None:
        return JSONResponse({"error": "Δεν υπάρχει εικόνα για αυτή τη στιγμή."}, status_code=404)
    return Response(png, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


app = Starlette(routes=[
    Route("/api/regions", regions),
    Route("/api/csv/preview", csv_preview, methods=["POST"]),
    Route("/api/load", load, methods=["POST"]),
    Route("/api/drops", drops, methods=["POST"]),
    Route("/api/day", day, methods=["POST"]),
    Route("/api/image", image),
    Route("/api/runs", runs),
    Mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web"),
])
