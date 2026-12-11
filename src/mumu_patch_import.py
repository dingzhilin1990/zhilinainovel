"""增量导入组织成员 / 角色职业关联（从 mumu patch JSON）。

patch JSON 由 export_patch.sh 生成，含 id 关联的原表行。
本脚本把它们按 id->名字映射后写入 zhi 的 org_members / character_careers。
"""
from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path


def main():
    db_path, patch_path, title = sys.argv[1], sys.argv[2], sys.argv[3]
    data = json.loads(Path(patch_path).read_text(encoding="utf-8"))
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    nid = cur.execute("SELECT id FROM novels WHERE title=?", (title,)).fetchone()[0]

    now = datetime.utcnow().isoformat(sep=" ", timespec="seconds")
    chars = {c["id"]: c["name"] for c in data.get("characters") or []}
    orgs = {o["id"]: chars.get(o.get("character_id"), "") for o in data.get("organizations") or []}
    careers = {c["id"]: c["name"] for c in data.get("careers") or []}

    # 清旧的
    cur.execute("DELETE FROM org_members WHERE novel_id=?", (nid,))
    cur.execute("DELETE FROM character_careers WHERE novel_id=?", (nid,))

    n_om = 0
    for m in data.get("organization_members_raw") or []:
        org = orgs.get(m.get("organization_id"), "")
        ch = chars.get(m.get("character_id"), "")
        if not org or not ch:
            continue
        cur.execute(
            """INSERT INTO org_members
               (novel_id,org_name,character_name,position,rank,status,loyalty,contribution,notes,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (nid, org, ch, m.get("position") or "", int(m.get("rank") or 0),
             m.get("status") or "active", int(m.get("loyalty") or 50),
             int(m.get("contribution") or 0), m.get("notes") or "", now),
        )
        n_om += 1

    n_cc = 0
    for cc in data.get("character_careers_raw") or []:
        ch = chars.get(cc.get("character_id"), "")
        car = careers.get(cc.get("career_id"), "")
        if not ch or not car:
            continue
        cur.execute(
            """INSERT INTO character_careers
               (novel_id,character_name,career_name,career_type,stage,progress,notes,created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (nid, ch, car, cc.get("career_type") or "main",
             int(cc.get("current_stage") or 1), int(cc.get("stage_progress") or 0),
             cc.get("notes") or "", now),
        )
        n_cc += 1

    conn.commit()
    conn.close()
    print(json.dumps({"novel_id": nid, "org_members": n_om, "char_careers": n_cc}, ensure_ascii=False))


if __name__ == "__main__":
    main()
