# -*- coding: utf-8 -*-
"""App 内伪 core 模块：让插件代码无需修改即可在 Chaquopy 里 import"""
import os
from pathlib import Path


class MessageEvent:
    pass


def on_message(*args, **kwargs):
    def deco(fn):
        return fn
    return deco


class Plugin:
    def __init__(self, *args, **kwargs):
        base = Path(os.environ.get("PJSK_DATA_DIR") or (Path(__file__).resolve().parent / "pjsk_data"))
        base.mkdir(parents=True, exist_ok=True)
        self.data_dir = base
        self.plugin_dir = Path(__file__).resolve().parent
