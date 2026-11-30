"""导出模块 —— TXT / Markdown / EPUB，全部标准库实现，不引入第三方依赖。"""

from __future__ import annotations

import io
import re
import zipfile
from datetime import datetime
from typing import Dict, List
from xml.sax.saxutils import escape

from src.database import repo


def _chapters(novel_id: int) -> List[Dict]:
    return [c for c in repo.list_chapters(novel_id, with_content=True) if (c.get("content") or "").strip()]


def _header(novel: Dict) -> str:
    lines = [novel.get("title") or "未命名"]
    meta = " · ".join(
        x for x in (novel.get("genre"), novel.get("length"), f"{novel.get('stats', {}).get('total_words', 0)} 字") if x
    )
    if meta:
        lines.append(meta)
    if novel.get("synopsis"):
        lines.append("")
        lines.append(novel["synopsis"])
    return "\n".join(lines)


def to_txt(novel_id: int) -> str:
    novel = repo.get_novel(novel_id)
    if not novel:
        raise ValueError("小说不存在")
    parts = [_header(novel), ""]
    for ch in _chapters(novel_id):
        parts.append("")
        parts.append(f"第{ch['num']}章 {ch.get('title') or ''}".strip())
        parts.append("")
        parts.append(ch["content"].strip())
    return "\n".join(parts)


def to_markdown(novel_id: int) -> str:
    novel = repo.get_novel(novel_id)
    if not novel:
        raise ValueError("小说不存在")
    lines = [f"# {novel.get('title') or '未命名'}", ""]
    if novel.get("synopsis"):
        lines += [f"> {novel['synopsis']}", ""]
    meta = " · ".join(x for x in (novel.get("genre"), novel.get("length")) if x)
    if meta:
        lines += [f"*{meta}*", ""]
    for ch in _chapters(novel_id):
        lines += ["", f"## 第{ch['num']}章 {ch.get('title') or ''}".strip(), ""]
        lines.append(ch["content"].strip())
    return "\n".join(lines)


_XHTML = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml"><head><title>{title}</title>
<link rel="stylesheet" href="style.css" type="text/css"/></head>
<body><h2>{heading}</h2>
{body}
</body></html>"""


def _paragraphs(text: str) -> str:
    blocks = [p.strip() for p in re.split(r"\n\s*\n|\r\n\s*\r\n", text or "") if p.strip()]
    if not blocks:
        blocks = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return "\n".join(f"<p>{escape(b)}</p>" for b in blocks)


def to_epub(novel_id: int) -> bytes:
    """生成最小可用 EPUB 3。"""
    novel = repo.get_novel(novel_id)
    if not novel:
        raise ValueError("小说不存在")
    chapters = _chapters(novel_id)
    if not chapters:
        raise ValueError("还没有正文章节，无法导出 EPUB")

    title = novel.get("title") or "未命名"
    book_id = f"urn:uuid:zhilinainovel-{novel_id}-{datetime.utcnow().timestamp():.0f}"
    now = datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        # mimetype 必须是第一个条目且不压缩
        zf.writestr(
            zipfile.ZipInfo("mimetype"),
            "application/epub+zip",
            compress_type=zipfile.ZIP_STORED,
        )
        zf.writestr(
            "META-INF/container.xml",
            """<?xml version="1.0" encoding="utf-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>""",
        )
        zf.writestr(
            "OEBPS/style.css",
            "body{font-family:serif;line-height:1.8;margin:1em;}h2{font-size:1.2em;margin:1.2em 0 .8em;}p{text-indent:2em;margin:.5em 0;}",
        )

        manifest = []
        spine = []
        nav_points = []

        # 简介页
        intro_body = _paragraphs(novel.get("synopsis") or "")
        zf.writestr(
            "OEBPS/intro.xhtml",
            _XHTML.format(title="简介", heading=escape(title), body=intro_body or "<p></p>"),
        )
        manifest.append('<item id="intro" href="intro.xhtml" media-type="application/xhtml+xml"/>')
        spine.append('<itemref idref="intro"/>')
        nav_points.append('<navPoint id="nav-intro" playOrder="1"><navLabel><text>简介</text></navLabel><content src="intro.xhtml"/></navPoint>')

        for idx, ch in enumerate(chapters, start=1):
            name = f"chap{idx:03d}.xhtml"
            heading = f"第{ch['num']}章 {ch.get('title') or ''}".strip()
            zf.writestr(
                f"OEBPS/{name}",
                _XHTML.format(title=escape(heading), heading=escape(heading), body=_paragraphs(ch["content"])),
            )
            manifest.append(f'<item id="c{idx}" href="{name}" media-type="application/xhtml+xml"/>')
            spine.append(f'<itemref idref="c{idx}"/>')
            nav_points.append(
                f'<navPoint id="nav-{idx}" playOrder="{idx + 1}"><navLabel><text>{escape(heading)}</text></navLabel>'
                f'<content src="{name}"/></navPoint>'
            )

        zf.writestr(
            "OEBPS/toc.ncx",
            f"""<?xml version="1.0" encoding="utf-8"?>
<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">
<head><meta name="dtb:uid" content="{book_id}"/></head>
<docTitle><text>{escape(title)}</text></docTitle>
<navMap>{''.join(nav_points)}</navMap></ncx>""",
        )

        zf.writestr(
            "OEBPS/content.opf",
            f"""<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="bookid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="bookid">{book_id}</dc:identifier>
    <dc:title>{escape(title)}</dc:title>
    <dc:language>zh-CN</dc:language>
    <dc:creator>zhilinainovel</dc:creator>
    <dc:description>{escape(novel.get('synopsis') or '')}</dc:description>
    <meta property="dcterms:modified">{now}</meta>
  </metadata>
  <manifest>
    <item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
    <item id="css" href="style.css" media-type="text/css"/>
    {''.join(manifest)}
  </manifest>
  <spine toc="ncx">{''.join(spine)}</spine>
</package>""",
        )

    return buffer.getvalue()


EXPORTERS = {"txt": to_txt, "md": to_markdown, "markdown": to_markdown, "epub": to_epub}


def export_novel(novel_id: int, fmt: str = "txt"):
    fmt = (fmt or "txt").lower()
    if fmt not in EXPORTERS:
        raise ValueError(f"不支持的格式：{fmt}，可选 txt / md / epub")
    return EXPORTERS[fmt](novel_id)
