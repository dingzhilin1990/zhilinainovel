"""对标 MuMuAINovel 的扩展数据模型。

设计原则：不改动原有 16 张表的语义，新增表全部以 novel_id 关联，
并在 Novel 上补 mumu 的世界观四段式 / 目标字数等字段（通过迁移加列）。

这些表承载从 mumuainovel 迁移过来的结构化数据：
- Outline       分级大纲（mumu: outlines）
- Relationship  人物关系（mumu: character_relationships）
- Organization  组织（mumu: organizations + characters[is_organization]）
- OrgMember     组织成员（mumu: organization_members）
- StoryMemory   故事记忆（mumu: story_memories）
- Career        职业/等级体系（mumu: careers + character_careers）
- WritingStyle  写作风格（mumu: writing_styles）
- PlotAnalysis  剧情分析（mumu: plot_analysis）

每张表都存 `source_id`（mumu 原记录 id），便于幂等重导与追溯。
"""

from datetime import datetime

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)

from src.database.models import Base


def _now() -> datetime:
    return datetime.utcnow()


class Outline(Base):
    """分级大纲。mumu 的 outline_mode=one-to-many 下一章可挂多条子大纲。"""

    __tablename__ = "outlines"

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(Integer, ForeignKey("novels.id", ondelete="CASCADE"), index=True)
    source_id = Column(String(36), default="", index=True)   # mumu 原 id
    title = Column(String(200), nullable=False)
    content = Column(Text, default="")
    structure = Column(Text, default="")        # mumu structure (JSON 文本)
    order_index = Column(Integer, default=0)
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "novel_id": self.novel_id, "source_id": self.source_id,
            "title": self.title, "content": self.content or "",
            "structure": self.structure or "", "order_index": self.order_index or 0,
        }


class Relationship(Base):
    """人物/组织关系。"""

    __tablename__ = "relationships"

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(Integer, ForeignKey("novels.id", ondelete="CASCADE"), index=True)
    source_name = Column(String(100), nullable=False)
    target_name = Column(String(100), nullable=False)
    name = Column(String(100), default="")          # 关系名
    intimacy = Column(Integer, default=50)          # 亲密度
    status = Column(String(20), default="active")
    description = Column(Text, default="")
    created_at = Column(DateTime, default=_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "novel_id": self.novel_id,
            "source": self.source_name, "target": self.target_name,
            "name": self.name or "", "intimacy": self.intimacy or 0,
            "status": self.status or "active", "description": self.description or "",
        }


class Organization(Base):
    """组织 / 势力。"""

    __tablename__ = "organizations"

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(Integer, ForeignKey("novels.id", ondelete="CASCADE"), index=True)
    name = Column(String(100), nullable=False)
    parent_name = Column(String(100), default="")
    power_level = Column(Integer, default=50)
    member_count = Column(Integer, default=0)
    location = Column(Text, default="")
    motto = Column(Text, default="")
    color = Column(String(30), default="")
    org_type = Column(String(100), default="")
    purpose = Column(Text, default="")
    created_at = Column(DateTime, default=_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "novel_id": self.novel_id, "name": self.name,
            "parent": self.parent_name or "", "power": self.power_level or 0,
            "members": self.member_count or 0, "location": self.location or "",
            "motto": self.motto or "", "color": self.color or "",
            "type": self.org_type or "", "purpose": self.purpose or "",
        }


class OrgMember(Base):
    """组织成员。"""

    __tablename__ = "org_members"

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(Integer, ForeignKey("novels.id", ondelete="CASCADE"), index=True)
    org_name = Column(String(100), nullable=False)
    character_name = Column(String(100), nullable=False)
    position = Column(String(100), default="")
    rank = Column(Integer, default=0)
    status = Column(String(20), default="active")
    loyalty = Column(Integer, default=50)
    contribution = Column(Integer, default=0)
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "novel_id": self.novel_id,
            "org": self.org_name, "character": self.character_name,
            "position": self.position or "", "rank": self.rank or 0,
            "status": self.status or "active", "loyalty": self.loyalty or 0,
            "contribution": self.contribution or 0, "notes": self.notes or "",
        }


