# -*- coding: utf-8 -*-
"""音游单曲分数计算（从 Rhythm Game Calc 插件移植）"""
import math, json

MAIMAI_TABLE = [
    (100.5, 0.224), (100.4999, 0.222), (100.0, 0.216), (99.9999, 0.214),
    (99.5, 0.211), (99.0, 0.208), (98.9999, 0.206), (98.0, 0.203),
    (97.0, 0.200), (96.9999, 0.176), (94.0, 0.168), (90.0, 0.152),
    (80.0, 0.136), (79.9999, 0.128), (75.0, 0.120), (70.0, 0.112),
    (60.0, 0.096), (50.0, 0.080), (40.0, 0.064), (30.0, 0.048),
    (20.0, 0.032), (10.0, 0.016),
]


def _mai_mult(achi):
    for th, m in MAIMAI_TABLE:
        if achi >= th:
            return m
    return MAIMAI_TABLE[-1][1]


def _chu_rating(diff, score):
    if score >= 1009000: return diff + 2.15
    if score >= 1007500: return diff + 2.0 + ((score - 1007500) / 100) * 0.01
    if score >= 1005000: return diff + 1.5 + ((score - 1005000) / 500) * 0.1
    if score >= 1000000: return diff + 1.0 + ((score - 1000000) / 1000) * 0.1
    if score >= 990000: return diff + 0.5 + ((score - 990000) / 2500) * 0.1
    if score >= 975000: return diff + ((score - 975000) / 2500) * 0.1
    if score >= 925000: return diff - 3.0
    if score >= 900000: return diff - 5.0
    if score >= 800000: return (diff - 5.0) / 2
    return 0.0


def calc(game, a, b="", c=""):
    """game: phi / arc / mai / chu / riz；a=定数, b=acc/分数/达成率, c=clear|lost 或 ap"""
    try:
        game = str(game).lower()
        diff = float(str(a).strip())
        if game == "phi":
            acc = float(str(b).strip())
            rks = 0.0 if acc < 70 else ((acc - 55) / 45) ** 2 * diff
            return json.dumps({"ok": True, "label": "单曲 rks", "value": "%.4f" % rks,
                               "sub": "定数 %s · acc %s%%" % (diff, acc)}, ensure_ascii=False)
        if game == "arc":
            score = int(float(str(b).strip()))
            status = str(c).strip().lower() or "clear"
            if score > 10000000: ptt = diff + 2
            elif score >= 9800000: ptt = diff + 1.0 + (score - 9800000) / 200000
            else: ptt = diff + (score - 9500000) / 300000
            if status == "clear": ptt += 0.2
            ptt = max(0.0, ptt)
            return json.dumps({"ok": True, "label": "单曲 ptt", "value": "%.4f" % ptt,
                               "sub": "定数 %s · 分数 %s · %s" % (diff, score, status)}, ensure_ascii=False)
        if game == "mai":
            achi = float(str(b).strip())
            is_ap = str(c).strip().lower() == "ap"
            rating = math.floor(diff * min(achi, 100.5) * _mai_mult(achi))
            if is_ap: rating += 1
            return json.dumps({"ok": True, "label": "单曲 rating", "value": str(rating),
                               "sub": "定数 %s · 达成率 %s%s" % (diff, achi, "（AP）" if is_ap else "")},
                              ensure_ascii=False)
        if game == "chu":
            score = int(float(str(b).strip()))
            return json.dumps({"ok": True, "label": "单曲 rating", "value": "%.2f" % _chu_rating(diff, score),
                               "sub": "定数 %s · 分数 %s" % (diff, score)}, ensure_ascii=False)
        if game == "riz":
            return json.dumps({"ok": False, "reason": "riz"})
        return json.dumps({"ok": False, "reason": "game"})
    except Exception as e:
        return json.dumps({"ok": False, "reason": "error", "msg": str(e)})
