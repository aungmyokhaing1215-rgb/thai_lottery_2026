"""
FastAPI backend — Thai Lottery Intelligence Dashboard
Run: uvicorn main:app --port 8509 --reload
"""
from __future__ import annotations
from fastapi import FastAPI, Query, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from pathlib import Path
from contextlib import asynccontextmanager
import asyncio
import csv
import json
import logging
import threading
import re
import ipaddress
import pandas as pd
import numpy as np
from datetime import datetime
from urllib.parse import urlsplit
from data_status import read_cache_health, prediction_provenance
from thai_time import thailand_now_naive
from draw_cache_worker import DrawCacheWorker

from scraper import load_data, get_cache_info, incremental_update
from analyzer import (
    predict_numbers, hot_cold_numbers,
    PREDICT_NUMBERS_DEFAULT_WEIGHTS,
    prize1_backtest, prize1_digit_analysis,
    predict_prize1_ultimate,
    freq_table, heatmap_data, trend_data, never_appeared,
    digit_frequency, overdue_with_prob, next_thai_draw,
    predict_with_reasons, prediction_confidence, ensemble_predict,
    pair_analysis, consecutive_pattern, decade_comparison,
    number_network_data, ticket_analysis,
)
from watchlist import (
    WatchlistPersistenceError, load_watchlist, add_to_watchlist,
    remove_from_watchlist, watchlist_status,
)

@asynccontextmanager
async def _lifespan(application):
    worker = _create_draw_cache_worker()
    application.state.draw_cache_worker = worker
    worker.start()
    try:
        yield
    finally:
        if not await asyncio.to_thread(worker.stop):
            logging.getLogger(__name__).warning('draw cache worker did not finish within shutdown timeout')


app = FastAPI(title="Lottery Stats API", version="2.0", lifespan=_lifespan)

class FirstPrizeSubmission(BaseModel):
    target_date: str
    method: str
    numbers: list[str]
    settings: dict = {}
    provenance: dict = {}


@app.get('/api/llm-god/v8')
def api_llm_god_v8(date: str = Query(...)):
    import llm_god_v8
    try:
        return llm_god_v8.forecast(date)
    except ValueError as exc:
        raise HTTPException(422, detail='วันที่ไม่ถูกต้องหรือปิดรับคำทำนาย V8 แล้ว') from exc

@app.get('/api/llm-god/v10')
def api_llm_god_v10(date: str = Query(...)):
    import llm_god_v10
    try:
        return llm_god_v10.forecast(date)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

@app.get('/api/llm-god/v9')
def api_llm_god_v9(date: str = Query(...)):
    import llm_god_v9
    try:
        return llm_god_v9.forecast(date)
    except ValueError as exc:
        raise HTTPException(422, detail='วันที่ไม่ถูกต้องหรือปิดรับคำทำนาย V9 แล้ว') from exc

@app.get('/api/llm-god/v7')
def api_llm_god_v7(date: str = Query(...)):
    import llm_god_v7
    try:
        return llm_god_v7.forecast(date)
    except ValueError as exc:
        raise HTTPException(422, detail='วันที่ไม่ถูกต้องหรือปิดรับคำทำนาย V7 แล้ว') from exc


@app.get('/api/llm-god/v6')
def api_llm_god_v6(date: str = Query(...)):
    import llm_god_v6
    try:
        return llm_god_v6.forecast(date)
    except ValueError as exc:
        raise HTTPException(422, detail='วันที่ไม่ถูกต้องหรือปิดรับคำทำนาย V6 แล้ว') from exc

@app.get('/api/llm-god/v5')
def api_llm_god_v5(date: str = Query(...)):
    import llm_god_v5
    try:
        return llm_god_v5.forecast(date)
    except ValueError as exc:
        raise HTTPException(422, detail='วันที่ไม่ถูกต้องหรือปิดรับคำทำนาย V5 แล้ว') from exc


@app.get('/api/llm-god/v4')
def api_llm_god_v4(date: str = Query(...)):
    import llm_god_v4
    try:
        return llm_god_v4.forecast(date)
    except ValueError as exc:
        raise HTTPException(422, detail='วันที่ไม่ถูกต้องหรือปิดรับคำทำนาย V4 แล้ว') from exc


@app.post('/api/llm-god/retry')
def api_retry(request: Request, date: str = Query(...)):
    import llm_god
    if request.headers.get('X-LLM-Retry') != '1':
        raise HTTPException(status_code=403, detail='X-LLM-Retry: 1 header required')
    try:
        return llm_god.retry_failed(date)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get('/api/llm-god/formula')
def api_llm_god_formula(date: str = Query(...)):
    """Serve the stored five tickets, or start the four-stage pipeline and return `pending`.

    Deliberately never blocks: four model calls take 36-104 seconds, which is longer than a page will wait.
    The pipeline writes its record in the background and the next read serves it.
    """
    import llm_god
    from draw_history import DrawInputError, DrawCacheError
    try:
        return llm_god.ensure_precomputed(date)
    except llm_god.ClosedTarget:
        # Three failure causes, three messages. Bundling them made a date bug read as missing history for
        # weeks in RLL, so a closed draw never borrows the "not enough data" sentence.
        raise HTTPException(422, detail='งวดนี้ผ่านเวลาออกผลแล้ว — สูตร LLM GOD บันทึกคำทำนายได้ถึง 16:00 '
                                        'ของวันออกผล และจะไม่คำนวณย้อนหลังให้งวดที่ออกผลแล้ว')
    except DrawInputError as exc:
        raise HTTPException(422, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc))
    except DrawCacheError:
        raise HTTPException(503, detail='อ่านประวัติรางวัลจากแคชเดิมไม่ได้')


@app.get('/api/llm-god/state')
def api_llm_god_state():
    import llm_god
    return llm_god.state()


@app.get('/api/llm-god/live')
def llm_god_live(date: str = Query(None)):
    import llm_god, god_live
    try:
        if date is not None:
            date = llm_god._canonical_target(date).isoformat()
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return god_live.snapshot(date)

@app.get('/api/llm-god/stages')
def api_llm_god_stages(date: str = Query(...)):
    """The stage log for one draw — what ran, and where a failed run stopped."""
    import llm_god
    return {'ok': True, 'protocol': llm_god.PROTOCOL, 'target_date': date,
            'stages': llm_god.stages_for(date)}


@app.post('/api/llm-god/resolve')
def api_llm_god_resolve(date: str = Query(...), prize1: str = Query(...)):
    import llm_god
    try:
        return llm_god.resolve(date, prize1)
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc))


