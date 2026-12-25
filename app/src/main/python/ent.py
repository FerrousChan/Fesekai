# -*- coding: utf-8 -*-
"""Fesekai 娱乐模块（本地单用户版）—— 积分/签到（规则照搬插件 Entertainment）"""
import json
import random
from datetime import date, datetime, timedelta
from pathlib import Path

_DATA_DIR = None

def setup(data_dir):
    global _DATA_DIR
    _DATA_DIR = str(data_dir)

BOND_TIERS = [
    ("陌生", "🚶", 0, 8, 4), ("眼熟", "👀", 8, 24, 4), ("支持", "✨", 24, 56, 4),
    ("陪伴", "🎈", 56, 120, 4), ("默契", "🤝", 120, 248, 4), ("守护", "☔", 248, 504, 4),
    ("珍视", "🎀", 504, 1016, 4), ("同行", "🛣", 1016, 2040, 4), ("荣光", "🏆", 2040, 3414, 4),
]
ETERNAL_BASE, ETERNAL_STEP, ETERNAL_N = 3414, 100, 10
ETERNAL_ICON, EX_SPAN, EX_ICON = "⏳", 1000, "✨"
EP_PER_POINT = 10
DEV_COEF_SIGN = 1.5
BOND_SIGN_MIN, BOND_SIGN_MAX = 0.5, 1.0
BOND_DECAY_MIN, BOND_DECAY_MAX = 0.1, 0.3


def _default():
    return {"points": 200, "ep": 0, "bond": 0.0, "consecutive_days": 0,
            "last_sign": None, "bond_settle_date": date.today().isoformat(),
            "sign_dates": [], "dev_date": "", "dev_today": 0, "supports": {},
            "mine_win": {}, "mine_best": {}}


def _load():
    p = Path(_DATA_DIR) / "ent.json"
    if p.exists():
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            for k, v in _default().items():
                d.setdefault(k, v)
            return d
        except Exception:
            pass
    return _default()


