"""离线自检脚本 —— 不需要 API Key，不需要联网。

用假的 LLM 实现跑通：建项目 → 生成设定 → 写正文（流式）→ 定稿归档 → 装配上下文 → 导出，
再顺带验证 TXT 切章、think 过滤和 HTTP 接口。

用法（在容器内或本地）：
    python tests/selftest.py
"""

import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

# 必须在 import src.* 之前设置，config 在导入时读取环境变量
_TMP = tempfile.mkdtemp(prefix="zin_selftest_")
os.environ["DATABASE_URL"] = f"sqlite:///{os.path.join(_TMP, 'selftest.db')}"
os.environ.setdefault("OPENAI_API_KEY", "sk-selftest-not-used")

PASS, FAIL = [], []


def check(name, cond, detail=""):
    if cond:
        PASS.append(name)
        print(f"  [OK]   {name}")
    else:
        FAIL.append(f"{name} {detail}")
        print(f"  [FAIL] {name} {detail}")


def section(title):
    print(f"\n=== {title} ===")


# ---------------------------------------------------------------- 1. 流式过滤

section("1. think 流式过滤")
from src.core.llm import ThinkFilter, extract_json, strip_think  # noqa: E402


def run_filter(chunks):
    f = ThinkFilter()
    data = [f.feed(c) for c in chunks]
    data.append(f.flush())
    return "".join(data)


check("闭合标签", run_filter(["<think>想</think>正文"]) == "正文")
check("标签跨块切分", run_filter(["<thi", "nk>想</thi", "nk>正文"]) == "正文")
check("未闭合只丢弃思考", run_filter(["前文<think>思考没完"]) == "前文")
check("strip_think", strip_think("<think>a</think> 正文 ") == "正文")
check("JSON 带围栏可解析", extract_json('```json\n{"a": 1}\n```') == {"a": 1})
check("JSON 带尾逗号可解析", extract_json('{"a": 1,}') == {"a": 1})


# ---------------------------------------------------------------- 2. TXT 切章

section("2. TXT 切章")
from src.crawler import importer  # noqa: E402

SAMPLE = """《测试书》

第一章 开端

这是第一章的正文内容，写得足够长以便通过最小长度检查。主角登场了，天在下雨，他站在门口。

第二章 冲突

第二章正文。冲突爆发，两人吵了起来，气氛紧张到极点，读者应该会想看下一章。
"""

parts = importer.split_chapters(SAMPLE)
check("识别章数", len(parts) == 2, f"实际 {len(parts)}")
check("标题去除章节号", parts[0]["title"] == "开端", parts[0]["title"])
check("内容包含正文", "主角登场" in parts[0]["content"])

fallback = importer.split_chapters("没有任何章节标题的一大段文字。" * 40)
check("无标题时退化为分块", len(fallback) >= 1)

from src.crawler import ranking  # noqa: E402

RANK = """1. 我在县城当AI总监 张三 都市 连载 120万字
2. 深海回声 李四 悬疑 连载 89万字
3. 剑起苍澜 王五 仙侠 完结 300万字"""
rank_items = ranking.parse_ranking_text(RANK)
check("榜单解析条数", len(rank_items) == 3, str(len(rank_items)))
check("榜单题材归一", rank_items[2]["genre"] == "玄幻", rank_items[2]["genre"])
check("榜单题材分布", ranking.genre_distribution(rank_items).get("都市") == 1)


# ---------------------------------------------------------------- 3. 数据库与流水线

section("3. 数据层与创作流水线")
from src.core import context as ctx_mod  # noqa: E402
from src.core import llm, pipeline, prompts  # noqa: E402
from src.database import repo  # noqa: E402

BIBLE = {
    "synopsis": "被裁员的张明靠一套旧代码翻身。",
    "worldview": "现代都市，滨江市，互联网行业寒冬。",
    "style": "第三人称，短句，节奏快，对话多。",
    "characters": [
        {"name": "张明", "role": "主角", "gender": "男", "age": "32", "personality": "倔", "motivation": "证明自己", "ability": "技术", "speech_style": "话少", "arc": "从自卑到自信"},
        {"name": "李静", "role": "女主", "gender": "女", "age": "29", "personality": "冷静", "motivation": "守住团队", "ability": "管理", "speech_style": "直接", "arc": "学会信任"},
    ],
    "foreshadows": [{"title": "旧硬盘", "detail": "张明抽屉里一块旧硬盘", "plant_chapter": 1, "payoff_chapter": 8}],
    "chapters": [
        {"num": 1, "title": "裁员通知", "beat": "张明被叫进会议室，收到裁员通知。", "hook": "他笑了。"},
        {"num": 2, "title": "旧硬盘", "beat": "张明回家翻出旧硬盘，里面是当年的代码。", "hook": "硬盘亮了。"},
    ],
}

FINAL = {
    "summary": "张明被裁员，回家翻出旧硬盘。",
    "events": ["被裁员", "找到旧硬盘"],
    "character_updates": [{"name": "张明", "status_note": "失业，攥着旧硬盘"}],
    "new_foreshadows": [{"title": "神秘短信", "detail": "深夜收到陌生短信", "payoff_chapter": 5}],
    "paid_foreshadows": [],
}

_calls = {"chat": 0, "json": 0, "stream": 0}


