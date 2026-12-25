# -*- coding: utf-8 -*-
"""App 驱动：把（几乎原样的）pjsk_border 插件代码当普通模块用"""
import os
from pathlib import Path

_pl = None
_pb = None
_fonts = ("", "", "")


def setup(data_dir, font_regular, font_bold, font_num):
    try:
        import ent as _ent
        _ent.setup(data_dir)
    except Exception:
        pass
    global _pl, _pb, _fonts
    os.environ["PJSK_DATA_DIR"] = data_dir
    try:
        import certifi
        os.environ["SSL_CERT_FILE"] = certifi.where()
    except Exception:
        pass
    import pjsk_border_plugin as pb
    _pb = pb
    _fonts = (font_regular, font_bold, font_num)
    pl = pb.PjskBorderPlugin()
    pl.FONT_CN = font_regular
    pl.FONT_CN_B = font_bold
    pl.FONT_NUM = font_num
    _pl = pl
    return "ok"


def _new_plugin():
    """新建一个独立的插件实例（每区服一个，避免 self.cache 共享冲突）"""
    if _pb is None:
        return _pl
    pl = _pb.PjskBorderPlugin()
    pl.FONT_CN, pl.FONT_CN_B, pl.FONT_NUM = _fonts
    return pl


def collect(region="cn"):
    import traceback
    import time as _t
    t0 = _t.time()
    try:
        evs = _pl._fetch_events(region)
    except Exception as e:
        return "fetch_events 失败: %r | %s" % (e, traceback.format_exc()[-500:])
    t1 = _t.time()
    try:
        _pl._collect_once(region)
    except Exception:
        return "collect 异常: " + traceback.format_exc()[-500:]
    t2 = _t.time()
    c = _pl._region_cache(region) or {}
    ss = c.get("samples") or []
    import time as _t
    now = int(_t.time())
    last = ss[-1].get("ts") if ss else 0
    return "%s: events=%d event=%s samples=%d last_ts=%s now=%s gap=%s ev_ms=%d coll_ms=%d" % (
        region, len(evs or []), c.get("event_id"), len(ss), last, now,
        (now - last) if last else "-", int((t1 - t0) * 1000), int((t2 - t1) * 1000))


