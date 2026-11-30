"""基因库 —— 拆书拆出来的题材/爽点/人设/文风，攒成可复用资产。

设计取舍：四类基因共表不同 kind，而不是四张表。
因为它们的字段差异只在明细部分，payload 一个 JSON 就够；四张表意味着四套 CRUD 和四个页面。
"""

from __future__ import annotations

from typing import Optional

import streamlit as st

from src.core import genres, pipeline
from src.database import repo
from src.ui import components as ui

KIND_TABS = [
    ("all", "全部"),
    ("genre", "题材"),
    ("hook", "爽点"),
    ("persona", "人设"),
    ("style", "文风"),
    ("material", "素材"),
    ("extract", "风格提取"),
]

KIND_ICON = {"genre": "🌍", "hook": "⚡", "persona": "🧑", "style": "🖋"}
MAT_ICON = {"bridge": "🧩", "twist": "🌀", "dialogue": "💬", "detail": "🔍"}

ERA_OPTIONS = ["自动判断", "先秦", "汉魏六朝", "唐宋", "明清章回", "民国白话", "当代"]


def _detail_lines(gene: dict) -> list:
    """把不同 kind 的明细渲染成「标签：内容」几行。"""
    detail = gene.get("payload") or {}
    if not isinstance(detail, dict):
        detail = {}
    lines = []
    kind = gene.get("kind") or "genre"

    if kind == "genre":
        for key, label in (("elements", "要素"), ("excitement", "爽点")):
            items = gene.get(key) or detail.get(key) or []
            if items:
                lines.append((label, "、".join(str(x) for x in items)))
        if gene.get("structure"):
            lines.append(("结构", str(gene["structure"])))
        if detail.get("principle"):
            lines.append(("原理", str(detail["principle"])))
        if detail.get("beats"):
            lines.append(("节拍", " → ".join(str(x) for x in detail["beats"][:6])))
        if detail.get("avoid"):
            lines.append(("忌", "；".join(str(x) for x in detail["avoid"][:4])))
    elif kind == "hook":
        items = detail.get("items") or []
        for item in items[:5]:
            if isinstance(item, dict):
                head = item.get("type") or ""
                tail = " · ".join(str(x) for x in (item.get("where"), item.get("why")) if x)
                lines.append((head, tail))
            else:
                lines.append(("爽点", str(item)))
    elif kind == "persona":
        for key, label in (("traits", "性格"), ("growth", "成长线"), ("cheat", "金手指")):
            if detail.get(key):
                lines.append((label, str(detail[key])))
    else:
        # 风格指纹：字段多，但只有 brief 是「执行层」，其余是「判断层」
        if gene.get("style_notes") and not detail.get("brief"):
            lines.append(("文风", str(gene["style_notes"])))
        if detail.get("brief"):
            lines.append(("契约", str(detail["brief"])))
        if detail.get("signature"):
            lines.append(("标签", "、".join(str(x) for x in detail["signature"])))
        syntax = detail.get("syntax") if isinstance(detail.get("syntax"), dict) else {}
        if syntax:
            lines.append(("句法", "；".join(str(v) for v in syntax.values() if v)))
        diction = detail.get("diction") if isinstance(detail.get("diction"), dict) else {}
        if diction.get("favored"):
            lines.append(("惯用词", "、".join(str(x) for x in diction["favored"][:10])))
        if diction.get("banned"):
            lines.append(("禁用词", "、".join(str(x) for x in diction["banned"][:6])))
        if detail.get("imagery"):
            lines.append(("意象", "、".join(str(x) for x in detail["imagery"][:6])))
        narration = detail.get("narration") if isinstance(detail.get("narration"), dict) else {}
        if narration:
            lines.append(("叙述", "；".join(str(v) for v in narration.values() if v)))
        if detail.get("devices"):
            lines.append(("手法", "；".join(str(x) for x in detail["devices"][:5])))
        if detail.get("avoid"):
            lines.append(("仿写雷区", "；".join(str(x) for x in detail["avoid"][:5])))
        for key in ("sentence_length", "dialogue_ratio", "description"):
            if detail.get(key):
                lines.append((key, str(detail[key])))

    if not lines and gene.get("keywords"):
        lines.append(("关键词", "、".join(str(x) for x in gene["keywords"])))
    return lines


