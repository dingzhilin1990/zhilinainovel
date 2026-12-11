"""一次性建表/加列：对标 mumuainovel 的扩展字段。

用法： python -m src.database.extend_schema
幂等：新表用 IF NOT EXISTS，新列先查 PRAGMA 再 ALTER。

为什么要单独写而不是塞进 session._migrate()：
- 扩展表由 models_ext.py 定义，create_all 默认不知道它们；
- 这里显式 create_all(models_ext.Base 的元数据已挂在同一个 Base 上)；
- 独立脚本便于在导入数据前先跑一次，也便于回滚核对。
"""

import sqlite3
import sys
from pathlib import Path


# (table, column, ddl) —— 给现有表补 mumu 对标字段
ADDED_COLUMNS = [
    # novels: mumu project 的世界观四段式 + 字数体系
    ("novels", "world_period", "TEXT DEFAULT ''"),
    ("novels", "world_location", "TEXT DEFAULT ''"),
    ("novels", "world_atmosphere", "TEXT DEFAULT ''"),
    ("novels", "world_rules", "TEXT DEFAULT ''"),
    ("novels", "target_words", "INTEGER DEFAULT 0"),
    ("novels", "current_words", "INTEGER DEFAULT 0"),
    ("novels", "narrative_perspective", "VARCHAR(50) DEFAULT ''"),
    ("novels", "source_project_id", "VARCHAR(36) DEFAULT ''"),   # mumu 原项目 uuid
    ("novels", "outline_mode", "VARCHAR(20) DEFAULT 'one-to-many'"),
    # characters: mumu character 的补充字段
    ("characters", "background", "TEXT DEFAULT ''"),
    ("characters", "appearance", "TEXT DEFAULT ''"),
    ("characters", "traits", "JSON"),
    ("characters", "role_type", "VARCHAR(50) DEFAULT ''"),
    ("characters", "is_organization", "INTEGER DEFAULT 0"),
    ("characters", "source_id", "VARCHAR(36) DEFAULT ''"),
    # foreshadows: mumu foreshadow 的追踪字段
    ("foreshadows", "hint_text", "TEXT DEFAULT ''"),
    ("foreshadows", "resolution_text", "TEXT DEFAULT ''"),
    ("foreshadows", "importance", "REAL DEFAULT 0.5"),
    ("foreshadows", "category", "VARCHAR(50) DEFAULT ''"),
    ("foreshadows", "tags", "JSON"),
    ("foreshadows", "source_id", "VARCHAR(36) DEFAULT ''"),
    ("foreshadows", "plant_chapter_num", "INTEGER DEFAULT 0"),
    ("foreshadows", "payoff_chapter_num", "INTEGER DEFAULT 0"),
    # chapters: mumu 的细纲关联 / 展开规划
    ("chapters", "outline_id", "VARCHAR(36) DEFAULT ''"),
    ("chapters", "sub_index", "INTEGER DEFAULT 1"),
    ("chapters", "expansion_plan", "TEXT DEFAULT ''"),
    ("chapters", "source_id", "VARCHAR(36) DEFAULT ''"),
]