@app.get('/api/first-prize')
def api_first_prize_board():
    import first_prize
    from draw_history import DrawCacheError
    try:
        return first_prize.board()
    except (ValueError, OSError, first_prize.sqlite3.Error, DrawCacheError):
        raise HTTPException(503, detail='ไม่สามารถอ่านทะเบียนหรือผลรางวัลจากแคชเดิมได้')


@app.post('/api/first-prize/register')
def api_first_prize_register(body: FirstPrizeSubmission):
    import first_prize
    from draw_history import DrawInputError
    if body.method.startswith(('astra-', 'sigma-', 'fano-', 'rll-')):
        raise HTTPException(422, detail='วิธีทดลอง Astra, Sigma และระนาบฟาโน ต้องลงทะเบียนผ่านการคำนวณบนเซิร์ฟเวอร์')
    try:
        return first_prize.register(body.target_date, body.method, body.numbers, body.settings, body.provenance)
    except (ValueError, DrawInputError):
        raise HTTPException(422, detail='ต้องเป็นงวดอนาคตและมีเลข 6 หลักไม่ซ้ำอย่างน้อย 5 ชุด')


PREDICT_ALL_SHARED_WEIGHTS = dict(PREDICT_NUMBERS_DEFAULT_WEIGHTS)


def _same_local_origin(request: Request, origin: str) -> bool:
    try:
        parsed = urlsplit(origin)
        origin_port = parsed.port
        request_port = request.url.port
    except ValueError:
        return False
    scheme = parsed.scheme.lower()
    if (
        not parsed.netloc
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in ("", "/")
        or parsed.query
        or parsed.fragment
        or scheme not in {"http", "https"}
        or scheme != request.url.scheme.lower()
    ):
        return False

    origin_host = (parsed.hostname or "").lower()
    request_host = (request.url.hostname or "").lower()
    if not origin_host or origin_host != request_host:
        return False

    default_port = 443 if scheme == "https" else 80
    origin_effective_port = origin_port if origin_port is not None else default_port
    request_effective_port = request_port if request_port is not None else default_port
    if origin_effective_port != request_effective_port:
        return False
    if origin_host == "localhost":
        return True
    try:
        return ipaddress.ip_address(origin_host).is_loopback
    except ValueError:
        return False


# CORS controls response sharing, not form submission; keep unsafe browser requests same-origin.
@app.middleware("http")
async def reject_cross_origin_mutations(request: Request, call_next):
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        fetch_site = request.headers.get("sec-fetch-site", "").lower()
        has_origin = "origin" in request.headers
        origin = request.headers.get("origin")
        if fetch_site and fetch_site not in {"same-origin", "none"}:
            return JSONResponse({"detail": "cross-origin mutation blocked"}, status_code=403)
        if has_origin and (not origin or not _same_local_origin(request, origin)):
            return JSONResponse({"detail": "cross-origin mutation blocked"}, status_code=403)
    return await call_next(request)


BASE_DIR = Path(__file__).parent
STATIC_DIR = BASE_DIR / "static"
STATIC_DIR.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

_df_cache: pd.DataFrame | None = None
_df_signature = None
_df_mutex = threading.RLock()

LOTTERY_WIDTHS = {
    "prize1": 6,
    "top3": 3,
    "top2": 2,
    "front3_1": 3,
    "front3_2": 3,
    "back3_1": 3,
    "back3_2": 3,
    "bottom2": 2,
}

P1_PRESETS: dict[str, dict] = {
    "optimized": {
        "label": "Prize1 optimized",
        "params": {
            "_selection_mode": "diverse_pair",
            "_back_pool_factor": 4,
            "_front_w": 0.48,
            "_back3_pos_w": 0.28,
            "_back3_hot_w": 0.06,
            "_back3_direct_w": 0.35,
            "_junc_w": 0.06,
            "_lag_pen": 0.50,
        },
    },
    "balanced": {
        "label": "Balanced coverage",
        "params": {
            "_selection_mode": "diverse_front",
            "_back_pool_factor": 4,
            "_back3_direct_w": 0.25,
        },
    },
    "coverage": {
        "label": "Front/back coverage",
        "params": {
            "_selection_mode": "diverse_front",
            "_back_pool_factor": 5,
            "_front_w": 0.44,
            "_back3_pos_w": 0.24,
            "_back3_hot_w": 0.10,
            "_back3_direct_w": 0.40,
        },
    },
}


def _p1_preset_kwargs(preset: str | None) -> tuple[str, dict]:
    key = (preset or "optimized").strip().lower()
    if key not in P1_PRESETS:
        key = "optimized"
    return key, P1_PRESETS[key]["params"].copy()
LOTTERY_COLS = set(LOTTERY_WIDTHS)
ML_COLS = LOTTERY_COLS - {"prize1"}


def _cache_signature():
    try:
        stat = (BASE_DIR / 'lottery_cache.csv').stat()
        return stat.st_mtime_ns, stat.st_size
    except FileNotFoundError:
        return None
    except OSError:
        raise ResultCacheInvalid() from None


class ResultCacheMissing(Exception):
    """Raised when a read-only analysis request has no local history cache."""


class ResultCacheInvalid(Exception):
    """Raised when the local history cache exists but cannot be read safely."""


def get_df() -> pd.DataFrame:
    global _df_cache, _df_signature
    with _df_mutex:
        signature = _cache_signature()
        if signature is None:
            _df_cache = None
            _df_signature = None
            raise ResultCacheMissing()
        if _df_cache is None or signature != _df_signature:
            try:
                _df_cache = load_data(allow_scrape=False)
            except FileNotFoundError:
                _df_cache = None
                _df_signature = None
                raise ResultCacheMissing() from None
            except (OSError, ValueError, UnicodeError, csv.Error, pd.errors.ParserError):
                _df_cache = None
                _df_signature = None
                raise ResultCacheInvalid() from None
            _df_signature = signature
        return _df_cache


def _safe_records(df: pd.DataFrame | None) -> list[dict]:
    if df is None or df.empty:
        return []
    out = []
    for rec in df.to_dict("records"):
        clean: dict = {}
        for k, v in rec.items():
            if isinstance(v, pd.Timestamp):
                clean[k] = v.strftime("%Y-%m-%d")
            elif isinstance(v, (np.floating, np.integer)):
                clean[k] = v.item()
            elif isinstance(v, float) and (np.isnan(v) or np.isinf(v)):
                clean[k] = None
            elif pd.isna(v) if not isinstance(v, (list, dict, str)) else False:
                clean[k] = None
            else:
                clean[k] = v
        out.append(clean)
    return out


def _safe_str(v) -> str:
    if isinstance(v, (pd.Timestamp, datetime)):
        return v.strftime("%Y-%m-%d") if pd.notna(v) else ""
    s = str(v) if v is not None and not (isinstance(v, float) and np.isnan(v)) else ""
    return "" if s in ("nan", "None", "NaT") else s


