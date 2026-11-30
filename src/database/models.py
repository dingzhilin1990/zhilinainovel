"""数据模型定义。

设计原则：所有"生成过的东西"都必须落库，否则长篇创作就没有记忆载体。
章节正文是事实源（source of truth），摘要/角色状态/伏笔是它的投影。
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
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


def _now() -> datetime:
    return datetime.utcnow()


class Novel(Base):
    """小说项目 —— 一个项目对应一本书。"""

    __tablename__ = "novels"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String(200), nullable=False)
    genre = Column(String(50), default="都市")
    theme = Column(String(300), default="")          # 一句话主题
    length = Column(String(20), default="中篇")       # 短篇/中篇/长篇/超长篇
    synopsis = Column(Text, default="")              # 简介
    worldview = Column(Text, default="")             # 世界观设定
    style = Column(Text, default="")                 # 文风/基调要求
    target_chapters = Column(Integer, default=30)
    words_per_chapter = Column(Integer, default=2500)
    status = Column(String(20), default="drafting")  # drafting/finished/archived
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)

    chapters = relationship("Chapter", back_populates="novel", cascade="all, delete-orphan")
    characters = relationship("Character", back_populates="novel", cascade="all, delete-orphan")
    foreshadows = relationship("Foreshadow", back_populates="novel", cascade="all, delete-orphan")

    def to_dict(self, with_stats: bool = False) -> dict:
        data = {
            "id": self.id,
            "title": self.title,
            "genre": self.genre,
            "theme": self.theme,
            "length": self.length,
            "synopsis": self.synopsis,
            "worldview": self.worldview,
            "style": self.style,
            "target_chapters": self.target_chapters,
            "words_per_chapter": self.words_per_chapter,
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if with_stats:
            chapters = list(self.chapters or [])
            data["stats"] = {
                "chapters": len(chapters),
                "written_chapters": len([c for c in chapters if c.content]),
                "final_chapters": len([c for c in chapters if c.status == "final"]),
                "total_words": sum(c.word_count or 0 for c in chapters),
            }
        return data


class Character(Base):
    """角色卡 —— 长篇一致性的第一道防线。"""

    __tablename__ = "characters"

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(Integer, ForeignKey("novels.id", ondelete="CASCADE"), index=True)
    name = Column(String(100), nullable=False)
    role = Column(String(20), default="配角")        # 主角/女主/配角/反派
    gender = Column(String(10), default="")
    age = Column(String(20), default="")
    personality = Column(Text, default="")
    motivation = Column(Text, default="")            # 目标/动机
    ability = Column(Text, default="")               # 能力/金手指
    speech_style = Column(Text, default="")          # 说话风格
    arc = Column(Text, default="")                   # 成长弧线
    status_note = Column(Text, default="")           # 当前状态（随剧情更新）
    # 「作者真相」：只有作者知道、角色自己可能都不知道的信息。
    # 未到 reveal_chapter 之前，正文里不允许写出来，更不能让别的角色说出来。
    secrets = Column(Text, default="")
    reveal_chapter = Column(Integer, default=0)      # 计划揭示章；0=未定
    created_at = Column(DateTime, default=_now)

    novel = relationship("Novel", back_populates="characters")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "novel_id": self.novel_id,
            "name": self.name,
            "role": self.role,
            "gender": self.gender,
            "age": self.age,
            "personality": self.personality,
            "motivation": self.motivation,
            "ability": self.ability,
            "speech_style": self.speech_style,
            "arc": self.arc,
            "status_note": self.status_note,
            "secrets": self.secrets,
            "reveal_chapter": self.reveal_chapter,
        }

    def brief(self) -> str:
        parts = [f"{self.name}（{self.role}"]
        if self.gender:
            parts[0] += f"·{self.gender}"
        if self.age:
            parts[0] += f"·{self.age}"
        parts[0] += "）"
        head = parts[0]
        detail = []
        if self.personality:
            detail.append(f"性格：{self.personality}")
        if self.motivation:
            detail.append(f"动机：{self.motivation}")
        if self.ability:
            detail.append(f"能力：{self.ability}")
        if self.speech_style:
            detail.append(f"说话风格：{self.speech_style}")
        if self.status_note:
            detail.append(f"当前状态：{self.status_note}")
        return head + ("；" + "；".join(detail) if detail else "")


class Foreshadow(Base):
    """伏笔台账 —— 埋了什么、该在哪收、收了没有。"""

    __tablename__ = "foreshadows"

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(Integer, ForeignKey("novels.id", ondelete="CASCADE"), index=True)
    title = Column(String(200), nullable=False)
    detail = Column(Text, default="")
    plant_chapter = Column(Integer, default=0)
    payoff_chapter = Column(Integer, default=0)
    status = Column(String(20), default="open")      # open/paid/dropped
    resolution = Column(Text, default="")
    created_at = Column(DateTime, default=_now)

    novel = relationship("Novel", back_populates="foreshadows")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "novel_id": self.novel_id,
            "title": self.title,
            "detail": self.detail,
            "plant_chapter": self.plant_chapter,
            "payoff_chapter": self.payoff_chapter,
            "status": self.status,
            "resolution": self.resolution,
        }


class Chapter(Base):
    """章节 —— 正文即事实源。"""

    __tablename__ = "chapters"
    __table_args__ = (UniqueConstraint("novel_id", "num", name="uq_chapter_num"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(Integer, ForeignKey("novels.id", ondelete="CASCADE"), index=True)
    num = Column(Integer, nullable=False)
    title = Column(String(200), default="")
    beat = Column(Text, default="")                  # 本章细纲
    hook = Column(Text, default="")                  # 结尾钩子
    summary = Column(Text, default="")               # 定稿后由 AI 提取
    content = Column(Text, default="")
    word_count = Column(Integer, default=0)
    status = Column(String(20), default="planned")   # planned/draft/final
    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)

    novel = relationship("Novel", back_populates="chapters")

    def to_dict(self, with_content: bool = True) -> dict:
        data = {
            "id": self.id,
            "novel_id": self.novel_id,
            "num": self.num,
            "title": self.title,
            "beat": self.beat,
            "hook": self.hook,
            "summary": self.summary,
            "word_count": self.word_count,
            "status": self.status,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
        if with_content:
            data["content"] = self.content
        return data


class ChapterVersion(Base):
    """章节正文快照 —— 每次覆盖前留档，写废了可以退回去。

    写作工具最怕的不是写不出来，而是"改坏之后再也要不回来"。
    重写/续写/手动保存/导入覆盖前都会先落一份快照，只保留最近若干份。
    """

    __tablename__ = "chapter_versions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(Integer, ForeignKey("novels.id", ondelete="CASCADE"), index=True)
    num = Column(Integer, nullable=False, index=True)
    content = Column(Text, default="")
    word_count = Column(Integer, default=0)
    source = Column(String(30), default="manual")  # write/rewrite/continue/manual/import/restore
    created_at = Column(DateTime, default=_now)

    def to_dict(self, with_content: bool = False) -> dict:
        data = {
            "id": self.id,
            "novel_id": self.novel_id,
            "num": self.num,
            "word_count": self.word_count,
            "source": self.source,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
        if with_content:
            data["content"] = self.content
        return data


class StoryState(Base):
    """全局状态 —— 一行一个项目，滚动前情 + 进度指针。"""

    __tablename__ = "story_states"

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(Integer, ForeignKey("novels.id", ondelete="CASCADE"), unique=True, index=True)
    rolling_summary = Column(Text, default="")       # 前 N 章压缩后的前情
    last_chapter = Column(Integer, default=0)
    updated_at = Column(DateTime, default=_now, onupdate=_now)


class UsageLog(Base):
    """调用记录 —— 让用户看得见花了多少。"""

    __tablename__ = "usage_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(Integer, index=True, nullable=True)
    task = Column(String(50), default="")
    prompt_chars = Column(Integer, default=0)
    output_chars = Column(Integer, default=0)
    elapsed = Column(Float, default=0.0)
    created_at = Column(DateTime, default=_now)


class GeneTemplate(Base):
    """基因库条目：题材 / 爽点 / 人设 / 文风四类可复用资产。

    kind 区分类型；payload 存结构化明细（不同 kind 字段不同，所以用 JSON 而不是加列）。
    老数据（v0.4 之前的题材模板）kind 默认 genre，payload 为空，仍然可用。
    """

    __tablename__ = "gene_templates"

    id = Column(Integer, primary_key=True, autoincrement=True)
    genre = Column(String(50), index=True)
    name = Column(String(200))
    kind = Column(String(20), default="genre", index=True)   # genre/hook/persona/style
    elements = Column(JSON)
    excitement = Column(JSON)
    structure = Column(String(200))
    keywords = Column(JSON)
    style_notes = Column(Text)
    payload = Column(JSON)                                    # 结构化明细
    source = Column(String(100), default="")                  # 拆书 / 手写 / 市场
    uses = Column(Integer, default=0)                         # 被套用次数
    novel_id = Column(Integer, index=True, nullable=True)     # 来源书
    created_at = Column(DateTime, default=_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "genre": self.genre,
            "name": self.name,
            "kind": self.kind or "genre",
            "elements": self.elements,
            "excitement": self.excitement,
            "structure": self.structure,
            "keywords": self.keywords,
            "style_notes": self.style_notes,
            "payload": self.payload,
            "source": self.source or "",
            "uses": self.uses or 0,
            "novel_id": self.novel_id,
        }


class GoldenSentence(Base):
    """金句库。"""

    __tablename__ = "golden_sentences"

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(Integer, index=True, nullable=True)
    genre = Column(String(50))
    sentence = Column(Text)
    source = Column(String(200))
    tags = Column(JSON)
    used_chapter = Column(Integer, nullable=True)   # 被用进第几章
    created_at = Column(DateTime, default=_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "novel_id": self.novel_id,
            "genre": self.genre,
            "sentence": self.sentence,
            "source": self.source,
            "tags": self.tags,
            "used_chapter": self.used_chapter,
        }


class ContinuationReport(Base):
    """烂尾书续写前的「体检报告」。

    续写最容易翻车的不是文笔，而是**没读懂原作**：把主角写死、把已回收的线索再埋一遍、
    把作者埋的暗线当废笔删掉。所以先把全文读成一份结构化报告，再动笔。
    """

    __tablename__ = "continuation_reports"

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(Integer, ForeignKey("novels.id", ondelete="CASCADE"), index=True)
    summary = Column(Text, default="")               # 全书情节梗概
    breakpoint_note = Column(Text, default="")       # 断点：最后一章停在哪
    style = Column(Text, default="")                 # 文风特征
    threads = Column(JSON)                           # 未回收线索
    directions = Column(JSON)                        # 建议续写方向
    chars_analyzed = Column(Integer, default=0)      # 参与分析的字数
    chapters_imported = Column(Integer, default=0)
    source_note = Column(String(200), default="")    # 原文来源/书名备注
    created_at = Column(DateTime, default=_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "novel_id": self.novel_id,
            "summary": self.summary or "",
            "breakpoint_note": self.breakpoint_note or "",
            "style": self.style or "",
            "threads": self.threads or [],
            "directions": self.directions or [],
            "chars_analyzed": self.chars_analyzed or 0,
            "chapters_imported": self.chapters_imported or 0,
            "source_note": self.source_note or "",
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Material(Base):
    """素材卡 —— 某一章在写作时可以用上的具体料。

    和基因的区别：基因是"这类书为什么好看"的抽象规律，素材是"这一章可以插一句什么"。
    素材按章存，采用后标记 adopted，方便回头查"这章用了哪些料"。
    """

    __tablename__ = "materials"

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(Integer, ForeignKey("novels.id", ondelete="CASCADE"), index=True)
    num = Column(Integer, index=True)                # 拟用于第几章
    kind = Column(String(20), default="bridge")      # bridge/twist/dialogue/detail
    text = Column(Text, default="")                  # 素材正文（一句可直接用的话）
    hint = Column(String(60), default="")            # 建议插入位置
    why = Column(String(200), default="")            # 为什么有效
    tags = Column(JSON)
    adopted = Column(Integer, default=0)             # 是否已被采用
    created_at = Column(DateTime, default=_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "novel_id": self.novel_id,
            "num": self.num,
            "kind": self.kind or "bridge",
            "text": self.text or "",
            "hint": self.hint or "",
            "why": self.why or "",
            "tags": self.tags,
            "adopted": bool(self.adopted),
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class RankingSnapshot(Base):
    """榜单快照 —— 一次榜单采集的结果，用来对比"什么题材在涨"。

    不抓取站点，只解析用户粘贴的榜单文本；items 存整份条目，
    genres/keywords 是入库时算好的聚合结果，省得每次打开页面重算。
    """

    __tablename__ = "ranking_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    source = Column(String(50), default="")          # 起点/番茄/七猫/手动
    note = Column(String(200), default="")           # 备注：男频月票榜等
    count = Column(Integer, default=0)
    items = Column(JSON)
    genres = Column(JSON)                            # {题材: 本数}
    keywords = Column(JSON)                          # [热词]
    captured_at = Column(DateTime, default=_now)

    def to_dict(self, with_items: bool = False) -> dict:
        data = {
            "id": self.id,
            "source": self.source or "",
            "note": self.note or "",
            "count": self.count or 0,
            "genres": self.genres or {},
            "keywords": self.keywords or [],
            "captured_at": self.captured_at.isoformat() if self.captured_at else None,
        }
        if with_items:
            data["items"] = self.items or []
        return data


class BranchPlan(Base):
    """剧情多线推演的结果。

    写下一章之前先让模型给出几条互斥走向，作者挑一条再落成细纲。
    推演本身不改正文，只留候选计划，避免"AI 直接替你写歪"。
    """

    __tablename__ = "branch_plans"

    id = Column(Integer, primary_key=True, autoincrement=True)
    novel_id = Column(Integer, ForeignKey("novels.id", ondelete="CASCADE"), index=True)
    num = Column(Integer, index=True)
    payload = Column(JSON)
    adopted = Column(Integer, default=0)             # 是否已被采用
    created_at = Column(DateTime, default=_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "novel_id": self.novel_id,
            "num": self.num,
            "payload": self.payload or {},
            "adopted": bool(self.adopted),
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class ScheduledTask(Base):
    """定时任务定义 —— 什么时候跑什么，跑完结果记在 task_runs 里。

    为什么把定义放数据库而不是 APScheduler 的 JobStore：
    调度器在 API 容器里跑，任务是在 Streamlit 里编辑的，两个进程。
    定义落库、调度器每 30 秒扫一次「到点没」，改配置不用重启、不依赖跨进程唤醒。
    """

    __tablename__ = "scheduled_tasks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False)
    kind = Column(String(30), nullable=False)          # backup/health/deslop/ranking
    cron = Column(String(80), default="0 9 * * *")     # 五段式：分 时 日 月 周
    params = Column(JSON)                              # 任务自己的参数
    novel_id = Column(Integer)                         # 0/None = 全部书
    enabled = Column(Integer, default=1)
    last_run_at = Column(DateTime)
    last_status = Column(String(20), default="")       # ok/warn/error
    last_message = Column(Text, default="")
    next_run_at = Column(DateTime, index=True)
    run_count = Column(Integer, default=0)
    created_at = Column(DateTime, default=_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "cron": self.cron or "",
            "params": self.params or {},
            "novel_id": self.novel_id or 0,
            "enabled": bool(self.enabled),
            "last_run_at": self.last_run_at.isoformat() if self.last_run_at else None,
            "last_status": self.last_status or "",
            "last_message": self.last_message or "",
            "next_run_at": self.next_run_at.isoformat() if self.next_run_at else None,
            "run_count": self.run_count or 0,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class TaskRun(Base):
    """一次任务执行的结果。detail 存结构化内容，message 存一句人话。"""

    __tablename__ = "task_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    task_id = Column(Integer, index=True)
    kind = Column(String(30), default="")
    name = Column(String(100), default="")
    status = Column(String(20), default="ok")          # ok/warn/error
    message = Column(Text, default="")
    detail = Column(JSON)
    elapsed = Column(Float, default=0.0)
    started_at = Column(DateTime, default=_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "task_id": self.task_id,
            "kind": self.kind or "",
            "name": self.name or "",
            "status": self.status or "",
            "message": self.message or "",
            "detail": self.detail or {},
            "elapsed": round(float(self.elapsed or 0), 2),
            "started_at": self.started_at.isoformat() if self.started_at else None,
        }


class SchedulerState(Base):
    """调度器心跳 —— 单行表（id 恒为 1）。

    Streamlit 侧据此判断「现在到底有没有人在自动跑任务」，
    不猜、不留假绿点：心跳超过 90 秒就显示未运行。
    """

    __tablename__ = "scheduler_state"

    id = Column(Integer, primary_key=True, autoincrement=True)
    pid = Column(Integer, default=0)
    host = Column(String(80), default="")
    # 进程启动标识：容器里 PID 恒为 1，靠它判断「换没换进程」
    boot_id = Column(String(40), default="")
    enabled = Column(Integer, default=1)
    started_at = Column(DateTime)
    heartbeat_at = Column(DateTime)
    tick_seconds = Column(Integer, default=30)
    note = Column(String(200), default="")

    def to_dict(self) -> dict:
        return {
            "pid": self.pid or 0,
            "host": self.host or "",
            "boot_id": self.boot_id or "",
            "enabled": bool(self.enabled),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "heartbeat_at": self.heartbeat_at.isoformat() if self.heartbeat_at else None,
            "tick_seconds": self.tick_seconds or 30,
            "note": self.note or "",
        }
