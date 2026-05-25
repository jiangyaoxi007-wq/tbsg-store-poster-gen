"""
generate-image 命令

统一的图片生成入口，包含以下子命令：
- generate-image create: 生成图片（有 --image-urls 则图生图，否则文生图）
- generate-image query-task: 查询异步图生图任务结果

用法：
    # 文生图
    python cli.py generate-image create --text "牛奶 5 折促销海报"
    python cli.py generate-image create --text "科技风产品发布海报" --image-size "960*1280"

    # 图生图
    python cli.py generate-image create --text "赛博朋克风格" --image-urls '["https://example.com/a.png"]'

    # 查询异步任务结果
    python cli.py generate-image query-task --task-id "abc-123-task-id"
"""

import argparse
import json
import sys

from commands.generation_poster_by_text import run as run_text2img
from commands.generation_image_by_image import run as run_img2img
from commands.generation_image_by_image import query_task_result


def register(subparsers) -> None:
    """Register the generate-image subcommand into the CLI."""
    parser = subparsers.add_parser(
        "generate-image",
        help="统一图片生成入口（create / query-task）",
        description=("""
统一图片生成命令，包含以下子命令：
  create       生成图片（有 --image-urls 则图生图，否则文生图）
  query-task   查询异步图生图任务结果

示例：
  python cli.py generate-image create --text "牛奶促销海报"
  python cli.py generate-image create --text "赛博朋克风" --image-urls '["https://example.com/a.png"]'
  python cli.py generate-image query-task --task-id "abc-123-task-id"
"""
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    sub = parser.add_subparsers(dest="sub_action", help="子命令")

    # ── create 子命令 ──
    create_parser = sub.add_parser(
        "create",
        help="生成图片，有 --image-urls 则图生图，否则文生图",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    create_parser.add_argument(
        "--text",
        required=True,
        help="图片描述文本 / 提示词",
    )
    create_parser.add_argument(
        "--image-urls",
        default=None,
        nargs="+",
        help="参考图片 URL 列表，多个 URL 用空格分隔。提供此参数时走图生图",
    )
    create_parser.add_argument(
        "--image-size",
        default="960*1280",
        help="图片分辨率（仅文生图生效），默认 960*1280",
    )
    create_parser.set_defaults(handler=run_create)

    # ── query-task 子命令 ──
    query_parser = sub.add_parser(
        "query-task",
        help="查询异步图生图任务结果",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    query_parser.add_argument(
        "--task-id",
        required=True,
        help="异步图生图任务 ID",
    )
    query_parser.set_defaults(handler=run_query_task)

    parser.set_defaults(handler=lambda args: parser.print_help() or sys.exit(2))


def run_create(args) -> None:
    """根据是否提供 image-urls 路由到文生图或图生图。"""
    if args.image_urls:
        print("🔀 检测到 --image-urls 参数，使用图生图模式")
        print()
        img2img_args = argparse.Namespace(
            prompt=args.text,
            image_urls=args.image_urls,
        )
        run_img2img(img2img_args)
    else:
        print("🔀 未提供 --image-urls 参数，使用文生图模式")
        print()
        text2img_args = argparse.Namespace(
            text=args.text,
            image_size=args.image_size,
        )
        run_text2img(text2img_args)


def run_query_task(args) -> None:
    """单次查询异步图生图任务结果，返回当前状态。"""
    print(f"🔍 查询异步任务结果，taskId: {args.task_id}")
    print()
    result = query_task_result(args.task_id)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result.get("success") else 1)