def _safe_val(v):
    if isinstance(v, (np.floating, np.integer)):
        return v.item()
    if isinstance(v, float) and (np.isnan(v) or np.isinf(v)):
        return None
    if isinstance(v, pd.Timestamp):
        return v.strftime("%Y-%m-%d")
    return v


def _validate_col(col: str) -> str:
    if col not in LOTTERY_COLS:
        allowed = ", ".join(sorted(LOTTERY_COLS))
        raise HTTPException(status_code=400, detail=f"invalid col; allowed: {allowed}")
    return col


def _validate_ml_col(col: str) -> str:
    col = _validate_col(col)
    if col not in ML_COLS:
        allowed = ", ".join(sorted(ML_COLS))
        raise HTTPException(status_code=400, detail=f"ML is not available for {col}; allowed: {allowed}")
    return col


def _validate_number(col: str, number: str) -> str:
    number = str(number).strip()
    width = LOTTERY_WIDTHS[col]
    if re.fullmatch(rf"[0-9]{{{width}}}", number) is None:
        raise HTTPException(status_code=400, detail=f"number for {col} must be exactly {width} digits")
    return number


def _target_date(date: str | None) -> datetime:
    if not date:
        return thailand_now_naive()
    try:
        return datetime.strptime(date, "%Y-%m-%d")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="date must use YYYY-MM-DD") from exc


# ── Routes ──────────────────────────────────────────────────────────────────

@app.get("/")
def root():
    return FileResponse(str(STATIC_DIR / "index.html"))


def _api_failure(exc, **fallback):
    logging.getLogger(__name__).error("API calculation failed: %s", type(exc).__name__, exc_info=True)
    return JSONResponse(status_code=500, content={**fallback, "ok": False,
        "error": "คำนวณหรือโหลดข้อมูลไม่สำเร็จ กรุณาลองใหม่ หากยังเกิดปัญหาให้ตรวจสถานะข้อมูล",
        "error_code": "calculation_failed", "retryable": True})


@app.exception_handler(Exception)
async def unhandled_api_failure(request: Request, exc: Exception):
    return _api_failure(exc)


@app.exception_handler(ResultCacheMissing)
async def result_cache_missing(request: Request, exc: ResultCacheMissing):
    return JSONResponse(status_code=503, content={"ok": False, "error_code": "cache_missing",
        "error": "ยังไม่มีแคชข้อมูลในเครื่อง เปิดเมนูรีเฟรชข้อมูลเพื่อดึงผลรางวัล", "retryable": False})


@app.exception_handler(ResultCacheInvalid)
async def result_cache_invalid(request: Request, exc: ResultCacheInvalid):
    return JSONResponse(status_code=422, content={"ok": False, "error_code": "cache_invalid",
        "error": "อ่านแคชไม่ได้หรือโครงสร้างไฟล์ไม่ถูกต้อง กรุณาตรวจไฟล์ข้อมูล", "retryable": False})


@app.get("/api/data-status")
def api_data_status():
    try:
        return read_cache_health(BASE_DIR / "lottery_cache.csv")
    except FileNotFoundError:
        return JSONResponse(status_code=404, content={"ok": False, "error_code": "cache_missing",
            "error": "ยังไม่มีแคชข้อมูลในเครื่อง เปิดเมนูรีเฟรชข้อมูลเพื่อดึงผลรางวัล", "retryable": False})
    except (ValueError, UnicodeError, OSError, csv.Error):
        return JSONResponse(status_code=422, content={"ok": False, "error_code": "cache_invalid",
            "error": "อ่านแคชไม่ได้หรือโครงสร้างไฟล์ไม่ถูกต้อง กรุณาตรวจไฟล์ข้อมูล", "retryable": False})


@app.get("/api/summary")
def api_summary():
    df = get_df()
    if df.empty:
        return {"error": "ไม่มีข้อมูล"}

    df_s = df.sort_values("date").reset_index(drop=True)
    latest = df_s.iloc[-1]

    try:
        hot_df = hot_cold_numbers(df, "top3", recent_months=12)
        hot_list = _safe_records(
            hot_df.sort_values(["ล่าสุด", "ทั้งหมด", "เลข"], ascending=[False, False, True]).head(10)
            if hot_df is not None and not hot_df.empty
            else None
        )
    except Exception:
        hot_list = []
    try:
        cache_info = get_cache_info()
    except Exception:
        cache_info = {}

    recent = df_s.tail(15).copy()
    recent["date"] = recent["date"].dt.strftime("%d/%m/%Y")
    cols = ["date", "prize1", "top3", "top2", "front3_1", "front3_2", "back3_1", "back3_2", "bottom2"]
    recent = recent[[c for c in cols if c in recent.columns]]

    return {
        "total_draws": int(len(df)),
        "date_min": df_s["date"].min().strftime("%Y-%m-%d"),
        "date_max": df_s["date"].max().strftime("%Y-%m-%d"),
        "latest": {
            "date": _safe_str(latest.get("date")),
            "prize1": _safe_str(latest.get("prize1")),
            "top3": _safe_str(latest.get("top3")),
            "top2": _safe_str(latest.get("top2")),
            "front3_1": _safe_str(latest.get("front3_1")),
            "front3_2": _safe_str(latest.get("front3_2")),
            "back3_1": _safe_str(latest.get("back3_1")),
            "back3_2": _safe_str(latest.get("back3_2")),
            "bottom2": _safe_str(latest.get("bottom2")),
        },
        "hot_top3": hot_list,
        "recent_draws": _safe_records(recent),
        "cache_info": cache_info,
    }


def _create_draw_cache_worker():
    import os
    return DrawCacheWorker(BASE_DIR / 'lottery_cache.csv',
                           on_cache_change=_invalidate_dataframe,
                           enabled=os.environ.get('ASTRA_AUTO_ENABLED', '1') != '0')


def _invalidate_dataframe():
    global _df_cache, _df_signature
    with _df_mutex:
        _df_cache = None
        _df_signature = None
    _resolve_llm_god_after_cache_change()


def _resolve_llm_god_after_cache_change():
    """Score any stored LLM GOD forecast whose draw just landed. Never raises into the caller.

    Same shape and same reason as the RLL sweep: `resolve` is the only path a reward takes into the bandit,
    so without a caller the posterior sits at n = 0 forever. A hook on only one of the two cache-write paths
    is dead, which is why both `_invalidate_dataframe()` and the refresh route call this.
    """
    try:
        import llm_god
        rows = llm_god.resolve_pending()
        resolved = [r for r in rows if r.get('status') == 'resolved']
        if resolved:
            print('llm-god: resolved ' +
                  ', '.join(f'{r["target_date"]} r={r["r"]} pool={r["r_pool"]}' for r in resolved),
                  flush=True)
    except Exception as exc:                      # pragma: no cover - defensive by design
        print(f'llm-god: reward sweep skipped ({exc})', flush=True)


