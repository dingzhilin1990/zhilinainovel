"""创作引擎（无状态版本）。

对有项目的场景，请用 `src.core.pipeline`：它会读写数据库、装配上下文、维护长篇记忆。
这里保留纯函数的生成能力，方便脚本调用和旧接口兼容。
"""

from typing import Dict, List, Optional

from src.core import genres, llm, pipeline, prompts
from src.core.genres import GENRE_GENES  # 兼容旧引用

__all__ = ["NovelGenerator", "GENRE_GENES", "get_generator"]


class NovelGenerator:
    """AI 小说生成引擎（不落库，单次调用）。"""

    def __init__(self, client=None):
        # client 参数仅为兼容旧代码保留
        self._client = client

    # ---- 大纲 ----

    def generate_outline(
        self,
        genre: str,
        theme: str,
        main_char: str,
        length: str = "短篇",
        style_genes: Optional[Dict] = None,
    ) -> Dict:
        """一次生成大纲 + 设定 + 首批章节细纲。"""
        target = genres.default_chapters(length)
        novel = {
            "title": f"{main_char}·{theme}",
            "genre": genre,
            "theme": theme,
            "length": length,
            "target_chapters": target,
            "words_per_chapter": genres.default_words(length),
        }
        data = llm.chat_json(prompts.bible_messages(novel, batch=min(target, 10)), max_tokens=4500)

        if style_genes:
            data["style"] = (data.get("style") or "") + f"（参考风格：{style_genes}）"

        outline_text = self._render_outline(novel, data)
        return {
            "genre": genre,
            "theme": theme,
            "main_char": main_char,
            "length": length,
            "chapters": target,
            "outline": outline_text,
            "synopsis": data.get("synopsis") or "",
            "worldview": data.get("worldview") or "",
            "style": data.get("style") or "",
            "characters": data.get("characters") or [],
            "foreshadows": data.get("foreshadows") or [],
            "chapter_beats": data.get("chapters") or [],
        }

    @staticmethod
    def _render_outline(novel: Dict, data: Dict) -> str:
        lines = [f"《{novel['title']}》", ""]
        if data.get("synopsis"):
            lines += ["【简介】", data["synopsis"], ""]
        if data.get("worldview"):
            lines += ["【世界观】", data["worldview"], ""]
        if data.get("style"):
            lines += ["【文风】", data["style"], ""]
        chars = data.get("characters") or []
        if chars:
            lines.append("【人物】")
            for c in chars:
                if not isinstance(c, dict):
                    continue
                lines.append(
                    f"- {c.get('name', '')}（{c.get('role', '')}）：{c.get('personality', '')}；"
                    f"动机 {c.get('motivation', '')}；能力 {c.get('ability', '')}"
                )
            lines.append("")
        beats = data.get("chapters") or []
        if beats:
            lines.append("【章节细纲】")
            for b in beats:
                if not isinstance(b, dict):
                    continue
                lines.append(f"第{b.get('num', '?')}章 {b.get('title', '')}：{b.get('beat', '')}")
        return "\n".join(lines)

    # ---- 章节 ----

    def generate_chapter(
        self,
        outline: str,
        previous_content: str,
        chapter_num: int,
        genre: str = "都市",
        style_genes: Optional[Dict] = None,
        word_count: int = 2000,
    ) -> str:
        """无项目状态下的续写：把大纲和前文直接塞进 prompt。"""
        novel = {
            "title": "",
            "genre": genre,
            "worldview": outline[:1200],
            "words_per_chapter": word_count,
        }
        story = _AdHocContext(novel, previous_content)
        chapter = {"num": chapter_num, "title": "", "beat": outline[:600], "hook": "", "target_words": word_count}
        return llm.chat(
            prompts.chapter_write_messages(novel, chapter, story.render()),
            max_tokens=word_count + 600,
        )

    def continue_chapter(self, *args, **kwargs) -> str:
        """兼容旧命名。"""
        return self.generate_chapter(*args, **kwargs)

    # ---- 其它 ----

    def generate_dialogue(self, character1: str, character2: str, context: str, emotion: str = "normal") -> str:
        return pipeline.dialogue(character1, character2, context, emotion)

    def generate_scene(self, location: str, time: str, mood: str, key_events: List[str]) -> str:
        user = f"""请写一个场景描写：
- 地点：{location}
- 时间：{time}
- 氛围：{mood}
- 关键事件：{'、'.join(key_events)}

要求：300-800 字，画面感强，多用感官细节，不要总结抒情。直接输出正文。"""
        return llm.chat(
            [
                {"role": "system", "content": "你是擅长场景描写的小说作者。"},
                {"role": "user", "content": user},
            ],
            max_tokens=1200,
        )

    def polish_chapter(self, content: str, level: str = "medium") -> str:
        return pipeline.polish(content, level)

    def _estimate_chapters(self, length: str) -> int:
        return genres.default_chapters(length)


class _AdHocContext:
    """无项目时用的极简上下文。"""

    def __init__(self, novel: Dict, previous: str):
        self.novel = novel
        self.previous = previous or ""

    def render(self) -> str:
        parts = [f"【小说档案】\n题材：{self.novel.get('genre')}\n世界观/大纲：\n{self.novel.get('worldview')}"]
        if self.previous:
            parts.append(f"【前文结尾】\n{self.previous[-1500:]}")
        return "\n\n".join(parts)


def get_generator() -> NovelGenerator:
    return NovelGenerator()


if __name__ == "__main__":  # pragma: no cover
    gen = get_generator()
    result = gen.generate_outline("都市", "逆袭", "张明")
    print(result["outline"])