def fake_chat_json(messages, max_tokens=2000, **kwargs):
    _calls["json"] += 1
    text = str(messages[-1].get("content", ""))
    if "定稿归档" in text:
        return FINAL
    if "走向推演" in text:
        return {
            "branches": [
                {
                    "title": "硬闯",
                    "summary": "张明直接杀回公司对质。",
                    "beats": ["他坐电梯上楼", "前台拦人", "他把硬盘拍在桌上"],
                    "choice": "当面对质",
                    "change": "旧同事知道他有底牌",
                    "risk": "冲突来得太早",
                    "fit": 88,
                    "hook": "硬盘里的文件是空的。",
                },
                {
                    "title": "示弱",
                    "summary": "他先低头，回头再找证据。",
                    "beats": ["他签字走人", "在楼下遇到李静"],
                    "choice": "暂时签字",
                    "change": "保住了体面但丢了先机",
                    "risk": "读者会觉得憋屈",
                    "fit": 150,
                },
                {"title": "", "summary": "脏数据，应被丢弃", "fit": 10},
            ]
        }
    if "开篇切入点" in text:
        return {
            "ideas": [
                {
                    "title": "签字那一刻",
                    "opening": "笔尖停在纸上，他看见自己名字被印在裁员名单第一行。",
                    "twist": "名单是他自己昨晚改的。",
                    "why": "读者立刻想知道他为什么改。",
                    "cost": "低",
                },
                {"title": "", "opening": "空标题应被丢弃"},
            ]
        }
    if "风格指纹" in text:
        return {
            "author": "鲁迅",
            "era": "民国白话",
            "signature": ["冷眼白描", "反讽", "名词句收束", ""],
            "syntax": {"sentence": "短句为主，三五字一顿", "punctuation": "少破折号，句号密", "paragraph": "常单句成段"},
            "diction": {"register": "文白夹杂", "favored": ["大抵", "的确", "然而", {"name": "罢了"}, 5], "banned": ["十分", "超级"]},
            "imagery": [],
            "narration": {"person": "第一人称", "distance": "冷眼旁观", "interior": ""},
            "rhythm": "先给结论，再补细节",
            "opening": "以一句判断句切入",
            "closing": "戛然而止，留一句反问",
            "devices": ["反讽", "白描", "重复递进"],
            "avoid": ["直接抒情", "形容词堆叠"],
            "evidence": [{"point": "短句", "quote": "我大抵是病了"}, {"point": "", "quote": "无结论应被丢弃"}],
            "brief": "句子要短，三到八字一顿；不写形容词，只写动作与物件；情绪压住，不许喊。",
        }
    if "文言" in text:
        return {
            "style_note": "明清散文：简峭，虚词少",
            "lines": [
                {"src": "庆历四年春", "dst": "庆历四年的春天", "note": "庆历，宋仁宗年号"},
                {"src": "", "dst": "", "note": "空行应被丢弃"},
            ],
            "glossary": [{"word": "谪", "mean": "贬官外放"}],
            "allusions": [{"name": "岳阳楼", "from": "岳阳楼记", "use": "起兴引出下文"}],
            "summary": "滕子京被贬到巴陵郡。",
            "reusable": ["越明年，政通人和"],
            "polished": "庆历四年的春天，滕子京被贬为巴陵郡太守。",
        }
    if "找素材" in text:
        return {
            "materials": [
                {"kind": "bridge", "text": "张明把裁员通知折成纸飞机，从十八楼窗口扔了出去。", "where": "章首", "why": "立人物"},
                {"kind": "twist", "text": "通知上的日期是三年前——他早就被裁过一次。", "where": "中段", "why": "信息差"},
                {"kind": "dialogue", "text": "李静：你笑什么？张明：我在数他们能撑几个月。", "where": "章末", "why": "留悬念"},
                {"kind": "detail", "text": "工位抽屉里那盒没拆封的降压药，过期了两年。", "where": "前段", "why": "具体可感"},
                {"kind": "bridge", "text": "张明把裁员通知折成纸飞机，从十八楼窗口扔了出去。", "where": "章首", "why": "重复项"},
                {"kind": "nonsense", "text": "类别写错的素材应该归到桥段里去。", "where": "中段", "why": "兜底"},
                {"kind": "detail", "text": "短", "where": "", "why": ""},
            ]
        }
    if "未完结" in text:
        return {
            "genre": "都市",
            "summary": "张明被裁员后靠旧硬盘里的代码创业，三年做到行业头部，现在卡在资本围剿这一步。",
            "breakpoint_note": "最后一章停在他推开会议室的门，里面坐着他以为早已出国的合伙人。",
            "style": "第三人称，短句为主，对话密集，每章约两千字。",
            "characters": [
                {"name": "张明", "role": "主角", "personality": "倔", "status_note": "公司被围剿，人在总部"},
                {"name": "李静", "role": "女主", "personality": "冷静", "status_note": "被调离核心岗位"},
                {"name": "", "role": "配角", "personality": "空名字应被丢弃"},
            ],
            "threads": [
                {"title": "旧硬盘", "detail": "抽屉里那块硬盘，代码里夹着父亲的名字", "chapter": 1},
                {"title": "", "detail": "空标题应被丢弃"},
            ],
            "directions": [
                {"title": "回头找李静", "desc": "先夺回内部支持，再对外开战", "risk": "节奏会慢一拍"},
                {"title": "", "desc": "空标题应被丢弃"},
            ],
        }
    if "接手续写" in text:
        return {
            "chapters": [
                {"num": 4, "title": "门里门外", "beat": "张明推开会议室的门，看见三年前消失的合伙人。", "hook": "合伙人的桌上摆着他的旧硬盘。"},
                {"num": 5, "title": "旧账", "beat": "两人对质，翻出父亲当年的合同。", "hook": "合同上的签名是张明自己的字。"},
            ]
        }
    if "一致性审校" in text:
        return {"score": 88, "issues": [{"chapter": 1, "type": "节奏问题", "detail": "开篇略慢", "suggestion": "删掉一段回忆"}], "summary": "整体稳"}
    if "拆解" in text or "创作设定" in text:
        return {"genre": "都市", "synopsis": "拆出来的简介", "worldview": "拆出来的世界观", "style": "短句", "characters": [], "foreshadows": [], "chapters": []}
    return BIBLE


def fake_chat(messages, max_tokens=2000, **kwargs):
    _calls["chat"] += 1
    return "压缩后的前情摘要。"


def fake_chat_stream(messages, max_tokens=2000, **kwargs):
    _calls["stream"] += 1
    for piece in ["<think>先想", "一下</think>", "雨下得很大，", "张明站在楼下。"]:
        yield piece


llm.chat = fake_chat
llm.chat_json = fake_chat_json
llm.chat_stream = fake_chat_stream

novel = repo.create_novel(title="自检小说", genre="都市", theme="逆袭", length="中篇")
nid = novel["id"]
check("创建项目", novel["id"] > 0 and novel["target_chapters"] > 0, str(novel.get("target_chapters")))

result = pipeline.bootstrap(nid)
check("bootstrap 写入世界观", "滨江" in (result["novel"]["worldview"] or ""))
check("bootstrap 写入角色", len(result["characters"]) == 2, str(len(result["characters"])))
check("bootstrap 写入伏笔", len(result["foreshadows"]) == 1)
check("bootstrap 写入细纲", len(result["chapters"]) == 2, str(len(result["chapters"])))

text = pipeline.write_chapter(nid, 1, stream=True)
joined = "".join(text)
saved = repo.get_chapter(nid, 1)
check("流式结果落库且无 think 残留", "<think>" not in (saved["content"] or "") and "先想" not in (saved["content"] or ""), (saved["content"] or "")[:40])
check("流式已产出片段", len(joined) > 0)
check("流式结果已落库", (saved["content"] or "").strip().endswith("张明站在楼下。"))
check("字数已统计", saved["word_count"] > 5, str(saved["word_count"]))
check("状态为草稿", saved["status"] == "draft")

fin = pipeline.finalize_chapter(nid, 1)
chapter_after = repo.get_chapter(nid, 1)
check("定稿状态", chapter_after["status"] == "final")
check("写入章节摘要", chapter_after["summary"] == FINAL["summary"], chapter_after["summary"])
check("角色状态回写", any("旧硬盘" in (c["status_note"] or "") for c in repo.list_characters(nid)))
check("新伏笔入库", any(f["title"] == "神秘短信" for f in repo.list_foreshadows(nid)))
check("滚动前情已更新", "第1章" in (fin.get("rolling_summary") or ""))

plan = pipeline.plan_chapters(nid, 3, 2)
check("续规划返回章节", len(plan["chapters"]) >= 2)

# 上下文装配
ctx = ctx_mod.build_context(nid, 2)
rendered = ctx.render()
check("上下文含角色卡", "张明" in rendered)
check("上下文含伏笔", "旧硬盘" in rendered)
check("上下文含前情", "前情提要" in rendered)
check("上下文含最近章节", "第1章" in rendered)
stats_ctx = ctx.stats()
check("上下文不超预算", stats_ctx["total"] < 12000, str(stats_ctx))

# 手动编辑保护：已写正文的章节不被细纲覆盖
repo.upsert_chapter(nid, 1, content="手工写的正文", status="draft")
pipeline.plan_chapters(nid, 1, 2)
check("不覆盖已有正文", repo.get_chapter(nid, 1)["content"] == "手工写的正文")

review = pipeline.review(nid, 1, 0, 3)
check("审校返回评分", review["score"] == 88 and len(review["issues"]) == 1)

decomposed = pipeline.decompose("这是一段测试正文。" * 60)
check("拆书返回题材", decomposed["genre"] == "都市")


# ---------------------------------------------------------------- 3.5 版本 / 检索 / 看板

section("3.5 版本快照、全文检索、看板")

list(pipeline.write_chapter(nid, 1, stream=True))
versions = repo.list_versions(nid, 1)
check("覆盖前自动快照", len(versions) >= 1, str(len(versions)))
if versions:
    restored = repo.restore_version(nid, versions[-1]["id"])
    check("回滚到历史版本", restored["content"] == "手工写的正文", (restored["content"] or "")[:20])
check("快照有字数", bool(versions) and versions[0]["word_count"] > 0)

hits = repo.search_chapters(nid, "正文")
check("全文检索命中", len(hits) >= 1, str(len(hits)))
check("检索带片段", bool(hits) and bool(hits[0]["snippet"]), str(hits[:1]))

repo.upsert_foreshadow(
    nid, {"title": "定时炸弹", "detail": "楼道里的包裹", "plant_chapter": 1, "payoff_chapter": 2}
)
ctx_due = ctx_mod.build_context(nid, 2)
check("到期伏笔被识别", any(f["title"] == "定时炸弹" for f in ctx_due.due_foreshadows))
check("到期伏笔注入上下文", "本章应当回收的伏笔" in ctx_due.render())
check("到期伏笔写入提示词", "定时炸弹" in prompts.chapter_write_messages(
    repo.get_novel(nid), {"num": 2, "title": "", "beat": "", "hook": "", "target_words": 2000},
    "上下文", "", ctx_due.due_foreshadows)[1]["content"])