# 新表建表 SQL（与 models_ext.py 一一对应）
NEW_TABLES = {
    "outlines": """
        CREATE TABLE IF NOT EXISTS outlines (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            novel_id INTEGER REFERENCES novels(id) ON DELETE CASCADE,
            source_id VARCHAR(36) DEFAULT '',
            title VARCHAR(200) NOT NULL,
            content TEXT DEFAULT '',
            structure TEXT DEFAULT '',
            order_index INTEGER DEFAULT 0,
            created_at DATETIME, updated_at DATETIME
        )""",
    "relationships": """
        CREATE TABLE IF NOT EXISTS relationships (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            novel_id INTEGER REFERENCES novels(id) ON DELETE CASCADE,
            source_name VARCHAR(100) NOT NULL,
            target_name VARCHAR(100) NOT NULL,
            name VARCHAR(100) DEFAULT '',
            intimacy INTEGER DEFAULT 50,
            status VARCHAR(20) DEFAULT 'active',
            description TEXT DEFAULT '',
            created_at DATETIME
        )""",
    "organizations": """
        CREATE TABLE IF NOT EXISTS organizations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            novel_id INTEGER REFERENCES novels(id) ON DELETE CASCADE,
            name VARCHAR(100) NOT NULL,
            parent_name VARCHAR(100) DEFAULT '',
            power_level INTEGER DEFAULT 50,
            member_count INTEGER DEFAULT 0,
            location TEXT DEFAULT '', motto TEXT DEFAULT '',
            color VARCHAR(30) DEFAULT '', org_type VARCHAR(100) DEFAULT '',
            purpose TEXT DEFAULT '', created_at DATETIME
        )""",
    "org_members": """
        CREATE TABLE IF NOT EXISTS org_members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            novel_id INTEGER REFERENCES novels(id) ON DELETE CASCADE,
            org_name VARCHAR(100) NOT NULL, character_name VARCHAR(100) NOT NULL,
            position VARCHAR(100) DEFAULT '', rank INTEGER DEFAULT 0,
            status VARCHAR(20) DEFAULT 'active', loyalty INTEGER DEFAULT 50,
            contribution INTEGER DEFAULT 0, notes TEXT DEFAULT '', created_at DATETIME
        )""",
    "story_memories": """
        CREATE TABLE IF NOT EXISTS story_memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            novel_id INTEGER REFERENCES novels(id) ON DELETE CASCADE,
            source_id VARCHAR(100) DEFAULT '', chapter_id VARCHAR(36) DEFAULT '',
            memory_type VARCHAR(50) DEFAULT '', title VARCHAR(200) DEFAULT '',
            content TEXT DEFAULT '', full_context TEXT DEFAULT '',
            related_characters JSON, related_locations JSON, tags JSON,
            importance REAL DEFAULT 0.5, timeline INTEGER DEFAULT 0, created_at DATETIME
        )""",
    "careers": """
        CREATE TABLE IF NOT EXISTS careers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            novel_id INTEGER REFERENCES novels(id) ON DELETE CASCADE,
            name VARCHAR(100) NOT NULL, career_type VARCHAR(20) DEFAULT 'main',
            category VARCHAR(100) DEFAULT '', description TEXT DEFAULT '',
            stages TEXT DEFAULT '', max_stage INTEGER DEFAULT 10,
            requirements TEXT DEFAULT '', abilities TEXT DEFAULT '',
            world_rules TEXT DEFAULT '', created_at DATETIME
        )""",
    "character_careers": """
        CREATE TABLE IF NOT EXISTS character_careers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            novel_id INTEGER REFERENCES novels(id) ON DELETE CASCADE,
            character_name VARCHAR(100) NOT NULL, career_name VARCHAR(100) NOT NULL,
            career_type VARCHAR(20) DEFAULT 'main', stage INTEGER DEFAULT 1,
            progress INTEGER DEFAULT 0, notes TEXT DEFAULT '', created_at DATETIME
        )""",
    "writing_styles": """
        CREATE TABLE IF NOT EXISTS writing_styles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            novel_id INTEGER REFERENCES novels(id) ON DELETE CASCADE,
            name VARCHAR(100) NOT NULL, style_type VARCHAR(50) DEFAULT 'custom',
            preset_id VARCHAR(50) DEFAULT '', description TEXT DEFAULT '',
            prompt TEXT DEFAULT '', order_index INTEGER DEFAULT 0, created_at DATETIME
        )""",
    "plot_analyses": """
        CREATE TABLE IF NOT EXISTS plot_analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            novel_id INTEGER REFERENCES novels(id) ON DELETE CASCADE,
            chapter_num INTEGER, plot_stage VARCHAR(50) DEFAULT '',
            conflict_level INTEGER DEFAULT 0, conflict_types JSON,
            emotional_tone VARCHAR(100) DEFAULT '', emotional_intensity REAL DEFAULT 0,
            hooks JSON, payload JSON, created_at DATETIME
        )""",
}

INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_outlines_novel ON outlines(novel_id)",
    "CREATE INDEX IF NOT EXISTS idx_rel_novel ON relationships(novel_id)",
    "CREATE INDEX IF NOT EXISTS idx_org_novel ON organizations(novel_id)",
    "CREATE INDEX IF NOT EXISTS idx_orgmem_novel ON org_members(novel_id)",
    "CREATE INDEX IF NOT EXISTS idx_mem_novel ON story_memories(novel_id)",
    "CREATE INDEX IF NOT EXISTS idx_mem_src ON story_memories(source_id)",
    "CREATE INDEX IF NOT EXISTS idx_career_novel ON careers(novel_id)",
    "CREATE INDEX IF NOT EXISTS idx_cc_novel ON character_careers(novel_id)",
    "CREATE INDEX IF NOT EXISTS idx_ws_novel ON writing_styles(novel_id)",
    "CREATE INDEX IF NOT EXISTS idx_pa_novel ON plot_analyses(novel_id)",
    "CREATE INDEX IF NOT EXISTS idx_ch_src ON chapters(source_id)",
    "CREATE INDEX IF NOT EXISTS idx_ch_outline ON chapters(outline_id)",
]


def extend(db_path: str) -> dict:
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    added_cols, created_tables = [], []

    for table, col, ddl in ADDED_COLUMNS:
        cols = {r[1] for r in cur.execute(f"PRAGMA table_info({table})").fetchall()}
        if not cols:                      # 表不存在，跳过（新表在下面建）
            continue
        if col not in cols:
            cur.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
            added_cols.append(f"{table}.{col}")

    for name, ddl in NEW_TABLES.items():
        before = cur.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone()[0]
        cur.execute(ddl)
        after = cur.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone()[0]
        if not before and after:
            created_tables.append(name)

    for idx in INDEXES:
        cur.execute(idx)

    conn.commit()

    # 校验
    report = {
        "db": db_path,
        "added_columns": added_cols,
        "created_tables": created_tables,
        "tables": [r[0] for r in cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()],
    }
    conn.close()
    return report


if __name__ == "__main__":
    db = sys.argv[1] if len(sys.argv) > 1 else "/app/data/zhilinainovel.db"
    r = extend(db)
    print("DB:", r["db"])
    print("NEW TABLES:", ", ".join(r["created_tables"]) or "(none)")
    print("ADDED COLUMNS (%d):" % len(r["added_columns"]))
    for c in r["added_columns"]:
        print("  +", c)
    print("ALL TABLES (%d):" % len(r["tables"]), ", ".join(r["tables"]))