def _save(d):
    try:
        p = Path(_DATA_DIR) / "ent.json"
        p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def bond_level(bond):
    bond = float(bond)
    for name, icon, lo, hi, n in BOND_TIERS:
        if bond < hi:
            span = (hi - lo) / n
            sub = int((bond - lo) // span) + 1 if span > 0 else 1
            sub = max(1, min(sub, n))
            return name, sub, icon, round(lo + span * sub, 2)
    cur = float(ETERNAL_BASE)
    for k in range(1, ETERNAL_N + 1):
        span = ETERNAL_STEP * k
        if bond < cur + span:
            return "永恒", k, ETERNAL_ICON, round(cur + span, 2)
        cur += span
    k = int((bond - cur) // EX_SPAN) + 1
    return "EX", k, EX_ICON, round(cur + EX_SPAN * k, 2)


def _settle(d):
    today = date.today()
    s = d.get("bond_settle_date")
    if not s:
        d["bond_settle_date"] = today.isoformat()
        return 0.0
    sd = datetime.strptime(s, "%Y-%m-%d").date()
    if sd >= today:
        return 0.0
    old = float(d.get("bond", 0.0)); b = old
    cur = sd + timedelta(days=1)
    while cur < today:
        b = max(0.0, round(b - round(random.uniform(BOND_DECAY_MIN, BOND_DECAY_MAX), 2), 2))
        cur += timedelta(days=1)
    d["bond"] = b
    d["bond_settle_date"] = today.isoformat()
    return round(old - b, 2)


def _extra(days):
    if days < 2:
        return 0
    return min(10 + (days - 2), 30)


def _prune(d):
    """只保留本月的签到历史"""
    ym = date.today().strftime("%Y-%m")
    d["sign_dates"] = sorted(x for x in (d.get("sign_dates") or []) if x.startswith(ym))


def status():
    d = _load(); _prune(d)
    today = date.today().isoformat()
    name, sub, icon, nxt = bond_level(d.get("bond", 0.0))
    return json.dumps({
        "points": d["points"], "ep": d.get("ep", 0),
        "bond": round(float(d.get("bond", 0.0)), 2),
        "tier": name, "sub": sub, "icon": icon, "next": nxt,
        "consecutive": d.get("consecutive_days", 0),
        "signed_today": d.get("last_sign") == today,
        "signed": d.get("sign_dates") or [],
        "today": today,
        "base": 20, "extra": _extra(d.get("consecutive_days", 0) + 0 if d.get("last_sign") == today else d.get("consecutive_days", 0)),
    }, ensure_ascii=False)


def do_sign():
    d = _load(); _prune(d)
    today = date.today(); ts = today.isoformat()
    if d.get("last_sign") == ts:
        return json.dumps({"ok": False, "reason": "signed"}, ensure_ascii=False)
    deducted = _settle(d)
    ls = d.get("last_sign")
    if ls and datetime.strptime(ls, "%Y-%m-%d").date() == today - timedelta(days=1):
        days = int(d.get("consecutive_days", 0)) + 1
    else:
        days = 1
    extra = _extra(days)
    gain = 20 + extra
    d["points"] = int(d.get("points", 0)) + gain
    d["consecutive_days"] = days
    bg = round(random.uniform(BOND_SIGN_MIN, BOND_SIGN_MAX), 2)
    d["bond"] = round(float(d.get("bond", 0.0)) + bg, 2)
    ep_gain = int(round(gain * EP_PER_POINT * DEV_COEF_SIGN))
    d["ep"] = int(d.get("ep", 0)) + ep_gain
    if d.get("dev_date") != ts:
        d["dev_date"] = ts; d["dev_today"] = 0
    d["dev_today"] = int(d.get("dev_today", 0)) + ep_gain
    d["last_sign"] = ts
    if ts not in (d.get("sign_dates") or []):
        d.setdefault("sign_dates", []).append(ts)
    _prune(d)
    _save(d)
    name, sub, icon, nxt = bond_level(d["bond"])
    return json.dumps({"ok": True, "gain": gain, "extra": extra, "consecutive": days,
                       "bond_gain": bg, "bond": d["bond"], "tier": name, "sub": sub,
                       "icon": icon, "next": nxt, "deducted": deducted,
                       "ep_gain": ep_gain, "points": d["points"], "ep": d["ep"]},
                      ensure_ascii=False)


# ==================== 24 点 ====================
def _solvable(nums):
    import itertools
    def f(vals):
        if len(vals) == 1:
            return abs(vals[0] - 24) < 1e-5
        for i in range(len(vals)):
            for j in range(len(vals)):
                if i == j: continue
                rest = [vals[k] for k in range(len(vals)) if k != i and k != j]
                a, b = vals[i], vals[j]
                cands = [a + b, a - b, a * b]
                if abs(b) > 1e-9: cands.append(a / b)
                for c in cands:
                    if f(rest + [c]): return True
        return False
    return f([float(x) for x in nums])


def new_24():
    import random, json
    while True:
        nums = [random.randint(1, 13) for _ in range(4)]
        if _solvable(nums):
            return json.dumps({"nums": nums})


def submit_24(nums, expr):
    import json, re as _re
    try:
        if isinstance(nums, str):
            nums = json.loads(nums)
        else:
            nums = list(nums)
    except Exception:
        return json.dumps({"ok": False, "reason": "error", "msg": "bad nums"})
    res = {"ok": False}
    try:
        e = (expr or "").strip()
        if not _re.fullmatch(r"[0-9\+\-\*/()\s]+", e):
            res["reason"] = "chars"; return json.dumps(res)
        used = [int(x) for x in _re.findall(r"\d+", e)]
        if sorted(used) != sorted(int(x) for x in nums):
            res["reason"] = "numbers"; return json.dumps(res)
        v = eval(e, {"__builtins__": {}}, {})
        if abs(float(v) - 24) > 1e-5:
            res = {"ok": False, "reason": "wrong", "value": float(v)}; return json.dumps(res)
        d = _load()
        today = date.today().isoformat()
        if d.get("24_date") != today:
            d["24_date"] = today; d["24_count"] = 0
        d["24_count"] = int(d.get("24_count", 0)) + 1
        gained = 50
        d["points"] = int(d.get("points", 0)) + 50
        ep_gain = int(round(50 * EP_PER_POINT * 2.0))
        d["ep"] = int(d.get("ep", 0)) + ep_gain
        d["game24_total"] = int(d.get("game24_total", 0)) + 1
        _save(d)
        return json.dumps({"ok": True, "gain": gained, "ep_gain": ep_gain,
                           "points": d["points"], "total": d["game24_total"]}, ensure_ascii=False)
    except Exception as ex:
        res = {"ok": False, "reason": "error", "msg": str(ex)}
        return json.dumps(res)


# ==================== Memory 翻牌（单机版：免费） ====================
MEMORY_GOODS = [(5, 40), (10, 30), (20, 20), (50, 8), (100, 2)]
MEMORY_JACKPOT = [(500, 70), (1000, 30)]
_MEM = None


def _mem_board():
    import random
    pairs = []
    if random.uniform(0, 100) < 3:
        pairs.append(random.choices([a for a, _ in MEMORY_JACKPOT],
                                    [w for _, w in MEMORY_JACKPOT], k=1)[0])
    while len(pairs) < 9:
        pairs.append(random.choices([a for a, _ in MEMORY_GOODS],
                                    [w for _, w in MEMORY_GOODS], k=1)[0])
    cells = []
    for x in pairs:
        cells += [x, x]
    random.shuffle(cells)
    return [cells[r * 6:(r + 1) * 6] for r in range(3)]


def _mem_settle(m):
    pairs = sum(1 for row in m["state"] for x in row if x == 2) // 2
    d = _load()
    # 单机版免费：0 对不返还积分（本来就没扣）
    m["dev"] = 500 if pairs == 0 else pairs * 1234
    d["ep"] = int(d.get("ep", 0)) + m["dev"]
    _save(d)


def _mem_json():
    m = _MEM
    if not m:
        return json.dumps({"active": False})
    st = [[2 if (m["over"] or m["cleared"]) else x for x in row] for row in m["state"]]
    return json.dumps({"active": True, "vals": m["board"], "state": st,
                       "errors": m["errors"], "limit": 2, "gained": m["gained"],
                       "over": m["over"], "cleared": m["cleared"], "dev": m["dev"],
                       "points": _load()["points"]})


def memory_new():
    global _MEM
    _MEM = {"board": _mem_board(), "state": [[0] * 6 for _ in range(3)],
            "flipped": [], "errors": 0, "gained": 0, "over": False, "cleared": False, "dev": 0}
    return _mem_json()


def memory_flip(r, c):
    global _MEM
    m = _MEM
    if not m or m["over"] or m["cleared"]:
        return _mem_json()
    if m["state"][r][c] != 0:
        return _mem_json()
    m["state"][r][c] = 1
    m["flipped"].append((r, c))
    if len(m["flipped"]) == 2:
        (r1, c1), (r2, c2) = m["flipped"]
        a1, a2 = m["board"][r1][c1], m["board"][r2][c2]
        if a1 == a2:
            m["state"][r1][c1] = 2; m["state"][r2][c2] = 2
            m["flipped"] = []
            m["gained"] += a1
            d = _load(); d["points"] = int(d.get("points", 0)) + a1; _save(d)
            if all(all(x == 2 for x in row) for row in m["state"]):
                m["cleared"] = True
                _mem_settle(m)
        else:
            m["errors"] += 1
            if m["errors"] >= 2:
                m["over"] = True
                _mem_settle(m)
    return _mem_json()


def memory_unflip():
    """两次不匹配后，把翻开的两张翻回去"""
    global _MEM
    m = _MEM
    if m and len(m["flipped"]) == 2:
        for (r, c) in m["flipped"]:
            if m["state"][r][c] == 1:
                m["state"][r][c] = 0
        m["flipped"] = []
    return _mem_json()


# ==================== 扭蛋机（3 分/次，CD 30s，日限 1000） ====================
GACHA_LIMIT = 1000
GACHA_PRICE = 3
GACHA_CD = 30
GACHA_POOL = [
    (50, 0, "空蛋"),
    (29, 1, "普通扭蛋"),
    (15, 8, "蓝色扭蛋"),
    (5, 30, "金色扭蛋"),
    (1, 100, "彩色扭蛋"),
]


def gacha(count=1):
    import json, time, random
    try:
        count = int(count)
        if count < 1 or count > 50:
            return json.dumps({"ok": False, "reason": "count"})
        d = _load()
        now = int(time.time())
        last = int(d.get("gacha_ts", 0))
        if now - last < GACHA_CD:
            return json.dumps({"ok": False, "reason": "cd", "wait": GACHA_CD - (now - last)})
        today = date.today().isoformat()
        if d.get("gacha_date") != today:
            d["gacha_date"] = today
            d["gacha_count"] = 0
        used = int(d.get("gacha_count", 0))
        remain = GACHA_LIMIT - used
        if remain <= 0:
            return json.dumps({"ok": False, "reason": "daily"})
        if count > remain:
            return json.dumps({"ok": False, "reason": "remain", "remain": remain})
        cost = GACHA_PRICE * count
        if int(d.get("points", 0)) < cost:
            return json.dumps({"ok": False, "reason": "points", "need": cost})
        d["points"] = int(d["points"]) - cost
        d["gacha_count"] = used + count
        d["gacha_ts"] = now
        weights = [w[0] for w in GACHA_POOL]
        res = {}
        total = 0
        dev = 0
        single = None
        for _ in range(count):
            _, prize, label = random.choices(GACHA_POOL, weights=weights, k=1)[0]
            d["points"] = int(d["points"]) + prize
            total += prize
            g = int(round(prize * EP_PER_POINT * 0.6))
            d["ep"] = int(d.get("ep", 0)) + g
            dev += g
            res[label] = res.get(label, 0) + 1
            single = {"label": label, "prize": prize}
        d["gacha_total"] = int(d.get("gacha_total", 0)) + count
        _save(d)
        out = {"ok": True, "count": count, "cost": cost, "total": total, "dev": dev,
               "points": d["points"], "remain": GACHA_LIMIT - int(d["gacha_count"]),
               "results": [{"label": k, "n": v} for k, v in res.items()]}
        if count == 1:
            out["single"] = single
        return json.dumps(out, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"ok": False, "reason": "error", "msg": str(e)})


def gacha_status():
    import json, time
    d = _load()
    today = date.today().isoformat()
    used = int(d.get("gacha_count", 0)) if d.get("gacha_date") == today else 0
    wait = max(0, GACHA_CD - (int(time.time()) - int(d.get("gacha_ts", 0))))
    return json.dumps({"points": d.get("points", 0), "remain": GACHA_LIMIT - used,
                       "cd": wait, "price": GACHA_PRICE}, ensure_ascii=False)


# ==================== 应援商店 ====================
SUPPORT_ITEMS = {
    "A": {"name": "荧光棒", "icon": "🪄", "price": 20, "bond": 0.5},
    "B": {"name": "应援扇", "icon": "🪭", "price": 50, "bond": 1.5},
    "C": {"name": "手幅", "icon": "🪧", "price": 100, "bond": 3.5},
    "D": {"name": "玩偶", "icon": "🧸", "price": 200, "bond": 8.0},
    "E": {"name": "花篮", "icon": "💐", "price": 400, "bond": 20.0},
    "F": {"name": "烟花秀", "icon": "🎆", "price": 800, "bond": 45.0},
}


def shop_status():
    import json
    d = _load()
    sup = d.get("supports") or {}
    name, sub, icon, nxt = bond_level(d.get("bond", 0.0))
    items = []
    for c in "ABCDEF":
        it = SUPPORT_ITEMS[c]
        items.append({"code": c, "name": it["name"], "icon": it["icon"], "price": it["price"],
                      "bond": it["bond"], "own": int(sup.get(c, 0))})
    return json.dumps({"points": d.get("points", 0), "bond": round(float(d.get("bond", 0.0)), 2),
                       "tier": name, "sub": sub, "icon": icon, "items": items}, ensure_ascii=False)


def buy_support(code):
    import json
    code = str(code).upper()
    if code not in SUPPORT_ITEMS:
        return json.dumps({"ok": False, "reason": "code"})
    it = SUPPORT_ITEMS[code]
    d = _load()
    if int(d.get("points", 0)) < it["price"]:
        return json.dumps({"ok": False, "reason": "points"})
    d["points"] = int(d["points"]) - it["price"]
    sup = d.setdefault("supports", {})
    sup[code] = int(sup.get(code, 0)) + 1
    _save(d)
    return json.dumps({"ok": True, "points": d["points"], "own": sup[code], "name": it["name"]}, ensure_ascii=False)


def use_support(code):
    import json
    code = str(code).upper()
    if code not in SUPPORT_ITEMS:
        return json.dumps({"ok": False, "reason": "code"})
    d = _load()
    sup = d.get("supports") or {}
    if int(sup.get(code, 0)) <= 0:
        return json.dumps({"ok": False, "reason": "none"})
    _settle(d)
    it = SUPPORT_ITEMS[code]
    sup[code] = int(sup[code]) - 1
    if sup[code] <= 0:
        sup.pop(code, None)
    d["supports"] = sup
    d["bond"] = round(float(d.get("bond", 0.0)) + it["bond"], 2)
    _save(d)
    name, sub, icon, nxt = bond_level(d["bond"])
    return json.dumps({"ok": True, "bond": d["bond"], "gain": it["bond"], "tier": name,
                       "sub": sub, "icon": icon, "name": it["name"], "own": sup.get(code, 0)},
                      ensure_ascii=False)


# ==================== 刮刮乐 ====================
SCRATCH_CD = 30


def scratch_buy(game, face):
    import json, time
    face = int(face)
    try:
        d = _load()
        now = int(time.time())
        last = int(d.get("scratch_ts", 0))
        if now - last < SCRATCH_CD:
            return json.dumps({"ok": False, "reason": "cd", "wait": SCRATCH_CD - (now - last)})
        if int(d.get("points", 0)) < face:
            return json.dumps({"ok": False, "reason": "points", "need": face})
        import scratch as _sc
        r = json.loads(_sc.gen(game, face))
        win = int(r.get("win", 0))
        d["points"] = int(d["points"]) - face + win
        # 中奖也按 bot 同规则发 Dev（ep_gain = 中奖积分 × EP_PER_POINT × 1.0）
        ep_gain = 0
        if win > 0:
            ep_gain = int(round(win * EP_PER_POINT * 1.0))
            d["ep"] = int(d.get("ep", 0)) + ep_gain
        d["scratch_ts"] = now
        d["scratch_total"] = int(d.get("scratch_total", 0)) + 1
        _save(d)
        return json.dumps({"ok": True, "ui": r["ui"], "win": win, "face": face,
                           "ep_gain": ep_gain, "points": d["points"]}, ensure_ascii=False)
    except Exception as e:
        import traceback
        return json.dumps({"ok": False, "reason": "error", "msg": str(e) + " | " + traceback.format_exc()[-300:]})


# ==================== 兑换码 ====================
REDEEM_PREFIXES = {"FEC", "MNR", "HRK", "ARI", "SZK"}
REDEEM_VALUE = 100


def _lid(ch):
    return ord(ch) - 64          # A=1 … Z=26


def _next_same_value(li):
    """字母序号向前环扫，直到找到「值相同」(序号 mod 10) 的下一个字母"""
    v = li % 10
    j = li
    for _ in range(26):
        j = (j % 26) + 1
        if j % 10 == v:
            return j
    return li


def redeem(code):
    """[前缀3][中段4: L1 D1 L2 D2][尾段3 字母]
       数字步长 s = (D2-D1) mod 10 ∈ {1,3,7,9}
       字母步长 l = (L2-L1) mod 26，与 26 互质
       排布 k=0..9：数字 (D1+k*s)%10 ← 字母 (L1+k*l) mod 26
       尾段：数字→基础字母；若该字母已用过 → 顺序环扫下一个同值字母"""
    import json, math, re
    bad = lambda why: json.dumps({"ok": False, "reason": why})
    raw = re.sub(r"[\s\-]", "", str(code or "")).upper()
    if len(raw) != 10:
        return bad("invalid")
    pre, mid, tail = raw[:3], raw[3:7], raw[7:]
    if pre not in REDEEM_PREFIXES:
        return bad("invalid")
    L1, D1, L2, D2 = mid[0], mid[1], mid[2], mid[3]
    if not (L1.isalpha() and L2.isalpha() and D1.isdigit() and D2.isdigit()):
        return bad("invalid")
    if not tail.isalpha():
        return bad("invalid")
    s = (int(D2) - int(D1)) % 10
    if s not in (1, 3, 7, 9):
        return bad("invalid")
    l1, l2 = _lid(L1), _lid(L2)
    if not (1 <= l1 <= 26 and 1 <= l2 <= 26):
        return bad("invalid")
    l = (l2 - l1) % 26
    if l == 0 or math.gcd(l, 26) != 1:
        return bad("invalid")

    dmap, lmap = {}, {}     # digit -> base letter index / index -> digit
    for k in range(10):
        d = (int(D1) + k * s) % 10
        li = ((l1 - 1 + k * l) % 26) + 1
        dmap[d] = li
        lmap[li] = d

    # 尾段：双指针模型。
    #   数字指针：从 D1 每次 +s（10 刻度循环）；字母指针：从 L1 每次 +l（26 刻度循环）
    #   某数字第 t 次被指到 → 取此刻字母指针所指字母（第 0 次 = 第一次）
    base_k = {}
    for k in range(10):
        base_k[(int(D1) + k * s) % 10] = k

    def _enc(serial):
        cnt = {}; out = []
        for ch in serial:
            d = int(ch); t = cnt.get(d, 0); cnt[d] = t + 1
            li = ((l1 - 1) + (base_k[d] + 10 * t) * l) % 26 + 1
            out.append(chr(64 + li))
        return "".join(out)

    serial = None
    for n in range(1000):
        t3 = "%03d" % n
        if _enc(t3) == tail:
            serial = t3
            break
    if serial is None:
        return bad("invalid")
    digits = [int(x) for x in serial]

    d = _load()
    used_codes = d.get("redeem_used") or []
    if raw in used_codes:
        return bad("used")
    d["points"] = int(d.get("points", 0)) + REDEEM_VALUE
    used_codes.append(raw)
    d["redeem_used"] = used_codes
    _save(d)
    return json.dumps({"ok": True, "gain": REDEEM_VALUE, "points": d["points"],
                       "serial": "".join(str(x) for x in digits)}, ensure_ascii=False)


# ==================== 娱乐个人信息 ====================
def profile():
    import json
    d = _load()
    name, sub, icon, nxt = bond_level(d.get("bond", 0.0))
    sup = d.get("supports") or {}
    return json.dumps({
        "points": int(d.get("points", 0)), "ep": int(d.get("ep", 0)),
        "bond": round(float(d.get("bond", 0.0)), 2), "tier": name, "sub": sub, "next": nxt,
        "consecutive": int(d.get("consecutive_days", 0)),
        "month_signs": len(d.get("sign_dates") or []),
        "gacha_total": int(d.get("gacha_total", 0)),
        "h24_total": int(d.get("game24_total", 0)),
        "scratch_total": int(d.get("scratch_total", 0)),
        "support_total": sum(int(v) for v in sup.values()),
        "redeem_used": len(d.get("redeem_used") or []),
        "mine_win": d.get("mine_win") if isinstance(d.get("mine_win"), dict) else {},
        "mine_best": d.get("mine_best") if isinstance(d.get("mine_best"), dict) else {},
    }, ensure_ascii=False, default=str)


# ==================== 扫雷 ====================
MINE_REWARD = {"beg": 50, "mid": 100, "adv": 200}
MINE_DEV_COEF = 1.5


def _mine_ensure(d):
    if not isinstance(d.get("mine_win"), dict):
        d["mine_win"] = {}
    if not isinstance(d.get("mine_best"), dict):
        d["mine_best"] = {}
    return d


def mine_status():
    import json
    d = _mine_ensure(_load())
    return json.dumps({"ok": True,
                       "win": d["mine_win"], "best": d["mine_best"],
                       "points": int(d.get("points", 0))}, ensure_ascii=False)


def mine_finish(diff, win, seconds):
    import json
    try:
        diff = str(diff)
        if diff not in MINE_REWARD:
            return json.dumps({"ok": False, "reason": "diff"})
        sec = round(float(seconds or 0), 2)
        d = _mine_ensure(_load())
        reward = 0; ep_gain = 0
        if bool(win):
            reward = MINE_REWARD[diff]
            d["points"] = int(d.get("points", 0)) + reward
            ep_gain = int(round(reward * EP_PER_POINT * MINE_DEV_COEF))
            d["ep"] = int(d.get("ep", 0)) + ep_gain
            d["mine_win"][diff] = int(d["mine_win"].get(diff, 0)) + 1
            if sec > 0:
                best = float(d["mine_best"].get(diff, 0) or 0)
                if best <= 0 or sec < best:
                    d["mine_best"][diff] = sec
        _save(d)
        return json.dumps({"ok": True, "reward": reward, "ep_gain": ep_gain,
                           "win": d["mine_win"], "best": d["mine_best"],
                           "points": int(d.get("points", 0))}, ensure_ascii=False)
    except Exception as ex:
        return json.dumps({"ok": False, "reason": str(ex)})


# ==================== 引继码（新：紧凑 ID + 校验码 + 密码） ====================
from datetime import date as _date0

_B36 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_EPOCH = _date0(2020, 1, 1)


def _b36e(n: int) -> str:
    n = int(n)
    if n == 0:
        return "0"
    out = []
    while n:
        n, r = divmod(n, 36)
        out.append(_B36[r])
    return "".join(reversed(out))


def _b36d(s: str) -> int:
    n = 0
    for ch in str(s).strip().upper():
        n = n * 36 + _B36.index(ch)
    return n


def _vi_put(buf, n):
    n = int(n)
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            buf.append(b | 0x80)
        else:
            buf.append(b)
            return


def _vi_get(buf, i):
    n = 0; sh = 0
    while True:
        b = buf[i]; i += 1
        n |= (b & 0x7F) << sh
        if not (b & 0x80):
            return n, i
        sh += 7


def _d2n(ds):
    """日期串 → 距 2020-01-01 的天数 + 1；空/坏 → 0"""
    if not ds:
        return 0
    try:
        from datetime import datetime as _dt
        d = _dt.strptime(str(ds)[:10], "%Y-%m-%d").date()
        return (d - _EPOCH).days + 1
    except Exception:
        return 0


def _n2d(n):
    if not n:
        return ""
    from datetime import timedelta as _td
    return (_EPOCH + _td(days=int(n) - 1)).isoformat()


def _checksum(idstr: str, pwd: str) -> str:
    import hashlib
    h = hashlib.sha256((str(idstr) + "|" + str(pwd).strip()).encode("utf-8")).digest()
    v = int.from_bytes(h[:4], "big") % (36 ** 5)
    return _b36e(v).rjust(5, "0")



# ==================== 兑换码紧凑序号（引继码 v4 用） ====================
# 码（去连字符 10 字符）→ 28 位序号：
#   bits 27..25 prefix(3) | 24..20 L1-1(5) | 19..16 D1(4) | 15..14 s_idx(2) | 13..10 l_idx(4) | 9..0 serial(10)
_CODE_PREFIX_ORDER = ["FEC", "MNR", "HRK", "ARI", "SZK"]
_CODE_S_LIST = [1, 3, 7, 9]
_CODE_L_LIST = [x for x in range(1, 26) if __import__("math").gcd(x, 26) == 1]


def _code_norm(code):
    import re
    return re.sub(r"[\s\-]", "", str(code or "")).upper()


def _code_to_serial(code):
    """兑换码 → 28 位序号；不合法返回 None"""
    raw = _code_norm(code)
    if len(raw) != 10:
        return None
    pre, mid, tail = raw[:3], raw[3:7], raw[7:]
    if pre not in _CODE_PREFIX_ORDER:
        return None
    L1, D1, L2, D2 = mid[0], mid[1], mid[2], mid[3]
    if not (L1.isalpha() and L2.isalpha() and D1.isdigit() and D2.isdigit() and tail.isalpha()):
        return None
    s = (int(D2) - int(D1)) % 10
    l = (_lid(L2) - _lid(L1)) % 26
    if s not in _CODE_S_LIST or l not in _CODE_L_LIST:
        return None
    l1 = _lid(L1)
    # 用 redeem 同款双指针模型反推 serial（0..999）
    base_k = {}
    for k in range(10):
        base_k[(int(D1) + k * s) % 10] = k

    def _enc(serial):
        cnt = {}; out = []
        for ch in serial:
            d = int(ch); t = cnt.get(d, 0); cnt[d] = t + 1
            li = ((l1 - 1) + (base_k[d] + 10 * t) * l) % 26 + 1
            out.append(chr(64 + li))
        return "".join(out)

    serial = None
    for n in range(1000):
        t3 = "%03d" % n
        if _enc(t3) == tail:
            serial = n
            break
    if serial is None:
        return None
    val = serial
    val |= _CODE_L_LIST.index(l) << 10
    val |= _CODE_S_LIST.index(s) << 14
    val |= int(D1) << 16
    val |= (l1 - 1) << 20
    val |= _CODE_PREFIX_ORDER.index(pre) << 25
    return val


def _serial_to_code(v):
    """28 位序号 → 去连字符的 10 字符兑换码（小写前缀用原样大写，和 redeem 的 raw 一致）"""
    v = int(v)
    serial = v & 0x3FF
    l_idx = (v >> 10) & 0xF
    s_idx = (v >> 14) & 0x3
    D1 = (v >> 16) & 0xF
    l1 = ((v >> 20) & 0x1F) + 1
    pidx = (v >> 25) & 0x7
    if serial > 999 or l_idx >= len(_CODE_L_LIST) or s_idx >= len(_CODE_S_LIST) \
            or D1 > 9 or l1 > 26 or pidx >= len(_CODE_PREFIX_ORDER):
        return None
    pre = _CODE_PREFIX_ORDER[pidx]
    s = _CODE_S_LIST[s_idx]
    l = _CODE_L_LIST[l_idx]
    L1 = chr(64 + l1)
    L2 = chr(64 + (((l1 - 1) + l) % 26) + 1)
    D2 = (D1 + s) % 10
    t3 = "%03d" % serial
    base_k = {}
    for k in range(10):
        base_k[(D1 + k * s) % 10] = k
    cnt = {}; tail = []
    for ch in t3:
        d = int(ch); t = cnt.get(d, 0); cnt[d] = t + 1
        li = ((l1 - 1) + (base_k[d] + 10 * t) * l) % 26 + 1
        tail.append(chr(64 + li))
    return pre + L1 + str(D1) + L2 + str(D2) + "".join(tail)


def _encode_id(d: dict) -> str:
    buf = bytearray()
    _vi_put(buf, 4)                                     # format version
    _vi_put(buf, int(d.get("points", 0) or 0))
    _vi_put(buf, int(d.get("ep", 0) or 0))
    _vi_put(buf, int(round(float(d.get("bond", 0.0) or 0.0) * 100)))
    _vi_put(buf, _d2n(d.get("bond_settle_date")))
    _vi_put(buf, int(d.get("consecutive_days", 0) or 0))
    _vi_put(buf, _d2n(d.get("last_sign")))
    _vi_put(buf, _d2n(d.get("24_date")))
    _vi_put(buf, int(d.get("24_count", 0) or 0))
    _vi_put(buf, int(d.get("game24_total", 0) or 0))
    _vi_put(buf, _d2n(d.get("gacha_date")))
    _vi_put(buf, int(d.get("gacha_count", 0) or 0))
    sup = d.get("supports") or {}
    for c in "ABCDEF":
        _vi_put(buf, int(sup.get(c, 0) or 0))
    # sign_dates → 月 key + 31 位位图
    mkey = 0; mask = 0
    try:
        from datetime import datetime as _dt
        for x in (d.get("sign_dates") or []):
            dd = _dt.strptime(str(x)[:10], "%Y-%m-%d").date()
            k = dd.year * 12 + (dd.month - 1) + 1
            if mkey == 0:
                mkey = k
            if k == mkey:
                mask |= 1 << (dd.day - 1)
    except Exception:
        pass
    _vi_put(buf, mkey)
    _vi_put(buf, mask)
    _vi_put(buf, int(d.get("gacha_total", 0) or 0))
    _vi_put(buf, int(d.get("scratch_total", 0) or 0))
    mw = d.get("mine_win") if isinstance(d.get("mine_win"), dict) else {}
    mb = d.get("mine_best") if isinstance(d.get("mine_best"), dict) else {}
    for k in ("beg", "mid", "adv"):
        _vi_put(buf, int(mw.get(k, 0) or 0))
    for k in ("beg", "mid", "adv"):
        _vi_put(buf, int(round(float(mb.get(k, 0) or 0) * 100)))
    # v4：已用兑换码 → 28 位序号，排序 + 差分 varint；解析不了的兜底存原始串
    used = d.get("redeem_used") or []
    serials = []; raws = []
    for c in used:
        v = _code_to_serial(c)
        if v is None:
            raws.append(str(c))
        else:
            serials.append(v)
    serials = sorted(set(serials))
    _vi_put(buf, len(serials))
    prev = 0
    for v in serials:
        _vi_put(buf, v - prev)
        prev = v
    _vi_put(buf, len(raws))
    for cs in raws:
        _vi_put(buf, len(cs))
        for ch in cs:
            _vi_put(buf, ord(ch))
    return _b36e(int.from_bytes(bytes(buf), "big"))


def _decode_id(idstr: str) -> dict:
    n = _b36d(idstr)
    if n <= 0:
        raise ValueError("bad id")
    blen = (n.bit_length() + 7) // 8
    buf = n.to_bytes(blen, "big")
    i = 0
    ver, i = _vi_get(buf, i)
    if ver not in (2, 3, 4):
        raise ValueError("bad version")
    d = {}
    d["points"], i = _vi_get(buf, i)
    d["ep"], i = _vi_get(buf, i)
    d["bond"] = round(_vi_get(buf, i)[0] / 100.0, 2); i = _vi_get(buf, i)[1]
    v, i = _vi_get(buf, i); d["bond_settle_date"] = _n2d(v) or date.today().isoformat()
    d["consecutive_days"], i = _vi_get(buf, i)
    v, i = _vi_get(buf, i); d["last_sign"] = _n2d(v) or None
    v, i = _vi_get(buf, i); d["24_date"] = _n2d(v)
    d["24_count"], i = _vi_get(buf, i)
    d["game24_total"], i = _vi_get(buf, i)
    v, i = _vi_get(buf, i); d["gacha_date"] = _n2d(v)
    d["gacha_count"], i = _vi_get(buf, i)
    sup = {}
    for c in "ABCDEF":
        v, i = _vi_get(buf, i)
        if v:
            sup[c] = v
    d["supports"] = sup
    mkey, i = _vi_get(buf, i)
    mask, i = _vi_get(buf, i)
    sd = []
    if mkey:
        y = (mkey - 1) // 12; mo = (mkey - 1) % 12 + 1
        for day in range(1, 32):
            if mask & (1 << (day - 1)):
                try:
                    sd.append(date(y, mo, day).isoformat())
                except Exception:
                    pass
    d["sign_dates"] = sd
    d["gacha_total"], i = _vi_get(buf, i)
    d["scratch_total"], i = _vi_get(buf, i)
    if ver < 4:
        cnt, i = _vi_get(buf, i)
        used = []
        for _ in range(int(cnt)):
            ln, i = _vi_get(buf, i)
            used.append(bytes(buf[i:i + ln]).decode("ascii", "ignore"))
            i += ln
    else:
        used = []
    if ver >= 3:
        mw = {}
        for k in ("beg", "mid", "adv"):
            v, i = _vi_get(buf, i)
            if v:
                mw[k] = int(v)
        mb = {}
        for k in ("beg", "mid", "adv"):
            v, i = _vi_get(buf, i)
            if v:
                mb[k] = round(v / 100.0, 2)
        d["mine_win"] = mw
        d["mine_best"] = mb
    if ver >= 4:
        try:
            cnt, i = _vi_get(buf, i)
            acc = 0
            for _ in range(int(cnt)):
                dv, i = _vi_get(buf, i)
                acc += dv
                code = _serial_to_code(acc)
                if code:
                    used.append(code)
            rcnt, i = _vi_get(buf, i)
            for _ in range(int(rcnt)):
                ln, i = _vi_get(buf, i)
                used.append(bytes(buf[i:i + ln]).decode("ascii", "ignore"))
                i += ln
        except Exception:
            pass
    d["redeem_used"] = used
    return d


def build_transfer(pwd):
    """App 导出：用当前 ent.json + 密码 → {id, chk}"""
    import json
    pwd = str(pwd or "").strip()
    if not (4 <= len(pwd) <= 8 and pwd.isalnum()):
        return json.dumps({"ok": False, "reason": "pwd"})
    d = _load()
    idstr = _encode_id(d)
    return json.dumps({"ok": True, "id": idstr, "chk": _checksum(idstr, pwd)}, ensure_ascii=False)


def import_transfer(idstr, chk, pwd):
    """App 导入：三框（ID / 校验码 / 密码）"""
    import json
    idstr = "".join(str(idstr or "").split()).upper()
    chk = "".join(str(chk or "").split()).upper()
    pwd = str(pwd or "").strip()
    if not idstr or len(chk) != 5 or not pwd:
        return json.dumps({"ok": False, "reason": "bad"})
    try:
        if _checksum(idstr, pwd) != chk:
            return json.dumps({"ok": False, "reason": "wrong"})
        d = _decode_id(idstr)
    except Exception:
        return json.dumps({"ok": False, "reason": "bad"})
    # 组装完整 ent.json（缺省字段补默认）
    base = _default()
    base.update(d)
    base.setdefault("redeem_used", [])
    if not isinstance(base.get("mine_win"), dict):
        base["mine_win"] = {}
    if not isinstance(base.get("mine_best"), dict):
        base["mine_best"] = {}
    base["gacha_ts"] = 0
    base["scratch_ts"] = 0
    _save(base)
    return json.dumps({"ok": True, "points": int(base.get("points", 0))}, ensure_ascii=False)



# ==================== 双色球（本地版；规则同 bot；状态单独存 lottery_local.json，不进引继码） ====================
import time as _time
from math import comb as _comb

LOTTERY_PRICE = 2
LOTTERY_MAX_RED = 20
LOTTERY_MAX_BLUE = 16
LOTTERY_MAX_MULTIPLE = 99
LOTTERY_MAX_TICKETS = 10000
LOTTERY_MAX_COST = 20000
LOTTERY_DEV_COEF = 1.5
LOTTERY_DRAW_WEEKDAYS = (1, 3, 6)        # 周二 / 周四 / 周日（Mon=0）
LOTTERY_CLOSE_HM = (20, 0)
LOTTERY_DRAW_HM = (21, 15)
LOTTERY_REWARD = {
    (6, True): 1000000, (6, False): 250000, (5, True): 3000,
    (5, False): 200, (4, True): 200, (4, False): 10,
    (3, True): 10, (2, True): 5, (1, True): 5, (0, True): 5,
}


def _lot_path():
    return Path(_DATA_DIR) / "lottery_local.json"


def _lot_read():
    try:
        p = _lot_path()
        if p.exists():
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
    except Exception:
        pass
    return {}


def _lot_write(d):
    try:
        _lot_path().write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _lot_next_draw(now):
    for i in range(15):
        d = now.date() + timedelta(days=i)
        if d.weekday() in LOTTERY_DRAW_WEEKDAYS:
            dt = datetime(d.year, d.month, d.day, LOTTERY_DRAW_HM[0], LOTTERY_DRAW_HM[1])
            if dt > now:
                return dt
    return now + timedelta(days=1)


def _lot_close(draw_dt):
    return draw_dt.replace(hour=LOTTERY_CLOSE_HM[0], minute=LOTTERY_CLOSE_HM[1], second=0, microsecond=0)


def _lot_ticket_prize(t, drawn, win_blue):
    try:
        multiple = max(1, int(t.get("multiple", 1) or 1))
        blues = list(t.get("blues") or [])
        b_hit = 1 if win_blue in blues else 0
        b_miss = len(blues) - b_hit
        total = 0
        if t.get("mode") == "dantuo":
            dan = set(t.get("dan") or [])
            tuo = set(t.get("tuo") or [])
            need = 6 - len(dan)
            if need < 0 or len(tuo) < need:
                return 0
            d_hit = len(dan & drawn)
            t_hit = len(tuo & drawn)
            t_miss = len(tuo) - t_hit
            for j in range(0, need + 1):
                if j > t_hit or (need - j) > t_miss:
                    continue
                cnt = _comb(t_hit, j) * _comb(t_miss, need - j)
                k = d_hit + j
                if b_hit:
                    total += cnt * b_hit * LOTTERY_REWARD.get((k, True), 0)
                if b_miss:
                    total += cnt * b_miss * LOTTERY_REWARD.get((k, False), 0)
        else:
            reds = set(t.get("reds") or [])
            n = len(reds)
            if n < 6:
                return 0
            hit = len(reds & drawn)
            miss = n - hit
            for k in range(0, 7):
                if k > hit or (6 - k) > miss:
                    continue
                cnt = _comb(hit, k) * _comb(miss, 6 - k)
                if b_hit:
                    total += cnt * b_hit * LOTTERY_REWARD.get((k, True), 0)
                if b_miss:
                    total += cnt * b_miss * LOTTERY_REWARD.get((k, False), 0)
        return int(total * multiple)
    except Exception:
        return 0


def _lot_finalize(st):
    """开奖：随机生成红/蓝球，结算本期所有票的奖金（积分 + Dev×1.5）"""
    reds = sorted(random.sample(range(1, 34), 6))
    blue = random.randint(1, 16)
    drawn = set(reds)
    win_total = 0
    bets_total = 0
    for t in st.get("bets") or []:
        bets_total += int(t.get("count", 1) or 1)
        win_total += _lot_ticket_prize(t, drawn, blue)
    dev = 0
    if win_total > 0:
        d = _load()
        d["points"] = int(d.get("points", 0)) + int(win_total)
        dev = int(round(win_total * EP_PER_POINT * LOTTERY_DEV_COEF))
        d["ep"] = int(d.get("ep", 0)) + dev
        _save(d)
    st["result"] = {
        "period": st.get("period"), "reds": reds, "blue": blue,
        "win": int(win_total), "dev": int(dev),
        "bets_total": int(bets_total), "draw_ts": int(st.get("draw_ts") or 0),
    }
    return st["result"]


def _lot_sync():
    """同步状态：换期 / 到点开奖 / 错过补开（静默）"""
    now = datetime.now()
    draw_dt = _lot_next_draw(now)
    period = draw_dt.strftime("%Y%m%d")
    st = _lot_read()
    changed = False
    if not st.get("period"):
        st = {"period": period, "bets": [], "result": None,
              "draw_ts": int(draw_dt.timestamp()),
              "close_ts": int(_lot_close(draw_dt).timestamp())}
        changed = True
    elif st.get("period") != period:
        # 旧期未开 → 补开（静默）；记录到 last 展示
        if st.get("result") is None and st.get("bets"):
            _lot_finalize(st)
        if st.get("result"):
            st["last"] = st["result"]
        st["period"] = period
        st["bets"] = []
        st["result"] = None
        st["draw_ts"] = int(draw_dt.timestamp())
        st["close_ts"] = int(_lot_close(draw_dt).timestamp())
        changed = True
    # 到点开奖（含空开，保证推进）
    if st.get("result") is None and _time.time() >= int(st.get("draw_ts") or 0):
        _lot_finalize(st)
        st["last"] = st["result"]
        changed = True
    if changed:
        _lot_write(st)
    return st, now


def _lot_public_bets(st):
    out = []
    for t in st.get("bets") or []:
        out.append({
            "mode": t.get("mode", "single"),
            "reds": t.get("reds") or [], "dan": t.get("dan") or [], "tuo": t.get("tuo") or [],
            "blues": t.get("blues") or [], "multiple": int(t.get("multiple", 1) or 1),
            "count": int(t.get("count", 1) or 1), "cost": int(t.get("cost", 0) or 0),
        })
    return out


def lottery_state():
    """双色球状态（UI 用）"""
    try:
        st, now = _lot_sync()
        d = _load()
        now_ts = int(now.timestamp())
        if st.get("result") is not None:
            phase = "drawn"
        elif now_ts >= int(st.get("close_ts") or 0):
            phase = "closed"
        else:
            phase = "open"
        return json.dumps({
            "ok": True, "now": now_ts,
            "period": st.get("period"), "draw_ts": int(st.get("draw_ts") or 0),
            "close_ts": int(st.get("close_ts") or 0),
            "phase": phase, "bets": _lot_public_bets(st),
            "bets_total": sum(int(t.get("count", 1) or 1) for t in (st.get("bets") or [])),
            "result": st.get("result"), "last": st.get("last"),
            "points": int(d.get("points", 0)), "ep": int(d.get("ep", 0)),
            "price": LOTTERY_PRICE, "max_multiple": LOTTERY_MAX_MULTIPLE,
        }, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"ok": False, "reason": "error", "msg": str(e)})