def single_curve(region="cn", rank=100, mode="speed"):
    """单档时速/预测曲线（同 bot /sks|skp <rank> 单档画像算法）
    返回 JSON：series=[[ts,v]..]（speed: EWMA 1h增量；predict: 本地预测），
               moe=[[ts,v]..]（MoeSekai 预测，仅 CN 有），row=顶部数字条"""
    import json
    _use(region)
    c = _pl.cache or {}
    if not c.get("event_id"):
        raise ValueError("no cache")
    rank = int(rank)
    rk = str(rank)
    samples = c.get("samples") or []
    series = _pl._single_series(samples, rk, mode, step_sec=3600, from_start=True)
    moe = []
    if mode == "predict":
        for x in (c.get("pred_history_5m") or []):
            mv = (x.get("m") or {}).get(rk)
            if mv:
                moe.append([int(x.get("ts") or 0), int(mv)])
    try:
        row = _pl._row_of(rank) or {}
    except Exception:
        row = {}
    def _num(v):
        try:
            return None if v is None else float(v)
        except Exception:
            return None
    return json.dumps({
        "ok": True, "region": region, "rank": rank, "mode": mode,
        "event": c.get("name", ""), "event_id": str(c.get("event_id", "")),
        "updated": c.get("updated", ""),
        "progress": c.get("progress", 0),
        "start": int((c.get("start_at") or 0) // 1000), "end": int((c.get("end_at") or 0) // 1000),
        "series": [[int(t), int(v)] for (t, v) in series],
        "moe": moe,
        "row": {"cur": _num(row.get("cur")), "speed": _num(row.get("speed")),
                "d1h": _num(row.get("d1h")), "d24h": _num(row.get("d24h")),
                "speed24": _num(row.get("speed24")), "loc": _num(row.get("loc")),
                "offi": _num(row.get("offi")), "err": _num(row.get("err"))},
    }, ensure_ascii=False, default=str)


def archive_list(region="cn"):
    """往期（已结束活动）归档列表：data/archive/{region}_{event}.json"""
    import json
    out = []
    try:
        ad = _pl.archive_dir
        for f in sorted(ad.glob(f"{region}_*.json")):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            out.append({
                "file": f.name, "event_id": d.get("event_id"),
                "name": d.get("name") or "",
                "start_at": d.get("start_at") or 0, "end_at": d.get("end_at") or 0,
                "archived": d.get("archived") or "",
            })
    except Exception:
        pass
    def _eid(x):
        try:
            return int(x.get("event_id") or 0)
        except Exception:
            return 0
    out.sort(key=lambda x: (-_eid(x), -(x.get("end_at") or 0)))
    cur = {}
    try:
        c = _pl._region_cache(region) or {}
        if c.get("event_id"):
            cur = {"event_id": c.get("event_id"), "name": c.get("name") or ""}
    except Exception:
        pass
    return json.dumps({"current": cur, "list": out}, ensure_ascii=False)


def archive_view(region="cn", fname=""):
    """把往期归档转成 cache 同构 JSON（供榜线/追踪页面直接渲染）"""
    import json
    fname = str(fname or "")
    if (not fname.startswith(region + "_") or not fname.endswith(".json")
            or "/" in fname or "\\" in fname):
        raise ValueError("bad archive")
    p = _pl.archive_dir / fname
    d = json.loads(p.read_text(encoding="utf-8"))
    final = d.get("final") or {}
    speeds = d.get("speeds") or {}
    pred = d.get("predictions") or {}
    moe = pred.get("moe") or {}
    items = []
    for k, sc in final.items():
        try:
            rk = int(k)
        except Exception:
            continue
        sp = speeds.get(str(rk), 0)
        if isinstance(sp, dict):
            sp = sp.get("speed", 0)
        mv = moe.get(str(rk)) or 0
        items.append({"rank": rk, "score": sc, "speed": sp or 0, "prediction": mv or 0})
    items.sort(key=lambda x: x["rank"])
    out = {
        "region": d.get("region") or region,
        "event_id": d.get("event_id"),
        "name": d.get("name") or "",
        "start_at": d.get("start_at") or 0,
        "end_at": d.get("end_at") or 0,
        "status": "finished", "progress": 1.0,
        "updated": ("归档 " + (d.get("archived") or "")).strip(),
        "items": items,
        "samples": d.get("samples") or [],
        "last_predictions": pred,
        "finalized": True, "archive": True,
    }
    return json.dumps(out, ensure_ascii=False)


def _collect_one(region):
    """单个区服的抓取（用独立实例，可在子线程里跑）"""
    import traceback, time as _t
    t0 = _t.time()
    try:
        pl = _new_plugin()
        pl._collect_once(region)
        c = pl._region_cache(region) or {}
        ss = c.get("samples") or []
        last = ss[-1].get("ts") if ss else 0
        now = int(_t.time())
        return "%s: event=%s samples=%d last_ts=%s gap=%s %.1fs" % (
            region, c.get("event_id"), len(ss), last,
            (now - last) if last else "-", _t.time() - t0)
    except Exception:
        return "%s: 异常 %s" % (region, traceback.format_exc()[-300:])


def collect_multi(regions="cn,jp,en"):
    """按勾选列表并行抓多个区服：每区服 new 一个独立插件实例，各自写自己的 cache 文件；
    完成后让主实例的缓存失效（下次读自动重新加载最新文件）。"""
    rl = []
    for x in str(regions or "").split(","):
        x = x.strip().lower()
        if x in ("cn", "jp", "en") and x not in rl:
            rl.append(x)
    if not rl:
        return "no region"
    res = {}
    try:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=min(3, len(rl))) as ex:
            futs = {ex.submit(_collect_one, r): r for r in rl}
            for fu in futs:
                r = futs[fu]
                try:
                    res[r] = fu.result()
                except Exception as e:
                    res[r] = "%s: ERR %r" % (r, e)
    except Exception:
        for r in rl:
            res[r] = _collect_one(r)
    try:
        for r in rl:
            _pl.caches.pop(r, None)
        try:
            _pl._tls.cache = None
        except Exception:
            pass
    except Exception:
        pass
    return " | ".join(res.get(r, "") for r in rl)

def target_scores(region="cn", ranks="100"):
    """目标提醒用：返回当前活动 event_id 与指定名次的当前分"""
    import json
    _use(region)
    c = _pl.cache or {}
    items = {int(it.get("rank")): it.get("score", 0) for it in (c.get("items") or [])}
    out = {}
    for x in str(ranks or "").split(","):
        x = x.strip()
        if not x:
            continue
        try:
            rk = int(x)
        except Exception:
            continue
        if rk in items:
            out[x] = items[rk]
    return json.dumps({"event_id": str(c.get("event_id", "")), "scores": out}, ensure_ascii=False)


def _use(region):
    c = _pl._region_cache(region)
    if not c:
        raise ValueError("还没有 %s 的缓存，先点抓取" % region)
    _pl.cache = c
    return c


# ==================== 本地 HTTP server（给 WebView 用） ====================


def plan_html(region="cn"):
    """冲榜规划 html（内嵌数据，WebView loadDataWithBaseURL 用）"""
    _use(region)
    return _pl._build_plan_html()