ov = repo.novel_overview(nid)
check("看板返回下一章", ov["next_num"] >= 1, str(ov.get("next_num")))
check("看板含伏笔到期", any(f["title"] == "定时炸弹" for f in ov["due_foreshadows"]))
check("看板近七日有桶", len(ov["daily_words"]) == 7, str(len(ov["daily_words"])))

# 已有正文的章节，重新规划不得覆盖其细纲
before_beat = repo.get_chapter(nid, 1)["beat"]
pipeline.plan_chapters(nid, 1, 2)
check("重规划不动已写章节", repo.get_chapter(nid, 1)["beat"] == before_beat)


# ---------------------------------------------------------------- 4. 导出

section("4. 导出")
from src.core import export as exporter  # noqa: E402

repo.upsert_chapter(nid, 1, content="第一章正文。\n\n第二段。", status="draft")
txt = exporter.to_txt(nid)
md = exporter.to_markdown(nid)
epub = exporter.to_epub(nid)
check("TXT 含书名", "自检小说" in txt)
check("TXT 含章节标题", "第1章" in txt)
check("Markdown 含标题层级", md.startswith("# "))
check("EPUB 是 zip", epub[:2] == b"PK", str(epub[:4]))
check("EPUB 体积合理", len(epub) > 800, str(len(epub)))


# ---------------------------------------------------------------- 5. HTTP 接口

section("5. HTTP 接口")
from fastapi.testclient import TestClient  # noqa: E402

from src.api.main import app  # noqa: E402

with TestClient(app) as client:
    root = client.get("/")
    check("GET /", root.status_code == 200 and "version" in root.json())
    health = client.get("/health")
    check("GET /health", health.status_code == 200 and health.json()["database"] == "ok")
    genres_resp = client.get("/api/genres")
    check("GET /api/genres", genres_resp.status_code == 200 and len(genres_resp.json()["genres"]) >= 6)
    created = client.post("/api/novels", json={"title": "接口测试", "genre": "悬疑", "length": "短篇"})
    check("POST /api/novels", created.status_code == 200, created.text[:100])
    new_id = created.json()["id"]
    listed = client.get("/api/novels")
    check("GET /api/novels", any(n["id"] == new_id for n in listed.json()["items"]))
    detail = client.get(f"/api/novels/{new_id}")
    check("GET /api/novels/{id}", detail.status_code == 200)
    patched = client.patch(f"/api/novels/{new_id}", json={"theme": "雨夜"})
    check("PATCH /api/novels/{id}", patched.json()["theme"] == "雨夜")
    ctx_resp = client.get(f"/api/novels/{new_id}/context/1")
    check("GET context 预览", ctx_resp.status_code == 200 and "text" in ctx_resp.json())
    plan_resp = client.post(f"/api/novels/{new_id}/chapters/plan", json={"start": 1, "count": 2})
    check("POST chapters/plan", plan_resp.status_code == 200, plan_resp.text[:100])
    save_resp = client.put(f"/api/novels/{new_id}/chapters/1", json={"content": "手写正文内容", "title": "起"})
    check("PUT chapter", save_resp.status_code == 200 and save_resp.json()["content"] == "手写正文内容")
    ov_resp = client.get(f"/api/novels/{new_id}/overview")
    check("GET overview", ov_resp.status_code == 200 and "due_foreshadows" in ov_resp.json(), ov_resp.text[:120])
    search_resp = client.get(f"/api/novels/{new_id}/search", params={"q": "手写"})
    check("GET search", search_resp.status_code == 200 and len(search_resp.json()["items"]) >= 1, search_resp.text[:120])
    blank_search = client.get(f"/api/novels/{new_id}/search", params={"q": "  "})
    check("空搜索词 400", blank_search.status_code == 400)
    versions_resp = client.get(f"/api/novels/{new_id}/chapters/1/versions")
    check("GET versions", versions_resp.status_code == 200 and "items" in versions_resp.json())
    export_resp = client.get(f"/api/novels/{new_id}/export?fmt=epub")
    check("GET export epub", export_resp.status_code == 200 and export_resp.content[:2] == b"PK")
    missing = client.get("/api/novels/99999")
    check("404 处理", missing.status_code == 404)
    bad_export = client.get(f"/api/novels/{new_id}/export?fmt=docx")
    check("非法格式 400", bad_export.status_code == 400)
    deleted = client.delete(f"/api/novels/{new_id}")
    check("DELETE novel", deleted.status_code == 200)


# ---------------------------------------------------------------- 5.5 基因库与金句

section("5.5 基因库、金句库、情绪曲线")
from sqlalchemy import text as _sql_text  # noqa: E402

from src.database.session import engine as _db_engine  # noqa: E402

repo.init_db()
with _db_engine.begin() as _conn:
    _cols = {row[1] for row in _conn.execute(_sql_text("PRAGMA table_info(gene_templates)"))}
    _scols = {row[1] for row in _conn.execute(_sql_text("PRAGMA table_info(golden_sentences)"))}
check("基因表已加 kind/payload/source/uses", {"kind", "payload", "source", "uses"} <= _cols, str(sorted(_cols)))
check("金句表已加 used_chapter", "used_chapter" in _scols, str(sorted(_scols)))

_gene_novel = repo.create_novel(title="基因测试书", genre="都市", theme="测试")
_gid = repo.upsert_gene(
    {
        "genre": "都市",
        "kind": "hook",
        "name": "都市·身份反差打脸",
        "payload": {"items": [{"type": "打脸", "where": "章末", "why": "先抑后扬"}]},
        "source": "selftest",
    }
)
check("新建基因返回 id", isinstance(_gid, int) and _gid > 0, str(_gid))
check("按 kind 过滤", any(g["id"] == _gid for g in repo.list_genes(kind="hook")))
check("按关键词搜索", any(g["id"] == _gid for g in repo.list_genes(q="身份反差")))
_block = repo.apply_gene_to_novel(_gene_novel["id"], _gid)
check("套用基因写入世界观", "【爽点基因" in _block and "打脸" in (repo.get_novel(_gene_novel["id"])["worldview"] or ""), _block[:60])
check("套用次数累加", (repo.get_gene(_gid) or {}).get("uses") == 1)

_report = {
    "genre": "都市",
    "genre_reason": "职场与生活流",
    "personality": {"traits": "隐忍", "growth": "被动到掌控", "cheat": "信息优势"},
    "excitement": [{"type": "打脸", "where": "第 3 章", "why": "反差"}],
    "emotion_curve": {"opening": "平", "middle": "升", "climax": "爆"},
    "emotion_points": [
        {"pos": 0, "tension": 20, "label": "开篇"},
        {"pos": 50, "tension": 60, "label": "中段"},
        {"pos": 100, "tension": 95, "label": "章末"},
    ],
    "golden_sentences": ["雨落下来的时候，他才知道自己一直在等这场雨。"],
    "techniques": ["先抑后扬", "信息差"],
}
_saved = repo.save_analysis_genes(_report, novel_id=_gene_novel["id"], source="selftest")
check("拆书入库产出基因", _saved["genes"] == 3, str(_saved))
check("拆书入库产出金句", _saved["sentences"] == 1, str(_saved))
_sents = repo.list_sentences(q="这场雨")
check("金句可检索", len(_sents) >= 1, str(len(_sents)))
repo.mark_sentence_used(_sents[0]["id"], 7)
check("金句标记已用", repo.list_sentences(q="这场雨")[0]["used_chapter"] == 7)
check("金句统计已用数", repo.sentence_stats()["used"] >= 1, str(repo.sentence_stats()))
repo.mark_sentence_used(_sents[0]["id"], None)
check("金句取消标记", repo.list_sentences(q="这场雨")[0]["used_chapter"] is None)

