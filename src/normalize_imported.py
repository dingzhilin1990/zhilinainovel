"""导入资产归一化 —— 让 MuMu 迁来的数据真正被智林书坊的业务逻辑读懂。

背景：mumuainovel 导出的字段/枚举与本项目不同，直接塞进扩展表后，
原生业务代码（伏笔台账、写前守卫、角色卡、上下文装配、大纲页）读到的
是一堆「看得见但用不了」的数据。本模块做一次幂等的归一化：

  foreshadows.status   planted/resolved -> open/paid（原值留 source_status）
  foreshadows.resolution / tags / detail 从扩展列回填
  characters.role      protagonist/antagonist/supporting -> 主角/反派/配角
  characters.ability   <- traits(JSON 数组)
  characters.personality/arc/status_note 从 background / 组织成员关系补全
  chapters.beat        <- outlines.content（分级大纲正文）
  chapters.summary     <- story_memories(chapter_summary) / outlines.structure.summary
  chapters.hook        <- plot_analyses 里最强的钩子
  plot_analyses.chapter_num 按导入顺序回填（带数量校验）
  story_states        滚动前情 / 进度指针按实际有正文的章重置
  novels              目标章数与每章字数按实际修正

设计原则：只补空缺、不改已有正确内容；可重复执行；所有改动留痕在 import_meta。
"""

from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime

VERSION = "polish-1"


def _cols(c: sqlite3.Connection, table: str) -> set[str]:
    return {r[1] for r in c.execute(f"PRAGMA table_info({table})")}


def _add_col(c: sqlite3.Connection, table: str, name: str, decl: str = "TEXT") -> None:
    if name not in _cols(c, table):
        c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


def _json_list(value) -> list:
    if not value:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    try:
        v = json.loads(value)
        return v if isinstance(v, list) else []
    except Exception:
        return []


def _json_obj(value) -> dict:
    if not value:
        return {}
    if isinstance(value, dict):
        return value
    try:
        v = json.loads(value)
        return v if isinstance(v, dict) else {}
    except Exception:
        return {}


