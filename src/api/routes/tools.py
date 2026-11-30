"""工具类接口：拆书、分析、TXT 导入、导出、润色、对话，以及旧版兼容接口。"""

from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from src.api.schemas import (
    AnalyzeRequest,
    DecomposeRequest,
    DialogueRequest,
    ImportTxtRequest,
    LegacyChapterRequest,
    LegacyStoryRequest,
    PolishRequest,
)
from src.core import export as exporter
from src.core import deslop, genres, guard, pipeline
from src.crawler import importer, ranking
from src.database import repo
from src.generator.novel import GENRE_GENES, NovelGenerator

router = APIRouter(prefix="/api", tags=["tools"])


# ---------------------------------------------------------------- 榜单选题


@router.post("/ranking/parse")
def parse_ranking(payload: dict):
    """解析粘贴的榜单文本，返回条目、题材分布与高频词（不做任何站点抓取）。"""
    text = str(payload.get("text") or "")
    items = ranking.parse_ranking_text(text)
    return {
        "count": len(items),
        "items": items,
        "genres": ranking.genre_distribution(items),
        "keywords": ranking.hot_keywords(items),
    }


@router.post("/ranking/snapshots")
def create_ranking_snapshot(payload: dict):
    """解析并入库一份榜单快照。可以传 text，也可以直接传已解析好的 items。"""
    items = payload.get("items")
    if not isinstance(items, list) or not items:
        items = ranking.parse_ranking_text(str(payload.get("text") or ""))
    if not items:
        raise HTTPException(status_code=400, detail="没有解析出榜单条目")
    snap = repo.save_ranking_snapshot(
        str(payload.get("source") or "手动"),
        items,
        str(payload.get("note") or ""),
    )
    return {"snapshot": snap}


@router.get("/ranking/snapshots")
def list_ranking_snapshots(limit: int = 30):
    items = repo.list_ranking_snapshots(limit=limit)
    return {"count": len(items), "items": items}


@router.get("/ranking/snapshots/{snapshot_id}")
def get_ranking_snapshot(snapshot_id: int):
    snap = repo.get_ranking_snapshot(snapshot_id)
    if not snap:
        raise HTTPException(status_code=404, detail=f"快照 {snapshot_id} 不存在")
    return snap


@router.delete("/ranking/snapshots/{snapshot_id}")
def delete_ranking_snapshot(snapshot_id: int):
    if not repo.delete_ranking_snapshot(snapshot_id):
        raise HTTPException(status_code=404, detail=f"快照 {snapshot_id} 不存在")
    return {"deleted": snapshot_id}


