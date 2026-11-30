"""命令行入口 —— 不启动服务也能建项目、写章节、导出。

用法：
    python -m src.main new "书名" --genre 都市 --theme "被裁员后逆袭"
    python -m src.main list
    python -m src.main write 1 1            # 项目 1 的第 1 章
    python -m src.main finalize 1 1
    python -m src.main export 1 --fmt epub
"""

import argparse
import sys

from src.core import export as exporter
from src.core import genres, pipeline
from src.database import repo


def cmd_new(args) -> None:
    novel = repo.create_novel(
        title=args.title,
        genre=args.genre,
        theme=args.theme or "",
        length=args.length,
        target_chapters=args.chapters or genres.default_chapters(args.length),
        words_per_chapter=genres.default_words(args.length),
    )
    print(f"已创建项目 #{novel['id']}：{novel['title']}")
    print("正在生成世界观/角色/章节细纲…")
    result = pipeline.bootstrap(novel["id"], batch=args.batch)
    print(f"世界观 {len(result['novel']['worldview'] or '')} 字，角色 {len(result['characters'])} 个，细纲 {len(result['chapters'])} 章")


def cmd_list(args) -> None:
    items = repo.list_novels()
    if not items:
        print("还没有项目")
        return
    for n in items:
        s = n["stats"]
        print(f"#{n['id']:<3} {n['title']}  [{n['genre']}]  {s['written_chapters']}/{n['target_chapters']} 章  {s['total_words']} 字")


def cmd_write(args) -> None:
    chapter = repo.get_chapter(args.novel_id, args.chapter)
    label = f"第{args.chapter}章 {chapter.get('title') if chapter else ''}"
    print(f"写作 {label}…")
    text = ""
    for piece in pipeline.write_chapter(args.novel_id, args.chapter, instruction=args.instruction or "", stream=True):
        text += piece
        print(piece, end="", flush=True)
    print(f"\n\n完成，{len(text)} 字")


def cmd_finalize(args) -> None:
    result = pipeline.finalize_chapter(args.novel_id, args.chapter)
    print("摘要：", result["summary"])
    for upd in result["character_updates"]:
        print(f"  {upd['name']}：{upd.get('status_note', '')}")
    if result["new_foreshadows"]:
        print("新伏笔：", "、".join(f["title"] for f in result["new_foreshadows"]))


def cmd_export(args) -> None:
    data = exporter.export_novel(args.novel_id, args.fmt)
    path = args.output or f"novel_{args.novel_id}.{args.fmt}"
    mode = "wb" if isinstance(data, bytes) else "w"
    with open(path, mode, **({} if mode == "wb" else {"encoding": "utf-8"})) as fh:
        fh.write(data)
    print(f"已导出到 {path}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="zhilinainovel", description="AI 小说创作助手")
    sub = parser.add_subparsers(dest="command", required=True)

    p_new = sub.add_parser("new", help="新建项目并生成设定")
    p_new.add_argument("title")
    p_new.add_argument("--genre", default=genres.DEFAULT_GENRE)
    p_new.add_argument("--theme", default="")
    p_new.add_argument("--length", default="中篇", choices=list(genres.LENGTH_RULES))
    p_new.add_argument("--chapters", type=int, default=0)
    p_new.add_argument("--batch", type=int, default=12)
    p_new.set_defaults(func=cmd_new)

    p_list = sub.add_parser("list", help="列出项目")
    p_list.set_defaults(func=cmd_list)

    p_write = sub.add_parser("write", help="写某一章")
    p_write.add_argument("novel_id", type=int)
    p_write.add_argument("chapter", type=int)
    p_write.add_argument("--instruction", default="")
    p_write.set_defaults(func=cmd_write)

    p_fin = sub.add_parser("finalize", help="定稿归档")
    p_fin.add_argument("novel_id", type=int)
    p_fin.add_argument("chapter", type=int)
    p_fin.set_defaults(func=cmd_finalize)

    p_exp = sub.add_parser("export", help="导出")
    p_exp.add_argument("novel_id", type=int)
    p_exp.add_argument("--fmt", default="txt", choices=["txt", "md", "epub"])
    p_exp.add_argument("--output", default="")
    p_exp.set_defaults(func=cmd_export)

    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except KeyboardInterrupt:
        print("\n已中断")
        return 130
    except Exception as exc:  # noqa: BLE001
        print(f"失败：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
