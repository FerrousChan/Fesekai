# -*- coding: utf-8 -*-
"""刮刮乐生成桥：复用 ent_plugin（娱乐插件）的票面生成器"""
import json
from pathlib import Path

_pl = None

GAMES = [
    {"key": "lumina", "name": "LUMINA大奖赛", "faces": [10, 20, 50]},
    {"key": "xi", "name": "双倍心动", "faces": [10, 20, 50]},
    {"key": "bida", "name": "C位争夺战", "faces": [5, 10]},
    {"key": "anco", "name": "十倍安可", "faces": [10, 20]},
    {"key": "ganchang", "name": "赶场", "faces": [2, 5]},
    {"key": "match", "name": "JUMP!", "faces": [2, 5, 10, 20, 50, 100]},
]


def games_json():
    return json.dumps(GAMES, ensure_ascii=False)


def _get():
    global _pl
    if _pl is None:
        import os as _os
        import ent as _ent
        try:
            _os.chdir(_ent._DATA_DIR)          # 先切到可写目录（插件 __init__ 里会写相对路径文件）
        except Exception:
            pass
        import ent_plugin
        _pl = ent_plugin.SignInPlugin()
        try:
            _pl.data_file = str(Path(_ent._DATA_DIR) / "signin_global.json")
        except Exception:
            pass
    return _pl


def gen(game, face):
    """返回 JSON: {"ui": 给 HTML 的票面, "win": 中奖金额, "face": 面值}"""
    pl = _get()
    genf = pl._scratch_gen(game)
    tk = genf(str(face), "local", code=None)
    ui = pl._scratch_ui_ticket(tk)
    return json.dumps({"ui": ui, "win": int(ui.get("total", 0) or 0),
                       "face": int(ui.get("face", face) or face)}, ensure_ascii=False)
