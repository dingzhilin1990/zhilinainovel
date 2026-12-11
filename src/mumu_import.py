"""从 MuMuAINovel 导出的 JSON 导入到 zhilinainovel。

支持两种来源：
1. mumu 的 export-data JSON（含 project/chapters/characters/outlines/...）
2. 直接导出的 SQL 行数据（由迁移脚本生成，字段更全）

映射原则：
- project  -> novels（世界观四段式、目标字数、source_project_id）
- chapter  -> chapters（正文事实源；空正文的草稿章保留结构，status=planned）
- character-> characters（补充字段放新增列）
- outline  -> outlines（新表）
- relation -> relationships（新表，用角色名关联）
- org      -> organizations + org_members（新表）
- memory   -> story_memories（新表）
- career   -> careers + character_careers（新表）
- style    -> writing_styles（新表）
- foreshadow (若有) -> foreshadows（补充字段）

幂等：靠 source_id / (novel_id,title) 去重，重复导入不会翻倍。
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.database.repo import count_words


def _s(v: Any) -> str:
    return "" if v is None else str(v)


def _j(v: Any) -> str:
    """JSON 字段统一存文本。"""
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    return json.dumps(v, ensure_ascii=False)


def _status(status: Optional[str], has_content: bool) -> str:
    """mumu status -> zhi status。"""
    s = (status or "").lower()
    if s in ("completed", "published", "final", "done"):
        return "final"
    if s in ("draft", "writing", "in_progress"):
        return "draft" if has_content else "planned"
    return "final" if has_content else "planned"


def _parse_dt(v: Any) -> Optional[str]:
    if not v:
        return None
    s = str(v)
    # "2026-02-12T00:37:49.998233" -> sqlite 友好格式
    return s.replace("T", " ")[:19]


def import_project(conn: sqlite3.Connection, data: dict, overwrite: bool = False) -> dict:
    """导入一个 mumu export-data JSON。返回统计字典。"""
    cur = conn.cursor()
    p = data.get("project") or {}
    title = _s(p.get("title")) or "未命名"
    src_pid = _s(p.get("id"))  # export-data 可能不含 id，调用方可注入

    stats = {
        "title": title, "source_id": src_pid,
        "chapters": 0, "chapters_written": 0, "characters": 0,
        "outlines": 0, "relationships": 0, "organizations": 0,
        "org_members": 0, "memories": 0, "careers": 0,
        "char_careers": 0, "styles": 0, "foreshadows": 0, "plots": 0,
    }

    # ---------- 找/建 novel ----------
    if src_pid:
        row = cur.execute(
            "SELECT id FROM novels WHERE source_project_id=?", (src_pid,)
        ).fetchone()
    else:
        row = cur.execute(
            "SELECT id FROM novels WHERE title=? AND source_project_id<>''", (title,)
        ).fetchone()
    if row:
        nid = row[0]
        if not overwrite:
            # 已导入过：清空其扩展表后重灌（章节正文保护）
            for t in ("outlines", "relationships", "organizations", "org_members",
                      "story_memories", "careers", "character_careers", "writing_styles",
                      "plot_analyses", "foreshadows"):
                cur.execute(f"DELETE FROM {t} WHERE novel_id=?", (nid,))
    else:
        now = datetime.utcnow().isoformat(sep=" ", timespec="seconds")
        cur.execute(
            """INSERT INTO novels
               (title,genre,theme,length,synopsis,worldview,style,target_chapters,
                words_per_chapter,status,target_words,current_words,narrative_perspective,
                world_period,world_location,world_atmosphere,world_rules,
                source_project_id,outline_mode,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                title,
                _s(p.get("genre"))[:50] or "都市",
                _s(p.get("theme"))[:300],
                "长篇",
                _s(p.get("description")),
                _s(p.get("world_time_period")) + "\n" + _s(p.get("world_location"))
                + "\n" + _s(p.get("world_atmosphere")),
                _s(p.get("world_rules")),
                int(p.get("chapter_count") or 0) or 100,
                2500,
                "drafting",
                int(p.get("target_words") or 0),
                int(p.get("current_words") or 0),
                _s(p.get("narrative_perspective")),
                _s(p.get("world_time_period")),
                _s(p.get("world_location")),
                _s(p.get("world_atmosphere")),
                _s(p.get("world_rules")),
                src_pid,
                _s(p.get("outline_mode")) or "one-to-many",
                now, now,
            ),
        )
        nid = cur.lastrowid

    # 角色名 -> zhi character id（关系/组织成员要用）
    name2id: Dict[str, int] = {}

    # ---------- characters ----------
    for c in data.get("characters") or []:
        name = _s(c.get("name"))
        if not name:
            continue
        row = cur.execute(
            "SELECT id FROM characters WHERE novel_id=? AND name=?", (nid, name)
        ).fetchone()
        # 角色定位：mumu role_type -> zhi role
        rt = _s(c.get("role_type"))
        role = rt if rt in ("主角", "女主", "配角", "反派") else "配角"
        fields = (
            role, _s(c.get("gender")), _s(c.get("age")),
            _s(c.get("personality")), _s(c.get("background")),
            _s(c.get("appearance")), _j(c.get("traits")),
            rt, int(bool(c.get("is_organization"))), _s(c.get("id")),
        )
        if row:
            cid = row[0]
            cur.execute(
                """UPDATE characters SET role=?,gender=?,age=?,personality=?,
                   background=?,appearance=?,traits=?,role_type=?,
                   is_organization=?,source_id=? WHERE id=?""",
                fields + (cid,),
            )
        else:
            cur.execute(
                """INSERT INTO characters
                   (novel_id,name,role,gender,age,personality,background,appearance,
                    traits,role_type,is_organization,source_id,created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (nid, name) + fields + (datetime.utcnow().isoformat(sep=" ", timespec="seconds"),),
            )
            cid = cur.lastrowid
        name2id[name] = cid
        stats["characters"] += 1

    # ---------- outlines ----------
    for o in data.get("outlines") or []:
        title_o = _s(o.get("title"))
        if not title_o:
            continue
        cur.execute(
            """INSERT INTO outlines
               (novel_id,source_id,title,content,structure,order_index,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (nid, _s(o.get("id")), title_o, _s(o.get("content")),
             _s(o.get("structure")), int(o.get("order_index") or 0),
             _parse_dt(o.get("created_at")), datetime.utcnow().isoformat(sep=" ", timespec="seconds")),
        )
        stats["outlines"] += 1

    # ---------- chapters（含 outline_title 回填 outline_id） ----------
    # 先建 outline_title -> zhi outline id 映射
    ot2id = {}
    for r in cur.execute("SELECT id,title FROM outlines WHERE novel_id=?", (nid,)):
        ot2id[r[1]] = r[0]

    for c in data.get("chapters") or []:
        num = int(c.get("chapter_number") or 0)
        if num <= 0:
            continue
        content = _s(c.get("content"))
        has = bool(content.strip())
        oid = ot2id.get(_s(c.get("outline_title")), "")
        plan = c.get("expansion_plan")
        plan_text = json.dumps(plan, ensure_ascii=False) if isinstance(plan, dict) else _s(plan)
        now = datetime.utcnow().isoformat(sep=" ", timespec="seconds")
        row = cur.execute(
            "SELECT id FROM chapters WHERE novel_id=? AND num=?", (nid, num)
        ).fetchone()
        if row:
            if overwrite or not has:
                cur.execute(
                    """UPDATE chapters SET title=?,content=?,summary=?,word_count=?,
                       status=?,outline_id=?,sub_index=?,expansion_plan=?,source_id=?,updated_at=?
                       WHERE id=?""",
                    (_s(c.get("title")), content, _s(c.get("summary")),
                     count_words(content), _status(c.get("status"), has), oid,
                     int(c.get("sub_index") or 1), plan_text, _s(c.get("id")), now, row[0]),
                )
        else:
            cur.execute(
                """INSERT INTO chapters
                   (novel_id,num,title,content,summary,word_count,status,outline_id,
                    sub_index,expansion_plan,source_id,created_at,updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (nid, num, _s(c.get("title")), content, _s(c.get("summary")),
                 count_words(content), _status(c.get("status"), has), oid,
                 int(c.get("sub_index") or 1), plan_text, _s(c.get("id")),
                 _parse_dt(c.get("created_at")) or now, now),
            )
        stats["chapters"] += 1
        if has:
            stats["chapters_written"] += 1

    # ---------- relationships ----------
    for r in data.get("relationships") or []:
        src, tgt = _s(r.get("source_name")), _s(r.get("target_name"))
        if not src or not tgt:
            continue
        cur.execute(
            """INSERT INTO relationships
               (novel_id,source_name,target_name,name,intimacy,status,description,created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (nid, src, tgt, _s(r.get("relationship_name")),
             int(r.get("intimacy_level") or 50), _s(r.get("status")) or "active",
             _s(r.get("description")), datetime.utcnow().isoformat(sep=" ", timespec="seconds")),
        )
        stats["relationships"] += 1

    # ---------- organizations + members ----------
    for o in data.get("organizations") or []:
        cname = _s(o.get("character_name"))
        if not cname:
            continue
        cur.execute(
            """INSERT INTO organizations
               (novel_id,name,parent_name,power_level,member_count,location,motto,color,created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (nid, cname, _s(o.get("parent_org_name")), int(o.get("power_level") or 50),
             int(o.get("member_count") or 0), _s(o.get("location")),
             _s(o.get("motto")), _s(o.get("color")),
             datetime.utcnow().isoformat(sep=" ", timespec="seconds")),
        )
        stats["organizations"] += 1
    for m in data.get("organization_members") or []:
        org, ch = _s(m.get("organization_name")), _s(m.get("character_name"))
        if not org or not ch:
            continue
        cur.execute(
            """INSERT INTO org_members
               (novel_id,org_name,character_name,position,rank,status,loyalty,contribution,notes,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (nid, org, ch, _s(m.get("position")), int(m.get("rank") or 0),
             _s(m.get("status")) or "active", int(m.get("loyalty") or 50),
             int(m.get("contribution") or 0), _s(m.get("notes")),
             datetime.utcnow().isoformat(sep=" ", timespec="seconds")),
        )
        stats["org_members"] += 1

    # ---------- memories ----------
    for m in data.get("story_memories") or []:
        cur.execute(
            """INSERT INTO story_memories
               (novel_id,source_id,chapter_id,memory_type,title,content,full_context,
                related_characters,related_locations,tags,importance,timeline,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (nid, _s(m.get("id")), _s(m.get("chapter_id")), _s(m.get("memory_type")),
             _s(m.get("title")), _s(m.get("content")), _s(m.get("full_context")),
             _j(m.get("related_characters")), _j(m.get("related_locations")),
             _j(m.get("tags")), float(m.get("importance_score") or 0.5),
             int(m.get("story_timeline") or 0),
             _parse_dt(m.get("created_at")) or datetime.utcnow().isoformat(sep=" ", timespec="seconds")),
        )
        stats["memories"] += 1

    # ---------- careers ----------
    for c in data.get("careers") or []:
        cur.execute(
            """INSERT INTO careers
               (novel_id,name,career_type,category,description,stages,max_stage,
                requirements,abilities,world_rules,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (nid, _s(c.get("name")), _s(c.get("type")) or "main", _s(c.get("category")),
             _s(c.get("description")), _s(c.get("stages")), int(c.get("max_stage") or 10),
             _s(c.get("requirements")), _s(c.get("special_abilities")),
             _s(c.get("worldview_rules")), datetime.utcnow().isoformat(sep=" ", timespec="seconds")),
        )
        stats["careers"] += 1
    for cc in data.get("character_careers") or []:
        cur.execute(
            """INSERT INTO character_careers
               (novel_id,character_name,career_name,career_type,stage,progress,notes,created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (nid, _s(cc.get("character_name")), _s(cc.get("career_name")),
             _s(cc.get("career_type")) or "main", int(cc.get("current_stage") or 1),
             int(cc.get("stage_progress") or 0), _s(cc.get("notes")),
             datetime.utcnow().isoformat(sep=" ", timespec="seconds")),
        )
        stats["char_careers"] += 1

    # ---------- writing styles ----------
    for w in data.get("writing_styles") or []:
        cur.execute(
            """INSERT INTO writing_styles
               (novel_id,name,style_type,preset_id,description,prompt,order_index,created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (nid, _s(w.get("name")), _s(w.get("style_type")) or "custom",
             _s(w.get("preset_id")), _s(w.get("description")), _s(w.get("prompt_content")),
             int(w.get("order_index") or 0), datetime.utcnow().isoformat(sep=" ", timespec="seconds")),
        )
        stats["styles"] += 1

    # ---------- foreshadows ----------
    for f in data.get("foreshadows") or []:
        title_f = _s(f.get("title")) or (_s(f.get("detail"))[:40] or "未命名伏笔")
        cur.execute(
            """INSERT INTO foreshadows
               (novel_id,title,detail,plant_chapter,payoff_chapter,status,resolution,
                hint_text,resolution_text,importance,category,tags,source_id,
                plant_chapter_num,payoff_chapter_num,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (nid, title_f, _s(f.get("detail")),
             int(f.get("plant_chapter_number") or 0),
             int(f.get("payoff_chapter_number") or 0),
             _s(f.get("status")) or "open", _s(f.get("resolution")),
             _s(f.get("hint_text")), _s(f.get("resolution_text")),
             float(f.get("importance") or 0.5), _s(f.get("category")),
             _j(f.get("tags")), _s(f.get("id")),
             int(f.get("plant_chapter_number") or 0),
             int(f.get("payoff_chapter_number") or 0),
             _parse_dt(f.get("created_at")) or datetime.utcnow().isoformat(sep=" ", timespec="seconds")),
        )
        stats["foreshadows"] += 1

    # ---------- plot analysis ----------
    known = {"project_id", "chapter_id", "id", "created_at", "updated_at"}
    for pa in data.get("plot_analysis") or []:
        payload = {k: v for k, v in pa.items() if k not in known}
        cur.execute(
            """INSERT INTO plot_analyses
               (novel_id,chapter_num,plot_stage,conflict_level,conflict_types,
                emotional_tone,emotional_intensity,hooks,payload,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (nid, int(pa.get("chapter_number") or 0), _s(pa.get("plot_stage")),
             int(pa.get("conflict_level") or 0), _j(pa.get("conflict_types")),
             _s(pa.get("emotional_tone")), float(pa.get("emotional_intensity") or 0),
             _j(pa.get("hooks")), json.dumps(payload, ensure_ascii=False),
             _parse_dt(pa.get("created_at")) or datetime.utcnow().isoformat(sep=" ", timespec="seconds")),
        )
        stats["plots"] += 1

    # ---------- 前情摘要：用 mumu theme + description 兜底 ----------
    cur.execute("SELECT rolling_summary FROM story_states WHERE novel_id=?", (nid,))
    st = cur.fetchone()
    if st and not _s(st[0]).strip():
        summary = _s(p.get("theme"))
        cur.execute(
            "UPDATE story_states SET rolling_summary=?,last_chapter=? WHERE novel_id=?",
            (summary, stats["chapters"], nid),
        )
    elif not st:
        cur.execute(
            """INSERT INTO story_states (novel_id,rolling_summary,last_chapter,updated_at)
               VALUES (?,?,?,?)""",
            (nid, _s(p.get("theme")), stats["chapters"],
             datetime.utcnow().isoformat(sep=" ", timespec="seconds")),
        )

    return {"novel_id": nid, **stats}


def _normalize(data: dict) -> dict:
    """把 PG 原始导出（id 关联）归一化为导入器期望的字段（名字关联 + 章号）。

    export-data（官方 JSON）已是名字关联，这里对 id 字段做兼容，互不冲突。
    """
    chars = {c.get("id"): _s(c.get("name")) for c in (data.get("characters") or [])}
    orgs = {o.get("id"): _s(o.get("name")) for o in (data.get("organizations") or [])}
    chapters = data.get("chapters") or []
    chnum = {c.get("id"): int(c.get("chapter_number") or 0) for c in chapters}

    for r in data.get("relationships") or []:
        if not r.get("source_name") and r.get("character_from_id"):
            r["source_name"] = chars.get(r.get("character_from_id"), "")
        if not r.get("target_name") and r.get("character_to_id"):
            r["target_name"] = chars.get(r.get("character_to_id"), "")
        if not r.get("relationship_name") and r.get("name"):
            r["relationship_name"] = r.get("name")

    for o in data.get("organizations") or []:
        if not o.get("character_name") and o.get("character_id"):
            o["character_name"] = chars.get(o.get("character_id"), "")
        if not o.get("parent_org_name") and o.get("parent_org_id"):
            o["parent_org_name"] = orgs.get(o.get("parent_org_id"), "")

    for m in data.get("organization_members") or []:
        if not m.get("organization_name") and m.get("organization_id"):
            m["organization_name"] = orgs.get(m.get("organization_id"), "")
        if not m.get("character_name") and m.get("character_id"):
            m["character_name"] = chars.get(m.get("character_id"), "")

    for m in data.get("story_memories") or []:
        if not m.get("story_timeline") and m.get("chapter_id"):
            m["story_timeline"] = chnum.get(m.get("chapter_id"), 0)

    # mumu foreshadow: content -> detail, plant_chapter_id -> 章号
    for f in data.get("foreshadows") or []:
        if not f.get("detail") and f.get("content"):
            f["detail"] = f["content"]
        if not f.get("plant_chapter_number") and f.get("plant_chapter_id"):
            f["plant_chapter_number"] = chnum.get(f.get("plant_chapter_id"), 0)
        if not f.get("payoff_chapter_number"):
            f["payoff_chapter_number"] = chnum.get(
                f.get("actual_resolve_chapter_id") or f.get("target_resolve_chapter_id"), 0
            ) or int(f.get("payoff_number") or 0)
        if not f.get("title"):
            f["title"] = _s(f.get("content"))[:40] or "未命名伏笔"

    return data


def import_file(db_path: str, json_path: str, source_id: str = "", overwrite: bool = False) -> dict:
    data = json.loads(Path(json_path).read_text(encoding="utf-8"))
    if source_id and "project" in data:
        data["project"]["id"] = source_id
    data = _normalize(data)
    conn = sqlite3.connect(db_path)
    try:
        result = import_project(conn, data, overwrite=overwrite)
        conn.commit()
        return result
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("json", help="mumu export-data JSON 路径")
    ap.add_argument("--db", default="/app/data/zhilinainovel.db")
    ap.add_argument("--source-id", default="")
    ap.add_argument("--overwrite", action="store_true")
    a = ap.parse_args()
    r = import_file(a.db, a.json, a.source_id, a.overwrite)
    print(json.dumps(r, ensure_ascii=False, indent=2))