@app.get("/api/predict/prize1")
def api_predict_prize1(
    top_n: int = Query(20, ge=5, le=50),
    beam_width: int = Query(500, ge=50, le=1000),
    k_back: int = Query(100, ge=10, le=200),
    preset: str = Query("optimized"),
    date: str | None = Query(None),
):
    df = get_df()
    target = _target_date(date)
    preset_key, preset_kwargs = _p1_preset_kwargs(preset)
    try:
        res = predict_prize1_ultimate(
            df, target, top_n=top_n, beam_width=beam_width, k_back=k_back,
            **preset_kwargs,
        )
        return {
            "date": target.strftime("%Y-%m-%d"),
            "predictions": _safe_records(res),
            "algorithm": "ultimate",
            "preset": preset_key,
            "preset_label": P1_PRESETS[preset_key]["label"],
        }
    except Exception as e:
        return _api_failure(e, predictions=[])


@app.get("/api/predict/all")
def api_predict_all(
    top_n: int = Query(10, ge=5, le=50),
    beam_width: int = Query(500, ge=50, le=1000),
    k_back: int = Query(100, ge=10, le=200),
    preset: str = Query("optimized"),
    date: str | None = Query(None),
):
    """ทำนายทุกประเภทรางวัล: รางวัลที่1, 3บน, 3หน้า, 3ท้าย, 2ท้าย"""
    df = get_df()
    target = _target_date(date)
    preset_key, preset_kwargs = _p1_preset_kwargs(preset)
    result: dict = {
        "date": target.strftime("%Y-%m-%d"),
        "categories": {},
        "prize1_config": {
            "preset": preset_key,
            "preset_label": P1_PRESETS[preset_key]["label"],
            "beam_width": beam_width,
            "k_back": k_back,
        },
    }
    # รางวัลที่ 1
    try:
        p1 = predict_prize1_ultimate(
            df, target, top_n=top_n, beam_width=beam_width, k_back=k_back,
            **preset_kwargs,
        )
        result["categories"]["prize1"] = {
            "label": "รางวัลที่ 1",
            "digits": 6,
            "numbers": _safe_records(p1),
            "preset": preset_key,
        }
    except Exception as e:
        result["categories"]["prize1"] = {"label": "รางวัลที่ 1", "digits": 6, "numbers": [], "error": "คำนวณหมวดนี้ไม่สำเร็จ กรุณาลองใหม่", "error_code": "calculation_failed"}
    # 3 ตัวและ 2 ตัว
    for col, label, digits in [
        ("front3_1","หน้า 3 ตัว ชุด1", 3), ("front3_2","หน้า 3 ตัว ชุด2", 3),
        ("back3_1","ท้าย 3 ตัว ชุด1", 3), ("back3_2","ท้าย 3 ตัว ชุด2", 3),
        ("bottom2","ท้าย 2 ตัว", 2),
    ]:
        try:
            pred = predict_with_reasons(
                df, col, target, top_n=top_n, weights=PREDICT_ALL_SHARED_WEIGHTS
            )
            recs = _safe_records(pred) if pred is not None else []
            result["categories"][col] = {"label": label, "digits": digits, "numbers": recs}
        except Exception as e:
            result["categories"][col] = {"label": label, "digits": digits, "numbers": [], "error": "คำนวณหมวดนี้ไม่สำเร็จ กรุณาลองใหม่", "error_code": "calculation_failed"}
    result["report_status"] = "partial" if any(category.get("error") for category in result["categories"].values()) else "ready"
    result["report_provenance"] = prediction_provenance(df, target)
    return result


@app.get("/api/lucky-news")
async def api_lucky_news(date: str | None = Query(None)):
    """ดึงเลขเด็ดจากข่าว/ความเชื่อ ณ งวดนั้นๆ"""
    import httpx, re
    target = _target_date(date)
    # Format Thai draw date for search
    month_th = ["ม.ค.","ก.พ.","มี.ค.","เม.ย.","พ.ค.","มิ.ย.","ก.ค.","ส.ค.","ก.ย.","ต.ค.","พ.ย.","ธ.ค."]
    m_str = month_th[target.month - 1]
    d_str = str(target.day)
    y_str = str(target.year + 543)  # Buddhist era
    query = f"เลขเด็ด {d_str} {m_str} {y_str}"
    # Extract 2-3 digit numbers from text
    numbers_3: list[str] = []
    numbers_2: list[str] = []
    sources: list[str] = []
    source_failed = False
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            # Search Google
            headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
            urls_to_try = [
                f"https://www.sanook.com/lotto/search/?q={query}",
                f"https://www.thairath.co.th/search/{query}",
            ]
            all_text = ""
            for url in urls_to_try:
                try:
                    r = await client.get(url, headers=headers, follow_redirects=True)
                    r.raise_for_status()
                    all_text += r.text[:5000]
                    sources.append(url)
                    break  # Use the next configured source only when this one is unavailable.
                except Exception:
                    source_failed = True
            # Extract numbers: look for patterns like xx, xxx, xxxxxx near keywords
            found_3 = re.findall(r'\b(\d{3})\b', all_text)
            found_2 = re.findall(r'\b(\d{2})\b', all_text)
            # Count frequency
            from collections import Counter
            c3 = Counter(found_3).most_common(10)
            c2 = Counter(found_2).most_common(10)
            numbers_3 = [n for n, _ in c3]
            numbers_2 = [n for n, _ in c2]
    except Exception:
        source_failed = True
    result = {
        "date": target.strftime("%Y-%m-%d"),
        "query": query,
        "sources": sources,
        "numbers_3": numbers_3[:10],
        "numbers_2": numbers_2[:10],
        "note": "ข้อมูลจากข่าว/ความเชื่อ ใช้ประกอบการตัดสินใจเท่านั้น"
    }
    if source_failed and not sources:
        result.update({
            "ok": False,
            "error": "อ่านแหล่งข่าวไม่สำเร็จ กรุณาลองใหม่",
            "error_code": "news_source_unavailable",
            "retryable": True,
        })
    return result


@app.get("/api/stats")
def api_stats(
    col: str = Query("top3"),
    top_n: int = Query(20, ge=5, le=100),
    date: str | None = Query(None),
):
    col = _validate_col(col)
    df = get_df()
    target = _target_date(date)
    try:
        res = predict_numbers(df, col, target, top_n=top_n)
        return {"data": _safe_records(res), "col": col}
    except Exception as e:
        return _api_failure(e, data=[])


