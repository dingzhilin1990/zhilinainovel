"""兼容层：真实的实现已迁移到 src/core/llm.py。

保留此文件是为了不破坏已有 import（src.utils_llm.strip_think / with_headroom）。
"""

from src.core.llm import (  # noqa: F401
    MAX_OUTPUT_TOKENS,
    REASONING_HEADROOM,
    ThinkFilter,
    extract_json,
    strip_think,
)


def with_headroom(max_tokens: int, headroom: int = REASONING_HEADROOM) -> int:
    return max_tokens + headroom


__all__ = ["strip_think", "with_headroom", "ThinkFilter", "extract_json", "MAX_OUTPUT_TOKENS", "REASONING_HEADROOM"]
