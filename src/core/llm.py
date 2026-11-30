"""统一 LLM 调用层。

要点：
1. 推理模型（MiniMax M 系列）的思考过程会混入正文，流式场景必须实时过滤；
2. 长文生成动辄数十秒，需要合理的超时与重试；
3. 需要结构化输出时（大纲、拆书），JSON 解析必须容错。
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from typing import Any, Dict, Iterator, List, Optional

from src import config

log = logging.getLogger(__name__)

_THINK_CLOSED = re.compile(r"<think[^>]*>.*?</think\s*>", re.S | re.I)
_THINK_OPEN = re.compile(r"<think[^>]*>.*$", re.S | re.I)
_FENCE = re.compile(r"^```(?:json|JSON)?\s*|\s*```$", re.M)


class LLMError(RuntimeError):
    """LLM 调用失败（已重试）。"""


class MissingKeyError(LLMError):
    """未配置 API Key。"""


# ---------------------------------------------------------------- 文本清洗


def strip_think(text: Optional[str]) -> str:
    """移除已闭合或未闭合的 <think> 思考段。"""
    if not text:
        return text or ""
    cleaned = _THINK_CLOSED.sub("", text)
    cleaned = _THINK_OPEN.sub("", cleaned)
    return cleaned.strip()


class ThinkFilter:
    """流式 think 过滤器。

    逐块喂入模型输出，返回可安全展示的正文增量。能正确处理标签被任意切分的情况
    （例如 `<thi` + `nk>`、`</thi` + `nk>`），并在未见到闭合标签前保持静默。
    """

    OPEN = "<think"
    CLOSE = "</think"

    def __init__(self) -> None:
        self._buf = ""
        self._in_think = False

    @staticmethod
    def _partial_suffix(low: str, tag: str) -> int:
        """返回 buf 末尾与 tag 前缀匹配的最长长度。"""
        upper = min(len(tag) - 1, len(low))
        for k in range(upper, 0, -1):
            if low.endswith(tag[:k]):
                return k
        return 0

    def feed(self, chunk: str) -> str:
        if not chunk:
            return ""
        self._buf += chunk
        out: List[str] = []

        while self._buf:
            low = self._buf.lower()

            if self._in_think:
                idx = low.find(self.CLOSE)
                if idx < 0:
                    keep = self._partial_suffix(low, self.CLOSE)
                    self._buf = self._buf[-keep:] if keep else ""
                    break
                end = low.find(">", idx)
                if end < 0:  # 闭合标签还没收全
                    self._buf = self._buf[idx:]
                    break
                self._buf = self._buf[end + 1 :]
                self._in_think = False
                continue

            idx = low.find(self.OPEN)
            if idx < 0:
                keep = self._partial_suffix(low, self.OPEN)
                cut = len(self._buf) - keep
                if cut > 0:
                    out.append(self._buf[:cut])
                    self._buf = self._buf[cut:]
                break

            if idx > 0:
                out.append(self._buf[:idx])
                self._buf = self._buf[idx:]

            end = self._buf.find(">")
            if end < 0:  # 开标签未收全，等下一块
                break
            self._buf = self._buf[end + 1 :]
            self._in_think = True

        return "".join(out)

    def flush(self) -> str:
        """流结束时调用。思考未闭合则丢弃缓冲，否则吐出剩余正文。"""
        if self._in_think:
            self._buf = ""
            return ""
        rest, self._buf = self._buf, ""
        return rest


# ---------------------------------------------------------------- 客户端


_client = None


def api_key() -> str:
    for name in config.API_KEY_ENVS:
        value = os.getenv(name)
        if value:
            return value.strip()
    return ""


def is_configured() -> bool:
    return bool(api_key())


def get_client():
    global _client
    if _client is None:
        key = api_key()
        if not key:
            raise MissingKeyError(
                "未配置 API Key，请设置环境变量 OPENAI_API_KEY 或 MINIMAX_API_KEY"
            )
        from openai import OpenAI

        _client = OpenAI(
            api_key=key,
            base_url=config.BASE_URL,
            timeout=config.REQUEST_TIMEOUT,
            max_retries=0,  # 重试逻辑自己控制
        )
    return _client


def reset_client() -> None:
    """改配置后强制重建客户端（测试与热更新用）。"""
    global _client
    _client = None


def resolve_max_tokens(max_tokens: Optional[int], headroom: Optional[int] = None) -> int:
    """给推理模型预留思考额度，并压到模型上限内。"""
    base = int(max_tokens or 2000)
    extra = config.REASONING_HEADROOM if headroom is None else headroom
    return min(base + extra, config.MAX_OUTPUT_TOKENS)


def _retryable(exc: Exception) -> bool:
    text = str(exc).lower()
    for hint in ("timeout", "timed out", "connection", "429", "500", "502", "503", "504", "overload"):
        if hint in text:
            return True
    return False


# ---------------------------------------------------------------- 调用


def chat(
    messages: List[Dict[str, str]],
    max_tokens: int = 2000,
    temperature: Optional[float] = None,
    headroom: Optional[int] = None,
    retries: Optional[int] = None,
) -> str:
    """同步对话，返回已剥离思考过程的正文。"""
    client = get_client()
    attempts = (config.MAX_RETRIES if retries is None else retries) + 1
    limit = resolve_max_tokens(max_tokens, headroom)
    last: Optional[Exception] = None

    for i in range(attempts):
        try:
            resp = client.chat.completions.create(
                model=config.MODEL,
                messages=messages,
                temperature=config.TEMPERATURE if temperature is None else temperature,
                max_tokens=limit,
            )
            choice = resp.choices[0]
            content = choice.message.content or ""
            text = strip_think(content)
            if text:
                return text
            # 正文为空（思考吃满额度）→ 翻倍重试一次
            reason = (choice.finish_reason or "").lower()
            log.warning("空正文 finish=%s，尝试加大额度重试", reason)
            limit = min(limit + 4000, config.MAX_OUTPUT_TOKENS)
            last = LLMError(f"模型返回空正文（finish_reason={reason}）")
        except Exception as exc:  # noqa: BLE001
            last = exc
            if i == attempts - 1 or not _retryable(exc):
                break
            log.warning("LLM 调用失败，第 %d 次重试：%s", i + 1, exc)
            time.sleep(1.5 * (i + 1))

    raise LLMError(f"LLM 调用失败：{last}") from last


def chat_stream(
    messages: List[Dict[str, str]],
    max_tokens: int = 2000,
    temperature: Optional[float] = None,
    headroom: Optional[int] = None,
) -> Iterator[str]:
    """流式对话，逐段产出已过滤的正文。

    单个分块失败不重试（已吐出的内容无法回滚），直接抛出由调用方处理。
    """
    client = get_client()
    limit = resolve_max_tokens(max_tokens, headroom)
    stream = client.chat.completions.create(
        model=config.MODEL,
        messages=messages,
        temperature=config.TEMPERATURE if temperature is None else temperature,
        max_tokens=limit,
        stream=True,
    )

    filt = ThinkFilter()
    for event in stream:
        if not getattr(event, "choices", None):
            continue
        delta = event.choices[0].delta
        # 部分服务把思考过程放在独立字段，直接跳过
        if getattr(delta, "reasoning_content", None):
            continue
        piece = getattr(delta, "content", None) or ""
        if not piece:
            continue
        visible = filt.feed(piece)
        if visible:
            yield visible

    tail = filt.flush()
    if tail:
        yield tail


# ---------------------------------------------------------------- JSON


def extract_json(text: str) -> Dict[str, Any]:
    """从模型输出里抠出 JSON 对象。

    依次尝试：直接解析 → 去掉 ``` 围栏 → 截取首尾大括号 → 修复尾逗号。
    """
    raw = strip_think(text or "").strip()
    candidates: List[str] = []

    if raw:
        candidates.append(raw)
    unfenced = _FENCE.sub("", raw).strip()
    if unfenced and unfenced != raw:
        candidates.append(unfenced)

    for candidate in list(candidates):
        start, end = candidate.find("{"), candidate.rfind("}")
        if start >= 0 and end > start:
            candidates.append(candidate[start : end + 1])

    for candidate in candidates:
        for attempt in (candidate, re.sub(r",\s*([}\]])", r"\1", candidate)):
            try:
                data = json.loads(attempt)
                if isinstance(data, dict):
                    return data
            except json.JSONDecodeError:
                continue

    raise ValueError(f"无法解析 JSON，模型原始输出前 200 字：{raw[:200]}")


def chat_json(
    messages: List[Dict[str, str]],
    max_tokens: int = 2000,
    temperature: Optional[float] = None,
    headroom: Optional[int] = None,
) -> Dict[str, Any]:
    """要求模型输出 JSON，解析失败时追加纠正指令重试一次。"""
    text = chat(messages, max_tokens=max_tokens, temperature=temperature, headroom=headroom)
    try:
        return extract_json(text)
    except ValueError:
        log.warning("JSON 解析失败，追加纠正指令重试")
        repair = messages + [
            {"role": "assistant", "content": text[:1500]},
            {
                "role": "user",
                "content": "你刚才的输出不是合法 JSON。请只输出一个 JSON 对象，不要任何解释、不要 markdown 代码块。",
            },
        ]
        text2 = chat(repair, max_tokens=max_tokens, temperature=0.2, headroom=headroom)
        return extract_json(text2)


def usage_snapshot() -> Dict[str, Any]:
    """供 /health 展示的当前模型信息（不发起请求）。"""
    return {
        "model": config.MODEL,
        "base_url": config.BASE_URL,
        "configured": is_configured(),
        "max_output_tokens": config.MAX_OUTPUT_TOKENS,
        "reasoning_headroom": config.REASONING_HEADROOM,
    }
