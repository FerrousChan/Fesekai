"""
世界计划（Project SEKAI）榜线查询

数据源：pjsk.moe 的公开接口（rk.exmeaning.com）
指令：/sks  /时速  /榜线  /skp  /榜线预测   （/cn 前缀等价）

特性：
  · 后台每 10 分钟抓一次，降采样为每小时 1 点
  · 玩家查询只读缓存，不触发网络请求
  · 本地预测 = 末 12 点最小二乘外推
  · 活动结束后整期归档到 data/archive/，供将来做模板
"""
import asyncio
import io
import json
import threading
import math
import os
import time
import urllib.request
from pathlib import Path
from datetime import datetime, timedelta, timezone

from PIL import Image, ImageDraw, ImageFont

from core import Plugin, on_message, MessageEvent

try:
    from loguru import logger
except Exception:  # 兜底
    import logging
    logger = logging.getLogger("PjskBorder")


class PjskBorderPlugin(Plugin):
    name = "榜线查询"
    description = "世界计划活动榜线 / 时速 / 本地预测，数据来自 pjsk.moe"
    version = "3.0.0"
    author = "Minori"

    # ==================== 配置 ====================
    REGIONS = ("cn", "jp", "en")
    REGION = "cn"                      # 默认/兜底
    API_BASE = "https://rk.exmeaning.com/public"      # cn 数据源
    REFERER = "https://pjsk.moe/"

    # jp / en 数据源
    SB_API = "https://api.sekai.best"
    V2_API = "https://rks-n.exmeaning.com/api/public/v2"     # cn 的 v2（含 t1~t100）
    V2_API_ALT = "https://rks-n.pjsk.moe/api/public/v2"      # 备用域名
    SB_REFERER = "https://sekai.best/"
    MASTER_DB = {
        "jp": "https://gh-proxy.com/https://raw.githubusercontent.com/Sekai-World/sekai-master-db-diff/main/events.json",
        "en": "https://gh-proxy.com/https://raw.githubusercontent.com/Sekai-World/sekai-master-db-en-diff/main/events.json",
    }

    COLLECT_INTERVAL = 60              # 秒：服务端每分钟 :57 更新（t100 内精度更高）
    COLLECT_OFFSET = 3                 # 秒：在其后 3 秒抓，即 xx:xx:03
    SAMPLE_MIN_GAP = 3600              # 秒：超过此窗口后降为「每小时 1 点」
    MINUTE_WINDOW = 7 * 24 * 3600      # 整期都按分钟保留（约 10,000 条）               # 秒：最近 2 小时保留每分钟级采样
    PREDICT_POINTS = 24                # 覆盖完整昼夜，避免落在深夜低谷                # 线性外推用的小时级点数（≈ 最近 12 小时）
    PREDICT_MIN_PTS = 4                # 最少点数
    PREDICT_MIN_SPAN = 0.02
    PREDICT_BOOST = 1.0                # 末期加速倍数（1.0 = 关闭；试 1.15 / 1.3 / 1.5）            # 观测进度跨度下限（2%，约 4~5 小时）
    FINALIZE_DELAY_MIN = 10            # 活动结束后，服务端封存排行榜所需时间（分钟）
    MASTER_TTL = 1800                  # jp/en 的 events.json 缓存时长（秒）

    # 背景
    BG_DIR_NAME = "images"             # 手动放图的目录（插件根目录下）
    ADMIN_QQ = "1271880"               # 管理员 QQ（getbg 等管理指令用；群主/管理员也可）
    BG_AUTO_DOWNLOAD = False           # 找不到本地图时是否自动抓 pjsk.moe 的活动背景
    BG_ALPHA = 0.60                    # 压暗强度（0.60 = 透出 40%）
    MASK_ALPHA = 50                    # 表格区蒙版（越小越通透）
    HEAD_MASK_ALPHA = 120              # 标题区渐变的终点
    FOOT_MASK_ALPHA = 150              # 页脚区蒙版（保证署名可读）
    ROW_ALPHA = 0                      # 隔行再叠的淡色（0 = 关闭，无条纹）
    BG_BLUR = 0                        # 高斯模糊半径（0 = 不模糊，最清晰）
    BG_BRIGHT = 1.15                   # 亮度倍率（>1 提亮）
    MAX_SAMPLES = 12000                 # 168h × 60 = 10,080，留余量                 # 单期最多保留的采样点

    SERVER_LABEL = {"cn": "CN", "jp": "JP", "en": "EN"}
    SOURCE_LABEL = {
        "cn": "数据 pjsk.moe · 国服",
        "jp": "数据 sekai.best · 日服",
        "en": "数据 sekai.best · 国际服",
    }

    # 展示的档位（按顺序）
    RANKS_BASE = [50, 100, 200, 300, 400, 500, 1000, 1500,
                  2000, 3000, 4000, 5000, 10000, 30000, 100000]
    RANKS_EXTRA = [1, 10, 20, 30, 40]        # 只有 jp/en 有逐名数据
    RANKS = RANKS_BASE                        # 兜底（cn）

    @classmethod
    def ranks_of(cls, region: str):
        # cn 也有了 t1~t100（v2 API），三区服统一
        return list(cls.RANKS_EXTRA) + list(cls.RANKS_BASE)

    TOP100 = tuple(range(1, 101))     # 采样额外覆盖 1~100 逐名

    @classmethod
    def sample_ranks(cls, region: str):
        """采样集合：展示档位 + 1~100 逐名（表格仍只画 ranks_of）"""
        return sorted(set(cls.ranks_of(region)) | set(cls.TOP100))

    # 指令别名
    # 指令分组：含「预测」的查预测，其余查时速
    ALIASES_PREDICT = ("榜线预测", "skp")
    ALIASES_SPEED = ("时速", "sks", "榜线", "sk线")
    ALIASES_DAY = ("日速", "skd")
    ALIASES = ALIASES_PREDICT + ALIASES_SPEED + ALIASES_DAY
    TRACK_KEYWORD = "追踪"
    SPEED_EWMA_ALPHA = 0.4     # 时速曲线的 EWMA 平滑系数 λ
    TRACK_ALIASES = ("追踪", "ptr")    # 等价写法

    # 字体
    FONT_CN = "C:/Windows/Fonts/msyh.ttc"
    FONT_CN_B = "C:/Windows/Fonts/msyhbd.ttc"
    FONT_NUM = "C:/Windows/Fonts/segoeuib.ttf"

    # ==================== 当前区服缓存（线程隔离）====================
    @property
    def cache(self):
        """当前线程正在处理的区服缓存。

        用 thread-local 隔离：采集线程（executor）与渲染线程（事件循环）
        各自持有独立引用，互不覆盖。
        """
        c = getattr(self._tls, "cache", None)
        if c is None:
            c = (self.caches or {}).get("cn") or {}
            self._tls.cache = c
        return c

    @cache.setter
    def cache(self, v):
        self._tls.cache = v

    # ==================== 生命周期 ====================
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cache_files = {r: self.data_dir / f"cache_{r}.json"
                            for r in self.REGIONS}
        self.archive_dir = self.data_dir / "archive"
        self.archive_dir.mkdir(exist_ok=True)

        # 旧版单文件 cache.json → cn
        old_file = self.data_dir / "cache.json"
        try:
            if old_file.exists() and not self.cache_files["cn"].exists():
                old_file.rename(self.cache_files["cn"])
        except Exception:
            pass

        # 懒加载：启动时不再一次性把三个区服的 cache 都 json.loads（数据大时启动慢）
        self.caches = {}
        self._tls = threading.local()          # 每线程一份「当前区服」引用
        self.cache = {}
        self.cache_file = self.cache_files["cn"]
        self._collect_task = None
        self._bg_mem = {}              # 内存缓存
        self._cache_lock = threading.RLock()   # 采集线程 / 渲染线程互斥
        self._master_cache = {}                # {region: (ts, events)}
        self._sk_mem = {}                      # /sk 的 v2 数据短缓存
        self._unloaded = False                 # on_unload 置 True，采集线程据此提前退出

        # 每用户默认区服
        self.user_pref_file = self.data_dir / "user_region.json"
        self.user_pref = {}
        try:
            if self.user_pref_file.exists():
                self.user_pref = json.loads(
                    self.user_pref_file.read_text(encoding="utf-8")) or {}
        except Exception:
            self.user_pref = {}

    def _free_caches(self):
        """释放占内存的大对象（缓存 dict 等）"""
        try:
            self.caches = {}
            self.cache = {}              # ← 也必须清：它引用着上一次的 region cache（几 MB ~ 几十 MB）
            self._bg_mem = {}
            self._sk_mem = {}
            self._master_cache = {}
            self._honor_tbl = None
            self._card_tbl = None
        except Exception:
            pass

    def _retire_other_instances(self):
        """重载后旧实例可能还活着（框架仍握有引用）→ 主动释放它们的缓存

        实测（memprobe）：反复重载后内存里残留 20 个 PjskBorderPlugin 实例 ~1.4GB。
        """
        try:
            import gc
            cls = type(self)
            _name, _mod = cls.__name__, str(cls.__module__ or "")
            for o in gc.get_objects():
                if o is self:
                    continue
                try:
                    oc = type(o)
                    # 重载后模块会重新 import → 新旧类对象不是同一个 → 只能按「类名 + 模块」认
                    if oc.__name__ != _name or "pjsk_border" not in str(oc.__module__ or ""):
                        continue
                    o._unloaded = True
                    t = getattr(o, "_collect_task", None)
                    if t is not None and not t.done():
                        t.cancel()
                    o._free_caches()
                except Exception:
                    pass
        except Exception:
            logger.debug("[榜线] 旧实例清理失败", exc_info=True)

    async def on_load(self):
        self._retire_other_instances()
        self._collect_task = asyncio.create_task(self._collect_loop())

    async def on_unload(self):
        self._unloaded = True              # 让还在跑的采集线程尽快退出
        t = getattr(self, "_collect_task", None)
        if t is not None and not t.done():
            t.cancel()
            try:
                await t          # 等它真正退出，避免旧协程继续写缓存
            except asyncio.CancelledError:
                pass
            except Exception:
                pass
        self._free_caches()                # 旧实例被框架引用时，内存也能靠这里释放

    # ==================== 缓存读写 ====================
    def _load_cache(self, region: str = "cn") -> dict:
        f = self.cache_files.get(region) if hasattr(self, "cache_files") else self.cache_file
        if not f or not f.exists():
            return {}
        for _ in range(3):
            try:
                return json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                time.sleep(0.05)        # 可能撞上写入 → 稍等重试
        logger.warning(f"[榜线] {region} 缓存读取失败")
        return {}

    def _save_cache(self):
        # 采样数骤降 → 疑似被旧协程/并发写入覆盖，跳过本次
        try:
            sm = self.cache.get("samples") or []
            prev_len = int(self.cache.get("_last_len") or 0)
            if prev_len and len(sm) < prev_len * 0.7:
                logger.warning(
                    f"[榜线] 采样数从 {prev_len} 骤降到 {len(sm)}，"
                    f"疑似并发覆盖，跳过本次写入")
                return
            self.cache["_last_len"] = len(sm)

            # 记录本次的预测快照（活动结束后用来对比谁更准）
            if not self.cache.get("finalized") and sm:
                try:
                    snap_local, snap_moe = {}, {}
                    for it in self.cache.get("items", []):
                        rk = str(it["rank"])
                        lp = self._linear_predict(
                            sm, rk, self.PREDICT_POINTS, self.PREDICT_MIN_PTS)
                        if lp:
                            snap_local[rk] = int(lp)
                        if it.get("prediction"):
                            snap_moe[rk] = int(it["prediction"])
                    if snap_local or snap_moe:
                        prev = self.cache.get("last_predictions") or {}
                        self.cache["last_predictions"] = {
                            "progress": round(float(self.cache.get("progress") or 0), 6),
                            "updated": self.cache.get("updated", ""),
                            "local": snap_local,
                            "moe": snap_moe,
                            "samples": len(sm),
                        }

                        # 追加预测历史，按服务端刷新节奏分两档：
                        #   pred_history     每分钟，只存 t100 内（rank ≤ 100）
                        #   pred_history_5m  每 5 分钟，存全部档位
                        _now = int(time.time())
                        _p_now = round(float(self.cache.get("progress") or 0), 5)

                        _tier_le100 = {str(r) for r in
                                       self.ranks_of(self.cache.get("region") or "cn")
                                       if r <= 100}

                        def _pick(d):
                            # 只留「展示档位」里 ≤100 的（不然每分钟 100 个键 → 文件暴涨）
                            return {k: v for k, v in (d or {}).items()
                                    if k in _tier_le100}

                        _outside = _pick(snap_local)
                        _outside_m = _pick(snap_moe)
                        if _outside or _outside_m:
                            ph = self.cache.get("pred_history")
                            if not isinstance(ph, list):
                                ph = []
                                self.cache["pred_history"] = ph
                            e = {"ts": _now, "p": _p_now}
                            if _outside:
                                e["v"] = _outside
                            if _outside_m:
                                e["m"] = _outside_m
                            ph.append(e)
                            if len(ph) > int(self.MAX_SAMPLES):
                                del ph[:len(ph) - int(self.MAX_SAMPLES)]

                        # 5 分钟槽
                        _ph5 = self.cache.get("pred_history_5m")
                        if not isinstance(_ph5, list):
                            _ph5 = []
                            self.cache["pred_history_5m"] = _ph5
                        _last_slot = (_ph5[-1]["ts"] // 300) if _ph5 else -1
                        if _now // 300 != _last_slot and (snap_local or snap_moe):
                            e5 = {"ts": _now, "p": _p_now}
                            if snap_local:
                                e5["v"] = snap_local
                            if snap_moe:
                                e5["m"] = snap_moe
                            _ph5.append(e5)
                            if len(_ph5) > int(self.MAX_SAMPLES):
                                del _ph5[:len(_ph5) - int(self.MAX_SAMPLES)]
                except Exception:
                    logger.debug("[榜线] 预测快照记录失败", exc_info=True)

            _rg = self.cache.get("region") or "cn"
            _f = self.cache_files.get(_rg, self.cache_file)
            # 原子写：先落 .tmp 再 replace —— 避免「写到一半被读到」
            _tmp = _f.with_suffix(_f.suffix + ".tmp")
            _txt = json.dumps(self.cache, ensure_ascii=False, separators=(",", ":"))
            _tmp.write_text(_txt, encoding="utf-8")
            # WinError 32（杀软/索引占用）→ 重试 3 次；还不行就退化直写
            _ok = False
            for _try in range(3):
                try:
                    os.replace(str(_tmp), str(_f))
                    _ok = True
                    break
                except OSError:
                    time.sleep(0.15)
            if not _ok:
                try:
                    _f.write_text(_txt, encoding="utf-8")
                    logger.warning("[榜线] replace 失败 → 已退化直写缓存")
                except Exception:
                    logger.exception("[榜线] 缓存写入失败")
        except Exception:
            logger.exception("[榜线] 缓存写入失败")

    # ==================== HTTP ====================
    def _get(self, path: str, timeout: int = 20):
        """cn 主 API。Cloudflare 偶发 525（Origin SSL Handshake Error）→ 重试 3 次"""
        import urllib.error
        url = f"{self.API_BASE}{path}"
        last = None
        for attempt in range(3):
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                              "AppleWebKit/537.36 Chrome/120 Safari/537.36",
                "Accept": "application/json, */*",
                "Referer": self.REFERER,
                "Origin": "https://pjsk.moe",
            })
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    return json.loads(r.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                last = e
                if e.code < 500:
                    raise
                time.sleep(1.0 + attempt)
            except Exception as e:
                last = e
                time.sleep(1.0 + attempt)
        raise last

    # ==================== 多区服数据源 ====================
    def _v2_get(self, region: str, path: str, timeout: int = 25):
        """v2 接口：{base}/{region}/{path}（两域名 × 2 轮，防偶发 525）"""
        last = None
        for attempt in range(2):
            for base in (self.V2_API, self.V2_API_ALT):
                try:
                    req = urllib.request.Request(f"{base}/{region}/{path}", headers={
                        "User-Agent": "Mozilla/5.0 Chrome/120",
                        "Accept": "application/json, */*",
                        "Referer": self.REFERER,
                    })
                    with urllib.request.urlopen(req, timeout=timeout) as r:
                        return json.loads(r.read().decode("utf-8"))
                except Exception as e:
                    last = e
            if attempt == 0:
                time.sleep(1.0)
        raise last or RuntimeError("v2 get failed")

    def _v2_latest(self, region: str = "cn", timeout: int = 20):
        """v2 实时榜（含 t1~t100 逐名，但没有预测）"""
        return self._v2_get(region, "latest", timeout)

    def _sb_get(self, path: str, region: str = "jp", timeout: int = 25):
        """api.sekai.best 请求。region 走 query 参数（header 对被忽略）"""
        sep = "&" if "?" in path else "?"
        url = f"{self.SB_API}{path}{sep}region={region}"
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                          "AppleWebKit/537.36 Chrome/120 Safari/537.36",
            "Accept": "application/json, */*",
            "Referer": self.SB_REFERER,
        })
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def _master_events(self, region: str, force: bool = False):
        """jp/en 活动列表（sekai-world master db，走 gh-proxy 镜像）

        文件很大（jp 2.9MB / en 2.4MB），不能每分钟拉一次。
        按 MASTER_TTL 缓存；需要立刻刷新时传 force=True。
        """
        url = self.MASTER_DB.get(region)
        if not url:
            return []
        now = time.time()
        hit = self._master_cache.get(region)
        if hit and not force and (now - hit[0] < float(self.MASTER_TTL)):
            return hit[1]
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 Chrome/120", "Accept": "*/*"})
        with urllib.request.urlopen(req, timeout=40) as r:
            evs = json.loads(r.read().decode("utf-8"))
        self._master_cache[region] = (now, evs)
        logger.info(f"[榜线] {region} events.json 已刷新（{len(evs)} 个活动）")
        return evs

    def _fetch_events(self, region: str):
        """统一返回 [{'id','name','start_at','end_at','status'}...]"""
        if region == "cn":
            evs = self._get(f"/events?region={self.REGION}")
            out = []
            for e in evs:
                out.append({
                    "id": e.get("event_id") or e.get("id"),
                    "name": e.get("name") or "",
                    "start_at": e.get("start_at") or e.get("startAt"),
                    "end_at": e.get("end_at") or e.get("endAt") or e.get("aggregateAt"),
                    "status": e.get("status"),
                })
            return out

        def _build(evs):
            now_ms = time.time() * 1000
            res = []
            for e in evs:
                st = e.get("startAt")
                ed = e.get("aggregateAt")
                if st is None or ed is None:
                    continue
                res.append({
                    "id": e.get("id"),
                    "name": e.get("name") or "",
                    "start_at": st,
                    "end_at": ed,
                    "status": ("active" if st <= now_ms <= ed
                               else ("ended" if now_ms > ed else "future")),
                })
            return res

        out = _build(self._master_events(region))
        if not any(e["status"] == "active" for e in out):
            # 可能刚切期 → 强制刷一次再判断
            try:
                out = _build(self._master_events(region, force=True))
            except Exception:
                pass
        return out

    def _fetch_items(self, region: str, eid: int):
        """当前各档位的分数 → [{'rank','score','prediction'}]"""
        want = set(self.sample_ranks(region))

        # ① v2 API → 榜线分数（三服都是 1~100 逐名 + 整档）+ 时间
        rl, ts_ms = None, None
        try:
            V2 = self._v2_latest(region)
            if V2.get("event_id") == eid:
                rl = V2.get("rankings") or []
                ts_ms = V2.get("updated_at")
        except Exception as e:
            logger.debug(f"[榜线] {region} v2 latest 失败: {type(e).__name__}: {e}")

        # ② 预测：只有 cn 有 MoeSekai（原 API）；jp/en 恒为 0
        pred, updated_at, L = {}, None, {}
        if region == "cn":
            try:
                L = self._get(f"/event/{eid}/latest?region={self.REGION}")
            except Exception as e:
                logger.warning(f"[榜线] cn 预测源获取失败: {type(e).__name__}: {e}")
            pred = {it["rank"]: (it.get("prediction") or 0)
                    for it in (L.get("items") or [])}
            updated_at = L.get("updated_at")

        if ts_ms:
            try:
                updated_at = datetime.fromtimestamp(
                    ts_ms / 1000, tz=timezone.utc
                ).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
            except Exception:
                pass

        if rl:
            items = [{"rank": x["rank"], "score": int(x["score"]),
                      "prediction": pred.get(x["rank"], 0)}
                     for x in rl if x.get("rank") in want]
            items.sort(key=lambda x: x["rank"])
            if items:
                return items, updated_at

        # ---- 兜底：v2 挂了 ----
        if region == "cn":                       # 原 API 17 档（含预测）
            return ([{"rank": it["rank"], "score": it["score"],
                      "prediction": it.get("prediction") or 0}
                     for it in (L.get("items") or [])],
                    L.get("updated_at"))

        d = self._sb_get("/event/live", region)  # jp/en：api.sekai.best
        er = d.get("data", {}).get("eventRankings") or []
        out, ts = [], None
        for it in er:
            if it.get("eventId") != eid:
                continue
            if it.get("rank") not in want:
                continue
            out.append({"rank": it["rank"], "score": int(it["score"]),
                        "prediction": 0})
            ts = it.get("timestamp") or ts
        out.sort(key=lambda x: x["rank"])
        return out, ts
    def _fetch_history(self, region: str, eid: int, rank: int):
        """整期曲线（30 分钟粒度），用于回填历史采样"""
        if region == "cn":
            return []
        try:
            d = self._sb_get(f"/event/{eid}/rankings/graph?rank={rank}", region)
            return d.get("data", {}).get("eventRankings") or []
        except Exception:
            return []

    @staticmethod
    def _parse_dt(iso: str):
        """解析服务端的 ISO 时间，返回带时区的 datetime（失败返回 None）"""
        if not iso:
            return None
        try:
            s = iso.replace("Z", "+00:00")
            if "." in s:
                head, tail = s.split(".", 1)
                tz = ""
                for i, ch in enumerate(tail):
                    if ch in "+-":
                        tz = tail[i:]
                        break
                s = head + (tz or "+00:00")
            dt = datetime.fromisoformat(s)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except Exception:
            return None

    # 各区服显示时区
    REGION_TZ = {"cn": 8, "jp": 9, "en": None}      # en 需按夏令时判断

    @staticmethod
    def _us_pacific_offset(dt_utc: datetime) -> int:
        """美国太平洋时区偏移：夏令时 -7，冬令时 -8"""
        try:
            y = dt_utc.year
            # 3 月第二个周日 10:00 UTC 开始
            mar1 = datetime(y, 3, 1, tzinfo=timezone.utc)
            first_sun = mar1 + timedelta(days=(6 - mar1.weekday()) % 7)
            dst_start = first_sun + timedelta(days=7, hours=10)
            # 11 月第一个周日 09:00 UTC 结束
            nov1 = datetime(y, 11, 1, tzinfo=timezone.utc)
            first_sun_nov = nov1 + timedelta(days=(6 - nov1.weekday()) % 7)
            dst_end = first_sun_nov + timedelta(hours=9)
            return -7 if dst_start <= dt_utc < dst_end else -8
        except Exception:
            return -8

    @classmethod
    def _tz_of(cls, region: str, dt_utc: datetime = None):
        """返回该区服的时区；en 依时间自动判断夏令时"""
        r = (region or "cn").lower()
        if r == "en":
            base = dt_utc or datetime.now(timezone.utc)
            off = cls._us_pacific_offset(base.astimezone(timezone.utc))
            return timezone(timedelta(hours=off))
        return timezone(timedelta(hours=cls.REGION_TZ.get(r, 8)))

    @classmethod
    def _tz_label(cls, region: str, dt_utc: datetime = None) -> str:
        r = (region or "cn").lower()
        if r == "en":
            base = dt_utc or datetime.now(timezone.utc)
            off = cls._us_pacific_offset(base.astimezone(timezone.utc))
            return f"UTC{off:+d}"
        h = cls.REGION_TZ.get(r, 8)
        return f"UTC{h:+d}"

    @classmethod
    def _fmt_time(cls, iso: str, region: str = "cn") -> str:
        """服务端给的是 UTC，按区服本地时间显示"""
        if not iso:
            dt = datetime.now(timezone.utc)
            return dt.astimezone(cls._tz_of(region, dt)).strftime("%m-%d %H:%M")
        try:
            s = iso.replace("Z", "+00:00")
            if "." in s:
                head, tail = s.split(".", 1)
                tz = ""
                for i, ch in enumerate(tail):
                    if ch in "+-":
                        tz = tail[i:]
                        break
                s = head + (tz or "+00:00")
            dt = datetime.fromisoformat(s)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(cls._tz_of(region, dt)).strftime("%m-%d %H:%M")
        except Exception:
            return iso[:16].replace("T", " ")

    def _get_bytes(self, url: str, timeout: int = 25) -> bytes:
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                          "AppleWebKit/537.36 Chrome/120 Safari/537.36",
            "Referer": self.REFERER,
        })
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()

    # ==================== 采集循环 ====================
    async def _collect_loop(self):
        """后台循环：每分钟 :03 抓一次，遍历所有区服"""
        loop = asyncio.get_event_loop()

        async def _round():
            for r in self.REGIONS:
                if self._unloaded:
                    return
                try:
                    await loop.run_in_executor(None, self._collect_once, r)
                except Exception as e:
                    logger.warning(f"[榜线] {r} 采集失败: {type(e).__name__}: {e}")

        await _round()                      # 启动立刻跑一轮

        while True:
            try:
                now = time.time()
                step = int(self.COLLECT_INTERVAL)
                target = (int(now // step) + 1) * step + int(self.COLLECT_OFFSET)
                wait = target - now
                if wait < 5:
                    wait = step
                await asyncio.sleep(wait)
                await _round()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.warning(f"[榜线] 采集失败: {type(e).__name__}: {e}")
                await asyncio.sleep(30)

    def _collect_once(self, region: str = "cn"):
        """同步抓取：活动列表 → 当前活动 → 采样 + 时速 → 写缓存

        ★ 网络抓取全部放在锁外（可能好几秒），锁内只做「合并 + 写盘」（<0.5s）。
          这样用户的时速 / 预测查询不会再被采集线程长时间堵住。
        """
        if self._unloaded:
            return
        try:
            evs = self._fetch_events(region)
        except Exception as e:
            logger.warning(f"[榜线] {region} 活动列表抓取失败: {type(e).__name__}: {e}")
            return
        active = [e for e in evs if e.get("status") == "active"]
        ev = active[0] if active else None

        items, updated_at, pre_tl = None, None, None
        if ev is not None:
            eid = ev["id"]
            try:
                items, updated_at = self._fetch_items(region, eid)
            except Exception as e:
                logger.warning(f"[榜线] {region} {eid} 榜线抓取失败: {type(e).__name__}: {e}")
                return
            if not items:
                logger.info(f"[榜线] {region} {eid} 暂无榜线数据")
                return
            if region == "cn":                       # timeline 也在锁外抓
                try:
                    tl = self._get(f"/event/{eid}/timeline?region={self.REGION}")
                    pre_tl = tl.get("timeline") or []
                except Exception:
                    pre_tl = None

        fin = None
        if ev is None:
            fin = self._prefetch_finalize(region)      # 活动结束：抓最终榜线（也在锁外）

        with self._cache_lock:
            self._collect_apply(region, ev, items, updated_at, pre_tl, fin)

    def _prefetch_finalize(self, region: str = "cn"):
        """锁外：活动已结束且尚未 finalized → 尝试抓封存后的最终榜线"""
        c = self._region_cache(region)
        eid, end_at = c.get("event_id"), c.get("end_at") or 0
        if not eid or not end_at or c.get("finalized"):
            return None
        try:
            items, updated_at = self._fetch_items(region, eid)
        except Exception as e:
            logger.warning(f"[榜线] {region} 补抓最终值失败: {type(e).__name__}: {e}")
            return None
        if not items:
            return None
        ut = self._parse_dt(updated_at)
        if not ut:
            return None
        # 用「现在 - 结束时间」判断封存：cn 结束后回退旧 API，updated_at 会定在结束那一刻
        lag_min = (time.time() * 1000 - end_at) / 60000
        need = float(getattr(self, "FINALIZE_DELAY_MIN", 10))
        if lag_min < need:
            logger.info(f"[榜线] {region} 活动 {eid} 刚结束（{lag_min:.0f} 分钟），"
                        f"榜单尚未封存完成，稍后重试")
            return None
        return {"eid": eid, "items": items, "lag_min": lag_min}

    def _collect_apply(self, region, ev, items, updated_at, pre_tl=None, fin=None):
        """锁内：把已经抓好的数据合并进 cache 并写盘（不再抓网络）"""
        self.cache = self._region_cache(region)

        if ev is None:                       # 没有 active 活动
            old_id = self.cache.get("event_id")
            if old_id:
                _changed = False
                if not self.cache.get("finalized") and fin:
                    _old = {it["rank"]: it for it in (self.cache.get("items") or [])}
                    for it in fin.get("items") or []:
                        _o = _old.get(it["rank"]) or {}
                        _old[it["rank"]] = {
                            "rank": it["rank"], "score": it["score"],
                            "prediction": it.get("prediction") or _o.get("prediction") or 0,
                            "speed": _o.get("speed", 0)}
                    self.cache["items"] = [_old[k] for k in sorted(_old)]
                    self.cache["finalized"] = True
                    logger.info(f"[榜线] {region} 活动 {old_id} 最终榜线已获取"
                                f"（结束后 {fin.get('lag_min', 0):.0f} 分钟）")
                    self._archive(old_id, region, force=True)
                    _changed = True
                if not self.cache.get("stale"):
                    self.cache["stale"] = True
                    self.cache["updated"] = datetime.now().strftime("%Y-%m-%d %H:%M")
                    _changed = True
                # ★ 活动结束后不再写盘：只有「首次变 stale / 刚 finalize」那两次才写
                if _changed:
                    self._save_cache()
            else:
                self.caches[region] = {"region": region, "empty": True,
                                       "updated": datetime.now().strftime("%Y-%m-%d %H:%M")}
                self.cache = self.caches[region]
                self._save_cache()
            return

        eid = ev["id"]

        # 活动切换 → 归档旧数据 + 清空缓存
        old_id = self.cache.get("event_id")
        if old_id and old_id != eid:
            if not self.cache.get("finalized"):
                if self._try_finalize(old_id, region):
                    self._archive(old_id, region, force=True)
            self._archive(old_id, region)
            self._clear_bg_cache(old_id, region)
            self.caches[region] = {}
            self.cache = self.caches[region]
            logger.info(f"[榜线] {region} 活动切换 {old_id} → {eid}，已归档旧数据")

        # 进度
        progress = 0.0
        try:
            ut = self._parse_dt(updated_at)
            if ut:
                ms = ut.timestamp() * 1000
                span = ev["end_at"] - ev["start_at"]
                if span > 0:
                    progress = min(1.0, max(0.0, (ms - ev["start_at"]) / span))
        except Exception:
            progress = float(self.cache.get("progress") or 0)

        now_ts = int(time.time())
        row = {"p": round(float(progress), 6), "ts": now_ts,
               "s": {str(it["rank"]): int(it["score"]) for it in items if it.get("score")}}
        prev = self.cache.get("samples") or []

        if region == "cn":
            if pre_tl is not None:
                try:
                    prev = self._backfill_from_timeline(prev, pre_tl)
                except Exception:
                    pass
        else:
            try:
                prev = self._backfill_from_graph(prev, region, eid,
                                                 ev["start_at"], ev["end_at"])
            except Exception:
                pass

        slim = self._merge_samples(prev, row, now_ts)

        total_h = (ev["end_at"] - ev["start_at"]) / 3600000
        speeds = {}
        for it in items:
            rk = str(it["rank"])
            speeds[rk] = self._speed_now(slim, rk)

        # 重建 cache 前先保住「预测历史」——否则每轮采集都会把它清空
        _prev_ph = self.cache.get("pred_history") or []
        _prev_ph5 = self.cache.get("pred_history_5m") or []

        self.caches[region] = {
            "region": region,
            "event_id": eid,
            "name": ev.get("name") or "",
            "start_at": ev["start_at"],
            "end_at": ev["end_at"],
            "status": ev.get("status"),
            "progress": round(float(progress), 6),
            "updated": self._fmt_time(updated_at, region),
            "items": [{"rank": it["rank"],
                       "score": it["score"],
                       "prediction": it.get("prediction") or 0,
                       "speed": speeds.get(str(it["rank"]), 0)}
                      for it in items],
            "samples": slim,
            "pred_history": _prev_ph,
            "pred_history_5m": _prev_ph5,
        }
        self.cache = self.caches[region]
        self._save_cache()
        logger.info(f"[榜线] {region} 已采集 event {eid}：{len(items)} 档 / {len(slim)} 采样点")


    def _try_finalize(self, eid: int, region: str = "cn") -> bool:
        """活动结束后尝试拿最终榜线（需要等排行榜封存约 10 分钟）"""
        self.cache = self._region_cache(region)
        end_at = self.cache.get("end_at") or 0
        if not end_at:
            return False
        try:
            items, updated_at = self._fetch_items(region, eid)
        except Exception as e:
            logger.warning(f"[榜线] {region} 补抓最终值失败: {type(e).__name__}: {e}")
            return False
        if not items:
            return False
        ut = self._parse_dt(updated_at)
        if not ut:
            return False

        lag_min = (time.time() * 1000 - end_at) / 60000
        need = float(getattr(self, "FINALIZE_DELAY_MIN", 10))
        if lag_min < need:
            logger.info(f"[榜线] {region} 活动 {eid} 刚结束（{lag_min:.0f} 分钟），"
                        f"榜单尚未封存完成，稍后重试")
            return False

        self.cache["items"] = [
            {"rank": it["rank"], "score": it["score"],
             "prediction": it.get("prediction") or 0, "speed": 0}
            for it in items]
        self.cache["finalized"] = True
        logger.info(f"[榜线] {region} 活动 {eid} 最终榜线已获取（结束后 {lag_min:.0f} 分钟）")
        return True

    def _delta_1h(self, samples, rank_key):
        """近 1 小时的实际增量（绝对量，不做斜率推算）"""
        return self._delta_hours(samples, rank_key, 1)

    def _delta_hours(self, samples, rank_key, hours: float = 1):
        """近 N 小时的实际增量（按实际时间跨度折算；数据不足/缺口过大 → None）"""
        if not samples:
            return None
        now_ts = now_v = None
        for s in reversed(samples):
            v = (s.get("s") or {}).get(rank_key)
            if v:
                now_ts, now_v = (s.get("ts") or 0), v
                break
        if not now_ts or now_v is None:
            return None
        window = int(hours * 3600)
        cut = now_ts - window
        base_ts = base = None
        for s in reversed(samples):
            ts = s.get("ts") or 0
            if ts > cut:
                continue
            v = (s.get("s") or {}).get(rank_key)
            if v:
                base_ts, base = ts, v
                break
        if base is None or base_ts is None:
            return None
        span = now_ts - base_ts
        if span <= 0:
            return None
        if span > window * 2:
            return None          # 中间采样缺口太大 → 数据不足
        return int((now_v - base) * window / span)

    def _speed_now(self, samples, rank_key):
        """15min×4 时速：按「实际时间跨度」折算成年化时速（delta / span × 3600）

        数据不足时返回 None（App 显示「数据不足」）：
          · 最新样本已过期（距现在 > 15 分钟）
          · 没有 ≥15 分钟前的基准样本
          · 基准与最新样本间隔过大（> 2 小时，中间有采样缺口）
        """
        try:
            if not samples:
                return None
            now_ts = now_v = None
            for s in reversed(samples):
                v = (s.get("s") or {}).get(rank_key)
                if v:
                    now_ts, now_v = s.get("ts") or 0, v
                    break
            if not now_ts or now_v is None:
                return None
            if time.time() - now_ts > 900:
                return None
            cut = now_ts - 900
            base_ts = base = None
            for s in reversed(samples):
                ts = s.get("ts") or 0
                if ts > cut:
                    continue
                v = (s.get("s") or {}).get(rank_key)
                if v:
                    base_ts, base = ts, v
                    break
            if base is None or base_ts is None:
                return None
            span = now_ts - base_ts
            if span > 7200:
                return None
            if span <= 0:
                return None
            return int((now_v - base) * 3600.0 / span)
        except Exception:
            return None

    def _backfill_from_timeline(self, prev, timeline):
        """用 timeline 的小时级历史补全 samples 的前段。

        timeline 每次都返回整期曲线，所以每次采集都做一次合并即可，
        不必区分「首次」和「后续」——缓存被破坏/降级后也能自动补回来。
        """
        if not prev:
            prev = []

        # 已有 6 小时以上历史就不用再补
        if prev:
            span = max(s.get("ts") or 0 for s in prev) - min(s.get("ts") or 0 for s in prev)
            if span > 6 * 3600:
                return prev

        earliest = min((s.get("ts") or 0) for s in prev) if prev else float("inf")
        added = 0
        for s in timeline:
            p_ = s.get("progress")
            if p_ is None:
                continue
            dt = self._parse_dt(s.get("collect_time") or "")
            ts = int(dt.timestamp()) if dt else 0
            if not ts or ts >= earliest:
                continue          # 已有更新的采样覆盖这段
            prev.append({
                "p": round(float(p_), 6),
                "ts": ts,
                "s": {str(it["rank"]): int(it["score"])
                      for it in s.get("items", []) if it.get("score")},
            })
            added += 1

        if added:
            prev.sort(key=lambda x: x.get("ts") or 0)
            logger.info(f"[榜线] 已从 timeline 补全 {added} 条历史采样")
        return prev

    def _backfill_from_graph(self, prev, region, eid, start_at, end_at):
        """用 sekai.best 的 graph（30 分钟粒度）回填 jp/en 历史。

        已有足够采样时直接返回，避免每分钟都拉 15 次。
        """
        if prev and (self.cache.get("graph_backfilled") or len(prev) >= 100):
            return prev
        self.cache["graph_backfilled"] = True
        ts_map = {}
        ranks = list(self.ranks_of(region))

        def _one(rk):
            try:
                return rk, self._fetch_history(region, eid, rk) or []
            except Exception:
                return rk, []

        results = []
        if len(ranks) > 1:
            try:
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=min(8, len(ranks))) as ex:
                    results = list(ex.map(_one, ranks))
            except Exception:
                results = [_one(rk) for rk in ranks]
        else:
            results = [_one(rk) for rk in ranks]

        for rk, g in results:
            for it in g:
                dt = self._parse_dt(it.get("timestamp") or "")
                if not dt:
                    continue
                t = int(dt.timestamp())
                # 只接受落在本期活动时间内的点
                # （sekai.best 的 graph 对非 jp 区服会返回同 id 的历史活动数据）
                if not (start_at / 1000 <= t <= end_at / 1000 + 3600):
                    continue
                try:
                    ts_map.setdefault(t, {})[str(rk)] = int(it["score"])
                except Exception:
                    pass
        if not ts_map:
            return prev
        span = end_at - start_at
        out = []
        for t in sorted(ts_map):
            p_ = min(1.0, max(0.0, (t * 1000 - start_at) / span)) if span > 0 else 0.0
            out.append({"p": round(p_, 6), "ts": t, "s": ts_map[t]})
        by_ts = {s["ts"]: s for s in out}
        for s in prev:                       # 自己的采样更精确，优先
            by_ts[s["ts"]] = s
        merged = [by_ts[k] for k in sorted(by_ts)]
        logger.info(f"[榜线] {region} 已从 graph 回填历史 {len(out)} 点")
        return merged

    def _merge_samples(self, old, row, now_ts):
        """追加一条采样并按窗口分层：
             近 MINUTE_WINDOW 秒 → 每分钟保留
             更早              → 每小时只留最后一条
        """
        if old and (now_ts - old[-1].get("ts", 0)) < 55:
            old = old[:-1]              # 同一分钟内重复采集 → 覆盖
        seq = old + [row]

        window = int(self.MINUTE_WINDOW)
        recent, seen_hour, older = [], set(), []
        for s in reversed(seq):
            ts = s.get("ts")
            if ts is None:
                continue
            if now_ts - ts <= window:
                recent.append(s)
            else:
                h = ts // 3600
                if h not in seen_hour:
                    seen_hour.add(h)
                    older.append(s)
        recent.reverse()
        older.reverse()
        out = older + recent
        if len(out) > int(self.MAX_SAMPLES):
            out = out[-int(self.MAX_SAMPLES):]
        return out

    def _archive(self, eid: int, region: str = "cn", force: bool = False):
        """把某一期完整曲线归档，供将来做模板。"""
        self.cache = self._region_cache(region)
        out = self.archive_dir / f"{region}_{eid}.json"
        if out.exists() and not force:
            return
        try:
            data = {
                "event_id": eid,
                "region": region,
                "name": self.cache.get("name"),
                "start_at": self.cache.get("start_at"),
                "end_at": self.cache.get("end_at"),
                "samples": self.cache.get("samples", []),
                "final": {str(i["rank"]): i["score"]
                          for i in self.cache.get("items", [])},
                "predictions": self.cache.get("last_predictions") or {},
                "speeds": self._archive_speeds(),
                "finalized": bool(self.cache.get("finalized")),
                "archived": datetime.now().strftime("%Y-%m-%d %H:%M"),
            }
            out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")),
                           encoding="utf-8")
            logger.info(f"[榜线] 已归档 event {eid}")
        except Exception:
            logger.exception("[榜线] 归档失败")

    def _archive_speeds(self):
        """归档时把各档位「最后一刻」的时速算出来存下"""
        out = {}
        try:
            sm = self.cache.get("samples") or []
            if not sm:
                return out
            start = self.cache.get("start_at") or 0
            end = self.cache.get("end_at") or 0
            total_h = (end - start) / 3600000
            if total_h <= 0:
                return out
            for it in self.cache.get("items", []):
                rk = str(it["rank"])
                ph = self._speed_now(sm, rk)
                if ph:
                    out[rk] = int(ph)
        except Exception:
            logger.debug("[榜线] 归档时速计算失败", exc_info=True)
        return out

    # ==================== 预测 ====================
    # ==================== 活动背景 ====================
    def _fetch_bg_bytes(self, event_id: int):
        """从 pjsk.moe 活动页找出背景图地址并抓回字节；失败返回 None"""
        import re as _re
        try:
            html = self._get_bytes(
                f"https://pjsk.moe/zh-cn/events/{event_id}").decode("utf-8", errors="ignore")
        except Exception as e:
            logger.warning(f"[榜线] 活动页读取失败: {e}")
            return None

        m = _re.search(r'https://storage\.pjsk\.moe/[^"\'\s]+/screen/bg\.webp', html)
        if not m:
            logger.warning(f"[榜线] 活动 {event_id} 未找到背景图地址")
            return None

        url = m.group(0)
        cands = [url]
        if "sekai-cn-assets" in url:          # 活动页给的是 cn 桶；日服活动可能只有 jp/en 桶
            cands.append(url.replace("sekai-cn-assets", "sekai-jp-assets"))
            cands.append(url.replace("sekai-cn-assets", "sekai-en-assets"))
        for u in cands:
            try:
                return self._get_bytes(u)
            except Exception as e:
                logger.debug(f"[榜线] 背景地址尝试失败 {u}: {e}")
                continue
        logger.warning(f"[榜线] 背景下载失败: 活动 {event_id}")
        return None

    def _download_bg(self, event_id: int) -> bool:
        """从 pjsk.moe 活动页找出背景图地址并下载，缓存到 data/bg/{id}.webp"""
        out = self.data_dir / "bg" / f"{event_id}.webp"
        if out.exists():
            return True
        data = self._fetch_bg_bytes(event_id)
        if not data:
            return False
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
            logger.info(f"[榜线] 已缓存活动背景 {event_id}（{len(data)//1024} KB）")
            return True
        except Exception as e:
            logger.warning(f"[榜线] 背景下载失败: {e}")
            return False

    # 角色 id → 猜卡面题库的角色文件夹名（中文全名）
    CHAR_ID_NAME = {
        1: "星乃一歌", 2: "天马咲希", 3: "望月穗波", 4: "日野森志步", 5: "花里实乃理",
        6: "桐谷遥", 7: "桃井爱莉", 8: "日野森雫", 9: "小豆泽心羽", 10: "白石杏",
        11: "东云彰人", 12: "青柳冬弥", 13: "天马司", 14: "凤笑梦", 15: "草薙宁宁",
        16: "神代类", 17: "宵崎奏", 18: "朝比奈真冬", 19: "东云绘名", 20: "晓山瑞希",
        21: "初音未来", 22: "镜音铃", 23: "镜音连", 24: "巡音流歌", 25: "MEIKO", 26: "KAITO",
    }
    CARD_ART_DIR = ""          # 留空 = 同级 Entertainment/images/char_guess（猜卡面题库）

    def _card_art_dir(self) -> Path:
        p = str(getattr(self, "CARD_ART_DIR", "") or "")
        if p:
            return Path(p)
        return Path(self.plugin_dir).parent / "Entertainment" / "images" / "char_guess"

    def _local_card_ids(self) -> set:
        """猜卡面题库里已有的卡（asset → cardId）"""
        try:
            asset2id = {str(v[0]): int(k) for k, v in self._card_table().items() if str(k).isdigit()}
            ids = set()
            for p in self._card_art_dir().glob("*/*.webp"):
                n = p.stem
                for suf in ("_normal", "_after"):
                    if n.endswith(suf):
                        a = n[:-len(suf)]
                        if a in asset2id:
                            ids.add(asset2id[a])
                        break
            return ids
        except Exception:
            return set()

    def _fetch_card_bytes(self, asset: str, urlkind: str):
        for rg in ("jp", "cn", "en"):
            url = f"{self._honor_asset_base(rg)}/character/member/{asset}/{urlkind}.webp"
            try:
                return self._get_bytes(url)
            except Exception:
                continue
        return None

    @on_message(message_type="group", keywords=["getcard"])
    async def cmd_getcard(self, event: MessageEvent):
        """/getcard [卡ID] [t] → 仅管理员
        不带参数：把题库同步到最新（缺的「最新卡面」抓下来）→ 回「本地已经是最新卡面库」/「已获取 x 张最新卡面」
        带 ID  ：抓这一张 → 存进 猜卡面题库/角色文件夹/{asset}_{normal|after}.webp"""
        if str(getattr(event, "user_id", "")) != str(getattr(self, "ADMIN_QQ", "")):
            return
        import re as _re
        raw = (getattr(event, "raw_message", "") or "").strip().lstrip("/／").strip()
        m = _re.fullmatch(r"getcard(?:\s+(\d+))?(?:\s+(t|train|觉醒))?", raw, _re.I)
        if not m:
            return
        tbl = self._card_table()

        def _ok(row):
            return str(row[2] if len(row) > 2 else "") not in ("rarity_1", "rarity_2")

        # ---- 带 ID：单张 ----
        if m.group(1):
            cid = int(m.group(1))
            row = tbl.get(str(cid))
            if row is None:
                await self._reply(event.group_id, f" 没有 {cid} 这张卡～", at=event.user_id, mid=event.message_id)
                return
            if not _ok(row):
                await self._reply(event.group_id, f" 卡 #{cid} 是 1/2 星，跳过～",
                                  at=event.user_id, mid=event.message_id)
                return
            asset = row[0]
            try:
                char_id = int(row[1])
            except Exception:
                char_id = 0
            name = self.CHAR_ID_NAME.get(char_id) or f"char{char_id}"
            suffix = "after" if m.group(2) else "normal"
            urlkind = "card_after_training" if m.group(2) else "card_normal"
            out = self._card_art_dir() / name / f"{asset}_{suffix}.webp"
            data, used = None, ""
            if out.exists():
                try:
                    data = out.read_bytes(); used = "本地"
                except Exception:
                    data = None
            if not data:
                data = self._fetch_card_bytes(asset, urlkind)
                used = "网络" if data else ""
            if not data:
                await self._reply(event.group_id, f" 卡面下载失败（{cid} · {asset} · {suffix}）",
                                  at=event.user_id, mid=event.message_id)
                return
            try:
                out.parent.mkdir(parents=True, exist_ok=True)
                if used != "本地":
                    out.write_bytes(data)
            except Exception as e:
                logger.warning(f"[榜线] 卡面保存失败: {e}")
            src = "已缓存" if used == "本地" else "已下载"
            caption = f" 卡面 #{cid} · {name} · {asset}_{suffix} · {src}（{len(data)//1024} KB）"
            try:
                comps = [{"type": "reply", "data": {"id": str(event.message_id)}},
                         {"type": "text", "data": {"text": caption}},
                         {"type": "image", "data": {"file": "file:///" + str(out).replace("\\", "/")}}]
                await self.bot.api.send_group_msg(event.group_id, comps)
            except Exception:
                await self._reply(event.group_id, caption, at=event.user_id, mid=event.message_id)
            return

        # ---- 不带参数：把题库同步到最新 ----
        local_ids = self._local_card_ids()
        top = max(local_ids) if local_ids else 0
        newer = [(int(k), v) for k, v in tbl.items()
                 if str(k).isdigit() and _ok(v) and int(k) > top]
        if not newer:
            await self._reply(event.group_id, " 本地已经是最新卡面库", at=event.user_id, mid=event.message_id)
            return
        got = 0
        for cid, row in sorted(newer):
            asset = row[0]
            try:
                char_id = int(row[1])
            except Exception:
                char_id = 0
            name = self.CHAR_ID_NAME.get(char_id) or f"char{char_id}"
            saved_any = False
            for suffix, urlkind in (("normal", "card_normal"), ("after", "card_after_training")):
                out = self._card_art_dir() / name / f"{asset}_{suffix}.webp"
                if out.exists():
                    continue
                data = self._fetch_card_bytes(asset, urlkind)
                if not data:
                    continue
                try:
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(data)
                    saved_any = True
                except Exception as e:
                    logger.warning(f"[榜线] 卡面保存失败: {e}")
            if saved_any:
                got += 1
        if got <= 0:
            await self._reply(event.group_id, " 最新卡面下载失败～", at=event.user_id, mid=event.message_id)
            return
        await self._reply(event.group_id, f" 已获取 {got} 张最新卡面", at=event.user_id, mid=event.message_id)

    @on_message(message_type="group", keywords=["getbg"])
    async def cmd_getbg(self, event: MessageEvent):
        """/getbg → 仅管理员：按日服当前活动抓背景图 → images/{id}.webp"""
        if str(getattr(event, "user_id", "")) != str(getattr(self, "ADMIN_QQ", "")):
            return
        raw = (getattr(event, "raw_message", "") or "").strip().lstrip("/／").strip()
        if raw.lower() != "getbg":
            return
        eid = (self.caches.get("jp") or {}).get("event_id")
        if not eid:
            await self._reply(event.group_id, " 日服没有活动数据～", at=event.user_id, mid=event.message_id)
            return
        eid = int(eid)
        existing = self._bg_path(eid)
        if existing:
            await self._reply(event.group_id, f" 活动 {eid} 已有背景图：{existing.name}",
                              at=event.user_id, mid=event.message_id)
            return
        data = self._fetch_bg_bytes(eid)
        if not data:
            await self._reply(event.group_id, f" 背景图抓取失败（活动 {eid}）",
                              at=event.user_id, mid=event.message_id)
            return
        out = Path(self.plugin_dir) / str(self.BG_DIR_NAME) / f"{eid}.webp"
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
        except Exception as e:
            logger.warning(f"[榜线] 背景保存失败: {e}")
            await self._reply(event.group_id, " 背景图保存失败～", at=event.user_id, mid=event.message_id)
            return
        self._clear_bg_cache(eid, "jp")
        await self._reply(event.group_id, f" 已抓取活动 {eid} 背景图 → {out.name}（{len(data)//1024} KB）",
                          at=event.user_id, mid=event.message_id)

    def _bg_dirs(self):
        """背景图可能所在的目录（按优先级）"""
        out = []
        try:
            out.append(Path(self.plugin_dir) / str(self.BG_DIR_NAME))
        except Exception:
            pass
        out.append(Path(self.data_dir) / str(self.BG_DIR_NAME))
        try:
            out.append(Path(self.data_dir).parent / str(self.BG_DIR_NAME))
        except Exception:
            pass
        out.append(Path(self.data_dir) / "bg")     # 自动下载目录（BG_AUTO_DOWNLOAD）
        # 去重
        seen, uniq = set(), []
        for p in out:
            k = str(p)
            if k not in seen:
                seen.add(k)
                uniq.append(p)
        return uniq

    def _bg_path(self, event_id: int, region: str = "cn"):
        """找本地背景图：images/{活动id}.{png,webp,jpg,jpeg}（不分区服）"""
        try:
            for base in self._bg_dirs():
                for ext in ("png", "webp", "jpg", "jpeg"):
                    p = base / f"{event_id}.{ext}"
                    if p.exists():
                        return p
        except Exception as e:
            logger.warning(f"[榜线] 查找背景图出错: {type(e).__name__}: {e}")
        return None

    def _clear_bg_cache(self, event_id: int, region: str = "cn"):
        """活动切换时清掉旧活动的背景缓存（内存 + 磁盘）"""
        for k in [k for k in self._bg_mem if k[0] == event_id]:
            self._bg_mem.pop(k, None)
        cdir = self.data_dir / "bg_cache"
        if cdir.exists():
            removed = 0
            for f in cdir.glob(f"{event_id}_*.webp"):
                try:
                    f.unlink()
                    removed += 1
                except Exception:
                    pass
            if removed:
                logger.info(f"[榜线] 已清理活动 {event_id} 的背景缓存 {removed} 个")

    def _load_bg(self, event_id: int, size, region: str = "cn"):
        """返回与画布同尺寸的压暗模糊背景；无图则返回 None（纯色）"""
        path = self._bg_path(event_id, region)
        if path is None:
            if not getattr(self, "BG_AUTO_DOWNLOAD", False):
                return None                     # 手动模式：没放图就用纯色
            if not self._download_bg(event_id):
                return None
            path = self.data_dir / "bg" / f"{event_id}.webp"   # 仅在开启自动下载时用到

        # 缓存路径（内存命中也要校验磁盘文件是否还在，否则手动删文件后不生效）
        key = (f"{event_id}_{size[0]}x{size[1]}"
               f"_{self.BG_ALPHA}_{self.BG_BLUR}_{self.BG_BRIGHT}")
        cache_path = self.data_dir / "bg_cache" / f"{key}.webp"

        # ---- 一级：内存（磁盘文件必须存在）----
        mem_key = (event_id, size, self.BG_ALPHA, self.BG_BLUR, self.BG_BRIGHT)
        hit = self._bg_mem.get(mem_key)
        if hit is not None:
            if cache_path.exists():
                return hit
            self._bg_mem.pop(mem_key, None)     # 磁盘被删 → 内存也作废

        # ---- 二级：磁盘 ----
        if cache_path.exists():
            try:
                im = Image.open(cache_path).convert("RGB")
                self._bg_mem[mem_key] = im
                return im
            except Exception:
                pass                            # 缓存坏了，重新生成
        try:
            im = Image.open(path).convert("RGB")

            tw, th = size
            ratio = max(tw / im.width, th / im.height)
            nw = max(tw, int(im.width * ratio))
            nh = max(th, int(im.height * ratio))
            im = im.resize((nw, nh), Image.LANCZOS)
            left, top = (nw - tw) // 2, (nh - th) // 2
            im = im.crop((left, top, left + tw, top + th))

            if self.BG_BLUR > 0:
                try:
                    from PIL import ImageFilter
                    im = im.filter(ImageFilter.GaussianBlur(int(self.BG_BLUR)))
                except Exception:
                    logger.debug("[榜线] 无 ImageFilter，跳过模糊")

            k = float(getattr(self, "BG_BRIGHT", 1.0))
            if abs(k - 1.0) > 0.01:
                # 用 LUT 提亮（打包环境里 PIL 未必带 ImageEnhance）
                _lut = [min(255, int(i * k + 0.5)) for i in range(256)]
                if im.mode == "RGB":
                    im = im.point(_lut * 3)
                else:
                    im = im.convert("RGB").point(_lut * 3)

            dark = Image.new("RGB", size, "#0f1218")
            out = Image.blend(im, dark, float(self.BG_ALPHA))

            self._bg_mem[mem_key] = out
            try:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                out.save(cache_path, "WEBP", quality=88, method=4)
                logger.info(f"[榜线] 背景已处理并缓存 {cache_path.name}")
            except Exception:
                pass                        # 磁盘缓存失败不影响使用

            return out
        except Exception as e:
            logger.warning(f"[榜线] 背景处理失败，降级纯色: {type(e).__name__}: {e}")
            return None

    def _linear_predict(self, samples, rank_key, n_points=12, min_pts=4):
        """末 N 个「小时级」点做最小二乘，外推到 progress = 1.0

        采样密度随时间变化（近 2 小时每分钟、更早每小时），
        如果直接取末 N 条记录，在分钟级区段窗口只有十几分钟，外推距离过长。
        所以先把采样折叠成小时级（每小时留最后一条），再取末 N 点——
        这样无论采样多密，拟合窗口始终是最近 N 小时。
        """
        if not samples:
            return None

        # 折叠成小时级
        hourly = []
        last_hour = None
        for s in samples:
            ts = s.get("ts") or 0
            h = ts // 3600 if ts else None
            if h is None:
                continue
            if h != last_hour:
                hourly.append(s)
                last_hour = h
            else:
                hourly[-1] = s          # 同一小时覆盖，只留最后一条

        pts = [(float(s["p"]), (s.get("s") or {}).get(rank_key))
               for s in hourly if (s.get("s") or {}).get(rank_key)]
        if len(pts) < 3:
            pts = [(float(s["p"]), (s.get("s") or {}).get(rank_key))
                   for s in samples if (s.get("s") or {}).get(rank_key)]
        pts = pts[-n_points:]
        if len(pts) < 3:
            return None

        # 观测跨度太小 → 外推距离过长，误差会失控
        span = pts[-1][0] - pts[0][0]
        if span < float(self.PREDICT_MIN_SPAN):
            return None

        xs = [x for x, _ in pts]
        ys = [y for _, y in pts]
        m = len(xs)
        mx = sum(xs) / m
        my = sum(ys) / m
        den = sum((x - mx) ** 2 for x in xs)
        if den == 0:
            return None
        k = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den
        v = k * 1.0 + (my - k * mx)

        # 末期加速：只放大「剩余部分」的增量，已发生的部分不动
        boost = float(getattr(self, "PREDICT_BOOST", 1.0))
        if v > 0 and boost > 1.0:
            cur = ys[-1]
            v = cur + (v - cur) * boost

        return v if v > 0 else None

    # ==================== 称号图 ====================
    HONOR_ASSET_BASE = "https://storage.pjsk.moe/sekai-cn-assets"
    HONOR_SPRITE_BASE = "https://storage.pjsk.moe/client/jp/player/loose/Sprite"
    HONOR_RARITY_FRAME = {"low": 1, "middle": 2, "high": 3, "highest": 4}
    HONOR_RARITY_WORD = {"low": "01", "middle": "02", "high": "03", "highest": "04"}
    HONOR_TOP_SHIFT = 70        # 排名称号（第N名）主体右移像素

    def _honor_asset_base(self, region: str = "cn") -> str:
        """各区服素材根：sekai-{region}-assets"""
        return f"https://storage.pjsk.moe/sekai-{(region or 'cn').lower()}-assets"

    def _honor_tables(self, region: str = "cn") -> dict:
        """honor_tables[_region].json（id → …）懒加载；不同区服不同表"""
        cache = getattr(self, "_honor_tbl", None)
        if cache is None:
            cache = self._honor_tbl = {}
        rg = (region or "cn").lower()
        if rg in cache:
            return cache[rg]
        f = self.data_dir / f"honor_tables_{rg}.json"
        if not f.exists():
            f = self.data_dir / "honor_tables.json"     # 兜底（cn 表）
        try:
            d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        except Exception:
            logger.warning(f"[称号] honor_tables_{rg}.json 读取失败")
            d = {}
        cache[rg] = d
        return d

    def _honor_img(self, url: str, key: str):
        """下载并缓存一张称号素材 → RGBA Image / None"""
        try:
            cache_dir = self.data_dir / "honor_assets"
            cache_dir.mkdir(exist_ok=True)
            f = cache_dir / f"{key}.png"
            if f.exists():
                try:
                    return Image.open(f).convert("RGBA")
                except Exception:
                    pass
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                              "AppleWebKit/537.36 Chrome/120 Safari/537.36",
                "Referer": "https://pjsk.moe/",
            })
            with urllib.request.urlopen(req, timeout=20) as r:
                im = Image.open(io.BytesIO(r.read())).convert("RGBA")
            try:
                im.save(f)
            except Exception:
                pass
            return im
        except Exception:
            return None

    def _honor_sprite(self, name: str):
        """loose Sprite 小图（icon_degreeLv / frame_degree_m_N / degree_bgTexture_main）"""
        return self._honor_img(f"{self.HONOR_SPRITE_BASE}/{name}/image.png",
                               f"sprite_{name}")

    def _honor_file(self, asset: str, names, region: str = "cn"):
        tag = "" if (region or "cn") == "cn" else f"{region}_"
        base = self._honor_asset_base(region)
        for k in names:
            im = self._honor_img(f"{base}/honor/{asset}/{k}.webp",
                                 f"{tag}honor_{asset}_{k}")
            if im is not None:
                return im
        return None

    def _honor_stars(self, canvas, level, multi: bool):
        """等级星：青色 ≤5 颗，超出用紫色（同一位置叠上去）"""
        if not multi:
            return
        n = int(level or 0)
        if n <= 0:
            return
        s1 = self._honor_sprite("icon_degreeLv")
        s6 = self._honor_sprite("icon_degreeLv6")
        for i in range(min(5, n)):
            if s1 is not None:
                canvas.alpha_composite(s1, (50 + 16 * i, 64))
        for i in range(max(0, n - 5)):
            if s6 is not None:
                canvas.alpha_composite(s6, (50 + 16 * i, 64))    # 盖在青星上

    def _honor_cache_key(self, ph: dict, region: str = "cn") -> str:
        typ = ph.get("profileHonorType") or "normal"
        pre = "" if (region or "cn") == "cn" else f"{region}_"
        if typ == "bonds":
            return (f"{pre}bonds_{ph.get('honorId')}_{ph.get('bondsHonorWordId')}"
                    f"_{ph.get('honorLevel')}_{ph.get('bondsHonorViewType') or 'normal'}")
        return f"{pre}h_{ph.get('honorId')}_{ph.get('honorLevel')}"

    def _compose_honor(self, ph: dict, region: str = "cn"):
        """带成品缓存的称号合成：data/honor_cache/{key}.png"""
        try:
            d = self.data_dir / "honor_cache"
            d.mkdir(exist_ok=True)
            f = d / (self._honor_cache_key(ph, region) + ".png")
            if f.exists():
                try:
                    return Image.open(f).convert("RGBA")
                except Exception:
                    pass
            im = self._compose_honor_raw(ph, region)
            if im is not None:
                try:
                    im.save(f)
                except Exception:
                    pass
            return im
        except Exception:
            logger.debug("[称号] 合成失败", exc_info=True)
            return None

    def _compose_honor_raw(self, ph: dict, region: str = "cn"):
        """v2 的 profileHonors 一项 → 380×80 RGBA（失败返回 None，不走成品缓存）"""
        T = self._honor_tables(region)
        tag = "" if (region or "cn") == "cn" else f"{region}_"
        abase = self._honor_asset_base(region)
        typ = ph.get("profileHonorType") or "normal"
        lvl = ph.get("honorLevel") or 0
        c = Image.new("RGBA", (380, 80), (0, 0, 0, 0))

        if typ == "bonds":
            b = (T.get("bonds") or {}).get(str(ph.get("honorId")))
            if not b:
                return None
            _nm, rarity, u1, u2, nlev = b
            if (ph.get("bondsHonorViewType") or "") == "reverse":
                u1, u2 = u2, u1
            units = T.get("units") or {}
            cu1 = units.get(str(u1)) or [None, None]
            cu2 = units.get(str(u2)) or [None, None]

            if cu2[1]:
                c.paste(Image.new("RGBA", (380, 80), cu2[1]), (0, 0))
            if cu1[1]:
                c.paste(Image.new("RGBA", (193, 80), cu1[1]), (0, 0))
            pat = self._honor_sprite("degree_bgTexture_main")
            if pat is not None:
                c.alpha_composite(pat.resize((380, 80)), (0, 0))
            for cid, x in ((cu1[0], 0), (cu2[0], 220)):
                if cid:
                    ch = self._honor_img(
                        f"{abase}/bonds_honor/character/"
                        f"chr_sd_{int(cid):02d}_01/chr_sd_{int(cid):02d}_01.webp",
                        f"{tag}chr_sd_{int(cid):02d}_01")
                    if ch is not None:
                        c.alpha_composite(ch.resize((160, 136)), (x, -44))
            fr = self._honor_sprite(f"frame_degree_m_{self.HONOR_RARITY_FRAME.get(rarity, 1)}")
            if fr is not None:
                c.alpha_composite(fr.resize((380, 80)), (0, 0))
            w = (T.get("bond_words") or {}).get(str(ph.get("bondsHonorWordId")))
            if w:
                rw = self.HONOR_RARITY_WORD.get(rarity, "01")
                wd = self._honor_img(
                    f"{abase}/bonds_honor/word/{w[1]}_{rw}/"
                    f"{w[1]}_{rw}.webp", f"{tag}bword_{w[1]}_{rw}")
                if wd is not None:
                    c.alpha_composite(wd, ((380 - wd.width) // 2, (80 - wd.height) // 2))
            self._honor_stars(c, lvl, nlev > 1)
            return c

        # ---- 普通称号 ----
        h = (T.get("honors") or {}).get(str(ph.get("honorId")))
        if not h:
            return None
        _nm, asset, rarity, gid, nlev = h
        g = (T.get("groups") or {}).get(str(gid)) or [None, None, None]
        bgname = g[1]
        if bgname and bgname != asset:
            bg = self._honor_file(bgname, ["degree_main"], region)
            if bg is not None:
                c.alpha_composite(bg.resize((380, 80)), (0, 0))
        is_top = asset.startswith("honor_top")
        main = self._honor_file(asset, ["rank_main", "degree_main"] if is_top
                                else ["degree_main", "rank_main"], region)
        if main is not None:
            if main.width >= 380:        # 整牌（如 WL 单人称号 rank_main 380×80）
                c.alpha_composite(main, (0, 0))
            else:
                sx = self.HONOR_TOP_SHIFT if is_top else 0
                c.alpha_composite(main, ((380 - main.width) // 2 + sx,
                                         (80 - main.height) // 2))
        fr = self._honor_sprite(f"frame_degree_m_{self.HONOR_RARITY_FRAME.get(rarity, 1)}")
        if fr is not None:
            c.alpha_composite(fr.resize((380, 80)), (0, 0))
        self._honor_stars(c, lvl, nlev > 1)
        return c

    def _honors_from_v2(self, entry: dict, region: str = "cn"):
        """v2 rankings 一项的 profileHonors → [(seq, Image), ...]

        seq：1 = 主称号（上），2 = 副称号（左下），3 = 副称号（右下）
        """
        out = []
        for i, ph in enumerate((entry.get("profileHonors") or [])[:3]):
            try:
                im = self._compose_honor(ph, region)
                if im is not None:
                    try:
                        seq = int(ph.get("seq") or (i + 1))
                    except Exception:
                        seq = i + 1
                    out.append((seq, im))
            except Exception:
                logger.debug("[称号] 合成失败", exc_info=True)
        out.sort(key=lambda t: t[0])
        return out

    # ==================== /sk 玩家名片 ====================
    SK_CHURN_MAX_RANK = 100        # churn 只覆盖 1~100（200 有也不取）

    def _card_table(self) -> dict:
        """card_assets.json（cardId → [asset, charId, rarity]）懒加载"""
        if getattr(self, "_card_tbl", None) is None:
            try:
                f = self.data_dir / "card_assets.json"
                self._card_tbl = (json.loads(f.read_text(encoding="utf-8"))
                                  if f.exists() else {})
            except Exception:
                self._card_tbl = {}
        return self._card_tbl

    def _card_thumb(self, card_id, trained: bool, size: int = 124,
                    region: str = "cn"):
        """队长卡面 → 方形缩略图（居中裁切）

        磁盘只缓存裁好的缩略图（data/card_thumbs/*.webp，~6KB）
        ——原图 2520×1440 不落盘（以前存成 PNG，一张 3MB）
        """
        row = self._card_table().get(str(card_id))
        if not row:
            return None
        asset = row[0]
        kind = "card_after_training" if trained else "card_normal"
        tag = "" if (region or "cn") == "cn" else f"{region}_"
        try:
            cache_dir = self.data_dir / "card_thumbs"
            cache_dir.mkdir(exist_ok=True)
            f = cache_dir / f"{tag}{asset}_{kind}_{size}.webp"
            if f.exists():
                try:
                    th = Image.open(f).convert("RGBA")
                    if th.size == (size, size):
                        return th
                except Exception:
                    pass
            url = (f"{self._honor_asset_base(region)}/character/member/"
                   f"{asset}/{kind}.webp")
            req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                              "AppleWebKit/537.36 Chrome/120 Safari/537.36",
                "Referer": "https://pjsk.moe/",
            })
            with urllib.request.urlopen(req, timeout=25) as r:
                im = Image.open(io.BytesIO(r.read())).convert("RGBA")
            s = min(im.size)
            l = (im.width - s) // 2
            t = (im.height - s) // 2
            th = im.crop((l, t, l + s, t + s)).resize((size, size), Image.LANCZOS)
            try:
                th.save(f, "WEBP", quality=90)
            except Exception:
                pass
            return th
        except Exception:
            return None

    def _sk_mem_get(self, key, ttl):
        hit = self._sk_mem.get(key)
        if hit and (time.time() - hit[0]) < ttl:
            return hit[1]
        return None

    def _sk_mem_put(self, key, val):
        self._sk_mem[key] = (time.time(), val)

    def _sk_latest(self, region: str):
        hit = self._sk_mem_get(("latest", region), 20)
        if hit is not None:
            return hit
        d = self._v2_get(region, "latest", 25)
        self._sk_mem_put(("latest", region), d)
        return d

    def _sk_churn(self, region: str):
        hit = self._sk_mem_get(("churn", region), 300)
        if hit is not None:
            return hit
        d = self._v2_get(region, "churn?top=100", 30)
        self._sk_mem_put(("churn", region), d)
        return d

    def _sk_series(self, region: str, uid: str):
        key = ("series", region, str(uid))
        hit = self._sk_mem_get(key, 120)
        if hit is not None:
            return hit
        d = self._v2_get(region, f"user-series?userIds={uid}", 30)
        arr = (d.get("users") or {}).get(str(uid)) or []
        self._sk_mem_put(key, arr)
        return arr

    @staticmethod
    def _sk_hourly(series):
        """user-series → ([小时时间戳], [次数])（按 UTC 整点）"""
        buckets = {}
        for x in series or []:
            h = (x.get("t") or 0) // 3600000
            buckets[h] = buckets.get(h, 0) + 1
        if not buckets:
            return [], []
        h0, h1 = min(buckets), max(buckets)
        hours = list(range(h0, h1 + 1))
        return hours, [buckets.get(h, 0) for h in hours]

    @staticmethod
    def _sk_hourly_merge(hours, counts, hourly_churn):
        """用 churn API 的 hourly_churn（48h，权威）覆盖 user-series 的粗采样

        user-series 有时会「降采样」（每 5 分钟一条 → 12/h），
        churn 的 hourly_churn 是逐次统计的（31/32…），48h 内以它为准。
        """
        m = {h: c for h, c in zip(hours or [], counts or [])}
        for x in hourly_churn or []:
            try:
                hh = int(datetime.fromisoformat(
                    x["hour"].replace("Z", "+00:00")).timestamp()) // 3600
                m[hh] = int(x.get("count") or 0)
            except Exception:
                continue
        if not m:
            return hours, counts
        ks = sorted(m)
        return ks, [m[k] for k in ks]

    @staticmethod
    def _sk_churn_color(v: int):
        """周回格子配色：1 灰 → 18 天蓝 → 31~32 红 → ≥33 浅绿"""
        def lerp(a, b, t):
            return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
        gray = (107, 114, 128)
        sky = (56, 189, 248)
        red = (239, 68, 68)
        green = (134, 239, 172)
        if v <= 1:
            return gray if v >= 1 else (55, 60, 70)
        if v < 18:
            return lerp(gray, sky, (v - 1) / 17.0)
        if v < 31:
            return lerp(sky, red, (v - 18) / 13.0)
        if v <= 32:
            return red
        return green

    @staticmethod
    def _sk_text_col(rgb):
        lum = 0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]
        return "#0b0f14" if lum > 150 else "#ffffff"

    @staticmethod
    def _wrap_text(text, font, max_w):
        """按像素宽度逐字换行"""
        lines, cur = [], ""
        for ch in str(text):
            if cur and font.getlength(cur + ch) > max_w:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        if cur:
            lines.append(cur)
        return lines

    def _render_sk(self, region: str, rank: int, entry: dict, churn: dict = None,
                   hours=None, counts=None, rsc=None, line_row: dict = None) -> str:
        """玩家名片（920 宽，高度自适应）"""
        W = 920
        R = W - 30
        img = Image.new("RGBA", (W, 2600), (0, 0, 0, 0))   # 透明层，最后叠背景
        dr = ImageDraw.Draw(img)
        SK = dict(stroke_width=1, stroke_fill="#06080c")

        f_title = ImageFont.truetype(self.FONT_CN_B, 25)
        f_h = ImageFont.truetype(self.FONT_CN_B, 15)
        f_sub = ImageFont.truetype(self.FONT_CN, 13)
        f_lab = ImageFont.truetype(self.FONT_CN, 12)
        f_num = ImageFont.truetype(self.FONT_NUM, 22)
        f_sm = ImageFont.truetype(self.FONT_CN, 12)
        f_tiny = ImageFont.truetype(self.FONT_CN, 9)
        f_ax = ImageFont.truetype(self.FONT_NUM, 10)

        label = self.SERVER_LABEL.get(region, region.upper())
        dr.rectangle([0, 0, W, 4], fill="#6f9bff")
        dr.text((30, 14), f"{label}  #{rank}  {entry.get('name') or ''}",
                font=f_title, fill="#ffffff", **SK)
        _now_r = datetime.now(timezone.utc).astimezone(self._tz_of(region))
        dr.text((R, 24),
                f"数据 {_now_r:%m-%d %H:%M} ({self._tz_label(region)})",
                font=f_sm, fill="#a9b2c2", anchor="ra", **SK)
        up = entry.get("userProfile") or {}
        dr.line([(30, 58), (R, 58)], fill="#2a3444", width=1)

        # ---- 卡面 + 称号 ----
        CY = 70
        uc = entry.get("userCard") or {}
        thumb = self._card_thumb(uc.get("cardId"),
                                 uc.get("specialTrainingStatus") == "done", 124,
                                 region)
        if thumb is not None:
            img.alpha_composite(thumb.convert("RGBA"), (30, CY))
            dr.rectangle([30, CY, 30 + 124, CY + 124], outline="#3a4558", width=1)
        mr_n = int(uc.get("masterRank") or 0)
        if 1 <= mr_n <= 5:
            mi = self._honor_sprite(f"masterRank_S_{mr_n}")
            if mi is not None:
                mi = mi.resize((40, 40), Image.LANCZOS)
                img.alpha_composite(mi.convert("RGBA"), (30 + 124 - 40 - 4, CY + 124 - 40 - 4))
        lv = f"Lv.{uc.get('level')}"
        if mr_n:
            lv += f" · 大师 {mr_n}"
        dr.text((30 + 62, CY + 132), lv, font=f_sm, fill="#8b95a8", anchor="ma", **SK)

        himgs = self._honors_from_v2(entry, region)   # [(seq, im)]：1 主 / 2 左 / 3 右
        if himgs:
            main = next((im for s, im in himgs if s == 1), None)
            sub2 = next((im for s, im in himgs if s == 2), None)
            sub3 = next((im for s, im in himgs if s == 3), None)
            sw, sh, gap = int(380 * 0.7), int(80 * 0.7), 10
            block_w = sw * 2 + gap
            bx = R - block_w
            slot_x = {2: bx, 3: bx + sw + gap}
            placed = []
            if sub2 is not None or sub3 is not None:
                sy = CY + (main.height + 8 if main is not None else 0)
                for k, im in ((2, sub2), (3, sub3)):
                    if im is not None:
                        im2 = im.resize((sw, sh), Image.LANCZOS)
                        img.alpha_composite(im2.convert("RGBA"), (slot_x[k], sy))
                        placed.append(slot_x[k])
                if main is not None:
                    mx = bx + max(0, (block_w - main.width) // 2)
                    mx = min(mx, R - main.width)
                    img.alpha_composite(main.convert("RGBA"), (mx, CY))
                    placed.append(mx)
                bottom = max(CY + 124 + 26, sy + sh)
            elif main is not None:
                img.alpha_composite(main.convert("RGBA"), (R - main.width, CY))
                placed.append(R - main.width)
                bottom = max(CY + 124 + 26, CY + main.height)
            else:
                bottom = CY + 124 + 26
            honor_left = min(placed) if placed else R
        else:
            honor_left = R
            bottom = CY + 124 + 26

        # 签名：放在队长卡面与称号之间（自动换行、垂直居中）
        word = (up.get("word") or "").strip()
        if word:
            sx0 = 30 + 124 + 12
            maxw = max(60, honor_left - 12 - sx0)
            sig_lines = self._wrap_text(word, f_sub, maxw)
            lh = 20
            ty = CY + (124 - lh * len(sig_lines)) // 2
            for _i, _ln in enumerate(sig_lines):
                dr.text((sx0, ty + _i * lh), _ln, font=f_sub,
                        fill="#8b95a8", **SK)

        dr.line([(30, bottom + 2), (R, bottom + 2)], fill="#2a3444", width=1)

        # ---- 数据条 ----
        y = bottom + 18
        def _n(v, suf=""):
            if v is None:
                return "—"
            try:
                return f"{int(round(float(v))):,}{suf}"
            except Exception:
                return "—"

        if churn:
            blocks = [("分数", _n(entry.get("score")), "#dfe6f2"),
                      ("1h速", _n(churn.get("growth_1h"), "/h"), "#8ab4ff"),
                      ("1h周回", _n(churn.get("churn_1h")), "#5eead4"),
                      ("48h周回", _n(churn.get("churn_48h")), "#dfe6f2")]
        elif line_row:
            blocks = [("分数", _n(entry.get("score")), "#dfe6f2"),
                      ("15min×4时速", _n(line_row.get("speed"), "/h"), "#8ab4ff"),
                      ("1h增量", _n(line_row.get("d1h")), "#5eead4"),
                      ("24h增量", _n(line_row.get("d24h")), "#dfe6f2")]
        else:
            blocks = [("分数", _n(entry.get("score")), "#dfe6f2")]

        bw = (R - 30) / len(blocks)
        for i, (k, v, c) in enumerate(blocks):
            x = 30 + bw * i
            dr.text((x, y), k, font=f_lab, fill="#8b95a8", **SK)
            dr.text((x, y + 20), v, font=f_num, fill=c, **SK)
        y += 60
        dr.line([(30, y), (R, y)], fill="#2a3444", width=1)

        # ---- 全周回 网格 ----
        if counts:
            y += 18
            dr.text((30, y), "全周回", font=f_h, fill="#ffffff", **SK)
            dr.text((R, y + 3),
                    f"{len(counts)} 小时 · 合计 {sum(counts):,} · 峰值 {max(counts)}",
                    font=f_sm, fill="#a9b2c2", anchor="ra", **SK)
            y += 26
            COLS, CW, CH, GAP, LEFT = 24, 30, 24, 3, 108
            tz = self._tz_of(region)
            for i, v in enumerate(counts):
                r, c = divmod(i, COLS)
                x = LEFT + c * (CW + GAP)
                yy = y + r * (CH + GAP)
                col = self._sk_churn_color(v)
                dr.rounded_rectangle([x, yy, x + CW, yy + CH], radius=4, fill=col)
                sv = str(v)
                dr.text((x + CW / 2, yy + CH / 2), sv,
                        font=ImageFont.truetype(self.FONT_NUM, 11 if len(sv) < 3 else 9),
                        fill=self._sk_text_col(col), anchor="mm")
                if c == 0:
                    dr.text((LEFT - 6, yy + CH / 2),
                            datetime.fromtimestamp(hours[i] * 3600, tz).strftime("%m-%d %H时"),
                            font=f_tiny, fill="#c8d2e2", anchor="rm", **SK)
            rows_n = (len(counts) + COLS - 1) // COLS
            y += rows_n * (CH + GAP) + 10
            dr.line([(30, y), (R, y)], fill="#2a3444", width=1)

        # ---- 最近分数变化（时间轴，近 1 小时）----
        if rsc is not None:
            y += 18
            dr.text((30, y), "最近分数变化", font=f_h, fill="#ffffff", **SK)
            dr.text((R, y + 3), f"{len(rsc)} 次 · {sum((x.get('delta') or 0) for x in rsc):,}",
                    font=f_sm, fill="#a9b2c2", anchor="ra", **SK)
            y += 28
            now_ts = time.time()
            t0 = now_ts - 3600.0
            buckets = {}
            for x in rsc:
                tt = (x.get("t") or 0) / 1000.0
                m = int((tt - t0) // 60)
                if 0 <= m < 60:
                    buckets[m] = buckets.get(m, 0) + (x.get("delta") or 0)
            ch_h = 110
            PL = 90
            pw = R - PL
            tz = self._tz_of(region)
            if buckets:
                vmax = max(buckets.values()) * 1.15
                for i in range(3):
                    yy = y + ch_h - (i / 2) * ch_h
                    dr.line([(PL, yy), (R, yy)], fill="#222b3a", width=1)
                    dr.text((PL - 8, yy), f"{int(vmax * i / 2):,}", font=f_ax,
                            fill="#c8d2e2", anchor="rm", **SK)
                bw3 = pw / 60.0
                for m, v in buckets.items():
                    x = PL + m * bw3
                    hh = v / vmax * ch_h
                    dr.rectangle([x + 1, y + ch_h - hh, x + bw3 - 1, y + ch_h],
                                 fill="#7fb0ff")
                for k in range(0, 61, 10):
                    x = PL + k * bw3
                    dr.line([(x, y), (x, y + ch_h)], fill="#1c2534", width=1)
                    if k < 60:
                        dr.text((x, y + ch_h + 6),
                                datetime.fromtimestamp(t0 + k * 60, tz).strftime("%H:%M"),
                                font=f_ax, fill="#c8d2e2", anchor="ma", **SK)
            else:
                dr.text((W / 2, y + ch_h / 2), "近 1 小时没有涨分",
                        font=f_lab, fill="#a9b2c2", anchor="mm", **SK)
            y += ch_h + 24

        # 背景 + 蒙版（参数与其他出图一致：BG_ALPHA 0.6 / BG_BLUR 0 / BG_BRIGHT 1.15）
        H2 = int(y + 42)
        img = img.crop((0, 0, W, H2))
        base = Image.new("RGB", (W, H2), "#0f1218")
        _eid = (self._region_cache(region) or {}).get("event_id")
        if _eid:
            _bg = self._load_bg(_eid, (W, H2), region)
            if _bg is not None:
                base.paste(_bg, (0, 0))
            base = self._apply_table_mask(base, 58, H2 - 42, 58, 0, 0, 0)
        img = Image.alpha_composite(base.convert("RGBA"), img).convert("RGB")

        # 页脚（_footer 自带分隔线，画在 H-42）
        dr = ImageDraw.Draw(img)
        self._footer(img, dr, {"foot": ImageFont.truetype(self.FONT_CN, 11)}, region)
        out = str(self.data_dir / f"sk_{region}_{rank}.png")
        img.save(out, "PNG")
        return out

    # ==================== 指令 ====================
    # ==================== 区服前缀 ====================
    def _default_region(self, user_id) -> str:
        try:
            r = self.user_pref.get(str(user_id), "cn")
            return r if r in self.REGIONS else "cn"
        except Exception:
            return "cn"

    def _save_pref(self):
        try:
            self.user_pref_file.write_text(
                json.dumps(self.user_pref, ensure_ascii=False), encoding="utf-8")
        except Exception:
            logger.warning("[榜线] 保存用户默认区服失败")

    def _parse_region(self, body: str, event):
        """拆出前缀 cn/jp/en；没有就用用户默认服"""
        b = (body or "").strip()
        low = b.lower()
        for r in self.REGIONS:
            if low.startswith(r):
                return r, b[len(r):].strip()
        return self._default_region(getattr(event, "user_id", "")), b

    def _region_cache(self, region: str) -> dict:
        c = self.caches.get(region)
        if c is None:
            try:
                c = self._load_cache(region) or {}
            except Exception:
                c = {}
            self.caches[region] = c
        return c or {}

    @on_message(message_type="group", keywords=["默认"])
    async def cmd_default(self, event: MessageEvent):
        """/默认 jp  → 设置自己的默认区服"""
        import re as _re
        raw = (getattr(event, "raw_message", "") or "").strip()
        m = _re.fullmatch(r"[/／]?\s*默认\s*(cn|jp|en)?\s*", raw, _re.I)
        if not m:
            return
        cur = self._default_region(event.user_id)
        if not m.group(1):
            await self._reply(event.group_id,
                              f"当前默认区服：{self.SERVER_LABEL.get(cur, cur)}\n"
                              f"用法：/默认 jp  （可选 cn / jp / en）",
                              at=event.user_id, mid=event.message_id)
            return
        r = m.group(1).lower()
        self.user_pref[str(event.user_id)] = r
        self._save_pref()
        await self._reply(event.group_id,
                          f"已切换默认区服：{self.SERVER_LABEL.get(r, r)}", at=event.user_id, mid=event.message_id)

    @on_message(message_type="group",
                keywords=(list(ALIASES) + ["cn" + a for a in ALIASES]
                          + ["jp" + a for a in ALIASES]
                          + ["en" + a for a in ALIASES]))
    async def cmd_border(self, event: MessageEvent):
        raw = (getattr(event, "raw_message", "") or "").strip()
        body = raw.lstrip("/／").strip()
        region, body = self._parse_region(body, event)

        # 可选：别名 + 档位（/cnskp 1000 / /cnsks 1000）→ 单档画像
        import re as _re
        _rank = None
        _m2 = _re.fullmatch(r"(.+?)\s+(\d+)", body)
        if _m2 and _m2.group(1).strip() in self.ALIASES:
            body = _m2.group(1).strip()
            _rank = int(_m2.group(2))

        if body in self.ALIASES_PREDICT:
            mode = "predict"
        elif body in self.ALIASES_SPEED:
            mode = "speed"
        elif body in self.ALIASES_DAY:
            mode = "day"
        else:
            return

        # 状态判断 + 渲染都在锁内完成（防止采集线程中途切走 self.cache）
        _text = None
        try:
            with self._cache_lock:
                self.cache = self._region_cache(region)
                _empty = (not self.cache) or bool(self.cache.get("empty"))
                _stale = (not _empty) and bool(
                    self.cache.get("stale") or not self.cache.get("event_id"))
                if _empty:
                    pass
                elif _stale:
                    _text = (self._stale_predict_text() if mode == "predict"
                             else self._stale_speed_text())
                else:
                    if _rank is not None:
                        path = self._render_single(
                            _rank, "predict" if mode == "predict" else "speed")
                    elif mode == "predict":
                        path = self._render_predict()
                    elif mode == "day":
                        path = self._render_speed("day")
                    else:
                        path = self._render_speed()
        except ValueError as _ve:
            if _rank is not None and "no data for" in str(_ve):
                await self._reply(event.group_id,
                                  f"没有 #{_rank:,} 这一档的数据～",
                                  at=event.user_id, mid=event.message_id)
                return
            logger.exception(f"[榜线] {mode} 渲染失败")
            await self._reply(event.group_id, "图片生成失败，请稍后再试～",
                              at=event.user_id, mid=event.message_id)
            return
        except Exception:
            logger.exception(f"[榜线] {mode} 渲染失败")
            await self._reply(event.group_id, "图片生成失败，请稍后再试～", at=event.user_id, mid=event.message_id)
            return

        if _empty:
            await self._reply(event.group_id,
                              "榜线数据准备中，请稍后再试～", at=event.user_id, mid=event.message_id)
            return
        if _stale:
            await self._reply(event.group_id, _text, at=event.user_id, mid=event.message_id)
            return

        try:
            await self.bot.api.send_group_msg(
                event.group_id,
                [{"type": "reply", "data": {"id": str(event.message_id)}}, {"type": "image", "data": {"file": "file:///" + path.replace(chr(92), "/")}}])
        except Exception:
            logger.exception("[榜线] 图片发送失败")
            try:
                import base64
                with open(path, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode()
                await self.bot.api.send_group_msg(
                    event.group_id,
                    [{"type": "reply", "data": {"id": str(event.message_id)}}, {"type": "image", "data": {"file": "base64://" + b64}}])
            except Exception:
                await self._reply(event.group_id, "图片发送失败，请稍后再试～", at=event.user_id, mid=event.message_id)

    # ==================== 冲榜规划 ====================
    PLAN_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1">
<title>冲榜规划 · __TITLE__</title>
<style>
:root{--bg:#0d1017;--card:#161b24;--card2:#1c2230;--line:#262e3d;
--txt:#e8ecf3;--dim:#8b95a8;--dim2:#5c6478;--blue:#7fb0ff;--gold:#ffd166;
--green:#5eead4;--red:#f08f8f}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{margin:0 auto;padding:16px 14px 40px;background:var(--bg);color:var(--txt);
font:15px/1.6 -apple-system,"PingFang SC","Microsoft YaHei",sans-serif;max-width:640px}
h1{font-size:19px;margin:0 0 6px;letter-spacing:.3px}
h2{font-size:15px;margin:22px 0 10px;color:var(--dim);font-weight:600;display:flex;align-items:center;gap:8px}
h2::before{content:"";width:3px;height:14px;background:var(--blue);border-radius:2px}
.sub{font-size:12.5px;color:var(--dim2);margin-bottom:18px;line-height:1.7}
.sub b{color:var(--dim);font-weight:500}
.field{margin-bottom:14px}
label{display:block;font-size:13px;color:var(--dim);margin-bottom:6px}
label em{font-style:normal;color:var(--dim2);font-size:12px;margin-left:6px}
input{width:100%;padding:12px 13px;border-radius:10px;border:1px solid var(--line);
background:var(--card);color:var(--txt);font-size:16px;font-family:inherit;outline:none;transition:border-color .15s}
input:focus{border-color:var(--blue)}
input[type=datetime-local]{font-size:15px}
.row{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.hint{font-size:12px;color:var(--dim2);margin-top:5px;line-height:1.6}
.ranks{display:grid;grid-template-columns:repeat(auto-fill,minmax(96px,1fr));gap:8px}
.rk{padding:9px 5px 7px;border-radius:10px;border:1px solid var(--line);background:var(--card);
text-align:center;transition:.15s}
.rk .n{font-size:12.5px;color:var(--dim);margin-bottom:6px}
.rk .opt{display:block;padding:5px 3px;border-radius:7px;cursor:pointer;transition:.12s;
margin-bottom:4px;border:1px solid transparent}
.rk .opt:last-child{margin-bottom:0}
.rk .opt .t{font-size:10.5px;color:var(--dim2);display:block;margin-bottom:1px}
.rk .opt .v{font-size:13px;font-weight:600}
.rk .opt.local .v{color:var(--blue)}
.rk .opt.moe .v{color:var(--green)}
.rk .opt:hover{background:#1e2532}
.rk .opt.on{border-color:var(--blue);background:#1b2740}
.rk .opt.na{opacity:.35;cursor:default}
.res{background:var(--card2);border-radius:14px;padding:16px;margin-top:14px}
.res .big{font-size:26px;font-weight:700;letter-spacing:.5px}
.res .tag{display:inline-block;padding:3px 10px;border-radius:20px;font-size:12px;margin-left:8px;vertical-align:middle}
.ok{background:#12362e;color:var(--green)}
.no{background:#3a1f24;color:var(--red)}
.warn{background:#3a3018;color:var(--gold)}
.kv{display:flex;justify-content:space-between;padding:8px 0;border-bottom:1px solid var(--line);font-size:14px}
.kv:last-child{border:0}
.kv span:first-child{color:var(--dim)}
.kv span:last-child{font-weight:600}
.note{margin-top:12px;font-size:13px;color:var(--dim);line-height:1.7;
background:#12161f;border-left:3px solid var(--blue);padding:10px 12px;border-radius:0 8px 8px 0}
</style>
</head>
<body>
<h1>__TITLE__</h1>
<div class="sub">数据 <b>__UPDATED__</b> · 结束 <b>__ENDTXT__</b><br>预测来源：本地（线性外推）+ MoeSekai</div>
<h2>目标档位</h2>
<div class="ranks" id="ranks"></div>
<div class="hint">点击选择目标排名，或直接在下方填写目标 PT</div>
<h2>你的效率</h2>
<div class="row">
<div class="field"><label>一把平均 PT</label><input id="pt" type="number" inputmode="numeric" value="12000"></div>
<div class="field"><label>一小时周回数<em>能打几把</em></label><input id="rph" type="number" inputmode="numeric" value="15"></div>
</div>
<div class="field"><label>每天实际能打几小时<em>含疲劳与作息</em></label>
<input id="daily" type="number" inputmode="decimal" value="6">
<div class="hint">这是整期活动的可持续强度。连续打 3 小时以上效率会掉，填保守一点更准。</div></div>
<h2>你的进度</h2>
<div class="row">
<div class="field"><label>当前 PT</label><input id="cur" type="number" inputmode="numeric" value="__CUR__"></div>
<div class="field"><label>目标 PT<em id="gsrc">__GSRC__</em></label><input id="goal" type="number" inputmode="numeric" value="__GOAL__"></div>
</div>
<div class="field"><label>当前时间（可修改）</label><input id="now" type="datetime-local"></div>
<h2>规划结果</h2>
<div class="res" id="res"></div>
<script>
const DATA=__DATA__;
const nowEl=document.getElementById('now');
const pad=n=>String(n).padStart(2,'0');
function toLocal(ts){const d=new Date(ts);return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`}
nowEl.value=toLocal(Date.now());
const ranksEl=document.getElementById('ranks');
DATA.ranks.forEach(r=>{
const d=document.createElement('div');d.className='rk';d.dataset.pt=r.loc||r.offi||0;
d.innerHTML=`<div class="n">#${r.rank.toLocaleString()}</div>`
  + `<div class="opt local${r.loc?'':' na'}" data-pt="${r.loc||0}" data-src="本地">`
  + `<span class="t">本地</span><span class="v">${fmtShort(r.loc)}</span></div>`
  + `<div class="opt moe${r.offi?'':' na'}" data-pt="${r.offi||0}" data-src="MoeSekai">`
  + `<span class="t">MoeSekai</span><span class="v">${fmtShort(r.offi)}</span></div>`;
d.querySelectorAll('.opt').forEach(op=>{
  if(op.classList.contains('na')) return;
  op.onclick=()=>{
    document.querySelectorAll('.opt').forEach(x=>x.classList.remove('on'));
    op.classList.add('on');
    document.getElementById('goal').value=op.dataset.pt;
    document.getElementById('gsrc').textContent=op.dataset.src;
    calc();
  };
});
ranksEl.appendChild(d)});
function fmtShort(v){if(!v)return'—';if(v>=1e8)return(v/1e8).toFixed(2)+'亿';if(v>=1e4)return(v/1e4).toFixed(0)+'万';return String(v)}
const fmt=v=>Math.round(v).toLocaleString();
function calc(){
const pt=+document.getElementById('pt').value||0;
const rph=+document.getElementById('rph').value||0;
const dail=+document.getElementById('daily').value||0;
const cur=+document.getElementById('cur').value||0;
const goal=+document.getElementById('goal').value||0;
const now=new Date(nowEl.value).getTime();
const leftH=Math.max(0,(DATA.end_at-now)/3600000);
const leftD=leftH/24;
const speed=pt*rph;
const capH=leftD*dail;
const canGet=capH*speed;
const final=cur+canGet;
const need=Math.max(0,goal-cur);
let tag,cls,advice;
if(need===0){tag='已达成';cls='ok';advice='当前 PT 已达到目标，保持节奏即可。'}
else if(final>=goal*1.10){tag='稳';cls='ok';advice=`预计能到 ${fmt(final)}，超目标 ${fmt(final-goal)}，有余量应付榜线波动。`}
else if(final>=goal){tag='可行';cls='warn';advice=`预计 ${fmt(final)}，刚过目标 ${fmt(final-goal)}，不能有中断日。`}
else{tag='不够';cls='no';const nd=need/Math.max(0.01,leftD)/Math.max(1,speed);advice=`预计只能到 ${fmt(final)}，差 ${fmt(goal-final)}。`+(speed>0?`每天至少要打 ${nd.toFixed(1)} 小时。`:'')}
document.getElementById('res').innerHTML=`
<div style="margin-bottom:12px"><span class="big">${fmt(final)}</span><span class="tag ${cls}">${tag}</span></div>
<div class="kv"><span>理论时速</span><span>${fmt(speed)}/h</span></div>
<div class="kv"><span>活动剩余</span><span>${leftH.toFixed(1)}h（${leftD.toFixed(1)} 天）</span></div>
<div class="kv"><span>可投入时间</span><span>${capH.toFixed(1)}h（每天 ${dail}h）</span></div>
<div class="kv"><span>还能打</span><span style="color:var(--gold)">${fmt(canGet)}</span></div>
<div class="kv"><span>目标</span><span>${fmt(goal)}</span></div>
<div class="note">${advice}</div>`}
['pt','rph','daily','cur','goal','now'].forEach(id=>{
document.getElementById(id).addEventListener('input',calc)});
document.getElementById('goal').addEventListener('input',()=>{
document.getElementById('gsrc').textContent='手填';
document.querySelectorAll('.opt').forEach(x=>x.classList.remove('on'));
});
calc();
</script>
</body>
</html>"""

    def _build_plan_html(self) -> str:
        """生成冲榜规划 HTML（数据内嵌，离线可用）"""
        import json as _json
        c = self.cache or {}
        if not c.get("event_id"):
            raise ValueError("no event")

        _, rows, _, _, _ = self._common()
        data = {
            "label": self.SERVER_LABEL.get(c.get("region", "cn"), "CN"),
            "eid": c["event_id"],
            "name": c.get("name", ""),
            "start_at": c["start_at"],
            "end_at": c["end_at"],
            "updated": c.get("updated", ""),
            "ranks": [{"rank": r["rank"], "cur": int(r["cur"]),
                       "loc": int(r["loc"]) if r["loc"] else 0,
                       "offi": r["offi"] or 0} for r in rows],
        }
        _rg = c.get("region") or "cn"
        end = datetime.fromtimestamp(c["end_at"] / 1000, tz=self._tz_of(_rg))
        _tz = self._tz_label(_rg)
        title = f"{data['label']}-{c['event_id']} {c.get('name', '')}"

        # 默认：当前 PT 取中档，目标取 #100 的本地预测
        mid = rows[len(rows) // 2] if rows else None
        goal = next((r for r in rows if r["rank"] == 100), rows[0] if rows else None)

        html = (self.PLAN_TEMPLATE
                .replace("__TITLE__", title)
                .replace("__UPDATED__", f"{c.get('updated','')} ({_tz})")
                .replace("__ENDTXT__", end.strftime("%m-%d %H:%M") + f" ({_tz})")
                .replace("__CUR__", str(int(mid["cur"]) if mid else 0))
                .replace("__GOAL__", str(int(goal["loc"]) if goal and goal["loc"] else 0))
                .replace("__GSRC__", "本地预测" if (goal and goal["loc"]) else "MoeSekai 预测")
                .replace("__DATA__", _json.dumps(data, ensure_ascii=False)))
        return html

    def _plan_summary(self) -> str:
        """群内文本摘要（精简）"""
        c = self.cache or {}
        _, rows, days, hours, _ = self._common()
        end = datetime.fromtimestamp(c["end_at"] / 1000,
                                     tz=self._tz_of(c.get("region") or "cn"))
        label = self.SERVER_LABEL.get(c.get("region", "cn"), "CN")
        lines = [
            f"【冲榜规划】{label}-{c['event_id']} {c.get('name','')}",
            f"剩余 {days} 天 {hours} 时 · 结束 {end.strftime('%m-%d %H:%M')}"
            f" ({self._tz_label(c.get('region') or 'cn')})",
            "────────────",
        ]
        for r in rows:
            if r["rank"] not in (100, 1000, 5000):
                continue
            loc = f"{int(r['loc']):,}" if r["loc"] else "—"
            ofg = f"{r['offi']:,}" if r["offi"] else "—"
            lines.append(f"#{r['rank']:,}  {loc} · MoeSekai {ofg}")
        lines.append("────────────")
        lines.append("用浏览器（如Via Edge）打开文件，填入效率算缺口～")
        return "\n".join(lines)

    @on_message(message_type="group",
                keywords=["冲榜规划", "cn冲榜规划", "jp冲榜规划", "en冲榜规划"])
    async def cmd_plan(self, event: MessageEvent):
        raw = (getattr(event, "raw_message", "") or "").strip()
        body = raw.lstrip("/／").strip()
        region, body = self._parse_region(body, event)
        if body != "冲榜规划":
            return

        # 状态判断 + 摘要 + HTML 都在锁内算好（锁外不许动 self.cache）
        _sum = None
        _html = None
        _fname = None
        with self._cache_lock:
            self.cache = self._region_cache(region)
            _c = self.cache
            _empty = (not _c) or bool(_c.get("empty"))
            _stale = (not _empty) and bool(
                _c.get("stale") or not _c.get("event_id"))
            if not _empty and not _stale:
                try:
                    _sum = self._plan_summary()
                except Exception:
                    logger.exception("[榜线] 规划摘要生成失败")
                try:
                    _html = self._build_plan_html()
                    _fname = (f"冲榜规划_{_c.get('region','cn').upper()}"
                              f"{_c.get('event_id','0')}.html")
                except Exception:
                    logger.exception("[榜线] 规划 HTML 生成失败")

        if _empty:
            await self._reply(event.group_id, "榜线数据准备中，请稍后再试～",
                              at=event.user_id, mid=event.message_id)
            return
        if _stale:
            await self._reply(event.group_id, "当前没有进行中的活动。",
                              at=event.user_id, mid=event.message_id)
            return

        # ① 文本摘要
        if _sum:
            try:
                await self._reply(event.group_id, _sum, at=event.user_id, mid=event.message_id)
            except Exception:
                logger.exception("[榜线] 规划摘要发送失败")

        # ② HTML 文件
        try:
            import base64
            html = _html
            fname = _fname
            path = self.data_dir / fname
            path.write_text(html, encoding="utf-8")

            b64 = base64.b64encode(html.encode("utf-8")).decode()
            await self.bot.api.send_group_msg(
                event.group_id,
                [{"type": "reply", "data": {"id": str(event.message_id)}}, {"type": "file", "data": {"file": "base64://" + b64,
                                           "name": fname}}])
        except Exception:
            logger.exception("[榜线] 规划 HTML 发送失败")
            try:
                await self.bot.api.upload_group_file(
                    event.group_id, str(path), fname)
            except Exception:
                await self._reply(event.group_id,
                                  "规划文件发送失败，可能是群文件权限不足～",
                                  at=event.user_id, mid=event.message_id)

    # ---------- 活动结束后：用归档数据显示 ----------
    def _latest_archive(self):
        rg = (self.cache or {}).get("region") or "cn"
        files = sorted(self.archive_dir.glob(f"{rg}_*.json"))
        for f in reversed(files):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            if d.get("finalized"):
                return d
        return None

    def _stale_predict_text(self) -> str:
        """活动结束后，用归档数据显示「最终值 vs 当时预测」"""
        d = self._latest_archive()
        if not d:
            return "当前没有进行中的活动，也没有可用的归档记录。"
        p_ = d.get("predictions") or {}
        final = d.get("final") or {}
        loc = p_.get("local") or {}
        moe = p_.get("moe") or {}
        label = self.SERVER_LABEL.get(d.get("region", "cn"), "CN")
        lines = [
            f"【已结束】{label}-{d.get('event_id')} {d.get('name', '')}",
            f"预测快照 @ {p_.get('progress', 0)*100:.1f}%  ·  {p_.get('updated', '')}",
            "────────────",
        ]
        rows = []
        for rk in sorted({int(k) for k in final}):
            fv = final.get(str(rk))
            if not fv:
                continue
            le = ((loc[str(rk)] - fv) / fv * 100) if loc.get(str(rk)) else None
            me = ((moe[str(rk)] - fv) / fv * 100) if moe.get(str(rk)) else None
            rows.append((rk, fv, le, me))

        for rk, fv, le, me in rows:
            if rk not in (50, 100, 500, 1000, 5000, 10000):
                continue
            s = f"#{rk:,}  最终 {fv:,}"
            if le is not None:
                s += f"  本地 {le:+.1f}%"
            if me is not None:
                s += f"  MoeSekai {me:+.1f}%"
            lines.append(s)

        les = [abs(r[2]) for r in rows if r[2] is not None]
        mes = [abs(r[3]) for r in rows if r[3] is not None]
        lines.append("────────────")
        if les:
            lines.append(f"本地平均误差 {sum(les)/len(les):.1f}%")
        if mes:
            lines.append(f"MoeSekai 平均误差 {sum(mes)/len(mes):.1f}%")
        if les and mes:
            lines.append(f"本期更准：{'本地' if sum(les)/len(les) < sum(mes)/len(mes) else 'MoeSekai'}")
        return "\n".join(lines)

    def _stale_speed_text(self) -> str:
        """活动结束后，显示「结束前一刻」的时速定格"""
        d = self._latest_archive()
        if not d:
            return "当前没有进行中的活动，也没有可用的归档记录。"
        sp = d.get("speeds") or {}
        final = d.get("final") or {}
        if not sp:
            return (f"【已结束】{d.get('event_id')} {d.get('name','')}\n"
                    f"归档里没有时速数据（这期归档时还没有计算时速）。")
        label = self.SERVER_LABEL.get(d.get("region", "cn"), "CN")
        lines = [
            f"【已结束】{label}-{d.get('event_id')} {d.get('name', '')}",
            "结束前一刻的时速（15 分钟间隔 × 4 点）",
            "────────────",
        ]
        for rk in sorted({int(k) for k in sp}):
            if rk not in (1, 10, 20, 30, 40,
                          50, 100, 500, 1000, 5000, 10000, 30000, 100000):
                continue
            v = sp[str(rk)]
            fv = final.get(str(rk))
            tail = f"  最终 {fv:,}" if fv else ""
            lines.append(f"#{rk:<7,} {v:>10,}/h{tail}")
        return "\n".join(lines)

    @on_message(message_type="group",
                keywords=[k for _a in TRACK_ALIASES
                          for k in (_a, "cn" + _a, "jp" + _a, "en" + _a)])
    async def cmd_track(self, event: MessageEvent):
        """单档榜线追踪：/追踪 1000 [6h | 24h | all | 40-60]"""
        import re as _re
        raw = (getattr(event, "raw_message", "") or "").strip()
        m = _re.fullmatch(
            r"[/／]?\s*(?:(cn|jp|en))?\s*(?:追踪|ptr)\s*(\d+)"
            r"(?:\s+(?:(\d+(?:\.\d+)?)\s*[-~]\s*(\d+(?:\.\d+)?)"
            r"|(\d+(?:\.\d+)?)\s*([hm])"
            r"|(all|全程)))?",
            raw, _re.I)
        if not m:
            _bare = raw.lstrip("/／").strip().lower()
            _names = {x for _a in TRACK_ALIASES
                      for x in (_a, "cn" + _a, "jp" + _a, "en" + _a)}
            if _bare in _names:
                await self._reply(
                    event.group_id,
                    "用法：\n"
                    "/追踪 100            近 24 小时（默认）\n"
                    "/追踪 100 24h        近 24 小时\n"
                    "/追踪 100 all        全程曲线\n"
                    "/追踪 100 40-60      只看 40%~60% 的细节\n"
                    "/ptr 100             同 /追踪 100\n"
                    "可加前缀：/jp追踪 1   /jpptr 1   /enptr 10",
                    at=event.user_id, mid=event.message_id)
            return

        _rg = (m.group(1) or "").lower()
        region = _rg if _rg in self.REGIONS else self._default_region(event.user_id)
        rank = int(m.group(2))
        p0, p1, hours = 0.0, 1.0, 24.0

        if m.group(7):
            hours = None
        elif m.group(3) and m.group(4):
            a, b = float(m.group(3)), float(m.group(4))
            if a > b:
                a, b = b, a
            p0 = max(0.0, min(100.0, a)) / 100.0
            p1 = max(0.0, min(100.0, b)) / 100.0
            hours = None
            if p1 - p0 < 0.005:
                await self._reply(event.group_id, "区间太窄啦，至少 0.5% 宽～",
                                  at=event.user_id, mid=event.message_id)
                return
        elif m.group(5) and m.group(6):
            n = float(m.group(5))
            hours = n if m.group(6).lower() == "h" else n / 60.0
            if hours <= 0 or hours > 24 * 10:
                await self._reply(event.group_id, "时间范围请在 0~240 小时之间～",
                                  at=event.user_id, mid=event.message_id)
                return

        _msg = None          # 要回复的提示文本
        _path = None
        try:
            with self._cache_lock:
                self.cache = self._region_cache(region)
                _c = self.cache
                if not _c or _c.get("empty"):
                    _msg = (f"{self.SERVER_LABEL.get(region, region)} 区"
                            f"榜线数据准备中，请稍后再试～")
                elif _c.get("stale"):
                    _msg = (f"{self.SERVER_LABEL.get(region, region)} 当前没有进行中的活动。\n"
                            f"上一期：{_c.get('name','')}")
                else:
                    samples = _c.get("samples") or []
                    if not any(str(rank) in (s.get("s") or {}) for s in samples):
                        avail = sorted({int(k) for s in samples
                                        for k in (s.get("s") or {})})
                        tail = "、".join(f"#{a:,}" for a in avail[-8:])
                        _msg = f"没有 #{rank:,} 这一档的数据。\n可选：{tail}"
                    else:
                        n_pts = sum(1 for s in samples
                                    if (s.get("s") or {}).get(str(rank)))
                        if n_pts < 3:
                            _msg = (f"#{rank:,} 的数据点太少（{n_pts} 个），暂时画不出曲线～\n"
                                    f"等活动进行一段时间再来看看。")
                        else:
                            _path = self._render_track(rank, p0, p1, hours)
        except Exception:
            logger.exception("[榜线] 追踪渲染失败")
            await self._reply(event.group_id, "图片生成失败，请稍后再试～", at=event.user_id, mid=event.message_id)
            return

        if _msg:
            await self._reply(event.group_id, _msg, at=event.user_id, mid=event.message_id)
            return
        path = _path

        try:
            await self.bot.api.send_group_msg(
                event.group_id,
                [{"type": "reply", "data": {"id": str(event.message_id)}}, {"type": "image", "data": {"file": "file:///" + path.replace(chr(92), "/")}}])
        except Exception:
            try:
                import base64
                with open(path, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode()
                await self.bot.api.send_group_msg(
                    event.group_id,
                    [{"type": "reply", "data": {"id": str(event.message_id)}}, {"type": "image", "data": {"file": "base64://" + b64}}])
            except Exception:
                await self._reply(event.group_id, "图片发送失败～", at=event.user_id, mid=event.message_id)

    # ==================== 指令：/sk ====================
    SK_ALIASES = ("sk", "cf", "csb")    # 三者等价

    @on_message(message_type="group",
                keywords=["sk", "cnsk", "jpsk", "ensk",
                          "cf", "cncf", "jpcf", "encf",
                          "csb", "cncsb", "jpcsb", "encsb"])
    async def cmd_sk(self, event: MessageEvent):
        """/sk 14（或 /cf 14） →  玩家名片"""
        import re as _re
        raw = (getattr(event, "raw_message", "") or "").strip()
        body = raw.lstrip("/／").strip()
        region, body = self._parse_region(body, event)

        m = _re.fullmatch(r"(?:sk|cf|csb)\s*(\d+)", body, _re.I)
        if not m:
            if body.strip().lower() in self.SK_ALIASES:
                await self._reply(
                    event.group_id,
                    "用法：\n"
                    "/sk 14        查看 #14 的玩家名片（/cf 14、/csb 14 也行）\n"
                    "/cnsk 2  /jpsk 10  /ensk 3    指定区服\n"
                    "可查：1~100，以及 200 / 500 / 1000 … 等整档",
                    at=event.user_id, mid=event.message_id)
            return

        rank = int(m.group(1))
        want_churn = rank <= self.SK_CHURN_MAX_RANK       # churn 只有 1~100
        _loop = asyncio.get_running_loop()
        # latest 与 churn 互不依赖 → 并发拉（churn 926KB，最慢）
        fut_latest = _loop.run_in_executor(None, self._sk_latest, region)
        fut_churn = (_loop.run_in_executor(None, self._sk_churn, region)
                     if want_churn else None)
        try:
            d = await fut_latest
        except Exception as e:
            logger.warning(f"[sk] latest 获取失败: {type(e).__name__}: {e}")
            await self._reply(event.group_id, "数据获取失败，请稍后再试～", at=event.user_id, mid=event.message_id)
            return

        rankings = d.get("rankings") or []
        entry = next((x for x in rankings if x.get("rank") == rank), None)
        if not entry:
            tiers = [x["rank"] for x in rankings if (x.get("rank") or 0) > 100]
            tip = " / ".join(str(t) for t in tiers[:8]) + " …"
            await self._reply(event.group_id,
                              f"没有 #{rank} 这个名次的数据～\n"
                              f"可查：1~100，以及 {tip}",
                              at=event.user_id, mid=event.message_id)
            return

        churn = None
        hours = counts = None
        rsc = None
        if want_churn:
            try:
                cd = await fut_churn
                churn = next((x for x in (cd.get("rankings") or [])
                              if x.get("rank") == rank), None)
            except Exception as e:
                logger.debug(f"[sk] churn 获取失败: {type(e).__name__}: {e}")
            if churn:
                rsc = churn.get("recent_score_changes") or []
                try:
                    us = await _loop.run_in_executor(
                        None, self._sk_series, region, entry.get("userId"))
                    hours, counts = self._sk_hourly(us)
                except Exception as e:
                    logger.debug(f"[sk] user-series 获取失败: {type(e).__name__}: {e}")
                # 48h 内以 churn 的 hourly_churn 为准（user-series 有时会 12/h 粗采样）
                hours, counts = self._sk_hourly_merge(
                    hours, counts, churn.get("hourly_churn"))

        line_row = None
        if not churn:                               # 100 以外：用本地榜线数据
            try:
                with self._cache_lock:
                    self.cache = self._region_cache(region)
                    if self.cache.get("event_id") and not self.cache.get("empty"):
                        _c, rows = self._common()[:2]
                        line_row = next((r for r in rows if r.get("rank") == rank), None)
            except Exception:
                line_row = None

        try:
            path = self._render_sk(region, rank, entry, churn, hours, counts,
                                   rsc, line_row)
        except Exception:
            logger.exception("[sk] 渲染失败")
            await self._reply(event.group_id, "图片生成失败，请稍后再试～", at=event.user_id, mid=event.message_id)
            return

        try:
            await self.bot.api.send_group_msg(
                event.group_id,
                [{"type": "reply", "data": {"id": str(event.message_id)}}, {"type": "image",
                  "data": {"file": "file:///" + path.replace(chr(92), "/")}}])
        except Exception:
            try:
                import base64
                with open(path, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode()
                await self.bot.api.send_group_msg(
                    event.group_id,
                    [{"type": "reply", "data": {"id": str(event.message_id)}}, {"type": "image", "data": {"file": "base64://" + b64}}])
            except Exception:
                await self._reply(event.group_id, "图片发送失败～", at=event.user_id, mid=event.message_id)

    async def _reply(self, group_id, text, at=None, mid=None):
        if mid:
            text = f"[CQ:reply,id={mid}]" + text
        if at:
            text = f"[CQ:at,qq={at}] {text}"
        try:
            await self.bot.api.send_group_msg(group_id, text)
        except Exception:
            logger.exception("[榜线] 发送失败")

    # ==================== 单档追踪 ====================
    def _render_track(self, rank: int, p0: float = 0.0, p1: float = 1.0,
                      hours: float = None) -> str:
        """rank 的榜线曲线。

        p0/p1  限定进度区间（0~1），用于局部细节视图
        hours  只看最近 N 小时，X 轴切换为时钟
        """
        import math as _m
        c = self.cache
        samples = c.get("samples") or []
        progress = float(c.get("progress", 0))
        zoom = (p0 > 0.0) or (p1 < 1.0) or (hours is not None)

        pts = []
        for s in samples:
            v = (s.get("s") or {}).get(str(rank))
            if not v:
                continue
            pp = float(s["p"])
            ts = int(s.get("ts") or 0)
            if hours is not None:
                # 时间模式：先全收，稍后按 ts 截断
                pts.append((pp, int(v), ts))
            elif zoom and not (p0 - 1e-9 <= pp <= p1 + 1e-9):
                continue
            else:
                pts.append((pp, int(v), ts))

        if hours is not None and pts:
            now_ts = max(t[2] for t in pts)
            t_lo = now_ts - float(hours) * 3600
            pts = [t for t in pts if t[2] >= t_lo]
        if len(pts) < 2:
            raise ValueError(f"区间内只有 {len(pts)} 个采样点")

        # 按服务端实际更新周期重采样：
        #   t100 内  1 分钟一次 → 保持每分钟一个点
        #   t100 外  5 分钟一次 → 每 5 分钟保留一个点
        # 我们每分钟都在抓，所以 t100 外会有 5 个连续相同的值，
        # 按 5 分钟开槽取槽内最后一条，点间距就和服务端刷新节奏一致。
        n_raw = len(pts)
        if len(pts) >= 3:
            step = 60 if rank <= 100 else 300
            # 每个槽一个点：时间戳取「槽起点」，值取「槽内最后一条」
            # 这样相邻点间隔恒等于 step，不会出现 1 分钟的上升段
            _slim, _slot = [], None
            for _pt in pts:
                _s = _pt[2] // step
                if _s != _slot:
                    _slim.append([_pt[0], _pt[1], _s * step])
                    _slot = _s
                else:
                    _slim[-1][1] = _pt[1]      # 只更新值，时间不动
            if len(_slim) >= 2:
                pts = [tuple(x) for x in _slim]

        cur = pts[-1][1]
        start_v = pts[0][1]
        pred = self._linear_predict(samples, str(rank), self.PREDICT_POINTS, self.PREDICT_MIN_PTS)

        # 官方预测（如果接口给了）
        offi = 0
        for it in c.get("items", []):
            if it["rank"] == rank:
                offi = it.get("prediction") or 0
                break

        # 近一小时的增量
        now_ts = pts[-1][2]
        hour_ago = now_ts - 3600
        near = [v for _, v, ts in pts if ts >= hour_ago]
        delta_h = (near[-1] - near[0]) if len(near) >= 2 else 0

        # 本次查询跨度内的增量与平均时速
        span_h = max(0.0, (pts[-1][2] - pts[0][2]) / 3600.0)
        delta_span = cur - start_v
        speed_span = int(delta_span / span_h) if span_h > 0.05 else 0

        # 15min × 4 点的短时速度（与其他图口径一致，用全量 samples 算）
        _total_h = (c.get("end_at", 0) - c.get("start_at", 0)) / 3600000
        sp15 = self._speed_now(samples, str(rank))
        if hours is not None:
            span_tag = f"{hours:g}h"
        elif zoom:
            span_tag = f"{p0*100:.0f}-{p1*100:.0f}%"
        else:
            span_tag = f"{span_h:.0f}h"

        vmin, vmax = min(v for _, v, _ in pts), max(v for _, v, _ in pts)
        if zoom:
            # 局部视图：贴着区间值域放大，才能看出细节
            pad_v = max(1.0, (vmax - vmin) * 0.12)
            vlo, vhi = vmin - pad_v, vmax + pad_v
        else:
            if pred:
                vmax = max(vmax, pred)
            if offi:
                vmax = max(vmax, offi)
            if vmax <= vmin:
                vmax = vmin * 1.2 + 1
            # 纵轴固定从 0 起，避免视觉上「起点不在底部」造成误读
            vlo, vhi = 0, vmax * 1.08 + 1

        try:
            f_title = ImageFont.truetype(self.FONT_CN_B, 24)
            f_sub = ImageFont.truetype(self.FONT_CN, 14)
            f_axis = ImageFont.truetype(self.FONT_CN, 14)
            f_big = ImageFont.truetype(self.FONT_NUM, 26)
            f_mid = ImageFont.truetype(self.FONT_NUM, 19)
            f_lab = ImageFont.truetype(self.FONT_CN, 12)
            f_foot = ImageFont.truetype(self.FONT_CN, 12)
        except Exception:
            f_title = f_sub = f_axis = f_big = f_mid = f_lab = f_foot = ImageFont.load_default()

        W, H = 920, 600
        PAD_L, PAD_R, PAD_T, PAD_B = 96, 40, 168, 96
        pw, ph = W - PAD_L - PAD_R, H - PAD_T - PAD_B

        img = Image.new("RGB", (W, H), "#0f1218")
        _bg = self._load_bg(c.get("event_id"), (W, H), c.get("region") or "cn")
        if _bg is not None:
            img.paste(_bg, (0, 0))
        # 与另外两张图统一：标题渐变 + 表格区 MASK + 页脚 FOOT
        img = self._apply_table_mask(img, PAD_T - 10, H - 46,
                                     PAD_T, 0, 0, 0)
        dr = ImageDraw.Draw(img)
        dr.rectangle([0, 0, W, 4], fill="#6f9bff")

        label = self.SERVER_LABEL.get(c.get("region", "cn"), "CN")
        dr.text((36, 20), f"{label}-{c.get('event_id')} {c.get('name','')}", font=f_title, fill="#ffffff")
        _cnt = (f"{n_raw}→{len(pts)} 点" if len(pts) != n_raw else f"{len(pts)} 点")
        _tz = self._tz_label(c.get("region") or "cn")
        _upd = f"{c.get('updated','')} ({_tz})"
        if hours is not None:
            _sub = (f"#{rank:,} 近 {hours:g} 小时"
                    f"（{_cnt}） · 数据 {_upd}")
        elif zoom:
            _sub = (f"#{rank:,} 局部视图 {p0*100:.0f}%~{p1*100:.0f}%"
                    f"（{_cnt}） · 数据 {_upd}")
        else:
            _sub = (f"#{rank:,} 榜线追踪 · 进度 {progress*100:.1f}%"
                    f" · 数据 {_upd}")
        dr.text((36, 54), _sub, font=f_sub, fill="#c8d2e2",
                stroke_width=1, stroke_fill="#06080c")

        # 顶部四个数字：起点 / 当前 / 跨度增量 / 本地预测
        STROKE = dict(stroke_width=2, stroke_fill="#0a0c10")
        f_num_s = ImageFont.truetype(self.FONT_NUM, 22)
        sign_s = "+" if delta_span >= 0 else ""
        col_span = "#5eead4" if delta_span >= 0 else "#f08f8f"

        bx = 36
        GAP = 212
        # ① 起点
        dr.text((bx, 82), "起点", font=f_lab, fill="#c8d2e2", **STROKE)
        dr.text((bx, 100), f"{start_v:,}", font=f_num_s, fill="#a8b2c4", **STROKE)
        bx += GAP

        # ② 当前
        dr.text((bx, 82), "当前", font=f_lab, fill="#c8d2e2", **STROKE)
        dr.text((bx, 100), f"{cur:,}", font=f_num_s, fill="#ffffff", **STROKE)
        dr.text((bx, 132), f"1h {('+' if delta_h>=0 else '')}{delta_h:,}",
                font=f_axis, fill="#5eead4" if delta_h >= 0 else "#f08f8f", **STROKE)
        bx += GAP

        # ③ 跨度增量 + 均速
        dr.text((bx, 82), f"{span_tag} 增量", font=f_lab, fill="#c8d2e2", **STROKE)
        dr.text((bx, 100), f"{sign_s}{delta_span:,}", font=f_num_s, fill=col_span, **STROKE)
        dr.text((bx, 132), f"均速 {speed_span:,}/h", font=f_lab,
                fill="#8ab4ff", **STROKE)
        if sp15 is None:
            dr.text((bx, 148), "15min×4 —", font=f_lab,
                    fill="#4a5365", **STROKE)
        else:
            _sp_col = ("#5eead4" if sp15 < speed_span else "#f08f8f")
            dr.text((bx, 148), f"15min×4 {sp15:,}/h", font=f_lab,
                    fill=_sp_col, **STROKE)
        bx += GAP

        # ④ 本地预测
        dr.text((bx, 82), "本地预测" if offi else "本地预测",
                font=f_lab, fill="#c8d2e2", **STROKE)
        dr.text((bx, 100), f"{pred:,.0f}" if pred else "—",
                font=f_num_s, fill="#8ab4ff", **STROKE)
        if offi:
            dr.text((bx, 132), f"MoeSekai {offi:,}", font=f_axis, fill="#5eead4", **STROKE)

        # 网格
        for i in range(5):
            r = i / 4
            y = PAD_T + ph - r * ph
            dr.line([(PAD_L, y), (W - PAD_R, y)], fill="#2a3444", width=1)
            dr.text((PAD_L - 10, y), f"{int(vlo + (vhi-vlo)*r):,}", font=f_axis,
                    fill="#dfe6f2", anchor="rm",
                    stroke_width=1, stroke_fill="#06080c")

        # X 轴基准：时间模式用 ts，进度模式用 p
        if hours is not None:
            _t_hi = max(t[2] for t in pts)
            _t_lo = _t_hi - float(hours) * 3600
            x_of = lambda p_, ts_: (ts_ - _t_lo) / max(1, (_t_hi - _t_lo))
        else:
            x_of = lambda p_, ts_: ((p_ - p0) / (p1 - p0)) if p1 > p0 else 0.0

        for i in range(6):
            r_ = i / 5
            x = PAD_L + r_ * pw
            dr.line([(x, PAD_T), (x, PAD_T + ph)], fill="#252e3e", width=1)
            if hours is not None:
                lab = datetime.fromtimestamp(_t_lo + (_t_hi - _t_lo) * r_).strftime("%H:%M")
            else:
                lab = f"{(p0 + (p1 - p0) * r_)*100:.0f}%"
            dr.text((x, PAD_T + ph + 14), lab, font=f_axis,
                    fill="#dfe6f2", anchor="ma",
                    stroke_width=1, stroke_fill="#06080c")

        def xy_of(p_, v, ts_=0):
            r_ = x_of(p_, ts_)
            x = PAD_L + max(0.0, min(1.0, r_)) * pw
            y = PAD_T + ph - (v - vlo) / (vhi - vlo) * ph
            return x, y

        # 面积：半透明淡蓝，避免末端填满时像一块硬色块
        xy = [xy_of(p_, v, ts_) for p_, v, ts_ in pts]
        if len(xy) >= 2:
            area = xy + [(xy[-1][0], PAD_T + ph), (xy[0][0], PAD_T + ph)]
            _ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            _od = ImageDraw.Draw(_ov)
            _od.polygon(area, fill=(127, 176, 255, 48))
            img = Image.alpha_composite(img.convert("RGBA"), _ov).convert("RGB")
            dr = ImageDraw.Draw(img)
            dr.line(xy, fill="#7fb0ff", width=2, joint="curve")

        # 在 X 轴每个刻度处，标出曲线对应的纵坐标
        if len(xy) >= 2:
            f_tag = ImageFont.truetype(self.FONT_NUM, 12)
            for _i in range(6):
                _r = _i / 5
                _tx = PAD_L + _r * pw
                # 找到 _r 落在哪两点之间，线性插值
                _v = None
                for _a, _b in zip(xy, xy[1:]):
                    if _a[0] <= _tx <= _b[0]:
                        if _b[0] == _a[0]:
                            _v = _a[1]
                        else:
                            _t = (_tx - _a[0]) / (_b[0] - _a[0])
                            _v = _a[1] + (_b[1] - _a[1]) * _t
                        break
                if _v is None:
                    continue
                # 反算成数值（y → score）
                _score = vhi - (_v - PAD_T) / ph * (vhi - vlo)
                _label = f"{int(_score):,}"
                _ly = _v - 11
                _anchor = "mb"
                if _ly < PAD_T + 16:
                    _ly = _v + 15
                    _anchor = "mt"
                # 小圆点
                dr.ellipse([_tx - 2, _v - 2, _tx + 2, _v + 2],
                           fill="#0f1218", outline="#7fb0ff", width=1)
                # 数值
                dr.text((_tx, _ly), _label, font=f_tag, fill="#a8c4e8",
                        anchor=_anchor, stroke_width=1, stroke_fill="#06080c")

        # 当前点
        cx, cy = xy[-1]
        dr.line([(cx, PAD_T), (cx, PAD_T + ph)], fill="#2f3b52", width=1)
        dr.ellipse([cx - 5, cy - 5, cx + 5, cy + 5], fill="#7fb0ff")
        dr.ellipse([cx - 2, cy - 2, cx + 2, cy + 2], fill="#0f1218")

        # 预测虚线到 100%（局部视图不画，终点不在视野内）
        if pred and not zoom:
            ex, ey = xy_of(1.0, pred)
            # 虚线
            x0, y0 = cx, cy
            steps = 24
            for s in range(steps):
                t0, t1 = s / steps, (s + 0.55) / steps
                xa, xb_ = x0 + (ex - x0) * t0, x0 + (ex - x0) * t1
                ya, yb_ = y0 + (ey - y0) * t0, y0 + (ey - y0) * t1
                dr.line([(xa, ya), (xb_, yb_)], fill="#3f5f8f", width=2)
            dr.ellipse([ex - 4, ey - 4, ex + 4, ey + 4], outline="#7fb0ff", width=2)

        # 页脚
        SK2 = dict(stroke_width=1, stroke_fill="#06080c")
        dr.text((36, H - 26),
                self.SOURCE_LABEL.get(c.get("region") or "cn",
                                      self.SOURCE_LABEL["cn"]),
                font=f_foot, fill="#c8d2e2", **SK2)
        dr.text((W - 36, H - 26), "Designed by 亚铁酱",
                font=f_foot, fill="#b8e2d8", anchor="ra", **SK2)

        if hours is not None:
            _suffix = f"_{hours:g}h"
        elif zoom:
            _suffix = f"_{int(p0*100)}_{int(p1*100)}"
        else:
            _suffix = ""
        _rg = c.get("region") or "cn"
        out = str(self.data_dir / f"track_{_rg}_{rank}{_suffix}.png")
        img.save(out, "PNG")
        return out

    # ==================== 渲染：公共部分 ====================
    def _row_of(self, rk: int, items: dict = None, samples=None):
        """单个名次的统计行（缺数据 → None）。1~100 任意名次也能算"""
        c = self.cache or {}
        if items is None:
            items = {i["rank"]: i for i in c.get("items", [])}
        if samples is None:
            samples = c.get("samples") or []
        it = items.get(rk)
        if not it:
            return None
        _rk = str(rk)
        _d1h = self._delta_1h(samples, _rk)
        row = {
            "rank": rk,
            "speed": self._speed_now(samples, _rk),
            "d1h": _d1h,
            "d24h": self._delta_hours(samples, _rk, 24),
            # 日速 = 近 1 小时的实际增量 × 24（类推 15min×4）
            "speed24": (int(_d1h * 24) if _d1h is not None else None),
            "cur": it["score"],
            "loc": self._linear_predict(samples, _rk,
                                        self.PREDICT_POINTS, self.PREDICT_MIN_PTS),
            "offi": it.get("prediction") or 0,
        }
        row["err"] = ((row["loc"] - row["offi"]) / row["offi"] * 100
                      if (row["loc"] and row["offi"]) else None)
        return row

    def _common(self):
        """返回渲染共用的数据与字体"""
        c = self.cache
        items = {i["rank"]: i for i in c.get("items", [])}
        samples = c.get("samples", [])
        total_h = ((c.get("end_at") or 0) - (c.get("start_at") or 0)) / 3600000
        rows = []
        for rk in self.ranks_of(c.get("region") or "cn"):
            r = self._row_of(rk, items, samples)
            if r:
                rows.append(r)

        try:
            end = datetime.fromtimestamp(c["end_at"] / 1000, tz=timezone.utc)
            left = end - datetime.now(timezone.utc)
            days, hours = max(0, left.days), max(0, left.seconds // 3600)
        except Exception:
            days, hours = 0, 0

        try:
            fonts = {
                "title": ImageFont.truetype(self.FONT_CN_B, 26),
                "sub": ImageFont.truetype(self.FONT_CN, 14),
                "hdr": ImageFont.truetype(self.FONT_CN_B, 17),
                "rank": ImageFont.truetype(self.FONT_NUM, 20),
                "num": ImageFont.truetype(self.FONT_NUM, 19),
                "err": ImageFont.truetype(self.FONT_NUM, 17),
                "foot": ImageFont.truetype(self.FONT_CN, 12),
            }
        except Exception:
            d = ImageFont.load_default()
            fonts = {k: d for k in ("title", "sub", "hdr", "rank", "num", "err", "foot")}

        return c, rows, days, hours, fonts

    def _header(self, img, dr, c, days, hours, fonts, subtitle):
        W = img.size[0]
        PAD = 30
        dr.rectangle([0, 0, W, 4], fill="#6f9bff")
        label = self.SERVER_LABEL.get(c.get("region", "cn"), "CN")
        dr.text((PAD, 26), f"{label}-{c['event_id']} {c.get('name', '')}",
                font=fonts["title"], fill="#ffffff")
        dr.text((PAD, 74),
                f"进度 {c.get('progress', 0)*100:.1f}%   ·   剩余 {days} 天 {hours} 时"
                f"   ·   数据 {c.get('updated', '')} "
                f"({self._tz_label(c.get('region') or 'cn')})",
                font=fonts["sub"], fill="#c8d2e2")
        dr.text((PAD, 102), subtitle, font=fonts["sub"], fill="#8b95a8")

    def _footer(self, img, dr, fonts, region: str = "cn"):
        W, H = img.size
        PAD = 30
        fy = H - 42
        SK = dict(stroke_width=1, stroke_fill="#06080c")
        dr.line([(PAD, fy), (W - PAD, fy)], fill="#2a3444", width=1)
        dr.text((PAD, fy + 14),
                self.SOURCE_LABEL.get(region or "cn", self.SOURCE_LABEL["cn"]),
                font=fonts["foot"], fill="#c8d2e2", **SK)
        dr.text((W - PAD, fy + 14), "Designed by 亚铁酱",
                font=fonts["foot"], fill="#b8e2d8", anchor="ra", **SK)

    def _apply_table_mask(self, img, top, bottom, row_top, row_h, row_count, pad):
        """在表格区域铺半透明蒙版；标题区渐变、页脚区单独压暗"""
        W, H = img.size
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)

        # 标题区：从顶部 40 渐变到与表格区一致，避免亮背景吃掉文字
        head_h = max(1, int(top))
        head_end = int(getattr(self, "HEAD_MASK_ALPHA", 120))
        for y in range(head_h):
            ratio = y / head_h
            a = int(80 + (head_end - 80) * ratio)     # 80 → HEAD_MASK_ALPHA
            od.line([(0, y), (W, y)], fill=(15, 18, 24, a))

        # 表格区：整块
        od.rectangle([0, top, W, bottom], fill=(15, 18, 24, int(self.MASK_ALPHA)))

        # 页脚区：同样压暗，否则浅色文字会融进亮背景
        if bottom < H:
            fa = int(getattr(self, "FOOT_MASK_ALPHA", 150))
            od.rectangle([0, bottom, W, H], fill=(15, 18, 24, fa))

        # 隔行淡色：ROW_ALPHA=0 时整段跳过
        # （PIL 即使 alpha=0 也会写入像素，仍会产生可见条纹）
        ra = int(self.ROW_ALPHA)
        if ra > 0:
            for i in range(row_count):
                if i % 2 == 0:
                    y = row_top + i * row_h
                    od.rectangle([pad - 10, y, W - pad + 10, y + row_h - 2],
                                 fill=(22, 27, 36, ra))

        return Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")

    # ==================== 渲染：时速版 ====================
    # ==================== 渲染：单档 ====================
    def _single_series(self, samples, rank_key, mode="speed", step_sec=3600,
                       from_start=False):
        """每 step_sec 一个点，返回 [(ts, value)]

        · speed  → 该时刻的 1h 增量（小时级数据上也是准确的）
        · predict→ 该时刻的本地预测
        from_start=True 时从活动最开始的样本算起（不只分钟级区间）
        """
        if not samples:
            return []
        dense_from = 0
        if not from_start:
            for i in range(1, len(samples)):
                if (samples[i].get("ts") or 0) - (samples[i - 1].get("ts") or 0) <= 120:
                    dense_from = i
                    break
        out = []
        next_t = None
        for i in range(dense_from, len(samples)):
            ts = samples[i].get("ts") or 0
            if ts <= 0:
                continue
            if next_t is None:
                next_t = ts
                continue
            if ts < next_t:
                continue
            next_t = ts + int(step_sec)
            sub = samples[:i + 1]
            if mode == "predict":
                v = self._linear_predict(sub, rank_key,
                                         self.PREDICT_POINTS, self.PREDICT_MIN_PTS)
            else:
                v = self._delta_hours(sub, rank_key, 1)
            if v is not None and v > 0:
                out.append((ts, int(v)))
        if mode == "speed" and len(out) >= 2:
            # EWMA 平滑（λ = SPEED_EWMA_ALPHA）
            a = float(self.SPEED_EWMA_ALPHA)
            e = out[0][1]
            sm = [out[0]]
            for _t, _v in out[1:]:
                e = a * _v + (1 - a) * e
                sm.append((_t, int(round(e))))
            out = sm
        return out

    def _render_single(self, rank: int, mode: str = "speed") -> str:
        """单档画像图（920×640）：数据条 + 每小时曲线"""
        c, rows, days, hours, fonts = self._common()
        if not c.get("event_id"):
            raise ValueError("cache has no event_id")
        row = next((r for r in rows if r["rank"] == rank), None)
        if not row:
            row = self._row_of(rank)         # 1~100 任意名次（不在展示档位里）
        if not row:
            raise ValueError(f"no data for #{rank}")

        is_pred = (mode == "predict")
        samples = c.get("samples") or []
        # 每小时 1 个点，从活动开始算（更全面）
        series = self._single_series(samples, str(rank), mode, step_sec=3600,
                                     from_start=True)

        # MoeSekai 预测的变化（pred_history_5m，5 分钟一条）
        moe_series = []
        if is_pred:
            for _x in (c.get("pred_history_5m") or []):
                _mv = (_x.get("m") or {}).get(str(rank))
                if _mv:
                    moe_series.append((_x["ts"], int(_mv)))

        W, H = 920, 640
        img = Image.new("RGB", (W, H), "#0f1218")
        _bg = self._load_bg(c.get("event_id"), (W, H), c.get("region") or "cn")
        if _bg is not None:
            img.paste(_bg, (0, 0))
        img = self._apply_table_mask(img, 92, H - 44, 92, 0, 0, 0)

        dr = ImageDraw.Draw(img)
        SK = dict(stroke_width=1, stroke_fill="#06080c")
        f_title = ImageFont.truetype(self.FONT_CN_B, 24)
        f_sub = ImageFont.truetype(self.FONT_CN, 13)
        f_lab = ImageFont.truetype(self.FONT_CN, 13)
        f_val = ImageFont.truetype(self.FONT_NUM, 24)
        f_num = ImageFont.truetype(self.FONT_NUM, 12)
        f_ax = ImageFont.truetype(self.FONT_CN, 11)

        label = self.SERVER_LABEL.get(c.get("region", "cn"), "CN")
        kind = "预测" if is_pred else "时速"
        dr.rectangle([0, 0, W, 4], fill="#6f9bff")
        dr.text((36, 22), f"{label}-{c['event_id']}  #{rank:,}  {kind}",
                font=f_title, fill="#ffffff", **SK)
        _sub = (f"进度 {c.get('progress', 0)*100:.1f}%  ·  剩余 {days} 天 {hours} 时"
                f"  ·  数据 {c.get('updated','')} ({self._tz_label(c.get('region') or 'cn')})")
        if not is_pred:
            _sub += f"  ·  EWMA λ={self.SPEED_EWMA_ALPHA}"
        dr.text((36, 58), _sub, font=f_sub, fill="#8b95a8", **SK)
        dr.line([(36, 92), (W - 36, 92)], fill="#2a3444", width=1)

        # ---- 4 格数据 ----
        def _fmt(v, suf=""):
            if v is None:
                return "—"
            return f"{int(round(v)):,}{suf}"

        if is_pred:
            err = row.get("err")
            blocks = [
                ("当前榜线", _fmt(row["cur"]), "#dfe6f2"),
                ("本地预测", _fmt(row["loc"]), "#8ab4ff"),
                ("MoeSekai", _fmt(row["offi"]), "#5eead4"),
                ("偏差", ("—" if err is None else f"{err:+.1f}%"),
                 "#ffd166" if (err is not None and abs(err) < 10) else "#f08f8f"),
            ]
        else:
            d1h = row.get("d1h")
            blocks = [
                ("当前榜线", _fmt(row["cur"]), "#dfe6f2"),
                ("15min×4时速", _fmt(row.get("speed"), "/h"), "#8ab4ff"),
                ("1h增量", _fmt(d1h), "#5eead4"),
                ("24h增量", _fmt(row.get("d24h")), "#dfe6f2"),
                ("1h×24日速", _fmt(d1h * 24 if d1h is not None else None, "/d"), "#dfe6f2"),
            ]
        bw = (W - 72) / max(1, len(blocks))
        for i, (k, v, col) in enumerate(blocks):
            x = 36 + bw * i
            dr.text((x, 106), k, font=f_lab, fill="#8b95a8", **SK)
            dr.text((x, 128), v, font=f_val, fill=col, **SK)
        dr.line([(36, 172), (W - 36, 172)], fill="#2a3444", width=1)

        # ---- 曲线 ----
        PL, PR, PT, PB = 96, 40, 200, 560
        pw, ph = W - PL - PR, PB - PT

        if not is_pred:
            dr.text((PL, 176), f"1h增量 · EWMA λ={self.SPEED_EWMA_ALPHA}",
                    font=f_ax, fill="#8b95a8", **SK)

        if len(series) >= 2:
            xs = [q[0] for q in series]
            ys = [q[1] for q in series]
            t0, t1 = xs[0], xs[-1]
            _allv = ys + [v for _, v in moe_series]
            if is_pred:
                vlo = min(_allv) * 0.94
                vhi = max(_allv) * 1.06
            else:
                vlo = 0
                vhi = max(ys) * 1.15
            if vhi <= vlo:
                vhi = vlo + 1

            def _xy(ts, v):
                return (PL + (ts - t0) / max(1, (t1 - t0)) * pw,
                        PT + ph - (v - vlo) / (vhi - vlo) * ph)

            for i in range(5):
                r = i / 4
                y = PT + ph - r * ph
                dr.line([(PL, y), (W - PR, y)], fill="#2a3444", width=1)
                dr.text((PL - 10, y), f"{int(vlo + (vhi - vlo) * r):,}",
                        font=f_num, fill="#c8d2e2", anchor="rm", **SK)
            for i in range(6):
                ts = t0 + (t1 - t0) * i / 5
                x = PL + pw * i / 5
                dr.line([(x, PT), (x, PT + ph)], fill="#252e3e", width=1)
                dr.text((x, PT + ph + 10),
                        datetime.fromtimestamp(ts).strftime("%m-%d %H:%M"),
                        font=f_ax, fill="#c8d2e2", anchor="ma", **SK)

            pts2 = [_xy(t, v) for t, v in series]
            area = pts2 + [(pts2[-1][0], PT + ph), (pts2[0][0], PT + ph)]
            ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(ov).polygon(area, fill=(127, 176, 255, 40))
            img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
            dr = ImageDraw.Draw(img)
            dr.line(pts2, fill="#7fb0ff", width=2, joint="curve")

            # MoeSekai 预测曲线
            if moe_series:
                mpts = [_xy(t, v) for t, v in moe_series if t0 <= t <= t1]
                if len(mpts) >= 2:
                    dr.line(mpts, fill="#5eead4", width=2, joint="curve")
                if mpts:
                    mx, my = mpts[-1]
                    dr.ellipse([mx - 4, my - 4, mx + 4, my + 4], fill="#5eead4")

                # 图例
                ly = 176
                dr.line([(PL, ly + 8), (PL + 20, ly + 8)], fill="#7fb0ff", width=3)
                dr.text((PL + 26, ly), "本地预测", font=f_ax, fill="#c8d2e2", **SK)
                dr.line([(PL + 110, ly + 8), (PL + 130, ly + 8)], fill="#5eead4", width=3)
                dr.text((PL + 136, ly), "MoeSekai", font=f_ax, fill="#c8d2e2", **SK)

            avg = sum(ys) / len(ys)
            yavg = _xy(t0, avg)[1]
            dr.line([(PL, yavg), (W - PR, yavg)], fill="#5eead4", width=1)
            dr.text((PL + 6, yavg - 6), f"{avg:,.0f}", font=f_num,
                    fill="#5eead4", anchor="lb", **SK)

            imax = ys.index(max(ys))
            x0, y0 = pts2[imax]
            dr.ellipse([x0 - 4, y0 - 4, x0 + 4, y0 + 4], fill="#ffd166")
            dr.text((x0, y0 - 12), f"{ys[imax]:,}", font=f_num,
                    fill="#ffd166", anchor="mb", **SK)
            x1, y1 = pts2[-1]
            dr.ellipse([x1 - 5, y1 - 5, x1 + 5, y1 + 5], fill="#7fb0ff")
            dr.text((x1 - 8, y1 - 18), f"{ys[-1]:,}", font=f_num,
                    fill="#ffffff", anchor="rb",
                    stroke_width=2, stroke_fill="#06080c")
        else:
            dr.text((W / 2, PT + ph / 2), "数据点不足，稍后再看～",
                    font=f_lab, fill="#5c6478", anchor="mm")

        self._footer(img, dr, {"foot": ImageFont.truetype(self.FONT_CN, 12)},
                     c.get("region") or "cn")
        _tag = "pred" if is_pred else "speed"
        out = str(self.data_dir / f"single_{_tag}_{c.get('region') or 'cn'}_{rank}.png")
        img.save(out, "PNG")
        return out

    def _render_speed(self, mode: str = "speed") -> str:
        """mode: 'speed' 时速（15min×4） / 'day' 日速（1h×24）"""
        c, rows, days, hours, fonts = self._common()
        if not c.get("event_id"):
            raise ValueError("cache has no event_id")
        is_day = (mode == "day")

        W, PAD, ROW_H = 760, 30, 48
        HEAD_H, FOOT_H = 186, 54
        H = HEAD_H + ROW_H * max(1, len(rows)) + FOOT_H
        BG, CARD, LINE = "#0f1218", "#161b24", "#1f2634"

        img = Image.new("RGB", (W, H), BG)
        _bg = self._load_bg(c.get("event_id"), (W, H), c.get("region") or "cn")
        if _bg is not None:
            img.paste(_bg, (0, 0))
        img = self._apply_table_mask(img, HEAD_H - 44 - 6, H - FOOT_H + 4,
                                     HEAD_H, ROW_H, len(rows), PAD)
        dr = ImageDraw.Draw(img)
        _sub = ("日速一栏 = 近 1 小时增量 × 24" if is_day
                else "时速一栏 = 近 15 分钟增量 × 4")
        self._header(img, dr, c, days, hours, fonts, _sub)

        # 均分列宽：排名固定 76，其余三列平分
        RANK_W = 76
        x0 = PAD + RANK_W
        span = (W - PAD - x0) / 3
        x_cur = x0 + span
        x_d1h = x0 + span * 2
        x_sp = W - PAD

        cols = [(PAD, "排名", "l"), (x_cur, "当前榜线", "r"),
                (x_d1h, "24h增量" if is_day else "1h增量", "r"),
                (x_sp, "1h×24日速" if is_day else "15min×4时速", "r")]
        HDR_H = 44
        hy = HEAD_H - HDR_H // 2
        for x, t, al in cols:
            dr.text((x, hy), t, font=fonts["hdr"], fill="#c8d2e2",
                    anchor="lm" if al == "l" else "rm",
                    stroke_width=1, stroke_fill="#06080c")
        dr.line([(PAD, HEAD_H), (W - PAD, HEAD_H)], fill=LINE, width=1)

        y = HEAD_H
        for i, r in enumerate(rows):
            rk = r["rank"]
            if rk <= 100:
                rc = "#ffd166"          # 金
            elif rk <= 1000:
                rc = "#c7d0dd"          # 银
            elif rk <= 10000:
                rc = "#d98c5f"          # 铜
            else:
                rc = "#7a8397"          # 灰
            SK = dict(stroke_width=1, stroke_fill="#080a0e")
            dr.text((PAD, y + 14), f"{rk:,}", font=fonts["rank"], fill=rc,
                    anchor="la", **SK)
            dr.text((x_cur, y + 15), f"{r['cur']:,}",
                    font=fonts["num"], fill="#dfe6f2", anchor="ra", **SK)

            d1h = r["d24h"] if is_day else r["d1h"]
            if d1h is None:
                dr.text((x_d1h, y + 15), "—", font=fonts["num"],
                        fill="#4a5365", anchor="ra", **SK)
            elif d1h == 0:
                dr.text((x_d1h, y + 15), "0", font=fonts["num"],
                        fill="#8a93a3", anchor="ra", **SK)   # 无变化=中性灰
            else:
                col = "#ffd166" if d1h > 0 else "#c0b4cc"   # 涨=金，跌=灰紫
                dr.text((x_d1h, y + 15), f"{d1h:,}",
                        font=fonts["num"], fill=col, anchor="ra", **SK)

            # 与「同跨度的实际增量」比较：更慢=绿（减速）、更快=红（加速）
            #   时速图：时速 vs 1h增量
            #   日速图：日速 vs 24h增量
            sp = r["speed24"] if is_day else r["speed"]
            if sp is None:
                dr.text((x_sp, y + 15), "—", font=fonts["num"],
                        fill="#4a5365", anchor="ra", **SK)
            else:
                if d1h is None or d1h == 0:
                    sp_col = "#8ab4ff"
                elif sp < d1h:
                    sp_col = "#5eead4"
                elif sp > d1h:
                    sp_col = "#f08f8f"
                else:
                    sp_col = "#c8d2e2"
                dr.text((x_sp, y + 15), f"{sp:,}",
                        font=fonts["num"], fill=sp_col, anchor="ra", **SK)
            y += ROW_H

        self._footer(img, dr, fonts, c.get('region') or 'cn')
        _rg = c.get('region') or 'cn'
        out = str(self.data_dir / (f"day_{_rg}.png" if is_day else f"speed_{_rg}.png"))
        img.save(out, "PNG")
        return out

    # ==================== 渲染：预测版 ====================
    def _render_predict(self) -> str:
        c, rows, days, hours, fonts = self._common()
        if not c.get("event_id"):
            raise ValueError("cache has no event_id")

        _rg = c.get("region") or "cn"
        n_arch = len(list(self.archive_dir.glob(f"{_rg}_*.json")))
        subtitle = f"本地预测 = 线性外推（末 24 个整点）   ·   模板数据 {n_arch}/5 期"

        W, PAD, ROW_H = 900, 30, 48
        HEAD_H, FOOT_H = 186, 54
        H = HEAD_H + ROW_H * max(1, len(rows)) + FOOT_H
        BG, CARD, LINE = "#0f1218", "#161b24", "#1f2634"

        img = Image.new("RGB", (W, H), BG)
        _bg = self._load_bg(c.get("event_id"), (W, H), c.get("region") or "cn")
        if _bg is not None:
            img.paste(_bg, (0, 0))
        img = self._apply_table_mask(img, HEAD_H - 44 - 6, H - FOOT_H + 4,
                                     HEAD_H, ROW_H, len(rows), PAD)
        dr = ImageDraw.Draw(img)
        self._header(img, dr, c, days, hours, fonts, subtitle)

        # 前四列等距，偏差列单独左移 45px（数字窄，贴边会显空）
        RANK_W = 76
        x0 = PAD + RANK_W
        span = (W - PAD - x0) / 4
        x_cur = x0 + span
        x_loc = x0 + span * 2
        x_off = x0 + span * 3
        x_err = x0 + span * 4 - 45

        cols = [(PAD, "排名", "l"), (x_cur, "当前榜线", "r"),
                (x_loc, "本地预测", "r"), (x_off, "MoeSekai预测", "r"),
                (x_err, "偏差", "r")]
        HDR_H = 44
        hy = HEAD_H - HDR_H // 2
        for x, t, al in cols:
            dr.text((x, hy), t, font=fonts["hdr"], fill="#c8d2e2",
                    anchor="lm" if al == "l" else "rm",
                    stroke_width=1, stroke_fill="#06080c")
        dr.line([(PAD, HEAD_H), (W - PAD, HEAD_H)], fill=LINE, width=1)

        y = HEAD_H
        for i, r in enumerate(rows):
            rk = r["rank"]
            if rk <= 100:
                rc = "#ffd166"
            elif rk <= 1000:
                rc = "#c7d0dd"
            elif rk <= 10000:
                rc = "#d98c5f"
            else:
                rc = "#7a8397"
            SK = dict(stroke_width=1, stroke_fill="#080a0e")
            dr.text((PAD, y + 14), f"{rk:,}", font=fonts["rank"], fill=rc,
                    anchor="la", **SK)
            dr.text((x_cur, y + 15), f"{r['cur']:,}",
                    font=fonts["num"], fill="#dfe6f2", anchor="ra", **SK)
            dr.text((x_loc, y + 15),
                    f"{r['loc']:,.0f}" if r["loc"] else "—",
                    font=fonts["num"], fill="#8ab4ff" if r["loc"] else "#4a5365",
                    anchor="ra", **SK)
            dr.text((x_off, y + 15),
                    f"{r['offi']:,}" if r["offi"] else "—",
                    font=fonts["num"], fill="#5eead4" if r["offi"] else "#4a5365",
                    anchor="ra", **SK)
            if r["err"] is not None:
                e = r["err"]
                col = "#5eead4" if abs(e) < 5 else ("#ffd166" if abs(e) < 10 else "#f08f8f")
                dr.text((x_err, y + 17), f"{e:+.1f}%",
                        font=fonts["err"], fill=col, anchor="ra", **SK)
            y += ROW_H

        self._footer(img, dr, fonts, c.get('region') or 'cn')
        out = str(self.data_dir / f"predict_{c.get('region') or 'cn'}.png")
        img.save(out, "PNG")
        return out
