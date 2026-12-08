"""读取与保存乾隆足迹流程的 UTF-8 文件。"""

import json
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    """原子替换，保证中断后续跑时只读取完整文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".part")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def place_key(event):
    """区分同行程中的旧地名与外地重名站点。"""
    place = event.get("place")
    if not place:
        return None
    group = event.get("trip") or event["geography"].get("city") or ""
    return sha256(f"{place}|{group}".encode()).hexdigest()[:18]