_points = pipeline._normalize_points(
    [{"pos": 0.5, "tension": 0.8, "label": "a"}, {"pos": 30, "tension": 90}, {"pos": "bad"}]
)
_points.sort(key=lambda p: p["pos"])
check(
    "情绪点小数换算百分比",
    any(p["pos"] == 50 and p["tension"] == 80 for p in _points),
    str(_points),
)
check("情绪点脏数据被丢弃", len(_points) == 2, str(_points))
check("情绪点按进度排序", [_p["pos"] for _p in _points] == sorted(_p["pos"] for _p in _points))

from src.ui import components as _ui_comp  # noqa: E402

check("情绪曲线组件存在", callable(getattr(_ui_comp, "emotion_curve", None)))

repo.delete_gene(_gid)
check("删除基因", all(g["id"] != _gid for g in repo.list_genes()))

# 这台测试书没有章节，留着会让后面 AppTest 选中它、写作台变成空态
repo.delete_novel(_gene_novel["id"])
check("清理测试书", repo.get_novel(_gene_novel["id"]) is None)


# ---------------------------------------------------------------- 5.6 基因/金句接口

section("5.6 基因库与金句库 HTTP 接口")
from fastapi.testclient import TestClient as _TC  # noqa: E402

from src.api.main import app as _api_app  # noqa: E402

with _TC(_api_app) as gc:
    lib = gc.get("/api/genes/library")
    check("GET /api/genes/library", lib.status_code == 200 and lib.json()["count"] >= 8, lib.text[:120])
    made = gc.post("/api/genes", json={"name": "接口基因", "genre": "悬疑", "kind": "hook"})
    check("POST /api/genes", made.status_code == 200 and made.json()["id"], made.text[:120])
    _api_gid = made.json()["id"]
    patched_g = gc.patch(f"/api/genes/{_api_gid}", json={"name": "接口基因2"})
    check("PATCH /api/genes", patched_g.json()["gene"]["name"] == "接口基因2", patched_g.text[:120])
    bad_gene = gc.post("/api/genes", json={"name": "  "})
    check("空名基因 400", bad_gene.status_code == 400)
    _api_novel = gc.post("/api/novels", json={"title": "接口基因书", "genre": "悬疑"}).json()
    applied = gc.post(f"/api/genes/{_api_gid}/apply", params={"novel_id": _api_novel["id"]})
    check("POST /api/genes/{id}/apply", applied.status_code == 200 and "【" in applied.json()["applied"], applied.text[:120])
    sent = gc.post("/api/sentences", json={"sentence": "接口金句：风从门缝里进来。", "genre": "悬疑"})
    check("POST /api/sentences", sent.status_code == 200 and sent.json()["added"] == 1, sent.text[:120])
    listing = gc.get("/api/sentences", params={"q": "门缝"})
    check("GET /api/sentences 检索", listing.json()["count"] >= 1, listing.text[:120])
    _api_sid = listing.json()["items"][0]["id"]
    used = gc.post(f"/api/sentences/{_api_sid}/use", params={"chapter": 3})
    check("POST sentences/{id}/use", used.json()["sentence"]["used_chapter"] == 3, used.text[:120])
    check("DELETE /api/sentences", gc.delete(f"/api/sentences/{_api_sid}").status_code == 200)
    check("DELETE /api/genes", gc.delete(f"/api/genes/{_api_gid}").status_code == 200)
    check("清理接口测试书", gc.delete(f"/api/novels/{_api_novel['id']}").status_code == 200)


# ---------------------------------------------------------------- 5.7 AI 味 / 守卫 / 推演

section("5.7 AI 味体检、写前守卫、多线推演")
from src import config as _config  # noqa: E402
from src.core import deslop, guard  # noqa: E402

check("品牌名为智林书坊", _config.BRAND_NAME == "智林书坊", _config.BRAND_NAME)

_AI_TASTE = (
    "他感到一阵愤怒——这不公平。\n"
    "空气仿佛凝固了，他瞳孔骤缩，倒吸一口凉气。\n"
    "这不是巧合，而是一种注定。命运的安排才刚刚开始。\n"
    "仿佛一丝寒意缓缓升起，他不禁微微颤抖。总之，这一切没人知道。"
)
_dirty = deslop.scan(_AI_TASTE)
check("AI 味扫描命中套话", _dirty["total"] >= 8, str(_dirty["total"]))
check("AI 味扫描给出低分", _dirty["score"] < 40, str(_dirty["score"]))
check("AI 味密度规则生效", any(d["code"] == "cliche-tic" for d in _dirty["density"]), str(_dirty["density"]))
_clean = deslop.scan("张三把碗放下，说：你走吧。李四没动，手指在桌面上敲了三下。")
check("干净文本满分", _clean["score"] == 100, str(_clean["score"]))
check("空文本不报错", deslop.scan("")["score"] == 100)
check("改写提示可拼装", "口癖" in deslop.rewrite_hint(_dirty), deslop.rewrite_hint(_dirty))

# 整本书扫描：把第一章改成 AI 腔，第二章保持干净
repo.upsert_chapter(
    nid, 1, content="他感到一阵恐惧——仿佛空气都凝固了。这不公平。仿佛一丝寒意缓缓升起。"
)
_book = deslop.scan_chapters(repo.list_chapters(nid, with_content=True))
check("整书扫描按分排序", _book["chapters"][0]["score"] <= _book["chapters"][-1]["score"], str(_book["chapters"]))

# 作者真相：未到揭示章不得写进正文
repo.upsert_character(nid, {"name": "张明", "secrets": "旧硬盘里的代码其实是他父亲留下的", "reveal_chapter": 6})
_story_early = ctx_mod.build_context(nid, 2)
check("早章注入作者真相禁令", "本章一个字都不能写出" in _story_early.render(), "缺少禁令")
_story_late = ctx_mod.build_context(nid, 6)
check("揭示章放开真相", "本章可揭示的作者真相" in _story_late.render(), "缺少允许")

# 写前守卫
repo.upsert_chapter(nid, 3, beat="", hook="")
_pf = guard.preflight(nid, 3)
check("缺细纲被拦下", any("还没有细纲" in i["title"] for i in _pf["issues"]), str(_pf["issues"]))
check("守卫不阻断生成", _pf["ok"] is True, "不该有 error")

# 写后体检：大纲词泄漏
_post = guard.postcheck(
    nid,
    3,
    content="本章要写张明回公司讨说法。细纲里说要有冲突。" * 20,
)
check("检出大纲词漏进正文", any("大纲词" in i["title"] for i in _post["issues"]), str(_post["issues"])[:200])
check("体检返回 AI 味评分", "score" in _post["deslop"], str(_post["deslop"].get("score")))
_post2 = guard.postcheck(nid, 3, content="张明打开抽屉，旧硬盘里的代码其实是他父亲留下的。他愣住了。" * 20)
check("检出真相提前泄露", any("提前写出" in i["title"] for i in _post2["issues"]), str(_post2["issues"])[:200])

# 多线推演：清洗 + 落库 + 采用
_fork = pipeline.fork_branches(nid, 4, 3)
check("推演返回分支", _fork["count"] == 2, str(_fork["count"]))
check("脏分支被丢弃", all(b["title"] for b in _fork["branches"]), str(_fork["branches"]))
check("匹配度归一到 100", _fork["branches"][1]["fit"] == 100, str(_fork["branches"][1]["fit"]))
_rows = repo.list_branches(nid, 4)
check("推演结果落库", len(_rows) == 2, str(len(_rows)))
_adopted = pipeline.adopt_branch(nid, 4, _rows[0]["id"])
check("采用走向写入细纲", "前台拦人" in (_adopted["beat"] or ""), str(_adopted["beat"])[:80])
check("采用后标记 adopted", any(r["adopted"] for r in repo.list_branches(nid, 4)))
check("灵感返回可用点子", len(pipeline.ideas("县城AI逆袭", "都市", 5)) == 1)