def lottery_buy(payload):
    """购买：payload JSON {mode,reds,dan,tuo,blues,multiple}"""
    try:
        p = json.loads(payload) if isinstance(payload, str) else (payload or {})
        st, now = _lot_sync()
        if st.get("result") is not None:
            return json.dumps({"ok": False, "reason": "drawn"})
        if int(now.timestamp()) >= int(st.get("close_ts") or 0):
            return json.dumps({"ok": False, "reason": "closed",
                               "draw_ts": int(st.get("draw_ts") or 0)}, ensure_ascii=False)
        mode = str(p.get("mode") or "single")
        multiple = int(p.get("multiple", 1) or 1)
        if multiple < 1 or multiple > LOTTERY_MAX_MULTIPLE:
            return json.dumps({"ok": False, "reason": "multiple"})
        def _ints(key):
            out = []
            for x in (p.get(key) or []):
                try:
                    out.append(int(x))
                except Exception:
                    pass
            return sorted(out)
        reds = _ints("reds"); dan = _ints("dan"); tuo = _ints("tuo"); blues = _ints("blues")
        if len(blues) < 1 or len(blues) > LOTTERY_MAX_BLUE or len(set(blues)) != len(blues) \
                or any(b < 1 or b > 16 for b in blues):
            return json.dumps({"ok": False, "reason": "blue"})
        if mode == "dantuo":
            if len(dan) < 1 or len(dan) > 6:
                return json.dumps({"ok": False, "reason": "dan"})
            need = 6 - len(dan)
            if len(tuo) < need:
                return json.dumps({"ok": False, "reason": "tuo"})
            if len(dan) + len(tuo) > LOTTERY_MAX_RED:
                return json.dumps({"ok": False, "reason": "maxred"})
            if len(set(dan + tuo)) != len(dan + tuo):
                return json.dumps({"ok": False, "reason": "dup"})
            if any(r < 1 or r > 33 for r in dan + tuo):
                return json.dumps({"ok": False, "reason": "red"})
            count = _comb(len(tuo), need) * len(blues) * multiple
        else:
            if len(reds) < 6 or len(reds) > LOTTERY_MAX_RED:
                return json.dumps({"ok": False, "reason": "reds"})
            if len(set(reds)) != len(reds) or any(r < 1 or r > 33 for r in reds):
                return json.dumps({"ok": False, "reason": "red"})
            if mode == "single" and (len(reds) != 6 or len(blues) != 1):
                return json.dumps({"ok": False, "reason": "single"})
            count = _comb(len(reds), 6) * len(blues) * multiple
        cost = int(count) * LOTTERY_PRICE
        if count > LOTTERY_MAX_TICKETS or cost > LOTTERY_MAX_COST:
            return json.dumps({"ok": False, "reason": "max", "count": int(count), "cost": int(cost)})
        d = _load()
        if int(d.get("points", 0)) < cost:
            return json.dumps({"ok": False, "reason": "points", "need": cost,
                               "points": int(d.get("points", 0))})
        d["points"] = int(d.get("points", 0)) - cost
        _save(d)
        t = {"mode": mode, "reds": reds if mode != "dantuo" else [],
             "dan": dan if mode == "dantuo" else [], "tuo": tuo if mode == "dantuo" else [],
             "blues": blues, "multiple": multiple, "count": int(count), "cost": int(cost)}
        st.setdefault("bets", []).append(t)
        _lot_write(st)
        return lottery_state()
    except Exception as e:
        return json.dumps({"ok": False, "reason": "error", "msg": str(e)})