@app.get("/api/hot-cold")
def api_hot_cold(
    col: str = Query("top3"),
    months: int = Query(12, ge=1, le=36),
):
    col = _validate_col(col)
    df = get_df()
    try:
        res = hot_cold_numbers(df, col, recent_months=months)
        return {"data": _safe_records(res), "col": col}
    except Exception as e:
        return _api_failure(e, data=[])


@app.get("/api/backtest")
def api_backtest(
    n_draws: int = Query(50, ge=10, le=200),
    top_n: int = Query(20, ge=5, le=50),
    beam_width: int = Query(500, ge=50, le=1000),
    k_back: int = Query(100, ge=10, le=200),
    preset: str = Query("optimized"),
):
    df = get_df()
    preset_key, preset_kwargs = _p1_preset_kwargs(preset)
    try:
        result = prize1_backtest(
            df, n_draws=n_draws, top_n=top_n,
            beam_width=beam_width, k_back=k_back,
            **preset_kwargs,
        )
        result["preset"] = preset_key
        result["preset_label"] = P1_PRESETS[preset_key]["label"]
        clean: dict = {}
        for k, v in result.items():
            if isinstance(v, (np.floating, np.integer)):
                clean[k] = v.item()
            elif isinstance(v, float) and (np.isnan(v) or np.isinf(v)):
                clean[k] = 0.0
            else:
                clean[k] = v
        return clean
    except Exception as e:
        return _api_failure(e)


@app.get("/api/digit-analysis")
def api_digit_analysis(date: str | None = Query(None)):
    df = get_df()
    target = _target_date(date)
    try:
        res = prize1_digit_analysis(df, target)
        return {"data": _safe_records(res)}
    except Exception as e:
        return _api_failure(e, data=[])


@app.get("/api/cache-info")
def api_cache_info():
    info = get_cache_info()
    clean: dict = {}
    for k, v in info.items():
        if hasattr(v, "strftime"):
            clean[k] = v.strftime("%Y-%m-%d %H:%M")
        elif isinstance(v, pd.Timestamp):
            clean[k] = v.strftime("%Y-%m-%d")
        else:
            clean[k] = v
    return clean


@app.post("/api/refresh")
def api_refresh():
    global _df_cache, _df_signature
    from draw_cache_storage import StorageError, writer_lock
    try:
        with _df_mutex, writer_lock(BASE_DIR / 'astra_runtime' / 'cache.lock') as acquired:
            if not acquired:
                raise HTTPException(status_code=409, detail='result cache update is already running')
            _df_cache = incremental_update()
            _df_signature = _cache_signature()
            rows = int(len(_df_cache))
        # Outside the lock: /api/refresh is the second cache-write path (the automation hook is the
        # other), and a draw that lands through the button must close the reward loop too.
        _resolve_llm_god_after_cache_change()
        return {"status": "ok", "rows": rows}
    except StorageError:
        raise HTTPException(status_code=503, detail='result cache writer is unavailable') from None


# ── NEW ENDPOINTS ────────────────────────────────────────────────────────────

@app.get("/api/freq-table")
def api_freq_table(col: str = Query("top3"), top_n: int = Query(30, ge=5, le=200)):
    col = _validate_col(col)
    df = get_df()
    try:
        res = freq_table(df, col, top_n=top_n)
        never = never_appeared(df, col)
        return {"data": _safe_records(res), "never": never, "col": col}
    except Exception as e:
        return _api_failure(e, data=[], never=[])


@app.get("/api/heatmap")
def api_heatmap(col: str = Query("top3")):
    col = _validate_col(col)
    df = get_df()
    try:
        res = heatmap_data(df, col)
        return {"data": _safe_records(res), "col": col}
    except Exception as e:
        return _api_failure(e, data=[])


@app.get("/api/trend")
def api_trend(col: str = Query("top3"), number: str = Query(...)):
    col = _validate_col(col)
    number = _validate_number(col, number)
    df = get_df()
    try:
        res = trend_data(df, col, number)
        return {"data": _safe_records(res), "col": col, "number": number}
    except Exception as e:
        return _api_failure(e, data=[])


@app.get("/api/digit-freq")
def api_digit_freq(col: str = Query("top3")):
    col = _validate_col(col)
    df = get_df()
    try:
        res = digit_frequency(df, col)
        return {"data": _safe_records(res), "col": col}
    except Exception as e:
        return _api_failure(e, data=[])


@app.get("/api/overdue")
def api_overdue(col: str = Query("top3"), top_n: int = Query(20, ge=5, le=50)):
    col = _validate_col(col)
    df = get_df()
    try:
        res = overdue_with_prob(df, col, top_n=top_n)
        return {"data": _safe_records(res), "col": col}
    except Exception as e:
        return _api_failure(e, data=[])


@app.get("/api/history")
def api_history(col: str = Query("top3"), n: int = Query(50, ge=10, le=500)):
    col = _validate_col(col)
    df = get_df()
    try:
        df_s = df.sort_values("date", ascending=False).head(n).copy()
        df_s["date"] = df_s["date"].dt.strftime("%d/%m/%Y")
        cols = ["date", "prize1", "top3", "top2", "front3_1", "front3_2", "back3_1", "back3_2", "bottom2"]
        df_s = df_s[[c for c in cols if c in df_s.columns]]
        return {"data": _safe_records(df_s), "col": col}
    except Exception as e:
        return _api_failure(e, data=[])


@app.get("/api/prize-freq")
def api_prize_freq(prize: str = Query("prize2"), top_n: int = Query(20, ge=5, le=50)):
    """ความถี่เลขในรางวัลที่ 2, 3 หรือ near1 (ข้างเคียงรางวัลที่ 1)"""
    from scraper import SANOOK_COLS, SANOOK_MULTI_COLS
    valid = ["near1", "prize2", "prize3", "prize4", "prize5"]
    if prize not in valid:
        raise HTTPException(400, detail=f"prize ต้องเป็น {valid}")
    df = get_df()
    nums: list[str] = []
    if prize in SANOOK_MULTI_COLS:
        # prize4/prize5 เก็บเป็น string เดียวคั่น space
        if prize in df.columns:
            series = df[prize].dropna().astype(str)
            for v in series:
                nums.extend(v.split())
            total = int((series.str.strip() != "").sum())
        else:
            total = 0
    else:
        # รวมทุก sub-column ของรางวัลนั้น
        cols = [c for c in SANOOK_COLS if c.startswith(prize + "_")]
        for col in cols:
            if col in df.columns:
                nums.extend(df[col].dropna().astype(str).tolist())
        total = int(df[cols[0]].notna().sum()) if cols else 0
    nums = [n for n in nums if re.match(r"^\d{6}$", n)]
    from collections import Counter
    cnt = Counter(nums)
    result = [
        {"number": k, "count": v, "pct": round(v / max(total, 1) * 100, 2)}
        for k, v in cnt.most_common(top_n)
    ]
    return {"prize": prize, "data": result, "total_draws": int(total)}