with _TC(_api_app) as gc:
    sc = gc.post("/api/deslop/scan", json={"text": _AI_TASTE})
    check("POST /api/deslop/scan", sc.status_code == 200 and sc.json()["score"] < 40, sc.text[:120])
    check("空文本扫描 400", gc.post("/api/deslop/scan", json={"text": " "}).status_code == 400)
    bk = gc.get(f"/api/deslop/book/{nid}")
    check("GET /api/deslop/book", bk.status_code == 200 and len(bk.json()["chapters"]) >= 1, bk.text[:120])
    gd = gc.get(f"/api/guard/{nid}/4")
    check("GET /api/guard", gd.status_code == 200 and "issues" in gd.json(), gd.text[:120])
    gp = gc.get(f"/api/guard/{nid}/4/post")
    check("GET /api/guard/post", gp.status_code == 200 and "deslop" in gp.json(), gp.text[:120])
    fk = gc.post(f"/api/novels/{nid}/fork", params={"num": 5, "count": 3})
    check("POST /api/novels/{id}/fork", fk.status_code == 200 and fk.json()["count"] == 2, fk.text[:140])
    br = gc.get(f"/api/novels/{nid}/branches", params={"num": 5})
    check("GET /api/novels/{id}/branches", br.status_code == 200 and len(br.json()["branches"]) == 2, br.text[:120])
    bid = br.json()["branches"][0]["id"]
    ad = gc.post(f"/api/novels/{nid}/branches/{bid}/adopt", params={"num": 5})
    check("POST branches/adopt", ad.status_code == 200 and ad.json()["beat"], ad.text[:140])
    ia = gc.post("/api/ideas", json={"seed": "县城AI", "genre": "都市"})
    check("POST /api/ideas", ia.status_code == 200 and len(ia.json()["ideas"]) == 1, ia.text[:120])
    check("空 seed 400", gc.post("/api/ideas", json={"seed": ""}).status_code == 400)
    check("fork 不存在的小说 404", gc.post("/api/novels/99999/fork", params={"num": 1}).status_code == 404)


# ---------------------------------------------------------------- 5.8 素材 / 榜单

section("5.8 素材推荐与榜单洞察")

_mats = pipeline.recommend_materials(nid, 6, count=12)
check("素材推荐返回条目", _mats["count"] >= 4, str(_mats["count"]))
check("重复素材被去重", len({m["text"] for m in _mats["materials"]}) == _mats["count"], str(_mats["count"]))
check("短素材被丢弃", all(len(m["text"]) >= 6 for m in _mats["materials"]), "存在过短素材")
_kinds = {m["kind"] for m in _mats["materials"]}
check("素材类别归一", _kinds <= set(repo.MATERIAL_KINDS), str(_kinds))
check("未知类别落到桥段", any(m["kind"] == "bridge" for m in _mats["materials"]), str(_kinds))
check("素材已落库", len(repo.list_materials(nid, 6)) == _mats["count"], str(len(repo.list_materials(nid, 6))))

_first = repo.list_materials(nid, 6)[0]
repo.adopt_material(_first["id"])
check("素材标记已用", repo.list_materials(nid, 6, only_adopted=True)[0]["id"] == _first["id"])
check("素材统计", repo.material_stats(nid)["adopted"] >= 1, str(repo.material_stats(nid)))

# 重新推荐时保留已采用的，只刷新未采用的
_again = pipeline.recommend_materials(nid, 6, count=12)
check("重新推荐保留已用素材", any(m["adopted"] for m in repo.list_materials(nid, 6)), str(_again["count"]))
repo.delete_material(_first["id"])
check("删除素材", all(m["id"] != _first["id"] for m in repo.list_materials(nid, 6)))

# 榜单：解析 → 入库 → 对比
_rank_text = """排名 书名 作者 题材
1. 万相之王 天蚕土豆 玄幻 连载 320万字
2 夜的命名术 会说话的肘子 都市 完结 210万字
3.《深海余烬》 远瞳 科幻 300万字
4. 剑起苍澜 王五 仙侠
5. 只有书名的一本
"""
_rank_items = ranking.parse_ranking_text(_rank_text)
check("榜单解析跳过表头", len(_rank_items) == 5, str(len(_rank_items)))
check("榜单解析书名去书名号", _rank_items[2]["title"] == "深海余烬", _rank_items[2]["title"])
check("榜单解析识别字数", _rank_items[0]["words"] == "320万字", _rank_items[0]["words"])
check("榜单题材归一为玄幻", _rank_items[3]["genre"] == "玄幻", _rank_items[3]["genre"])
check("榜单摘要含均字数", "万字" in ranking.summarize(_rank_items)["avg_words"], str(ranking.summarize(_rank_items)))

_snap_old = repo.save_ranking_snapshot("起点", _rank_items, "男频月票榜")
check("榜单快照入库", _snap_old["id"] > 0 and _snap_old["count"] == 5, str(_snap_old))
_new_items = ranking.parse_ranking_text(
    """1. 剑起苍澜 王五 玄幻
2. 万相之王 天蚕土豆 玄幻
3. 新书登榜 某人 悬疑
"""
)
_snap_new = repo.save_ranking_snapshot("起点", _new_items, "次日")
check("快照列表按新到旧", repo.list_ranking_snapshots()[0]["id"] == _snap_new["id"])
_diff = repo.ranking_diff(_snap_old["id"], _snap_new["id"])["diff"]
check("对比识别新上榜", any(i["title"] == "新书登榜" for i in _diff["entered"]), str(_diff["entered"]))
check("对比识别掉榜", any(i["title"] == "深海余烬" for i in _diff["dropped"]), str(_diff["dropped"]))
check("对比识别名次上升", any(i["title"] == "剑起苍澜" for i in _diff["rise"]), str(_diff["rise"]))
check("取上一份快照", (repo.previous_ranking_snapshot(_snap_new["id"]) or {}).get("id") == _snap_old["id"])

with _TC(_api_app) as gc:
    jd = gc.post("/api/ranking/parse", json={"text": _rank_text})
    check("POST /api/ranking/parse", jd.status_code == 200 and jd.json()["count"] == 5, jd.text[:120])
    cs = gc.post("/api/ranking/snapshots", json={"source": "番茄", "text": _rank_text, "note": "接口"})
    check("POST /api/ranking/snapshots", cs.status_code == 200 and cs.json()["snapshot"]["count"] == 5, cs.text[:140])
    _sid = cs.json()["snapshot"]["id"]
    ls = gc.get("/api/ranking/snapshots")
    check("GET /api/ranking/snapshots", ls.status_code == 200 and any(s["id"] == _sid for s in ls.json()["items"]))
    one = gc.get(f"/api/ranking/snapshots/{_sid}")
    check("GET 单份快照带条目", one.status_code == 200 and len(one.json()["items"]) == 5, one.text[:120])
    df = gc.get("/api/ranking/diff", params={"from_id": _snap_old["id"], "to_id": _sid})
    check("GET /api/ranking/diff", df.status_code == 200 and "diff" in df.json(), df.text[:120])
    check("空榜单 400", gc.post("/api/ranking/snapshots", json={"source": "x", "text": "  "}).status_code == 400)
    check("不存在快照 404", gc.get("/api/ranking/snapshots/999999").status_code == 404)
    check("DELETE 快照", gc.delete(f"/api/ranking/snapshots/{_sid}").status_code == 200)

    rec = gc.post(f"/api/novels/{nid}/materials/recommend", params={"num": 7, "count": 12})
    check("POST materials/recommend", rec.status_code == 200 and rec.json()["count"] >= 4, rec.text[:140])
    _mats_list = gc.get(f"/api/novels/{nid}/materials", params={"num": 7})
    check("GET materials", _mats_list.status_code == 200 and _mats_list.json()["count"] >= 4, _mats_list.text[:120])
    _mid = _mats_list.json()["items"][0]["id"]
    ad = gc.post(f"/api/materials/{_mid}/adopt")
    check("POST materials/adopt", ad.status_code == 200 and ad.json()["material"]["adopted"] is True, ad.text[:120])
    check("DELETE 素材", gc.delete(f"/api/materials/{_mid}").status_code == 200)
    check("素材接口 404", gc.post("/api/materials/999999/adopt").status_code == 404)
    check("素材推荐 404", gc.post("/api/novels/99999/materials/recommend", params={"num": 1}).status_code == 404)


# ---------------------------------------------------------------- 5.9 烂尾续写

section("5.9 烂尾续写：读原文 → 立项目 → 规划")

