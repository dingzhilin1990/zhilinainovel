"""数据层统一出口。

新代码请直接用 `from src.database import repo`，或从这里导入需要的函数。
"""

from src.database.models import (  # noqa: F401
    Base,
    Chapter,
    ChapterVersion,
    Character,
    Foreshadow,
    GeneTemplate,
    GoldenSentence,
    Novel,
    StoryState,
    UsageLog,
)
from src.database.repo import (  # noqa: F401
    add_golden_sentences,
    bulk_upsert_chapters,
    count_words,
    create_novel,
    delete_chapter,
    delete_character,
    delete_foreshadow,
    delete_novel,
    get_chapter,
    get_novel,
    get_state,
    get_version,
    list_chapters,
    list_characters,
    list_foreshadows,
    list_gene_templates,
    list_golden_sentences,
    list_novels,
    list_versions,
    log_usage,
    pay_foreshadow_by_title,
    novel_overview,
    previous_chapters,
    replace_characters,
    replace_foreshadows,
    restore_version,
    search_chapters,
    seed_gene_templates,
    session,
    snapshot_chapter,
    update_character_status,
    update_novel,
    update_state,
    upsert_chapter,
    upsert_character,
    upsert_foreshadow,
    usage_stats,
)
from src.database.session import SessionLocal, engine, get_session, init_db  # noqa: F401


def get_db():
    """兼容旧代码的会话生成器。"""
    yield from get_session()


# ---- 兼容旧接口（README 里曾出现的用法）----

def save_outline(genre: str, theme: str, main_char: str, length: str, outline: str) -> dict:
    """[兼容] 旧版保存大纲 → 现在落地为一个小说项目。"""
    return create_novel(
        title=f"{main_char}·{theme}",
        genre=genre,
        theme=theme,
        length=length,
        synopsis=outline,
    )


def save_chapter(outline_id: int, chapter_num: int, content: str, word_count: int = 0) -> dict:
    """[兼容] 旧版保存章节 → 现在按 novel_id + 章节号写入。"""
    return upsert_chapter(
        outline_id,
        chapter_num,
        content=content,
        status="draft",
        word_count=word_count or None,
    )


def list_outlines(limit: int = 20) -> list:
    """[兼容] 旧版列出大纲 → 现在返回小说项目列表。"""
    return list_novels(limit=limit)


def search_genes(genre: str = None, keyword: str = None) -> list:
    """[兼容] 旧版搜索基因模板。"""
    items = list_gene_templates()
    if genre:
        items = [i for i in items if i.get("genre") == genre]
    if keyword:
        items = [i for i in items if keyword in (i.get("name") or "")]
    return items


__all__ = [
    "Base",
    "engine",
    "SessionLocal",
    "init_db",
    "get_db",
    "session",
    "Novel",
    "Chapter",
    "ChapterVersion",
    "Character",
    "Foreshadow",
    "StoryState",
    "UsageLog",
    "GeneTemplate",
    "GoldenSentence",
    "create_novel",
    "get_novel",
    "list_novels",
    "update_novel",
    "delete_novel",
    "list_chapters",
    "get_chapter",
    "upsert_chapter",
    "bulk_upsert_chapters",
    "delete_chapter",
    "previous_chapters",
    "snapshot_chapter",
    "list_versions",
    "get_version",
    "restore_version",
    "search_chapters",
    "novel_overview",
    "list_characters",
    "replace_characters",
    "upsert_character",
    "delete_character",
    "update_character_status",
    "list_foreshadows",
    "replace_foreshadows",
    "upsert_foreshadow",
    "pay_foreshadow_by_title",
    "delete_foreshadow",
    "get_state",
    "update_state",
    "log_usage",
    "usage_stats",
    "count_words",
    "seed_gene_templates",
    "list_gene_templates",
    "add_golden_sentences",
    "list_golden_sentences",
    "save_outline",
    "save_chapter",
    "list_outlines",
    "search_genes",
]