# ==================== 3D（本地版；规则同 bot：每日 20:30 停售 / 21:15 开奖） ====================
LOTTERY3D_PRICE = 2
LOTTERY3D_DEV_COEF = 1.5
LOTTERY3D_CLOSE_HM = (20, 30)
LOTTERY3D_DRAW_HM = (21, 15)
LOTTERY3D_PRIZES = {"single": 1040, "group3": 346, "group6": 173}


def _lot3_path():
    return Path(_DATA_DIR) / "lottery3d_local.json"


def _lot3_read():
    try:
        p = _lot3_path()
        if p.exists():
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                return d
    except Exception:
        pass
    return {}


def _lot3_write(d):
    try:
        _lot3_path().write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _lot3_next_draw(now):
    for i in range(3):
        day = now.date() + timedelta(days=i)
        dt = datetime(day.year, day.month, day.day, LOTTERY3D_DRAW_HM[0], LOTTERY3D_DRAW_HM[1])
        if dt > now:
            return dt
    return now + timedelta(days=1)


def _lot3_ticket_prize(t, win_digits):
    typ = t.get("type")
    d = list(t.get("digits") or [])
    mult = max(1, int(t.get("multiple", 1) or 1))
    w = list(win_digits)
    if typ == "single":
        return int(LOTTERY3D_PRIZES["single"]) * mult if d == w else 0
    if sorted(d) != sorted(w):
        return 0
    key = "group3" if typ == "group3" else "group6"
    return int(LOTTERY3D_PRIZES.get(key, 0)) * mult


