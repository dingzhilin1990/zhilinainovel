"""请求/响应模型。"""

from typing import List, Optional

from pydantic import BaseModel, Field


class NovelCreate(BaseModel):
    title: str = ""
    genre: str = "都市"
    theme: str = ""
    length: str = "中篇"
    target_chapters: Optional[int] = None
    words_per_chapter: Optional[int] = None


class NovelUpdate(BaseModel):
    title: Optional[str] = None
    genre: Optional[str] = None
    theme: Optional[str] = None
    length: Optional[str] = None
    synopsis: Optional[str] = None
    worldview: Optional[str] = None
    style: Optional[str] = None
    target_chapters: Optional[int] = None
    words_per_chapter: Optional[int] = None
    status: Optional[str] = None


class BootstrapRequest(BaseModel):
    batch: int = Field(default=12, ge=1, le=20)


class ChapterPlanRequest(BaseModel):
    start: int = Field(default=1, ge=1)
    count: int = Field(default=10, ge=1, le=20)


class ChapterWriteRequest(BaseModel):
    mode: str = Field(default="write", pattern="^(write|rewrite|continue)$")
    instruction: str = ""
    feedback: str = ""
    extra_words: int = Field(default=1200, ge=300, le=4000)
    stream: bool = False


class ChapterUpdate(BaseModel):
    title: Optional[str] = None
    beat: Optional[str] = None
    hook: Optional[str] = None
    content: Optional[str] = None
    summary: Optional[str] = None
    status: Optional[str] = None


class FinalizeRequest(BaseModel):
    use_ai: bool = True


class ReviewRequest(BaseModel):
    from_num: int = 1
    to_num: int = 0
    max_chapters: int = Field(default=5, ge=1, le=10)


class CharacterIn(BaseModel):
    id: Optional[int] = None
    name: str
    role: str = "配角"
    gender: str = ""
    age: str = ""
    personality: str = ""
    motivation: str = ""
    ability: str = ""
    speech_style: str = ""
    arc: str = ""
    status_note: str = ""


class ForeshadowIn(BaseModel):
    id: Optional[int] = None
    title: str
    detail: str = ""
    plant_chapter: int = 0
    payoff_chapter: int = 0
    status: str = "open"
    resolution: str = ""


class PayForeshadowRequest(BaseModel):
    resolution: str = ""


class AnalyzeRequest(BaseModel):
    content: str
    genre: Optional[str] = None


class DecomposeRequest(BaseModel):
    text: str
    title: str = ""
    create_novel: bool = True
    genre: Optional[str] = None


class ImportTxtRequest(BaseModel):
    text: str
    overwrite: bool = False


class PolishRequest(BaseModel):
    content: str
    level: str = "medium"


class DialogueRequest(BaseModel):
    character1: str
    character2: str
    context: str = ""
    emotion: str = "normal"


class LegacyStoryRequest(BaseModel):
    genre: str
    theme: str
    main_char: str
    length: str = "短篇"


class LegacyChapterRequest(BaseModel):
    outline: str
    previous_content: str = ""
    genre: str = "都市"
    chapter_num: int = 1
    word_count: int = 2000
    style_genes: Optional[dict] = None


class GenesQuery(BaseModel):
    genre: Optional[str] = None
    keywords: List[str] = []