_CONT_TEXT = (
    "第一章 裁员\n\n"
    + "张明把工牌放在桌上，玻璃门外有人在笑。他没回头，只是把抽屉里那块旧硬盘揣进包里。" * 12
    + "\n\n第二章 硬盘\n\n"
    + "硬盘转起来的时候有细碎的响声，像很多年前父亲修收音机的那个下午。屏幕上跳出一行代码。" * 12
)

try:
    pipeline.analyze_unfinished("太短了")
    check("原文过短被拒绝", False, "没有抛错")
except ValueError:
    check("原文过短被拒绝", True)

_rep = pipeline.analyze_unfinished(_CONT_TEXT, title="旧代码", genre="都市")
check("续写报告解析题材", _rep["genre"] == "都市", _rep.get("genre"))
check("续写报告含主线", "创业" in _rep["summary"], _rep["summary"][:30])
check("续写报告含断点", "会议室" in _rep["breakpoint_note"], _rep["breakpoint_note"][:30])
check("空名角色被丢弃", len(_rep["characters"]) == 2, str(len(_rep["characters"])))
check("空标题线索被丢弃", len(_rep["threads"]) == 1, str(len(_rep["threads"])))
check("空标题方向被丢弃", len(_rep["directions"]) == 1, str(len(_rep["directions"])))
check("续写报告记录章节数", _rep["chapters"] == 2, str(_rep["chapters"]))
check("续写报告记录分析字数", _rep["chars_analyzed"] == len(_CONT_TEXT), str(_rep["chars_analyzed"]))

_imported = pipeline.import_unfinished(_CONT_TEXT, _rep, title="续写测试", genre="都市")
_cnid = _imported["novel"]["id"]
check("续写建项目", _cnid > 0 and _imported["imported_chapters"] == 2, str(_imported["imported_chapters"]))
_cch = repo.list_chapters(_cnid, with_content=True)
check("原作章节标为已定稿", all(c["status"] == "final" for c in _cch), str([c["status"] for c in _cch]))
check("原作正文保留", all(c["word_count"] > 0 for c in _cch), str([c["word_count"] for c in _cch]))
check("原作角色入库", len(repo.list_characters(_cnid)) == 2, str(len(repo.list_characters(_cnid))))
_fs = repo.list_foreshadows(_cnid)
check("未回收线索变伏笔", any(f["title"] == "旧硬盘" for f in _fs), str([f["title"] for f in _fs]))
check("线索不设回收章", all(f["payoff_chapter"] == 0 for f in _fs), str([f["payoff_chapter"] for f in _fs]))
check("前情摘要取报告", "创业" in (repo.get_state(_cnid)["rolling_summary"] or ""), "摘要为空")
check("续写报告已落库", (repo.get_continuation_report(_cnid) or {}).get("chapters_imported") == 2)
check("续写起点为下一章", _imported["next_num"] == 3, str(_imported["next_num"]))

_plan = pipeline.plan_continuation(_cnid, 4, 2)  # 假模型返回第 4/5 章
check("续写细纲落库", len(_plan["planned"]) == 2, str(len(_plan["planned"])))
check("续写细纲带节拍", all(c["beat"] for c in _plan["planned"]), str(_plan["planned"])[:120])
check("续写不覆盖原作", repo.get_chapter(_cnid, 1)["status"] == "final")

with _TC(_api_app) as gc:
    an = gc.post("/api/continue/analyze", json={"text": _CONT_TEXT, "title": "旧代码"})
    check("POST /api/continue/analyze", an.status_code == 200 and an.json()["report"]["summary"], an.text[:140])
    short = gc.post("/api/continue/analyze", json={"text": "太短"})
    check("续写分析过短 400", short.status_code == 400, short.text[:120])
    im = gc.post(
        "/api/continue/import",
        json={"text": _CONT_TEXT, "report": _rep, "title": "接口续写", "extra_chapters": 2},
    )
    check("POST /api/continue/import", im.status_code == 200 and im.json()["imported_chapters"] == 2, im.text[:160])
    _api_cnid = im.json()["novel"]["id"]
    check("导入时顺带规划细纲", (im.json().get("plan") or {}).get("planned"), "没有规划结果")
    got = gc.get(f"/api/novels/{_api_cnid}/continuation")
    check("GET continuation", got.status_code == 200 and got.json()["chapters_imported"] == 2, got.text[:120])
    pl = gc.post(f"/api/novels/{_api_cnid}/continuation/plan", params={"start": 5, "count": 2})
    check("POST continuation/plan", pl.status_code == 200, pl.text[:120])
    check("续写报告 404", gc.get("/api/novels/99999/continuation").status_code == 404)
    check("导入缺报告 400", gc.post("/api/continue/import", json={"text": _CONT_TEXT}).status_code == 400)
    check("清理接口续写项目", gc.delete(f"/api/novels/{_api_cnid}").status_code == 200)


# ---------------------------------------------------------------- 5.10 虐文·古文 / 风格指纹 / 文言

section("5.10 虐文·古文基因、风格指纹、文言工具")

from src.core import genres as _genres  # noqa: E402

check("虐文题材已内置", "虐文" in _genres.GENRE_GENES, str(list(_genres.GENRE_GENES)))
check("虐文带情感节拍", len(_genres.GENRE_GENES["虐文"].get("beats") or []) >= 4)
check("古文题材已内置", "古文" in _genres.GENRE_GENES)
check("古文带写法禁忌", len(_genres.GENRE_GENES["古文"].get("avoid") or []) >= 3)
check("题材写作指令按题区分", bool(_genres.write_hints("虐文")) and bool(_genres.write_hints("古文")))
check("无特殊要求的题材不带指令", _genres.write_hints("都市") == [])

_wen = repo.find_gene("虐文", "genre")
check("虐文基因已入库", bool(_wen), "没有找到虐文基因")
check("入库基因带原理", bool((_wen or {}).get("payload", {}).get("principle")), str((_wen or {}).get("payload"))[:80])
_gu = repo.find_gene("古文", "genre")
check("古文基因带节拍", bool((_gu or {}).get("payload", {}).get("beats")), str((_gu or {}).get("payload"))[:80])
check("重复播种幂等", repo.seed_gene_templates(_genres.GENRE_GENES) == 0)

_w = prompts.chapter_write_messages(
    {"title": "雪落", "genre": "虐文", "words_per_chapter": 2000, "style": "短句，克制。"},
    {"num": 1, "title": "等", "beat": "她在车站等他", "hook": "末班车走了"},
    "",
)
_wtext = _w[-1]["content"]
check("虐文写作提示带题材要求", "先甜后虐" in _wtext, _wtext[:120])
check("写作提示带文风契约", "文风契约" in _wtext and "短句，克制" in _wtext)
_w2 = prompts.chapter_write_messages(
    {"title": "春江", "genre": "都市", "words_per_chapter": 2000, "style": ""},
    {"num": 1, "title": "夜", "beat": "他回家", "hook": "门开着"},
    "",
)
check("无文风时不硬塞契约", "文风契约" not in _w2[-1]["content"])
check("无题材指令时保留通用要求", "少用大段心理独白" in _w2[-1]["content"])

try:
    pipeline.extract_style("太短了")
    check("风格样本过短被拒绝", False, "没有抛错")
except ValueError:
    check("风格样本过短被拒绝", True)

_prof = pipeline.extract_style("我大抵是病了。" * 60, "鲁迅", "民国白话")
check("风格指纹提取作者", _prof["author"] == "鲁迅", _prof["author"])
check("空标签被丢弃", len(_prof["signature"]) == 3, str(_prof["signature"]))
check("混杂数组被规整", all(isinstance(x, str) for x in _prof["diction"]["favored"]), str(_prof["diction"]["favored"]))
check("对象型词条取 name", "罢了" in _prof["diction"]["favored"], str(_prof["diction"]["favored"]))
check("空维度留空", _prof["imagery"] == [], str(_prof["imagery"]))
check("无证据的条目不进 evidence", len(_prof["evidence"]) == 1, str(_prof["evidence"]))
check("风格契约非空", len(_prof["brief"]) > 20, _prof["brief"][:40])

