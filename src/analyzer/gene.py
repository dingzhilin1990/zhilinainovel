"""小说基因分析器。

旧版这里每个方法都是 `return {"genre": "待分析"}` 的占位实现，现在改为真实 LLM 拆解。
一次调用拿全量结构，各字段方法只是从结果里取切片，避免重复烧 token。
"""

from typing import Dict, List, Optional

from src.core import pipeline
from src.database import repo

# 题材基因模板（供 UI 展示与 prompt 参考）
GENE_TEMPLATES = {
    "玄幻": {
        "name": "玄幻",
        "elements": ["修炼体系", "功法", "灵宠", "异火", "阵法"],
        "excitement": ["越级挑战", "宝物现世", "势力崛起", "境界突破"],
        "structure": "升级流",
    },
    "都市": {
        "name": "都市",
        "elements": ["职场", "豪门", "医术", "商战", "人情"],
        "excitement": ["打脸", "甜宠", "逆袭", "马甲"],
        "structure": "生活流",
    },
    "悬疑": {
        "name": "悬疑",
        "elements": ["推理", "线索", "密室", "不在场证明", "反转"],
        "excitement": ["解密", "紧张", "推理", "真相大白"],
        "structure": "悬念流",
    },
    "科幻": {
        "name": "科幻",
        "elements": ["星际", "机甲", "基因", "AI", "末世"],
        "excitement": ["科技突破", "文明战争", "人类进化"],
        "structure": "设定流",
    },
}


class GeneAnalyzer:
    """小说基因分析引擎。"""

    def __init__(self, client=None):
        # client 参数保留是为了兼容旧调用，实际调用统一走 core.llm
        self._client = client
        self._cache: Dict[str, Dict] = {}

    # ---- 内部 ----

    def _analyze(self, content: str, genre: Optional[str] = None) -> Dict:
        key = f"{genre or ''}:{hash(content[:500])}"
        if key not in self._cache:
            self._cache[key] = pipeline.analyze(content, genre)
        return self._cache[key]

    # ---- 单项接口 ----

    def analyze_genre(self, content: str) -> Dict:
        data = self._analyze(content)
        return {"genre": data.get("genre") or "未知", "reason": data.get("genre_reason") or ""}

    def extract_personality(self, content: str) -> Dict:
        return self._analyze(content).get("personality") or {}

    def extract_excitement_points(self, content: str) -> List[Dict]:
        return self._analyze(content).get("excitement") or []

    def extract_golden_sentences(self, content: str) -> List[str]:
        return self._analyze(content).get("golden_sentences") or []

    def analyze_emotion_curve(self, content: str) -> Dict:
        return self._analyze(content).get("emotion_curve") or {}

    # ---- 汇总 ----

    def generate_gene_report(self, content: str, genre: Optional[str] = None) -> Dict:
        """完整基因报告。"""
        return self._analyze(content, genre)

    def save_report(self, report: Dict, novel_id: Optional[int] = None, genre: Optional[str] = None) -> Dict:
        """把金句沉淀进库，方便后续写作时引用。"""
        sentences = report.get("golden_sentences") or []
        saved = repo.add_golden_sentences(novel_id, genre or report.get("genre") or "", sentences, source="analyze")
        return {"golden_sentences_saved": saved}


def get_gene_templates() -> Dict:
    return GENE_TEMPLATES


if __name__ == "__main__":  # pragma: no cover
    print("基因分析器：", "、".join(GENE_TEMPLATES))