def _iso_ts(iso):
    try:
        from datetime import datetime
        return int(datetime.strptime(str(iso)[:19], "%Y-%m-%dT%H:%M:%S")
                   .replace(tzinfo=__import__("datetime").timezone.utc).timestamp())
    except Exception:
        return 0


def sk_data(region="cn", rank=100):
    """玩家名片的非图片数据（JSON 字符串），给原生 SkActivity 用"""
    import json
    import time as _t
    rank = int(rank)
    from concurrent.futures import ThreadPoolExecutor
    want_churn = rank <= getattr(_pl, "SK_CHURN_MAX_RANK", 100)
    with ThreadPoolExecutor(2) as ex:
        fl = ex.submit(_pl._sk_latest, region)
        fc = ex.submit(_pl._sk_churn, region) if want_churn else None
        d = fl.result()
        cd = fc.result() if fc else None

    rankings = d.get("rankings") or []
    entry = next((x for x in rankings if x.get("rank") == rank), None)
    if not entry:
        raise ValueError("no data for rank %d" % rank)
    up = entry.get("userProfile") or {}
    uc = entry.get("userCard") or {}

    churn = None
    if want_churn and cd:
        churn = next((x for x in (cd.get("rankings") or [])
                      if x.get("rank") == rank), None)

    out = {
        "region": region, "rank": rank,
        "name": entry.get("name") or "",
        "userId": str(entry.get("userId") or ""),
        "word": (up.get("word") or "").strip(),
        "level": uc.get("level"), "masterRank": uc.get("masterRank"),
        "cardId": uc.get("cardId"),
        "score": entry.get("score"),
        "honors": len(entry.get("profileHonors") or []),
    }
    if churn:
        out.update({
            "growth_1h": churn.get("growth_1h"),
            "churn_1h": churn.get("churn_1h"),
            "churn_20min": churn.get("churn_20min"),
            "churn_48h": churn.get("churn_48h"),
            "hourly": [{"h": x.get("hour"), "c": x.get("count"),
                        "t": _iso_ts(x.get("hour"))}
                       for x in (churn.get("hourly_churn") or [])],
            "recent": [{"t": x.get("t"), "d": x.get("delta")}
                       for x in (churn.get("recent_score_changes") or [])[-30:]],
            "parking": len(churn.get("parking_periods") or []),
        })
        # 全周回网格（user-series + hourly_churn 合并）
        hours = counts = None
        try:
            us = _pl._sk_series(region, entry.get("userId"))
            hours, counts = _pl._sk_hourly(us)
        except Exception:
            pass
        try:
            hours, counts = _pl._sk_hourly_merge(hours, counts, churn.get("hourly_churn"))
        except Exception:
            pass
        if counts:
            out["weeks"] = {
                "hours": [int(h) for h in hours],
                "counts": [int(x) for x in counts],
                "total": int(sum(counts)), "peak": int(max(counts)),
                "n": len(counts),
            }
        # 近 1 小时按分钟分桶
        rsc = churn.get("recent_score_changes") or []
        now_ms = int(_t.time() * 1000)
        t0 = now_ms - 3600000
        buckets = [0] * 60
        tot = 0
        for x in rsc:
            t = x.get("t") or 0
            m = int((t - t0) // 60000)
            if 0 <= m < 60:
                buckets[m] += int(x.get("delta") or 0)
            tot += int(x.get("delta") or 0)
        out["rsc_n"] = len(rsc)
        out["rsc_sum"] = tot
        out["buckets"] = buckets
        out["t0"] = t0
    else:
        line_row = None
        try:
            with _pl._cache_lock:
                _pl.cache = _pl._region_cache(region)
                if _pl.cache.get("event_id") and not _pl.cache.get("empty"):
                    _c, rows = _pl._common()[:2]
                    line_row = next((r for r in rows if r.get("rank") == rank), None)
        except Exception:
            line_row = None
        if line_row:
            out["line"] = {"speed": line_row.get("speed"),
                           "d1h": line_row.get("d1h"),
                           "d24h": line_row.get("d24h")}
    return json.dumps(out, ensure_ascii=False)


def speed_rows(region="cn", mode="speed"):
    """时速/日速 表格数据（复用插件 _row_of）：遍历 cache items 的全部档位（与榜线页一致），返回 JSON 数组"""
    import json
    _use(region)
    c = _pl.cache
    items_list = c.get("items") or []
    items = {i["rank"]: i for i in items_list}
    samples = c.get("samples") or []
    out = []
    for it in items_list:
        rk = it.get("rank")
        if rk is None:
            continue
        r = _pl._row_of(int(rk), items, samples)
        if r:
            out.append(r)
    return json.dumps(out, ensure_ascii=False)