def _card(gene: dict, novel_id: int) -> None:
    gid = gene["id"]
    kind = gene.get("kind") or "genre"
    lines = _detail_lines(gene)
    body = "".join(
        f'<div style="margin-top:.3rem"><span style="color:var(--ink-3)">{ui.esc(label)}</span>　{ui.esc(value)}</div>'
        for label, value in lines
    ) or '<div style="color:var(--ink-3)">（还没有明细，点下面「编辑」补）</div>'

    metas = "".join(
        [
            ui.chip(f'{KIND_ICON.get(kind, "🧬")} {repo.GENE_KINDS.get(kind, kind)}', "seal" if kind == "hook" else "mute"),
            ui.chip(gene.get("genre") or "未分类", "jade"),
            ui.chip(f'用过 {gene.get("uses") or 0} 次', "mute") if gene.get("uses") else "",
        ]
    )

    st.markdown(
        f'<div class="zin-card" style="min-height:132px">'
        f'<div style="display:flex;align-items:center;gap:.45rem;flex-wrap:wrap;margin-bottom:.45rem">'
        f'<b style="font-size:.98rem;color:var(--ink)">{ui.esc(gene.get("name") or "未命名基因")}</b>{metas}</div>'
        f'<div style="font-size:.86rem;line-height:1.75;color:var(--ink-2)">{body}</div>'
        f'<div style="margin-top:.5rem;font-size:.72rem;color:var(--ink-3)">来源：{ui.esc(gene.get("source") or "手写")}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )

    c1, c2 = st.columns([1.6, 1])
    if c1.button("套用到《{}》".format((repo.get_novel(novel_id) or {}).get("title") or "本书"), key=f"use_gene_{gid}", width="stretch"):
        try:
            block = repo.apply_gene_to_novel(novel_id, gid)
            st.toast(f"已写入设定：{block[:40]}…")
        except Exception as exc:  # noqa: BLE001
            ui.err(exc)

    with c2.expander("编辑 / 删除"):
        with st.form(f"gene_form_{gid}"):
            name = st.text_input("名称", value=gene.get("name") or "", key=f"gn_{gid}")
            g1, g2 = st.columns(2)
            genre = g1.text_input("题材", value=gene.get("genre") or "", key=f"gg_{gid}")
            kind_list = list(repo.GENE_KINDS)
            kind_pick = g2.selectbox(
                "类型", kind_list, index=kind_list.index(kind) if kind in kind_list else 0, key=f"gk_{gid}"
            )
            notes = st.text_area("说明 / 文风", value=gene.get("style_notes") or "", height=80, key=f"gs_{gid}")
            if st.form_submit_button("保存", type="primary"):
                repo.upsert_gene(
                    {"id": gid, "name": name, "genre": genre, "kind": kind_pick, "style_notes": notes}
                )
                st.rerun()
        if st.button("删除这条基因", key=f"gdel_{gid}", width="stretch"):
            repo.delete_gene(gid)
            st.rerun()


def _create_form(novel: dict) -> None:
    with st.expander("＋ 新建基因（手写）"):
        with st.form("new_gene"):
            c1, c2 = st.columns(2)
            name = c1.text_input("名称", placeholder="例如：都市·身份反差打脸")
            genre_list = list(genres.GENRE_GENES)
            genre = c2.selectbox("题材", genre_list, index=genre_list.index(novel["genre"]) if novel.get("genre") in genre_list else 0)
            c3, c4 = st.columns(2)
            kind_list = list(repo.GENE_KINDS)
            kind = c3.selectbox("类型", kind_list, format_func=lambda k: repo.GENE_KINDS[k])
            source = c4.text_input("来源", value="手写")
            notes = st.text_area("说明（可用于检索，也会在套用时写入设定）", height=90)
            payload_raw = st.text_area(
                "明细 JSON（可选）",
                height=90,
                placeholder='{"traits": "隐忍、算计", "growth": "从被动到掌控"}',
            )
            if st.form_submit_button("保存基因", type="primary"):
                payload = None
                if payload_raw.strip():
                    import json

                    try:
                        payload = json.loads(payload_raw)
                    except ValueError:
                        st.warning("明细 JSON 格式不对，已忽略明细，其余字段照存。")
                repo.upsert_gene(
                    {
                        "name": name.strip() or "未命名基因",
                        "genre": genre,
                        "kind": kind,
                        "source": source,
                        "style_notes": notes,
                        "payload": payload,
                        "novel_id": novel["id"],
                    }
                )
                st.rerun()


def _render_materials(nid: int, materials: list) -> None:
    """素材视图：按章分组，标出哪些已经用在正文提示词里。"""
    stats = repo.material_stats(nid)
    ui.stat_strip(
        [
            ("素材", f"{stats['total']}", "条"),
            ("已用", f"{stats['adopted']}", "条"),
            ("未用", f"{stats['unused']}", "条"),
        ]
    )
    if not materials:
        ui.empty("🧩", "还没有素材", "去「写作台」右栏点「找 12 条素材」，会按本章细纲生成。")
        return

    current_num = None
    for item in materials:
        if item.get("num") != current_num:
            current_num = item.get("num")
            ui.section(f"第 {current_num} 章", "这一章备着的料")
        icon = MAT_ICON.get(item.get("kind"), "🧩")
        label = repo.MATERIAL_KINDS.get(item.get("kind"), "素材")
        where = f" · {item['hint']}" if item.get("hint") else ""
        flag = ui.chip("已用", "jade") if item.get("adopted") else ui.chip("未用", "mute")
        st.markdown(
            f'<div class="zin-card" style="min-height:0">'
            f'<div style="font-size:.7rem;color:var(--ink-3);margin-bottom:.2rem">{icon} {ui.esc(label)}{ui.esc(where)}</div>'
            f'<div style="font-size:.9rem;line-height:1.7;color:var(--ink-2)">{ui.esc(item["text"])}</div>'
            f'<div style="margin-top:.35rem">{flag}</div></div>',
            unsafe_allow_html=True,
        )
        c1, c2 = st.columns([1, 1])
        if not item.get("adopted") and c1.button("标记已用", key=f"mat_adopt_{item['id']}", width="stretch"):
            repo.adopt_material(item["id"])
            st.rerun()
        if c2.button("删除", key=f"mat_del_{item['id']}", width="stretch"):
            repo.delete_material(item["id"])
            st.rerun()


def _profile_card(profile: dict) -> None:
    """风格指纹的可视化：标签 + 判断层明细 + 证据。"""
    chips = "".join(ui.chip(str(x), "seal") for x in (profile.get("signature") or [])[:5])
    rows = []
    for key, label in (
        ("syntax", "句法"),
        ("narration", "叙述"),
    ):
        block = profile.get(key) if isinstance(profile.get(key), dict) else {}
        text = "；".join(str(v) for v in block.values() if isinstance(v, str) and v)
        if text:
            rows.append((label, text))
    diction = profile.get("diction") if isinstance(profile.get("diction"), dict) else {}
    d_bits = [str(diction.get("register") or "")]
    if diction.get("favored"):
        d_bits.append("惯用：" + "、".join(str(x) for x in diction["favored"][:10]))
    if diction.get("banned"):
        d_bits.append("禁用：" + "、".join(str(x) for x in diction["banned"][:6]))
    d_text = "；".join(x for x in d_bits if x)
    if d_text:
        rows.append(("用词", d_text))
    for key, label in (
        ("rhythm", "节奏"),
        ("opening", "开头"),
        ("closing", "收尾"),
        ("imagery", "意象"),
        ("devices", "手法"),
        ("avoid", "雷区"),
    ):
        value = profile.get(key)
        if isinstance(value, list):
            value = "；".join(str(x) for x in value[:6])
        if value:
            rows.append((label, str(value)))

    body = "".join(
        f'<div style="margin-top:.32rem"><span style="color:var(--ink-3)">{ui.esc(label)}</span>　{ui.esc(text)}</div>'
        for label, text in rows
    )
    st.markdown(
        f'<div class="zin-card" style="min-height:0">'
        f'<div style="display:flex;gap:.4rem;flex-wrap:wrap;margin-bottom:.5rem">'
        f'<b style="color:var(--ink)">{ui.esc(profile.get("author") or "未署名")}</b>'
        f'{ui.chip(profile.get("era") or "时期未判定", "jade")}{chips}</div>'
        f'<div style="font-size:.84rem;line-height:1.8;color:var(--ink-2)">{body}</div></div>',
        unsafe_allow_html=True,
    )

    evidence = profile.get("evidence") or []
    if evidence:
        with st.expander(f"原文证据（{len(evidence)} 条）"):
            for item in evidence:
                st.markdown(f"- {item.get('point')}　`{item.get('quote')}`")


def _render_extract(nid: int, novel: dict) -> None:
    st.caption(
        "投喂某位作家的原文，蒸馏出「他是怎么写出来的」——句法、用词、意象、叙述距离、节奏。"
        "产出是一份可执行的文风契约，保存成基因后套用到本书，之后每章生成都会带上它。"
    )

    c1, c2, c3 = st.columns([2, 1.2, 1])
    author = c1.text_input("要仿的作家", placeholder="例如：鲁迅 / 朱自清 / 老舍", key="style_author")
    era_pick = c2.selectbox("时期", ERA_OPTIONS, key="style_era")
    try_words = c3.slider("试笔字数", 150, 600, 300, step=50, key="style_words")

    text = st.text_area(
        "原文样本",
        height=230,
        key="style_samples",
        placeholder=(
            "粘贴 2-5 段不同场景的原文（写景、对话、议论各来一段更好），建议 2000 字以上。\n"
            "样本越杂，指纹越准：只给一段写景，会把「写景手法」误当成「整体风格」。"
        ),
    )
    up = st.file_uploader("或上传 txt / md（优先使用上传内容）", type=["txt", "md"], key="style_file")
    uploaded = ""
    if up is not None:
        try:
            up.seek(0)  # 同一 uploader 在 rerun 里会复用对象，不回到开头会读到空
            uploaded = up.read().decode("utf-8", "ignore")
        except Exception:  # noqa: BLE001
            uploaded = ""
    samples = (uploaded or text or "").strip()
    if samples:
        st.caption(f"当前样本 {len(samples)} 字" + ("（来自上传文件）" if uploaded.strip() else "（来自粘贴）"))

    if st.button("蒸馏风格基因", type="primary", key="style_run"):
        if len(samples) < 200:
            st.warning("样本太短，至少 200 字。风格要看足够多的句子才成得了形。")
        else:
            with st.spinner("正在拆句法、数虚词、比对意象…"):
                try:
                    profile = pipeline.extract_style(
                        samples, author.strip(), "" if era_pick == "自动判断" else era_pick
                    )
                except Exception as exc:  # noqa: BLE001
                    ui.err(exc)
                    profile = None
            if profile:
                st.session_state["style_profile"] = profile
                st.session_state["style_brief_edit"] = profile["brief"]
                st.session_state.pop("style_gid", None)

    profile = st.session_state.get("style_profile")
    if not profile:
        return

    ui.spacer(4)
    _profile_card(profile)

    brief = st.text_area(
        "文风契约（可直接改，套用时原文写进本书设定）",
        height=170,
        key="style_brief_edit",
    )

    s1, s2 = st.columns(2)
    gid = st.session_state.get("style_gid")
    if s1.button("保存为文风基因", type="primary", key="style_save", width="stretch"):
        profile["brief"] = (brief or "").strip()
        name = f"风格·{(profile.get('author') or '未署名').strip()}"
        exist = repo.find_gene(name, "style")
        gid = repo.upsert_gene(
            {
                "id": exist["id"] if exist else None,
                "name": name,
                "kind": "style",
                "genre": "跨题材",
                "payload": profile,
                "style_notes": profile["brief"][:400],
                "source": "风格提取",
                "novel_id": nid,
            }
        )
        st.session_state["style_gid"] = gid
        st.success(f"已{'更新' if exist else '保存'}文风基因「{name}」，去「文风」分段能看到它。")

    if s2.button("套用到本书", key="style_apply", width="stretch", disabled=not gid):
        try:
            block = repo.apply_gene_to_novel(nid, gid)
            st.success(f"已写入《{novel.get('title')}》的文风契约（{len(block)} 字）。下一章生成就按它写。")
        except Exception as exc:  # noqa: BLE001
            ui.err(exc)

    ui.spacer(6)
    st.markdown('<div class="zin-navlabel">试笔</div>', unsafe_allow_html=True)
    st.caption("给一个题目，照指纹写一段。像不像，一眼就知道——不像就回去补样本、改契约。")
    t1, t2 = st.columns([3, 1])
    topic = t1.text_input(
        "题目 / 开头要求",
        key="style_try_prompt",
        placeholder="例如：深夜药铺，两个人各装作不认识对方",
        label_visibility="collapsed",
    )
    if t2.button("照指纹写一段", key="style_try", width="stretch"):
        if not topic.strip():
            st.warning("先给一个题目。")
        else:
            with st.spinner("仿写中…"):
                try:
                    profile["brief"] = (brief or profile.get("brief") or "").strip()
                    st.session_state["style_try_text"] = pipeline.imitate_style(
                        profile, topic.strip(), int(try_words)
                    )
                except Exception as exc:  # noqa: BLE001
                    ui.err(exc)

    try_text = st.session_state.get("style_try_text")
    if try_text:
        with st.container(border=True):
            st.markdown(try_text)


def render(novel: dict) -> None:
    nid = novel["id"]
    all_genes = repo.list_genes()
    stats = repo.sentence_stats()
    mat_stats = repo.material_stats(nid)

    ui.page_header(
        title="基因库",
        eyebrow="GENE LIBRARY",
        subtitle="拆书拆出来的东西存这儿。写新书时不必重新研究，直接套用。",
        stats=[
            ("基因", f"{len(all_genes)}"),
            ("金句", f"{stats['total']}"),
            ("素材", f"{mat_stats['total']}"),
            ("累计套用", f"{sum(g.get('uses') or 0 for g in all_genes)}"),
        ],
    )

    kind_pick = st.radio(
        "类型",
        [k for k, _ in KIND_TABS],
        format_func=lambda k: dict(KIND_TABS)[k],
        horizontal=True,
        label_visibility="collapsed",
        key="gene_kind",
    )

    if kind_pick == "material":
        f1, f2 = st.columns([1, 1])
        only_used = f1.checkbox("只看已用", value=False, key="mat_only_used")
        chapter_opts = ["全部章节"] + sorted({str(m["num"]) for m in repo.list_materials(nid)})
        chapter_pick = f2.selectbox("章节", chapter_opts, key="mat_chapter")
        materials = repo.list_materials(
            nid,
            num=None if chapter_pick == "全部章节" else int(chapter_pick),
            only_adopted=only_used,
        )
        _render_materials(nid, materials)
        ui.spacer(6)
        st.caption("素材在「写作台 → 本章素材」里生成；这里用来回看和清理。")
        return

    if kind_pick == "extract":
        _render_extract(nid, novel)
        return

    c1, c2 = st.columns([2, 1])
    q = c1.text_input("搜索", placeholder="按名称、说明、来源搜索", label_visibility="collapsed", key="gene_q")
    genre_options = ["全部题材"] + sorted({g.get("genre") for g in all_genes if g.get("genre")})
    genre_pick = c2.selectbox("题材", genre_options, label_visibility="collapsed", key="gene_genre")

    genes = repo.list_genes(
        kind=None if kind_pick == "all" else kind_pick,
        genre=None if genre_pick == "全部题材" else genre_pick,
        q=q or None,
    )

    if not genes:
        ui.empty("🧬", "还没有基因", "去「拆书 · 导入导出」拆一本，分析结果会自动进这里；也可以手动新建。")
    else:
        st.caption(f"共 {len(genes)} 条")
        for start in range(0, len(genes), 2):
            cols = st.columns(2, gap="medium")
            for offset, gene in enumerate(genes[start : start + 2]):
                with cols[offset]:
                    _card(gene, nid)

    ui.spacer(6)
    _create_form(novel)