class StoryMemory(Base):
    """故事记忆。mumu 用它做长篇连续性，4000 条级别也能装。"""

    __tablename__ = "story_memories"

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(Integer, ForeignKey("novels.id", ondelete="CASCADE"), index=True)
    source_id = Column(String(100), default="", index=True)
    chapter_id = Column(String(36), default="")     # mumu 的章节 uuid（追溯用）
    memory_type = Column(String(50), default="")
    title = Column(String(200), default="")
    content = Column(Text, default="")
    full_context = Column(Text, default="")
    related_characters = Column(JSON)
    related_locations = Column(JSON)
    tags = Column(JSON)
    importance = Column(Float, default=0.5)
    timeline = Column(Integer, default=0)           # 故事时间线=章节序号
    created_at = Column(DateTime, default=_now)

    def to_dict(self, with_content: bool = True) -> dict:
        data = {
            "id": self.id, "novel_id": self.novel_id, "source_id": self.source_id,
            "chapter_id": self.chapter_id, "type": self.memory_type or "",
            "title": self.title or "", "importance": self.importance or 0,
            "timeline": self.timeline or 0,
            "characters": self.related_characters or [],
            "locations": self.related_locations or [], "tags": self.tags or [],
        }
        if with_content:
            data["content"] = self.content or ""
            data["full_context"] = self.full_context or ""
        return data


class Career(Base):
    """职业 / 等级体系（修仙境界、魔法等级等）。"""

    __tablename__ = "careers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(Integer, ForeignKey("novels.id", ondelete="CASCADE"), index=True)
    name = Column(String(100), nullable=False)
    career_type = Column(String(20), default="main")   # main/sub
    category = Column(String(100), default="")
    description = Column(Text, default="")
    stages = Column(Text, default="")                  # JSON 文本
    max_stage = Column(Integer, default=10)
    requirements = Column(Text, default="")
    abilities = Column(Text, default="")
    world_rules = Column(Text, default="")
    created_at = Column(DateTime, default=_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "novel_id": self.novel_id, "name": self.name,
            "type": self.career_type, "category": self.category or "",
            "description": self.description or "", "stages": self.stages or "",
            "max_stage": self.max_stage or 10,
        }


class CharacterCareer(Base):
    """角色与职业的关联。"""

    __tablename__ = "character_careers"

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(Integer, ForeignKey("novels.id", ondelete="CASCADE"), index=True)
    character_name = Column(String(100), nullable=False)
    career_name = Column(String(100), nullable=False)
    career_type = Column(String(20), default="main")
    stage = Column(Integer, default=1)
    progress = Column(Integer, default=0)
    notes = Column(Text, default="")
    created_at = Column(DateTime, default=_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "novel_id": self.novel_id,
            "character": self.character_name, "career": self.career_name,
            "type": self.career_type, "stage": self.stage or 1,
            "progress": self.progress or 0, "notes": self.notes or "",
        }


class WritingStyle(Base):
    """写作风格（对标 mumu writing_styles）。"""

    __tablename__ = "writing_styles"

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(Integer, ForeignKey("novels.id", ondelete="CASCADE"), index=True)
    name = Column(String(100), nullable=False)
    style_type = Column(String(50), default="custom")
    preset_id = Column(String(50), default="")
    description = Column(Text, default="")
    prompt = Column(Text, default="")
    order_index = Column(Integer, default=0)
    created_at = Column(DateTime, default=_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "novel_id": self.novel_id, "name": self.name,
            "type": self.style_type, "preset": self.preset_id or "",
            "description": self.description or "", "prompt": self.prompt or "",
        }


class PlotAnalysis(Base):
    """章节剧情分析（对标 mumu plot_analysis）。"""

    __tablename__ = "plot_analyses"

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(Integer, ForeignKey("novels.id", ondelete="CASCADE"), index=True)
    chapter_num = Column(Integer, index=True)
    plot_stage = Column(String(50), default="")
    conflict_level = Column(Integer, default=0)
    conflict_types = Column(JSON)
    emotional_tone = Column(String(100), default="")
    emotional_intensity = Column(Float, default=0)
    hooks = Column(JSON)
    payload = Column(JSON)                  # 其余字段原样保留
    created_at = Column(DateTime, default=_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "novel_id": self.novel_id, "chapter": self.chapter_num,
            "stage": self.plot_stage or "", "conflict": self.conflict_level or 0,
            "tone": self.emotional_tone or "", "hooks": self.hooks or [],
            "payload": self.payload or {},
        }