@app.get("/api/prize-history")
def api_prize_history(n: int = Query(20, ge=5, le=600)):
    """ผลย้อนหลังพร้อม prize2/3/near1"""
    from scraper import SANOOK_COLS, SANOOK_MULTI_COLS
    df = get_df()
    df_s = df.sort_values("date", ascending=False).head(n).copy()
    df_s["date"] = df_s["date"].dt.strftime("%d/%m/%Y")
    base_cols = ["date", "prize1", "top3", "top2",
                 "front3_1", "front3_2", "back3_1", "back3_2", "bottom2"]
    extra_cols = [c for c in SANOOK_COLS + SANOOK_MULTI_COLS if c in df_s.columns]
    cols = base_cols + extra_cols
    df_s = df_s[[c for c in cols if c in df_s.columns]]
    return {"data": _safe_records(df_s)}


@app.get("/api/predict-general")
def api_predict_general(
    col: str = Query("top3"),
    top_n: int = Query(20, ge=5, le=50),
    date: str | None = Query(None),
):
    col = _validate_col(col)
    df = get_df()
    target = _target_date(date)
    try:
        res = predict_numbers(df, col, target, top_n=top_n)
        return {"data": _safe_records(res), "col": col}
    except Exception as e:
        return _api_failure(e, data=[])


@app.get("/api/predict-with-reasons")
def api_predict_with_reasons(
    col: str = Query("top3"),
    top_n: int = Query(20, ge=5, le=50),
    date: str | None = Query(None),
):
    col = _validate_col(col)
    df = get_df()
    target = _target_date(date)
    try:
        res = predict_with_reasons(df, col, target, top_n=top_n)
        return {"data": _safe_records(res), "col": col}
    except Exception as e:
        return _api_failure(e, data=[])


@app.get("/api/confidence")
def api_confidence(col: str = Query("top3"), date: str | None = Query(None)):
    col = _validate_col(col)
    df = get_df()
    target = _target_date(date)
    try:
        res = prediction_confidence(df, col, target)
        return {k: _safe_val(v) for k, v in res.items()}
    except Exception as e:
        return _api_failure(e)


@app.get("/api/ensemble")
def api_ensemble(
    col: str = Query("top3"),
    top_n: int = Query(20, ge=5, le=50),
    date: str | None = Query(None),
):
    col = _validate_col(col)
    df = get_df()
    target = _target_date(date)
    try:
        res = ensemble_predict(df, col, target, top_n=top_n)
        return {"data": _safe_records(res), "col": col}
    except Exception as e:
        return _api_failure(e, data=[])


@app.get("/api/pairs")
def api_pairs(
    col_a: str = Query("top3"),
    col_b: str = Query("top2"),
    query: str | None = Query(None),
    top_n: int = Query(10, ge=3, le=30),
):
    col_a = _validate_col(col_a)
    col_b = _validate_col(col_b)
    if query:
        query = _validate_number(col_a, query)
    df = get_df()
    try:
        if query:
            res = pair_analysis(df, col_a, col_b, query, top_n=top_n)
            return {"data": _safe_records(res), "col_a": col_a, "col_b": col_b}
        else:
            # overview: top 5 of col_a → top 3 in col_b
            top5 = freq_table(df, col_a)["เลข"].head(5).tolist()
            rows = []
            for num in top5:
                p_df = pair_analysis(df, col_a, col_b, str(num), top_n=3)
                top3 = " / ".join(p_df["เลข"].tolist()) if not p_df.empty else "-"
                rows.append({col_a: num, f"top3_{col_b}": top3})
            return {"data": rows, "col_a": col_a, "col_b": col_b}
    except Exception as e:
        return _api_failure(e, data=[])


@app.get("/api/consecutive")
def api_consecutive(
    col: str = Query("top3"),
    query: str | None = Query(None),
    top_n: int = Query(15, ge=5, le=30),
):
    col = _validate_col(col)
    if query:
        query = _validate_number(col, query)
    df = get_df()
    try:
        res = consecutive_pattern(df, col, query_num=query, top_n=top_n)
        return {"data": _safe_records(res), "col": col}
    except Exception as e:
        return _api_failure(e, data=[])


@app.get("/api/decade")
def api_decade(col: str = Query("top3"), top_n: int = Query(15, ge=5, le=30)):
    col = _validate_col(col)
    df = get_df()
    try:
        res = decade_comparison(df, col, top_n=top_n)
        _end_year = int(df["year"].max()) if not df.empty else 2026
        return {"data": _safe_records(res), "col": col, "end_year": _end_year}
    except Exception as e:
        return _api_failure(e, data=[])


@app.get("/api/network")
def api_network(
    col_a: str = Query("top3"),
    col_b: str = Query("top2"),
    min_weight: int = Query(4, ge=1, le=20),
):
    col_a = _validate_col(col_a)
    col_b = _validate_col(col_b)
    df = get_df()
    try:
        nodes, edges = number_network_data(df, col_a, col_b, min_weight=min_weight)
        return {"nodes": nodes, "edges": edges, "col_a": col_a, "col_b": col_b}
    except Exception as e:
        return _api_failure(e, nodes=[], edges=[])


@app.get("/api/next-draws")
def api_next_draws():
    draws = next_thai_draw(thailand_now_naive())
    return {"draws": [{"label": f"{d['day']}/{d['month']}/{d['year']+543}", "date": d["date"].strftime("%Y-%m-%d")} for d in draws]}


# ── Watchlist ────────────────────────────────────────────────────────────────

@app.get("/api/watchlist")
def api_get_watchlist(col: str = Query("top3")):
    col = _validate_col(col)
    df = get_df()
    try:
        wl = load_watchlist()
    except WatchlistPersistenceError as exc:
        raise HTTPException(status_code=500, detail="watchlist storage unavailable") from exc
    numbers = wl.get(col, [])
    valid_numbers: list[str] = []
    invalid_numbers: list[str] = []
    for number in numbers:
        try:
            valid_numbers.append(_validate_number(col, number))
        except HTTPException:
            invalid_numbers.append(str(number))
    if valid_numbers:
        status_df = watchlist_status(df, col, valid_numbers)
        return {
            "numbers": valid_numbers,
            "invalid_numbers": invalid_numbers,
            "status": _safe_records(status_df),
            "col": col,
        }
    return {"numbers": [], "invalid_numbers": invalid_numbers, "status": [], "col": col}