def _lot3_finalize(st):
    win = [random.randint(0, 9) for _ in range(3)]
    total = 0
    bets_total = 0
    for t in st.get("bets") or []:
        bets_total += 1
        total += _lot3_ticket_prize(t, win)
    dev = 0
    if total > 0:
        d = _load()
        d["points"] = int(d.get("points", 0)) + int(total)
        dev = int(round(total * EP_PER_POINT * LOTTERY3D_DEV_COEF))
        d["ep"] = int(d.get("ep", 0)) + dev
        _save(d)
    st["result"] = {"period": st.get("period"), "digits": win,
                    "win": int(total), "dev": int(dev),
                    "bets_total": int(bets_total), "draw_ts": int(st.get("draw_ts") or 0)}
    return st["result"]


def _lot3_sync():
    now = datetime.now()
    draw_dt = _lot3_next_draw(now)
    period = draw_dt.strftime("%Y%m%d")
    st = _lot3_read()
    changed = False
    if not st.get("period"):
        st = {"period": period, "bets": [], "result": None,
              "draw_ts": int(draw_dt.timestamp()),
              "close_ts": int(draw_dt.replace(hour=LOTTERY3D_CLOSE_HM[0], minute=LOTTERY3D_CLOSE_HM[1],
                                              second=0, microsecond=0).timestamp())}
        changed = True
    elif st.get("period") != period:
        if st.get("result") is None and st.get("bets"):
            _lot3_finalize(st)
        if st.get("result"):
            st["last"] = st["result"]
        st["period"] = period
        st["bets"] = []
        st["result"] = None
        st["draw_ts"] = int(draw_dt.timestamp())
        st["close_ts"] = int(draw_dt.replace(hour=LOTTERY3D_CLOSE_HM[0], minute=LOTTERY3D_CLOSE_HM[1],
                                             second=0, microsecond=0).timestamp())
        changed = True
    if st.get("result") is None and _time.time() >= int(st.get("draw_ts") or 0):
        _lot3_finalize(st)
        st["last"] = st["result"]
        changed = True
    if changed:
        _lot3_write(st)
    return st, now