@router.get("/ranking/diff")
def ranking_diff(from_id: int, to_id: int):
    """对比两份快照：新上榜 / 掉榜 / 名次升降。"""
    try:
        return repo.ranking_diff(from_id, to_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ---------------------------------------------------------------- 烂尾续写


@router.post("/continue/analyze")
def continue_analyze(payload: dict):
    """读一本没写完的书，返回续写报告（不建项目）。"""
    text = str(payload.get("text") or "")
    if len(text.strip()) < 1000:
        raise HTTPException(status_code=400, detail="原文太短，至少 1000 字")
    report = pipeline.analyze_unfinished(
        text,
        title=str(payload.get("title") or ""),
        genre=str(payload.get("genre") or ""),
        source_note=str(payload.get("source_note") or ""),
    )
    return {"report": report}


@router.post("/continue/import")
def continue_import(payload: dict):
    """把原作导入成项目，可选同时规划后续细纲。"""
    text = str(payload.get("text") or "")
    report = payload.get("report")
    if not isinstance(report, dict) or not report.get("summary"):
        raise HTTPException(status_code=400, detail="缺少 report（先调 /api/continue/analyze）")
    res = pipeline.import_unfinished(
        text,
        report,
        title=str(payload.get("title") or ""),
        genre=str(payload.get("genre") or ""),
        length=str(payload.get("length") or "长篇"),
        words_per_chapter=int(payload.get("words_per_chapter") or 2500),
        extra_chapters=int(payload.get("extra_chapters") or 0),
    )
    plan = None
    extra_chapters = int(payload.get("extra_chapters") or 0)
    if extra_chapters > 0:
        plan = pipeline.plan_continuation(
            res["novel"]["id"],
            res["next_num"],
            extra_chapters,
            str(payload.get("extra") or ""),
        )
    return {**res, "plan": plan}


@router.get("/novels/{novel_id}/continuation")
def get_continuation(novel_id: int):
    if not repo.get_novel(novel_id):
        raise HTTPException(status_code=404, detail="小说不存在")
    report = repo.get_continuation_report(novel_id)
    if not report:
        raise HTTPException(status_code=404, detail="还没有续写报告")
    return report


@router.post("/novels/{novel_id}/continuation/plan")
def continuation_plan(novel_id: int, start: int, count: int = 5, extra: str = ""):
    if not repo.get_novel(novel_id):
        raise HTTPException(status_code=404, detail="小说不存在")
    return pipeline.plan_continuation(novel_id, start, count, extra)


# ---------------------------------------------------------------- 素材推荐


@router.post("/novels/{novel_id}/materials/recommend")
def recommend_materials(novel_id: int, num: int, count: int = 12):
    """按章节细纲 + 基因库推荐素材，落库后返回。"""
    if not repo.get_novel(novel_id):
        raise HTTPException(status_code=404, detail=f"小说 {novel_id} 不存在")
    return pipeline.recommend_materials(novel_id, num, count=count)


@router.get("/novels/{novel_id}/materials")
def list_materials(novel_id: int, num: int | None = None, kind: str = "", adopted: bool = False):
    if not repo.get_novel(novel_id):
        raise HTTPException(status_code=404, detail=f"小说 {novel_id} 不存在")
    items = repo.list_materials(
        novel_id, num=num or None, kind=kind or None, only_adopted=adopted
    )
    return {"count": len(items), "kinds": repo.MATERIAL_KINDS, "items": items}


@router.post("/materials/{material_id}/adopt")
def adopt_material(material_id: int):
    row = repo.adopt_material(material_id)
    if not row:
        raise HTTPException(status_code=404, detail="素材不存在")
    return {"material": row}


@router.delete("/materials/{material_id}")
def delete_material(material_id: int):
    if not repo.delete_material(material_id):
        raise HTTPException(status_code=404, detail="素材不存在")
    return {"deleted": material_id}


# ---------------------------------------------------------------- 拆书


@router.post("/analyze")
def analyze(req: AnalyzeRequest, save: bool = False, novel_id: int | None = None):
    """拆解一段文本的成功要素。save=true 时顺带把结果写进基因库与金句库。"""
    report = pipeline.analyze(req.content, req.genre)
    # 兼容旧版返回：把结构化结果渲染成一段可读文本
    lines = [
        f"题材：{report.get('genre', '')}（{report.get('genre_reason', '')}）",
        "",
        f"人设：{(report.get('personality') or {}).get('traits', '')}",
        f"成长线：{(report.get('personality') or {}).get('growth', '')}",
        f"金手指：{(report.get('personality') or {}).get('cheat', '')}",
        "",
        "核心爽点：",
    ]
    for item in report.get("excitement") or []:
        if isinstance(item, dict):
            lines.append(f"- {item.get('type', '')}：{item.get('where', '')}｜{item.get('why', '')}")
    lines.append("")
    lines.append("金句：")
    for sentence in report.get("golden_sentences") or []:
        lines.append(f"- {sentence}")
    saved = None
    if save:
        saved = repo.save_analysis_genes(report, novel_id=novel_id, source="api")
    return {
        "analysis": "\n".join(lines),
        "report": report,
        "genre": req.genre or report.get("genre"),
        "saved": saved,
    }


@router.post("/decompose")
def decompose(req: DecomposeRequest):
    """拆书：从正文反推设定，可直接落成一个新项目。"""
    data = pipeline.decompose(req.text)
    novel = None
    if req.create_novel:
        created = repo.create_novel(
            title=req.title.strip() or f"拆书·{data.get('genre') or '未命名'}",
            genre=req.genre or data.get("genre") or genres.DEFAULT_GENRE,
            synopsis=data.get("synopsis") or "",
            worldview=data.get("worldview") or "",
            style=data.get("style") or "",
        )
        novel = pipeline.import_decomposed(created["id"], data)
    return {"data": data, "novel": novel}


# ---------------------------------------------------------------- 语料导入


@router.post("/novels/{novel_id}/import/preview")
def import_preview(novel_id: int, req: ImportTxtRequest):
    """只预览切章结果，不写库。"""
    if not repo.get_novel(novel_id):
        raise HTTPException(status_code=404, detail="小说不存在")
    return importer.preview(req.text)


@router.post("/novels/{novel_id}/import")
def import_txt(novel_id: int, req: ImportTxtRequest):
    """把 TXT 切章后导入项目。"""
    if not repo.get_novel(novel_id):
        raise HTTPException(status_code=404, detail="小说不存在")
    return importer.import_txt(novel_id, req.text, overwrite=req.overwrite)


# ---------------------------------------------------------------- 导出


def _filename(novel: dict, suffix: str) -> str:
    raw = f"{novel.get('title') or '未命名'}.{suffix}"
    return quote(raw)


@router.get("/novels/{novel_id}/export")
def export_novel(novel_id: int, fmt: str = "txt"):
    novel = repo.get_novel(novel_id)
    if not novel:
        raise HTTPException(status_code=404, detail="小说不存在")
    try:
        data = exporter.export_novel(novel_id, fmt)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    fmt = fmt.lower()
    if fmt == "epub":
        media, raw = "application/epub+zip", data
        suffix = "epub"
    elif fmt in ("md", "markdown"):
        media, raw = "text/markdown; charset=utf-8", data
        suffix = "md"
    else:
        media, raw = "text/plain; charset=utf-8", data
        suffix = "txt"

    return Response(
        content=raw,
        media_type=media,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{_filename(novel, suffix)}"},
    )


# ---------------------------------------------------------------- 辅助创作


@router.post("/polish")
def polish(req: PolishRequest):
    text = pipeline.polish(req.content, req.level)
    return {"polished": text, "level": req.level, "before": len(req.content), "after": len(text)}


@router.post("/generate/dialogue")
def dialogue(req: DialogueRequest):
    text = pipeline.dialogue(req.character1, req.character2, req.context, req.emotion)
    return {"dialogue": text, "character1": req.character1, "character2": req.character2, "emotion": req.emotion}


# ---------------------------------------------------------------- 旧版兼容


@router.post("/generate/story")
def generate_story(req: LegacyStoryRequest):
    """[兼容] 无项目状态下生成大纲。建议改用 /api/novels + /bootstrap。"""
    result = NovelGenerator().generate_outline(req.genre, req.theme, req.main_char, req.length)
    return {
        "outline": result["outline"],
        "genre": req.genre,
        "theme": req.theme,
        "length": req.length,
        "model": None,
        "structured": {k: result[k] for k in ("synopsis", "worldview", "style", "characters", "foreshadows")},
    }


@router.post("/generate/chapter")
def generate_chapter(req: LegacyChapterRequest):
    """[兼容] 无项目状态下续写。建议改用 /api/novels/{id}/chapters/{n}/write。"""
    text = NovelGenerator().generate_chapter(
        outline=req.outline,
        previous_content=req.previous_content,
        chapter_num=req.chapter_num,
        genre=req.genre,
        style_genes=req.style_genes,
        word_count=req.word_count,
    )
    return {"chapter": text, "genre": req.genre, "word_count": req.word_count}


@router.get("/genes")
def get_genes(genre: str = ""):
    """[兼容] 内置题材基因常量。新代码请用 /api/genes/library。"""
    if genre and genre in GENRE_GENES:
        return {genre: GENRE_GENES[genre]}
    return GENRE_GENES


# ---------------------------------------------------------------- 基因库 / 金句库


@router.get("/genes/library")
def gene_library(kind: str = "", genre: str = "", q: str = "", limit: int = 200):
    """基因库列表。kind 取 genre/hook/persona/style，留空为全部。"""
    items = repo.list_genes(kind=kind or None, genre=genre or None, q=q or None, limit=limit)
    return {"count": len(items), "kinds": repo.GENE_KINDS, "items": items}


@router.post("/genes")
def create_gene(payload: dict):
    if not (payload.get("name") or "").strip():
        raise HTTPException(status_code=400, detail="name 不能为空")
    gid = repo.upsert_gene(payload)
    return {"id": gid, "gene": repo.get_gene(gid)}


@router.patch("/genes/{gene_id}")
def patch_gene(gene_id: int, payload: dict):
    if not repo.get_gene(gene_id):
        raise HTTPException(status_code=404, detail="基因不存在")
    payload = {**payload, "id": gene_id}
    repo.upsert_gene(payload)
    return {"gene": repo.get_gene(gene_id)}


@router.delete("/genes/{gene_id}")
def delete_gene(gene_id: int):
    if not repo.get_gene(gene_id):
        raise HTTPException(status_code=404, detail="基因不存在")
    repo.delete_gene(gene_id)
    return {"deleted": gene_id}


@router.post("/genes/{gene_id}/apply")
def apply_gene(gene_id: int, novel_id: int):
    """把基因套用到某本书的设定里，返回写入的内容。"""
    if not repo.get_novel(novel_id):
        raise HTTPException(status_code=404, detail="小说不存在")
    try:
        block = repo.apply_gene_to_novel(novel_id, gene_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"applied": block, "gene": repo.get_gene(gene_id)}


@router.get("/sentences")
def list_sentences(genre: str = "", q: str = "", unused: bool = False, limit: int = 200):
    items = repo.list_sentences(genre=genre or None, q=q or None, only_unused=unused, limit=limit)
    return {"count": len(items), "stats": repo.sentence_stats(), "items": items}


@router.post("/sentences")
def add_sentences(payload: dict):
    sentence = str(payload.get("sentence") or "").strip()
    if len(sentence) < 6:
        raise HTTPException(status_code=400, detail="句子太短")
    count = repo.add_golden_sentences(
        payload.get("novel_id"),
        str(payload.get("genre") or "未分类"),
        [sentence],
        source=str(payload.get("source") or "api"),
    )
    return {"added": count}


@router.post("/sentences/{sentence_id}/use")
def use_sentence(sentence_id: int, chapter: int | None = None):
    repo.mark_sentence_used(sentence_id, chapter)
    rows = [s for s in repo.list_sentences(limit=500) if s["id"] == sentence_id]
    if not rows:
        raise HTTPException(status_code=404, detail="金句不存在")
    return {"sentence": rows[0]}


@router.delete("/sentences/{sentence_id}")
def delete_sentence(sentence_id: int):
    repo.delete_sentence(sentence_id)
    return {"deleted": sentence_id}


# ---------------------------------------------------------------- AI 味体检（不花 token）


@router.post("/deslop/scan")
def deslop_scan(payload: dict):
    """扫描一段正文的 AI 腔，返回逐处命中与干净度评分。"""
    text = str(payload.get("text") or "")
    if not text.strip():
        raise HTTPException(status_code=400, detail="text 不能为空")
    return deslop.scan(text)


@router.get("/deslop/book/{novel_id}")
def deslop_book(novel_id: int):
    """整本书扫一遍，按章给出评分（最脏的排前面）。"""
    if not repo.get_novel(novel_id):
        raise HTTPException(status_code=404, detail=f"小说 {novel_id} 不存在")
    chapters = [c for c in repo.list_chapters(novel_id, with_content=True) if (c.get("content") or "").strip()]
    return deslop.scan_chapters(chapters)


# ---------------------------------------------------------------- 写前守卫 / 写后体检


@router.get("/guard/{novel_id}/{num}")
def guard_check(novel_id: int, num: int):
    """动笔前的检查清单。"""
    if not repo.get_novel(novel_id):
        raise HTTPException(status_code=404, detail=f"小说 {novel_id} 不存在")
    return guard.preflight(novel_id, num)


@router.get("/guard/{novel_id}/{num}/post")
def guard_post(novel_id: int, num: int):
    """写完之后的自动体检（读库里现有正文）。"""
    if not repo.get_novel(novel_id):
        raise HTTPException(status_code=404, detail=f"小说 {novel_id} 不存在")
    return guard.postcheck(novel_id, num)


# ---------------------------------------------------------------- 灵感


@router.post("/ideas")
def idea_list(payload: dict):
    """一句话卖点 → 若干可落地的开篇切入点。"""
    seed = str(payload.get("seed") or "").strip()
    if not seed:
        raise HTTPException(status_code=400, detail="seed 不能为空")
    genre = str(payload.get("genre") or genres.DEFAULT_GENRE)
    try:
        count = int(payload.get("count") or 5)
    except (TypeError, ValueError):
        count = 5
    return {"ideas": pipeline.ideas(seed, genre, count, str(payload.get("platform") or ""))}


# ---------------------------------------------------------------- 风格指纹 / 文言


@router.post("/style/extract")
def style_extract(payload: dict):
    """投喂作家原文 → 风格指纹（不写正文）。"""
    samples = str(payload.get("samples") or payload.get("text") or "")
    try:
        return pipeline.extract_style(
            samples, str(payload.get("author") or ""), str(payload.get("era") or "")
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/classical")
def classical(payload: dict):
    """文言对译 / 白话改文言 / 赏析。mode: to_modern | to_classical | appreciate"""
    text = str(payload.get("text") or "")
    mode = str(payload.get("mode") or "to_modern")
    era = str(payload.get("era") or "明清")
    try:
        return pipeline.classical(text, mode, era)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