class WatchlistItem(BaseModel):
    col: str
    number: str


@app.post("/api/watchlist")
def api_add_watchlist(item: WatchlistItem):
    col = _validate_col(item.col)
    number = _validate_number(col, item.number)
    try:
        wl = add_to_watchlist(col, number)
    except WatchlistPersistenceError as exc:
        raise HTTPException(status_code=500, detail="watchlist persistence failed") from exc
    return {"ok": True, "watchlist": wl}


@app.delete("/api/watchlist")
def api_remove_watchlist(col: str = Query(...), number: str = Query(...)):
    col = _validate_col(col)
    number = str(number).strip()
    try:
        wl = remove_from_watchlist(col, number)
    except WatchlistPersistenceError as exc:
        raise HTTPException(status_code=500, detail="watchlist persistence failed") from exc
    return {"ok": True, "watchlist": wl}


# ── ML Prediction ────────────────────────────────────────────────────────────

@app.get("/api/ml-predict")
def api_ml_predict(
    col: str = Query("top3"),
    top_n: int = Query(20, ge=5, le=50),
    date: str | None = Query(None),
):
    col = _validate_ml_col(col)
    df = get_df()
    target = _target_date(date)
    try:
        from ml_predictor import predict_ml, model_exists, get_feature_importance
        if not model_exists(col):
            return {"error": "model_not_trained", "data": []}
        res = predict_ml(df, col, target, top_n=top_n)
        fi = get_feature_importance(col)
        return {"data": _safe_records(res), "feature_importance": _safe_records(fi), "col": col}
    except Exception as e:
        return _api_failure(e, data=[])


@app.post("/api/ml-train")
def api_ml_train(col: str = Query("top3")):
    col = _validate_ml_col(col)
    df = get_df()
    try:
        from ml_predictor import train_model
        train_model(df, col, force=True)
        return {"ok": True, "col": col}
    except Exception as e:
        return _api_failure(e)


@app.get("/api/ml-status")
def api_ml_status(col: str = Query("top3")):
    col = _validate_ml_col(col)
    try:
        from ml_predictor import model_exists
        return {"trained": model_exists(col), "col": col}
    except Exception as e:
        return _api_failure(e, trained=False, col=col)


@app.get("/api/ticket-analysis")
def api_ticket_analysis(col: str = Query("top3"), numbers: str = Query(...)):
    col = _validate_col(col)
    df = get_df()
    num_list = [_validate_number(col, n) for n in numbers.split(",") if n.strip()]
    try:
        res = ticket_analysis(df, col, num_list)
        return {"data": _safe_records(res), "col": col}
    except Exception as e:
        return _api_failure(e, data=[])


@app.get('/api/super-swarm/live')
def api_super_swarm_live(date: str = Query(...)):
    import llm_god
    try:
        target_date = llm_god._canonical_target(date).isoformat()
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    import super_swarm, swarm_roster, swarm_store
    from thai_time import THAILAND_TZ
    try:
        role_order = {role_id: index for index, role_id in enumerate(swarm_roster.ROLE_IDS)}
        with swarm_store.connection() as db:
            events = {}
            for row in db.execute(
                    'SELECT team_id, role_id, status, summary FROM swarm_team_events '
                    'WHERE target_date=?', (target_date,)).fetchall():
                events[(row['team_id'], row['role_id'])] = (row['status'], row['summary'] or '')
            teams = []
            for team in swarm_roster.TEAMS:
                roles, statuses = [], []
                for role_id in team['roles']:
                    event = events.get((team['id'], role_id))
                    status = event[0] if event else 'pending'
                    roles.append({'role_id': role_id,
                                  'label_th': swarm_roster.ROLE_BY_ID[role_id]['label_th'],
                                  'status': status, 'summary': event[1] if event else ''})
                    statuses.append(status)
                if 'failed' in statuses:
                    team_status = 'failed'
                elif 'ok' in statuses:
                    team_status = 'ok'
                elif 'skipped' in statuses:
                    team_status = 'skipped'
                else:
                    team_status = 'not_run'
                teams.append({'team_id': team['id'], 'name_th': team['name_th'],
                              'work_item': team['work_item'], 'status': team_status,
                              'roles': roles})
            votes_by_round = {}
            for row in db.execute(
                    'SELECT round, role_id, vote, reason, evidence_code FROM swarm_debate_votes '
                    'WHERE target_date=?', (target_date,)).fetchall():
                votes_by_round.setdefault(int(row['round']), []).append({
                    'role_id': row['role_id'], 'vote': row['vote'],
                    'reason': row['reason'] or '', 'evidence_code': row['evidence_code'] or ''})
            rounds = []
            for round_no in sorted(votes_by_round):
                votes = sorted(votes_by_round[round_no],
                               key=lambda vote: (role_order.get(vote['role_id'], len(role_order)),
                                                 vote['role_id']))
                rounds.append({'round': round_no, 'votes': votes})
            tests = [{'tid': row['tid'], 'kind': row['kind'], 'status': row['status'],
                      'summary': row['summary'] or ''}
                     for row in db.execute(
                         'SELECT tid, kind, status, summary FROM swarm_tests '
                         'WHERE target_date=? ORDER BY tid', (target_date,)).fetchall()]
            prediction = super_swarm.get_prediction(target_date, db=db)
        selection = None
        if prediction is not None:
            selection = {'locked': True, 'numbers': prediction['numbers'],
                         'source': prediction['source'],
                         'rationale': prediction['rationale'] or '',
                         'locked_at': prediction['locked_at'],
                         'data_fingerprint': prediction['data_fingerprint']}
        return {
            'ok': True,
            'protocol': swarm_store.PIPELINE_VERSION,
            'target_date': target_date,
            'is_prior': target_date < datetime.now(THAILAND_TZ).date().isoformat(),
            'flag': {'enabled': super_swarm.enabled()},
            'teams': teams,
            'debate': {'rounds': rounds},
            'tests': tests,
            'selection': selection,
        }
    except Exception as e:
        return _api_failure(e, ok=False)


@app.get('/api/super-swarm/results')
def api_super_swarm_results():
    import super_swarm
    try:
        return {'ok': True, **super_swarm.results_summary()}
    except Exception as e:
        return _api_failure(e, ok=False)


@app.post('/api/super-swarm/run')
async def api_super_swarm_run(request: Request):
    import super_swarm
    if not super_swarm.enabled():
        return JSONResponse(status_code=403, content={'ok': False, 'error': 'super-swarm disabled'})
    try:
        body = await request.json()
        if not isinstance(body, dict) or not isinstance(body.get('date'), str):
            raise ValueError('date must be a YYYY-MM-DD string in the JSON body')
        report = super_swarm.run(body['date'])
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    except Exception as e:
        return _api_failure(e, ok=False)
    return {'ok': True, 'report': report}