def run(db_path: str) -> dict:
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    stat: dict[str, int] = {}

    c.execute(
        "CREATE TABLE IF NOT EXISTS import_meta "
        "(key TEXT PRIMARY KEY, value TEXT, updated_at TEXT)"
    )
    _add_col(c, "foreshadows", "source_status")
    _add_col(c, "chapters", "normalized_at")

    # ---------------------------------------------------------------- 伏笔
    rows = c.execute(
        "SELECT id,status,source_status,resolution,resolution_text,category,tags,detail,hint_text,"
        "plant_chapter,payoff_chapter,plant_chapter_num,payoff_chapter_num "
        "FROM foreshadows"
    ).fetchall()
    mapping = {"planted": "open", "resolved": "paid", "open": "open", "paid": "paid"}
    for r in rows:
        old = r["status"]
        new = mapping.get(old, old)
        src = r["source_status"] or (old if old in ("planted", "resolved") else "")
        res = r["resolution"] or r["resolution_text"] or ""
        tags = r["tags"] or r["category"] or ""
        detail = r["detail"] or ""
        hint = r["hint_text"] or ""
        mark = "〔埋设提示〕"
        if hint and mark not in detail:
            detail = (detail + "\n" + mark + hint).strip()
        # 导入器把真实章号写在 *_num 扩展列，原生列全是 0 ——
        # 不回填的话伏笔台账、写前守卫、到期提醒全部失效。
        plant = r["plant_chapter"] or r["plant_chapter_num"] or 0
        payoff = r["payoff_chapter"] or r["payoff_chapter_num"] or 0
        c.execute(
            "UPDATE foreshadows SET status=?,source_status=?,resolution=?,tags=?,detail=?,"
            "plant_chapter=?,payoff_chapter=? WHERE id=?",
            (new, src, res, tags, detail, plant, payoff, r["id"]),
        )
        stat["foreshadows"] = stat.get("foreshadows", 0) + 1
    stat["foreshadow_open"] = c.execute(
        "SELECT count(*) FROM foreshadows WHERE status='open'"
    ).fetchone()[0]
    stat["foreshadow_payoff_set"] = c.execute(
        "SELECT count(*) FROM foreshadows WHERE payoff_chapter>0"
    ).fetchone()[0]

    # ---------------------------------------------------------------- 角色
    role_map = {"protagonist": "主角", "antagonist": "反派", "supporting": "配角"}
    org_by_char: dict[tuple[int, str], list[str]] = {}
    if "org_members" in {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
        for m in c.execute(
            "SELECT novel_id,character_name,org_name,position FROM org_members"
        ):
            key = (m["novel_id"], m["character_name"] or "")
            label = m["org_name"] or ""
            if m["position"]:
                label += f"（{m['position']}）"
            org_by_char.setdefault(key, []).append(label)

    for r in c.execute(
        "SELECT id,novel_id,name,role,role_type,personality,ability,traits,background,arc,status_note "
        "FROM characters"
    ).fetchall():
        role = role_map.get(r["role_type"] or "", r["role"] or "配角")
        traits = _json_list(r["traits"])
        ability = r["ability"] or "、".join(str(x) for x in traits if x)
        personality = r["personality"] or ""
        background = r["background"] or ""
        if background and "〔背景〕" not in personality:
            personality = (personality + "\n〔背景〕" + background).strip()
        arc = r["arc"] or background
        status_note = r["status_note"] or ""
        orgs = org_by_char.get((r["novel_id"], r["name"] or ""), [])
        if orgs and "所属组织：" not in status_note:
            status_note = (status_note + "\n所属组织：" + "；".join(orgs[:4])).strip()
        c.execute(
            "UPDATE characters SET role=?,ability=?,personality=?,arc=?,status_note=? WHERE id=?",
            (role, ability, personality, arc, status_note, r["id"]),
        )
        stat["characters"] = stat.get("characters", 0) + 1

    # ---------------------------------------------------------------- 情节分析章号
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "plot_analyses" in tables:
        for nid, cnt in c.execute("SELECT novel_id,count(*) FROM plot_analyses GROUP BY novel_id"):
            written = c.execute(
                "SELECT count(*) FROM chapters WHERE novel_id=? AND length(content)>0", (nid,)
            ).fetchone()[0]
            # 仅当数量与有正文章数一致、且章号确实没填时才按导入顺序回填
            bad = c.execute(
                "SELECT count(*) FROM plot_analyses WHERE novel_id=? AND (chapter_num IS NULL OR chapter_num=0)",
                (nid,),
            ).fetchone()[0]
            if cnt == written and bad == cnt and written > 0:
                ids = [r[0] for r in c.execute(
                    "SELECT id FROM plot_analyses WHERE novel_id=? ORDER BY id", (nid,)
                )]
                nums = [r[0] for r in c.execute(
                    "SELECT num FROM chapters WHERE novel_id=? AND length(content)>0 ORDER BY num", (nid,)
                )]
                for i, num in zip(ids, nums):
                    c.execute("UPDATE plot_analyses SET chapter_num=? WHERE id=?", (num, i))
                stat["plot_analyses_numbered"] = stat.get("plot_analyses_numbered", 0) + len(ids)

    # ---------------------------------------------------------------- 章节细纲/摘要/钩子
    outline_by_ch: dict[tuple[int, int], dict] = {}
    if "outlines" in tables:
        for o in c.execute("SELECT novel_id,order_index,content,structure FROM outlines"):
            st = _json_obj(o["structure"])
            num = st.get("chapter_number") or o["order_index"]
            try:
                num = int(num)
            except (TypeError, ValueError):
                continue
            outline_by_ch[(o["novel_id"], num)] = {
                "content": o["content"] or "",
                "summary": (st.get("summary") or ""),
                "st": st,
            }

    summary_by_ch: dict[tuple[int, int], str] = {}
    if "story_memories" in tables:
        for m in c.execute(
            "SELECT novel_id,timeline,content FROM story_memories WHERE memory_type='chapter_summary'"
        ):
            try:
                num = int(m["timeline"] or 0)
            except (TypeError, ValueError):
                continue
            if num and (m["novel_id"], num) not in summary_by_ch:
                summary_by_ch[(m["novel_id"], num)] = m["content"] or ""

    hook_by_ch: dict[tuple[int, int], str] = {}
    if "plot_analyses" in tables:
        for p in c.execute(
            "SELECT novel_id,chapter_num,hooks FROM plot_analyses WHERE chapter_num>0"
        ):
            hooks = _json_list(p["hooks"])
            if not hooks:
                continue
            best = max(hooks, key=lambda h: (h.get("strength") or 0) if isinstance(h, dict) else 0)
            if isinstance(best, dict):
                txt = best.get("content") or best.get("keyword") or ""
                if txt:
                    hook_by_ch[(p["novel_id"], p["chapter_num"])] = str(txt)[:300]

    for ch in c.execute(
        "SELECT id,novel_id,num,beat,summary,hook,normalized_at FROM chapters"
    ).fetchall():
        key = (ch["novel_id"], ch["num"])
        ol = outline_by_ch.get(key, {})
        beat = ch["beat"] or ol.get("content") or ""
        if not beat and ol.get("st"):
            st = ol["st"]
            parts = [f"场景：{'、'.join(st.get('scenes') or [])}",
                     f"出场：{'、'.join(st.get('characters') or [])}",
                     f"要点：{'、'.join(st.get('key_points') or [])}",
                     f"情绪：{st.get('emotion') or ''}", f"目标：{st.get('goal') or ''}"]
            beat = "\n".join(x for x in parts if not x.endswith("："))
        summary = ch["summary"] or summary_by_ch.get(key) or ol.get("summary") or ""
        hook = ch["hook"] or hook_by_ch.get(key) or ""
        c.execute(
            "UPDATE chapters SET beat=?,summary=?,hook=?,normalized_at=? WHERE id=?",
            (beat, summary[:4000], hook, datetime.utcnow().isoformat(timespec="seconds"), ch["id"]),
        )
        stat["chapters"] = stat.get("chapters", 0) + 1
    stat["chapters_with_beat"] = c.execute(
        "SELECT count(*) FROM chapters WHERE length(beat)>0"
    ).fetchone()[0]
    stat["chapters_with_summary"] = c.execute(
        "SELECT count(*) FROM chapters WHERE length(summary)>0"
    ).fetchone()[0]

    # ---------------------------------------------------------------- 滚动前情 / 项目参数
    for n in c.execute("SELECT id,target_chapters,words_per_chapter FROM novels").fetchall():
        nid = n["id"]
        nums = [r[0] for r in c.execute(
            "SELECT num FROM chapters WHERE novel_id=? AND length(content)>0 ORDER BY num", (nid,)
        )]
        if not nums:
            continue
        max_num = c.execute("SELECT max(num) FROM chapters WHERE novel_id=?", (nid,)).fetchone()[0]
        avg = c.execute(
            "SELECT avg(word_count) FROM chapters WHERE novel_id=? AND word_count>0", (nid,)
        ).fetchone()[0] or 0
        c.execute(
            "UPDATE novels SET target_chapters=?,words_per_chapter=? WHERE id=?",
            (max_num or max(nums), int(avg), nid),
        )
        tail = nums[-8:]
        pieces = []
        for num in tail:
            s = summary_by_ch.get((nid, num)) or ""
            if not s:
                s = c.execute(
                    "SELECT summary FROM chapters WHERE novel_id=? AND num=?", (nid, num)
                ).fetchone()[0]
            if s:
                pieces.append(f"第{num}章：{s}")
        rolling = "\n".join(pieces)[:1600]
        c.execute("SELECT id FROM story_states WHERE novel_id=?", (nid,)).fetchone()
        exists = c.execute("SELECT id FROM story_states WHERE novel_id=?", (nid,)).fetchone()
        if exists:
            c.execute(
                "UPDATE story_states SET last_chapter=?,rolling_summary=? WHERE novel_id=?",
                (nums[-1], rolling, nid),
            )
        else:
            c.execute(
                "INSERT INTO story_states(novel_id,rolling_summary,last_chapter) VALUES(?,?,?)",
                (nid, rolling, nums[-1]),
            )
        stat["novels"] = stat.get("novels", 0) + 1

    now = datetime.utcnow().isoformat(timespec="seconds")
    for k, v in stat.items():
        c.execute(
            "INSERT INTO import_meta(key,value,updated_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",
            (f"{VERSION}.{k}", str(v), now),
        )
    c.execute(
        "INSERT INTO import_meta(key,value,updated_at) VALUES(?,?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",
        (f"{VERSION}.done", now, now),
    )
    c.commit()
    c.close()
    return stat


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "/app/data/zhilinainovel.db"
    out = run(path)
    print("NORMALIZE_OK")
    for k, v in sorted(out.items()):
        print(f"  {k}: {v}")
