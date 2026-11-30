"""MiniMax 兼容客户端（保留旧接口，内部统一走 src.core.llm）。

历史上这里有一段"prompt 里出现'代码'就自动切到 kimi-code 模型"的逻辑，
该模型在普通账号下并不存在，写小说时会被误触发，已移除。
"""

from __future__ import annotations

import os
from typing import Dict, Iterator, List, Optional

from src.core import llm as core_llm


class _Message:
    def __init__(self, content: str):
        self.content = content
        self.reasoning_content = None


class _Choice:
    def __init__(self, content: str, finish_reason: str = "stop"):
        self.message = _Message(content)
        self.finish_reason = finish_reason


class _Response:
    """尽量贴近 openai 返回结构，兼容 `resp.choices[0].message.content` 的写法。"""

    def __init__(self, content: str):
        self.choices = [_Choice(content)]


class MiniMaxClient:
    """轻量封装：无状态对话、流式对话、JSON 对话。"""

    # 账号可用模型（2026-11 实测）
    MODELS = {
        "fast": "MiniMax-M2.5-highspeed",
        "quality": "MiniMax-M2.7",
        "default": None,  # 跟随环境变量 MODEL
    }

    def __init__(self, api_key: Optional[str] = None, base_url: Optional[str] = None):
        if api_key:
            os.environ.setdefault("OPENAI_API_KEY", api_key)
        if base_url:
            os.environ.setdefault("OPENAI_BASE_URL", base_url)
        core_llm.reset_client()
        self.default_model = core_llm.config.MODEL

    def chat(
        self,
        messages: List[Dict],
        model: Optional[str] = None,
        temperature: float = 0.7,
        max_tokens: int = 4096,
        stream: bool = False,
        **kwargs,
    ):
        if stream:
            return core_llm.chat_stream(messages, max_tokens=max_tokens, temperature=temperature)
        text = core_llm.chat(messages, max_tokens=max_tokens, temperature=temperature)
        return _Response(text)

    def chat_json(self, messages: List[Dict], max_tokens: int = 2000) -> Dict:
        return core_llm.chat_json(messages, max_tokens=max_tokens)

    def stream(self, messages: List[Dict], max_tokens: int = 2000) -> Iterator[str]:
        return core_llm.chat_stream(messages, max_tokens=max_tokens)