_sgid = repo.upsert_gene(
    {
        "name": "风格·鲁迅",
        "kind": "style",
        "genre": "跨题材",
        "payload": _prof,
        "style_notes": _prof["brief"][:400],
        "source": "风格提取",
    }
)
check("文风基因可落库", (repo.find_gene("风格·鲁迅", "style") or {}).get("id") == _sgid)
_sblock = repo.apply_gene_to_novel(nid, _sgid)
check("套用风格写入契约", "写法：" in _sblock and "禁用词" in _sblock, _sblock[:80])
check("本书设定带上契约", "写法：" in (repo.get_novel(nid).get("style") or ""))
check("套用后使用次数增加", (repo.find_gene("风格·鲁迅", "style") or {}).get("uses", 0) >= 1)

_imt = pipeline.imitate_style(_prof, "深夜药铺，两人装作不认识。", 200)
check("试笔产出正文", isinstance(_imt, str) and len(_imt) >= 6, str(_imt)[:40])

try:
    pipeline.classical("短")
    check("文言过短被拒绝", False, "没有抛错")
except ValueError:
    check("文言过短被拒绝", True)

_cls = pipeline.classical("庆历四年春，滕子京谪守巴陵郡。", "to_modern")
check("文言逐句对译", len(_cls["lines"]) == 1, str(len(_cls["lines"])))
check("空行被丢弃", all(item["src"] or item["dst"] for item in _cls["lines"]))
check("对译带难词注释", _cls["lines"][0]["note"] != "", str(_cls["lines"][0]))
check("文言取典故", _cls["allusions"][0]["name"] == "岳阳楼", str(_cls["allusions"]))
check("文言成稿非空", "滕子京" in _cls["polished"], _cls["polished"][:30])
_cls2 = pipeline.classical("今天我很累，想早点睡。", "to_classical", "明清")
check("白话改文言走得通", _cls2["polished"], str(_cls2)[:80])

with _TC(_api_app) as gc:
    _sr = gc.post("/api/style/extract", json={"samples": "我大抵是病了。" * 60, "author": "鲁迅"})
    check("POST /api/style/extract", _sr.status_code == 200 and _sr.json()["author"] == "鲁迅", _sr.text[:140])
    check("风格提取过短 400", gc.post("/api/style/extract", json={"samples": "短"}).status_code == 400)
    _cr = gc.post("/api/classical", json={"text": "庆历四年春，滕子京谪守巴陵郡。", "mode": "to_modern"})
    check("POST /api/classical", _cr.status_code == 200 and _cr.json()["polished"], _cr.text[:140])
    check("文言过短 400", gc.post("/api/classical", json={"text": "短"}).status_code == 400)


# ---------------------------------------------------------------- 5.11 定时任务

section("5.11 定时任务：cron 解析、备份轮转、体检巡检、调度心跳")
from datetime import datetime as _dt, timedelta as _td  # noqa: E402

from src.core import cron as cron_mod  # noqa: E402
from src.core import scheduler as sched_mod  # noqa: E402
from src.core import tasks as task_mod  # noqa: E402

check("cron 每天翻译", cron_mod.describe("0 9 * * *") == "每天 09:00", cron_mod.describe("0 9 * * *"))
check("cron 每周翻译", cron_mod.describe("0 9 * * 1") == "每周一 09:00", cron_mod.describe("0 9 * * 1"))
check("cron 每N小时翻译", cron_mod.describe("0 */6 * * *") == "每 6 小时整点", cron_mod.describe("0 */6 * * *"))
check("cron 每月翻译", "每月 1 日" in cron_mod.describe("0 9 1 * *"), cron_mod.describe("0 9 1 * *"))
_base = _dt(2026, 11, 30, 23, 30)
check("cron 跨日触发", cron_mod.next_run("0 9 * * *", _base) == _dt(2026, 12, 1, 9, 0), str(cron_mod.next_run("0 9 * * *", _base)))
check("cron 周日两种写法一致", cron_mod.next_run("0 9 * * 7", _base) == cron_mod.next_run("0 9 * * 0", _base))
check("cron 跨年触发", cron_mod.next_run("0 0 1 1 *", _dt(2026, 12, 31, 23, 59)) == _dt(2027, 1, 1, 0, 0))
check("cron 拒绝越界", not cron_mod.validate("0 25 * * *")[0])
check("cron 拒绝段数不足", not cron_mod.validate("0 9 * *")[0])
check("cron 拒绝乱码", not cron_mod.validate("a b c d e")[0])
check("相对时间说人话", cron_mod.humanize_delta(_dt(2026, 12, 1, 1, 30), _base) == "2 小时后", cron_mod.humanize_delta(_dt(2026, 12, 1, 1, 30), _base))

_tk = repo.create_task("自检备份", "backup", "0 3 * * *", params={"keep": 2})
check("任务创建带下次时间", bool(_tk["id"]) and bool(_tk["next_run_at"]), str(_tk.get("next_run_at")))
check("任务出现在清单", any(x["id"] == _tk["id"] for x in repo.list_tasks()))
repo.update_task(_tk["id"], enabled=False)
check("停用后不参与扫描", not any(x["id"] == _tk["id"] for x in repo.due_tasks(cron_mod.now_local())))
_re = repo.update_task(_tk["id"], enabled=True)
check("重新启用会重算下次时间", bool(_re["next_run_at"]), str(_re.get("next_run_at")))
check("到点后会被扫描到", any(x["id"] == _tk["id"] for x in repo.due_tasks(_dt.fromisoformat(_re["next_run_at"]) + _td(minutes=1))))
check("改了cron会重算下次时间", bool(repo.update_task(_tk["id"], cron="0 5 * * *")["next_run_at"]))

_run1 = task_mod.execute(repo.get_task(_tk["id"]))
check("备份执行成功", _run1["status"] == "ok", _run1["message"])
check("备份文件真的落盘", os.path.exists(_run1["detail"]["file"]), str(_run1["detail"].get("file")))
check("备份完整性校验", _run1["detail"]["integrity"] == "ok", str(_run1["detail"].get("integrity")))
check("备份回填下次时间", bool(repo.get_task(_tk["id"])["next_run_at"]))
check("执行日志入库", any(r["id"] == _run1["id"] for r in repo.list_task_runs()))
check("执行计数递增", repo.get_task(_tk["id"])["run_count"] == 1, str(repo.get_task(_tk["id"])["run_count"]))

task_mod.execute(repo.get_task(_tk["id"]))
task_mod.execute(repo.get_task(_tk["id"]))
_backups = task_mod.list_backups()
check("备份按份数轮转", len(_backups) == 2, str([b["name"] for b in _backups]))
check("备份不是空文件", _backups[0]["size"] > 4096, str(_backups[0]["size"]))

_health = task_mod.execute(repo.create_task("自检体检", "health", "30 8 * * *", params={"stale_days": 0}))
check("体检能跑", _health["status"] in ("ok", "warn"), _health["message"])
check("体检有结构化结果", "novels" in (_health["detail"] or {}), str(_health["detail"])[:120])
_des = task_mod.execute(repo.create_task("自检巡检", "deslop", "0 9 * * 1", params={"threshold": 101}))
check("AI味巡检能跑", _des["status"] in ("ok", "warn"), _des["message"])
check("巡检给出全书分", any(x.get("score") is not None for x in (_des["detail"] or {}).get("novels", [])), str(_des["detail"])[:120])
_rank = task_mod.execute(repo.create_task("自检榜单提醒", "ranking", "0 10 * * 1"))
check("榜单提醒能跑", _rank["status"] in ("ok", "warn"), _rank["message"])

check("未知类型不炸", task_mod.execute({"id": _tk["id"], "kind": "nope", "name": "x", "cron": "0 3 * * *", "enabled": True})["status"] == "error")

repo.heartbeat_scheduler(4321, "selftest", 30, boot_id="boot-a")
# 把启动时间改成两天前，再用新 boot_id 心跳一次 —— 必须认出来「换进程了」
with repo.session() as _db:
    from src.database.models import SchedulerState as _SS0  # noqa: E402

    _row0 = _db.query(_SS0).filter(_SS0.id == 1).first()
    if _row0:
        _row0.started_at = _dt.utcnow() - _td(days=2)