@app.get('/api/ops/status')
def api_ops_status():
    import swarm_ops
    try:
        return swarm_ops.status()
    except Exception as e:
        return _api_failure(e, ok=False)


@app.post('/api/ops/settle')
async def api_ops_settle(request: Request):
    import swarm_ops
    try:
        try:
            body = await request.json()
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            raise ValueError('request body must be a JSON object')
        result = swarm_ops.settle_from_history()
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    except Exception as e:
        return _api_failure(e, ok=False)
    return {'ok': True, **result}


@app.get('/api/ev/summary')
def api_ev_summary(date: str = Query(...)):
    import ev_report, llm_god, super_swarm
    try:
        target = llm_god._canonical_target(date).isoformat()
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    try:
        prediction = super_swarm.get_prediction(target)
        return {
            'ok': True,
            'date': target,
            'ticket_price': ev_report.TICKET_PRICE,
            'edge_required': ev_report.edge_required(),
            'tiers': ev_report.tier_breakdown(),
            'portfolio': ev_report.portfolio_summary(prediction['numbers']) if prediction else None,
        }
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    except Exception as e:
        return _api_failure(e, ok=False)


@app.get('/api/super-swarm/anomalies')
def api_super_swarm_anomalies():
    import data_audit, draw_history
    try:
        rows = draw_history.load_existing_history()
        return {'ok': True, **data_audit.anomaly_catalogue(rows)}
    except Exception as e:
        return _api_failure(e, ok=False)


@app.get('/api/super-swarm/rules')
def api_super_swarm_rules(date: str = Query(...)):
    import llm_god, swarm_rules
    try:
        target = llm_god._canonical_target(date).isoformat()
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    try:
        with llm_god.connection() as conn:
            found = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='god_v10'").fetchone()
            row = (conn.execute('SELECT forecast FROM god_v10 WHERE day=?', (target,)).fetchone()
                   if found else None)
    except Exception as e:
        return _api_failure(e, ok=False)
    if row is None:
        raise HTTPException(404, detail='no frozen V10 row for this date')
    try:
        frozen = json.loads(row[0])
    except (TypeError, ValueError) as e:
        return _api_failure(e, ok=False)
    try:
        comparison = swarm_rules.compare_rules(
            np.asarray(frozen['probs'], dtype=float), int(frozen['seed']))
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    except (KeyError, TypeError) as e:
        return _api_failure(e, ok=False)
    except Exception as e:
        return _api_failure(e, ok=False)
    return {'ok': True, 'target_date': target, 'rules': comparison}


@app.get('/api/super-swarm/league')
def api_super_swarm_league():
    import first_prize, swarm_league
    try:
        board = first_prize.board()
        entries = []
        for summary in (board.get('summaries') or []):
            if not isinstance(summary, dict):
                continue
            name = summary.get('method')
            draws = summary.get('draws')
            hits = summary.get('hits')
            if not isinstance(name, str) or not name:
                continue
            if isinstance(draws, bool) or not isinstance(draws, int) or draws < 0:
                continue
            if isinstance(hits, bool) or not isinstance(hits, int) or hits < 0:
                continue
            expected = summary.get('expected_hits')
            if isinstance(expected, bool) or not isinstance(expected, (int, float)):
                expected = None
            log_loss = None
            log_loss_sum = summary.get('log_loss_sum')
            probability_draws = summary.get('probability_draws')
            if (isinstance(log_loss_sum, (int, float)) and not isinstance(log_loss_sum, bool)
                    and isinstance(probability_draws, int) and not isinstance(probability_draws, bool)
                    and probability_draws > 0):
                log_loss = float(log_loss_sum) / probability_draws
            entries.append({'name': name, 'draws': draws, 'hits': hits,
                            'expected': expected, 'log_loss': log_loss})
        return {'ok': True, **swarm_league.leaderboard(entries)}
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    except Exception as e:
        return _api_failure(e, ok=False)


@app.get('/api/super-swarm/calibration')
def api_super_swarm_calibration():
    import llm_calibration, llm_god
    try:
        with llm_god.connection() as conn:
            found = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='god_v10'").fetchone()
            fetched = (conn.execute(
                'SELECT forecast, result FROM god_v10 WHERE result IS NOT NULL ORDER BY day').fetchall()
                if found else [])
    except Exception as e:
        return _api_failure(e, ok=False)

    rows_cal, weight_rows = [], []
    for raw, result_raw in fetched:
        try:
            frozen = json.loads(raw)
            result = json.loads(result_raw)
        except (TypeError, ValueError):
            continue
        if not isinstance(frozen, dict) or not isinstance(result, dict):
            continue
        candidate = {'probs': frozen.get('probs'), 'actual': result.get('actual')}
        try:
            llm_calibration.validate_rows([candidate])
        except ValueError:
            continue
        rows_cal.append(candidate)
        weights = frozen.get('weights')
        if isinstance(weights, dict) and weights:
            weight_rows.append({'weights': weights})

    log_loss_bits = brier = None
    bins = []
    if rows_cal:
        try:
            log_loss_bits = llm_calibration.log_loss_bits(rows_cal)
            brier = llm_calibration.brier(rows_cal)
            bins = llm_calibration.reliability_bins(rows_cal, 10)
        except ValueError as exc:
            raise HTTPException(422, detail=str(exc)) from exc
    try:
        weight_audit = llm_calibration.weight_audit(weight_rows)
    except (TypeError, ValueError):
        weight_audit = None
    return {
        'ok': True,
        'rows': len(rows_cal),
        'log_loss_bits': log_loss_bits,
        'brier': brier,
        'reliability_bins': bins,
        'weight_audit': weight_audit,
    }


@app.post('/api/dream')
async def api_dream_log(request: Request):
    import dream_journal
    try:
        body = await request.json()
        if not isinstance(body, dict):
            raise ValueError('request body must be a JSON object')
        if not isinstance(body.get('text'), str):
            raise ValueError('text must be a non-empty string')
        entry = dream_journal.log_dream(
            body['text'], body.get('numbers'), target_date=body.get('target_date'))
        return {'ok': True, 'entry': entry}
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    except Exception as e:
        return _api_failure(e, ok=False)


@app.get('/api/dream')
def api_dream_list(target_date: str | None = Query(None)):
    import dream_journal
    try:
        return {'ok': True, 'entries': dream_journal.entries(target_date=target_date)}
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc
    except Exception as e:
        return _api_failure(e, ok=False)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="127.0.0.1", port=8509, reload=True)
