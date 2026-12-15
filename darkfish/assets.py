"""자산(서버·서비스·장비·도메인)을 DB에 둔다. 웹 편집·AI 가져오기·YAML 이관이 모두 apply()를 거친다."""
from __future__ import annotations

import json
from pathlib import Path

from .inventory import _yaml_files, parse_docs, read_yaml_dir
from .model import Inventory

KEY = {"hosts": "name", "services": "id", "devices": "id", "domains": "name"}


def load(store) -> tuple[Inventory | None, list[str]]:
    inv, errs = parse_docs(store.assets_all())
    return (None if errs else inv), errs


def export(store) -> dict:
    return store.assets_all()


def apply(store, payload: dict, dry_run: bool = False) -> dict:
    """payload = {"hosts": [...], ...}. 항목마다 기존 문서에 병합(null은 필드 삭제, "_delete": true는 항목 삭제).
    병합한 전체를 검증해 오류가 하나라도 있으면 아무것도 쓰지 않는다."""
    rep = {"added": 0, "updated": 0, "deleted": 0, "errors": []}
    if not isinstance(payload, dict) or not payload or set(payload) - set(KEY):
        rep["errors"].append(f"최상위 키는 {', '.join(KEY)} 중에서만 쓸 수 있습니다")
        return rep
    cur = store.assets_all()
    docs = {k: {str(d.get(KEY[k])): d for d in cur.get(k, [])} for k in KEY}
    changes: list[tuple[str, str, dict | None]] = []
    for kind, items in payload.items():
        if not isinstance(items, list):
            rep["errors"].append(f"{kind}: 목록이어야 합니다")
            continue
        for item in items:
            key = item.get(KEY[kind]) if isinstance(item, dict) else None
            if not isinstance(key, str) or not key:
                rep["errors"].append(f"{kind}: '{KEY[kind]}'가 없는 항목: {item!r}"[:200])
                continue
            if item.get("_delete"):
                if key in docs[kind]:
                    del docs[kind][key]
                    changes.append((kind, key, None))
                    rep["deleted"] += 1
                continue
            old = docs[kind].get(key)
            new = {**(old or {}), **{k: v for k, v in item.items() if not k.startswith("_")}}
            new = {k: v for k, v in new.items() if v is not None}
            if new == old:
                continue
            docs[kind][key] = new
            changes.append((kind, key, new))
            rep["updated" if old else "added"] += 1
    if not rep["errors"]:
        rep["errors"] = parse_docs({k: list(v.values()) for k, v in docs.items()})[1]
    if not rep["errors"] and changes and not dry_run:
        store.assets_write(changes)
    return rep


def read_file(path: Path) -> dict:
    text = Path(path).read_text(encoding="utf-8-sig")
    if Path(path).suffix.lower() == ".json":
        return json.loads(text)
    from ruamel.yaml import YAML
    return YAML(typ="safe").load(text) or {}


def migrate_yaml(store, dir: Path) -> dict | None:
    """자산이 비어 있고 inventory/*.yaml이 있으면 한 번 옮긴다(defaults는 각 서버에 풀어 넣음)."""
    if any(store.assets_all().values()) or not Path(dir).is_dir() or not _yaml_files(Path(dir)):
        return None
    raw, errs = read_yaml_dir(Path(dir))
    if errs:
        return {"added": 0, "updated": 0, "deleted": 0, "errors": errs}
    return apply(store, {k: [d for _, d in v] for k, v in raw.items() if v})
