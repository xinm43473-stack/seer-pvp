# -*- coding: utf-8 -*-
"""关系边常量：唯一来源是 references/catalog/editor_schema.json。

历史上 check_roster.py / build_synergy_view.py 都从「一次性脚本」
apply_edge_view_edits.py 曾 import 这些常量；该脚本已随历史目录一并删除
之后，把常量收在这里，活脚本不再依赖历史目录。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import editor_schema  # noqa: E402

_SCHEMA = editor_schema.load_schema()
EDGE_TYPES = dict(_SCHEMA["edge_types"])
MIN_NOTE = int(_SCHEMA["limits"]["edge_note_min"])