TYPE_LABEL_3D = {"single": "单选", "group3": "组选3", "group6": "组选6"}


def lottery3d_state():
    try:
        st, now = _lot3_sync()
        d = _load()
        now_ts = int(now.timestamp())
        if st.get("result") is not None:
            phase = "drawn"
        elif now_ts >= int(st.get("close_ts") or 0):
            phase = "closed"
        else:
            phase = "open"
        bets = []
        for t in st.get("bets") or []:
            bets.append({"type": t.get("type"), "label": TYPE_LABEL_3D.get(t.get("type"), ""),
                         "digits": t.get("digits") or [], "multiple": int(t.get("multiple", 1) or 1),
                         "cost": int(t.get("cost", 0) or 0)})
        return json.dumps({
            "ok": True, "now": now_ts, "period": st.get("period"),
            "draw_ts": int(st.get("draw_ts") or 0), "close_ts": int(st.get("close_ts") or 0),
            "phase": phase, "bets": bets, "bets_total": len(bets),
            "result": st.get("result"), "last": st.get("last"),
            "points": int(d.get("points", 0)), "price": LOTTERY3D_PRICE,
        }, ensure_ascii=False)
    except Exception as e:
        return json.dumps({"ok": False, "reason": "error", "msg": str(e)})


def lottery3d_buy(payload):
    try:
        p = json.loads(payload) if isinstance(payload, str) else (payload or {})
        st, now = _lot3_sync()
        if st.get("result") is not None:
            return json.dumps({"ok": False, "reason": "drawn"})
        if int(now.timestamp()) >= int(st.get("close_ts") or 0):
            return json.dumps({"ok": False, "reason": "closed", "draw_ts": int(st.get("draw_ts") or 0)})
        kind = str(p.get("kind") or "single")
        digits = [int(x) for x in (p.get("digits") or [])]
        multiple = int(p.get("multiple", 1) or 1)
        if len(digits) != 3 or any(dd < 0 or dd > 9 for dd in digits):
            return json.dumps({"ok": False, "reason": "digits"})
        if multiple < 1 or multiple > LOTTERY_MAX_MULTIPLE:
            return json.dumps({"ok": False, "reason": "multiple"})
        if kind == "single":
            typ = "single"
        else:
            uniq = len(set(digits))
            if uniq == 1:
                return json.dumps({"ok": False, "reason": "group_same"})
            typ = "group3" if uniq == 2 else "group6"
        cost = LOTTERY3D_PRICE * multiple
        if cost > LOTTERY_MAX_COST:
            return json.dumps({"ok": False, "reason": "max", "cost": int(cost)})
        d = _load()
        if int(d.get("points", 0)) < cost:
            return json.dumps({"ok": False, "reason": "points", "need": cost,
                               "points": int(d.get("points", 0))})
        d["points"] = int(d.get("points", 0)) - cost
        _save(d)
        st.setdefault("bets", []).append({"type": typ, "digits": digits,
                                          "multiple": multiple, "cost": cost})
        _lot3_write(st)
        return lottery3d_state()
    except Exception as e:
        return json.dumps({"ok": False, "reason": "error", "msg": str(e)})


def reset_account():
    """清空娱乐数据（回到初始）"""
    import json
    _save(_default())
    return json.dumps({"ok": True})