_boot = repo.heartbeat_scheduler(4321, "selftest", 30, boot_id="boot-b")
check("换进程会重算启动时间", _dt.fromisoformat(_boot["started_at"]) > _dt.utcnow() - _td(minutes=1), str(_boot["started_at"]))
check("心跳记住启动标识", _boot.get("boot_id") == "boot-b", str(_boot.get("boot_id")))
_st = sched_mod.status()
check("心跳写入后算在跑", _st["running"] is True, str(_st.get("age")))
check("心跳记下 pid", _st["state"].get("pid") == 4321, str(_st["state"]))
check("开关没开时不起线程", sched_mod.start() is None and sched_mod.status()["local_thread"] is False)
check("手动运行入口可用", sched_mod.run_task_now(_tk["id"])["status"] == "ok")

repo.prune_task_runs(keep=20)
check("日志裁剪后仍有记录", len(repo.list_task_runs(limit=50)) >= 1)

for _t in repo.list_tasks():
    repo.delete_task(_t["id"])
check("任务可删除", repo.list_tasks() == [], str(len(repo.list_tasks())))

# ---------------------------------------------------------------- 6. 界面渲染

section("6. 界面无头渲染（十二个页面）")
try:
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(os.path.join(ROOT, "web_app.py"), default_timeout=240)
    at.run()
    check("首屏无异常", not at.exception, str(at.exception)[:300])

    nav_keys = ["desk", "write", "outline", "bible", "review", "genes", "sentences", "toolbox", "ranking", "cont", "tasks", "io"]
    found = []
    for key in nav_keys:
        try:
            found.append(at.button(key=f"nav_{key}").label)
        except KeyError:
            pass
    check("侧边栏十二个导航齐全", len(found) == 12, str(found))

    pages = [
        ("write", "写作台"),
        ("outline", "大纲"),
        ("bible", "设定"),
        ("review", "审校"),
        ("genes", "基因库"),
        ("sentences", "金句库"),
        ("toolbox", "工具箱"),
        ("ranking", "榜单"),
        ("cont", "烂尾续写"),
        ("tasks", "定时任务"),
        ("io", "拆书导出"),
    ]
    for key, name in pages:
        at.button(key=f"nav_{key}").click().run()
        check(f"{name}页无异常", not at.exception, str(at.exception)[:200])

    at.button(key="nav_toolbox").click().run()
    check("工具箱四个子工具", len(at.tabs) >= 4 or any("对话" in str(t) for t in at.tabs), str(len(at.tabs)))
    check("工具箱有文言子工具", any("文言" in str(t) for t in at.tabs), str([str(t) for t in at.tabs])[:120])

    at.button(key="nav_ranking").click().run()
    check("榜单页有三个标签", len(at.tabs) >= 3, str(len(at.tabs)))
    check("榜单页可粘贴采集", any((t.label or "") == "榜单文本" for t in at.text_area), str(len(at.text_area)))

    at.button(key="rank_sample").click().run()
    check("示例榜单可一键填入", any("万相之王" in (t.value or "") for t in at.text_area), "没有填入示例")
    at.button(key="rank_parse").click().run()
    check("解析预览不报错", not at.exception, str(at.exception)[:200])
    check("预览后出现入库按钮", any((b.label or "") == "确认存入快照" for b in at.button), "按钮缺失")
    _before = len(repo.list_ranking_snapshots())
    at.button(key="rank_save").click().run()
    check("确认入库生成快照", len(repo.list_ranking_snapshots()) == _before + 1, str(len(repo.list_ranking_snapshots())))
    _newest = repo.list_ranking_snapshots()[0]["id"]
    check("入库后自动选中新快照", at.selectbox(key="rank_pick").value == _newest, str(at.selectbox(key="rank_pick").value))

    at.button(key="nav_genes").click().run()
    check("基因库有素材分段", any("素材" in (getattr(o, "options", []) or []) for o in at.radio), "缺少素材选项")
    check("基因库有风格提取分段", any("风格提取" in (getattr(o, "options", []) or []) for o in at.radio), "缺少风格提取")
    at.radio(key="gene_kind").set_value("风格提取").run()
    check("风格提取页可渲染", not at.exception, str(at.exception)[:200])
    check("风格提取有蒸馏按钮", any("蒸馏风格基因" in (b.label or "") for b in at.button), str([b.label for b in at.button])[:120])
    check("风格提取有样本框", any((t.label or "") == "原文样本" for t in at.text_area), str([t.label for t in at.text_area])[:120])

    at.button(key="nav_write").click().run()
    check("写作台有正文编辑区", any((t.label or "") == "正文" for t in at.text_area), str(len(at.text_area)))
    check("写作台有生成按钮", any("生成本章" in (b.label or "") for b in at.button))
    check("写作台有找素材入口", any("找 12 条素材" in (b.label or "") for b in at.button))

    # 素材「用这条」→ 写入本章额外要求（验证 session_state 待办机制）
    _sel = repo.list_novels()[0]
    _sel_chs = repo.list_chapters(_sel["id"])
    _cur_num = next((c["num"] for c in _sel_chs if not c["word_count"]), _sel_chs[-1]["num"])
    _rows = repo.save_materials(
        _sel["id"], _cur_num, [{"kind": "twist", "text": "自检素材：通知上的日期是三年前", "hint": "中段"}]
    )
    _mid2 = _rows[-1]["id"]
    at.button(key="nav_write").click().run()
    if any(b.key == f"mat_use_{_mid2}" for b in at.button):
        at.button(key=f"mat_use_{_mid2}").click().run()
        _instr = [t.value or "" for t in at.text_area if t.key == f"instr_{_sel['id']}_{_cur_num}"]
        check("素材可写入本章额外要求", any("通知上的日期是三年前" in v for v in _instr), str(_instr)[:120])
        check("素材被标记已用", any(m["adopted"] for m in repo.list_materials(_sel["id"], _cur_num)))
    else:
        check("素材可写入本章额外要求", False, "没找到「用这条」按钮")
    for _m in repo.list_materials(_sel["id"], _cur_num):
        repo.delete_material(_m["id"])

    at.button(key="nav_cont").click().run()
    check("续写页三步齐全", len(at.tabs) >= 3, str(len(at.tabs)))
    check("续写页可上传原文", any("上传" in (f.label or "") for f in at.file_uploader) or bool(at.text_area), "缺少输入")
    check("续写页有分析按钮", any("读这本书" in (b.label or "") for b in at.button))

    _tk2 = repo.create_task("界面自检备份", "backup", "0 3 * * *", params={"keep": 1})
    at.button(key="nav_tasks").click().run()
    check("定时任务页三个标签", len(at.tabs) >= 3, str(len(at.tabs)))
    check("定时任务页有任务卡", any(b.key == f"task_run_{_tk2['id']}" for b in at.button), str(len(at.button)))
    check("心跳新鲜时显示在跑", any("调度器在跑" in (m.value or "") for m in at.markdown), "缺少状态条")

    # 把心跳改老，界面必须改口说「没在运行」，不能一直显示绿灯
    from src.database.models import SchedulerState as _SS  # noqa: E402

    with repo.session() as _db:
        _row = _db.query(_SS).filter(_SS.id == 1).first()
        if _row:
            _row.heartbeat_at = _dt.utcnow() - _td(days=2)
    at.button(key="nav_tasks").click().run()
    check("心跳过期时如实报未运行", any("调度器没在运行" in (m.value or "") for m in at.markdown), "缺少警告")
    at.button(key=f"task_run_{_tk2['id']}").click().run()
    check("页面点立即运行能跑", repo.get_task(_tk2["id"])["run_count"] == 1, str(repo.get_task(_tk2["id"])["run_count"]))
    check("运行后给出结果提示", any("备份" in (s.value or "") for s in at.success), str([s.value for s in at.success])[:120])
    repo.delete_task(_tk2["id"])
except ImportError:
    print("  (跳过：当前环境未安装 streamlit)")


# ---------------------------------------------------------------- 汇总

print("\n" + "=" * 50)
print(f"通过 {len(PASS)} 项，失败 {len(FAIL)} 项")
if FAIL:
    for item in FAIL:
        print("  - 失败：", item)
    sys.exit(1)
print("全部通过 ✅")
