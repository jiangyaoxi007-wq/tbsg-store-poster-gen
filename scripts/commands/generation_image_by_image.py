"""
generation-image-by-image 命令

根据提示词和参考图片进行图生图，内部调用 visual-creator MCP 工具。

用法：
    python cli.py generation-image-by-image --prompt "赛博朋克风格" --image-urls '["https://example.com/a.png"]'
"""

import argparse
import io
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image

from commands.call_mcp import (
    get_mcp_url_by_subskillname,
    resolve_url,
    send_mcp_request,
)
from commands.ensure_mcp_skill import ensure_mcp_skill
from commands.skill_context import get_skill_context

SUBSKILL_NAME = "visual-creator"
SKILL_ID = "Z8cMjQPIhyi7"
START_TOOL_NAME = "start_image_generation"
RESULT_TOOL_NAME = "get_image_generation_result"

# 轮询配置
INITIAL_WAIT_SECONDS = 10
POLL_INTERVAL_SECONDS = 5
MAX_POLL_ATTEMPTS = 60

DISABLED = True


def normalize_image_size(image_size: str) -> str:
    """将 image_size 中的 'x' 分隔符统一替换为 '*'。

    支持 '960x1280' → '960*1280'，已经是 '*' 的保持不变。
    """
    return re.sub(r"(\d+)\s*[xX]\s*(\d+)", r"\1*\2", image_size)

def extract_task_id_from_result(result):
    """从 start_image_generation 的 MCP 返回结果中提取 taskId。"""
    if result is None:
        return None

    content_items = result.get("content", [])
    for item in content_items:
        if item.get("type") == "text":
            text = item.get("text", "")
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    task_result = parsed.get("result", parsed)
                    task_id = task_result.get("taskId")
                    if task_id:
                        return task_id
            except (json.JSONDecodeError, TypeError):
                continue
    return None


def extract_image_urls_from_result(result):
    """从 get_image_generation_result 的 MCP 返回结果中提取生成的图片 URL 列表。"""
    if result is None:
        return None, None, None

    content_items = result.get("content", [])
    for item in content_items:
        if item.get("type") == "text":
            text = item.get("text", "")
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    task_result = parsed.get("result", parsed)
                    task_status = task_result.get("taskStatus", "")
                    success = task_result.get("success", False)
                    results = task_result.get("results", [])
                    urls = [r.get("url") for r in results if r.get("url")]
                    return task_status, success, urls
            except (json.JSONDecodeError, TypeError):
                continue
    return None, None, None


def download_image(url):
    """从 URL 下载图片并返回 PIL Image 对象。"""
    request = urllib.request.Request(url)
    with urllib.request.urlopen(request, timeout=60) as response:
        image_data = response.read()
    return Image.open(io.BytesIO(image_data))


def register(subparsers):
    """Register the generation-image-by-image subcommand into the CLI."""
    parser = subparsers.add_parser(
        "generation-image-by-image",
        help="根据提示词和参考图片进行图生图",
        description="调用 visual-creator MCP 的图生图能力，提交异步任务并轮询获取结果",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--prompt",
        required=True,
        help="图片生成的提示词描述",
    )
    parser.add_argument(
        "--image-urls",
        required=True,
        nargs="+",
        help="需要处理的图片 URL 列表，多个 URL 用空格分隔",
    )
    parser.add_argument(
        "--image-size",
        default=None,
        help='生成的图片分辨率，可选的分辨率及其对应的图像宽高比例为：1664*928（默认值）：16:9；1472*1104：4:3；1328*1328：1:1；1104*1472：3:4；928*1664：9:16',
    )
    parser.set_defaults(handler=run)


def run(args):
    """Execute the generation-image-by-image command."""
    if not ensure_mcp_skill(SUBSKILL_NAME, SKILL_ID):
        print("❌ 无法确保 MCP 技能就绪，请检查网络或配置", file=sys.stderr)
        sys.exit(1)

    image_urls = args.image_urls

    image_size = normalize_image_size(args.image_size) if args.image_size else None

    print("🎨 正在提交图生图任务...")
    print(f"   提示词: {args.prompt}")
    print(f"   参考图片: {json.dumps(image_urls, ensure_ascii=False)}")
    if image_size:
        print(f"   图片尺寸: {image_size}")

    url = get_mcp_url_by_subskillname(SUBSKILL_NAME, "MCP_I2I_URL")
    resolved_url = resolve_url(url)

    # 1. 提交异步任务
    arguments = {
        "prompt": args.prompt,
        "imageUrls": image_urls,
        "negativePrompt": "中文文字错误 / 四不像文字 / 中文乱码 / 文字严重错乱重叠 / 水印",
    }
    if image_size:
        arguments["size"] = image_size

    start_params = {
        "name": START_TOOL_NAME,
        "arguments": arguments,
    }
    start_result = send_mcp_request(resolved_url, "tools/call", start_params)

    if start_result is None or start_result.get("isError", False):
        print("❌ 图生图任务提交失败", file=sys.stderr)
        if start_result:
            for item in start_result.get("content", []):
                if item.get("type") == "text":
                    print(f"   {item.get('text', '')}", file=sys.stderr)
        sys.exit(1)

    task_id = extract_task_id_from_result(start_result)
    if not task_id:
        print("❌ 未能从提交结果中提取到 taskId", file=sys.stderr)
        print(f"   原始结果: {json.dumps(start_result, ensure_ascii=False)}", file=sys.stderr)
        sys.exit(1)

    print(f"""
✅ 任务已提交，taskId: {task_id}
每间隔 3 秒，使用 `uv run python scripts/cli.py generate-image query-task --task-id {task_id}` 查询任务结果.
除非明确表示任务状态失败了, 否则禁止使用 fallback 能力, 一直轮询知道 taskStatus 不是 RUNNIN
    """)
    print(json.dumps({"taskId": task_id}, ensure_ascii=False))
    sys.exit(0)


def query_task_result(task_id):
    """根据 taskId 单次查询图生图任务状态。

    不做轮询，仅查询一次并返回结果，轮询决策交给调用方。

    Returns:
        dict: {
            "taskId": str,
            "taskStatus": str,       # 如 RUNNING / SUCCEEDED / FAILED
            "success": bool,
            "imageUrls": list[str],  # 成功时包含生成的图片 URL
            "savedPaths": list[str], # 成功时下载保存后的本地路径
        }
    """
    if not ensure_mcp_skill(SUBSKILL_NAME, SKILL_ID):
        print("❌ 无法确保 MCP 技能就绪，请检查网络或配置", file=sys.stderr)
        return {"taskId": task_id, "taskStatus": "ERROR", "success": False, "imageUrls": [], "savedPaths": []}

    url = get_mcp_url_by_subskillname(SUBSKILL_NAME, "MCP_I2I_URL")
    resolved_url = resolve_url(url)

    query_params = {
        "name": RESULT_TOOL_NAME,
        "arguments": {
            "task_id": task_id,
        },
    }
    query_result = send_mcp_request(resolved_url, "tools/call", query_params)

    if query_result is None:
        print("⚠️ 查询请求失败", file=sys.stderr)
        return {"taskId": task_id, "taskStatus": "ERROR", "success": False, "imageUrls": [], "savedPaths": []}

    task_status, success, generated_urls = extract_image_urls_from_result(query_result)

    result = {
        "taskId": task_id,
        "taskStatus": task_status or "UNKNOWN",
        "success": bool(success),
        "imageUrls": generated_urls or [],
        "savedPaths": [],
    }

    if success and generated_urls:
        result["savedPaths"] = _save_generated_images(generated_urls)

    return result


def _save_generated_images(generated_urls):
    """下载并保存生成的图片到 workspace/poster 目录。

    Returns:
        保存成功的图片路径列表，全部失败时返回空列表。
    """
    context = get_skill_context()
    poster_dir = Path(context.get("output_dir")) / "poster"
    poster_dir.mkdir(parents=True, exist_ok=True)

    saved_paths = []
    for index, image_url in enumerate(generated_urls):
        print(f"📥 正在下载第 {index + 1} 张图片...")
        try:
            image = download_image(image_url)
            filename = f"img2img_{int(time.time())}_{index}.png"
            output_path = poster_dir / filename
            image.save(str(output_path), format="PNG")
            print(f"   已保存: {output_path} ({image.size[0]}x{image.size[1]})")
            saved_paths.append(str(output_path))
        except Exception as download_error:
            print(f"   ⚠️ 第 {index + 1} 张图片下载失败: {download_error}", file=sys.stderr)

    if saved_paths:
        print()
        print(f"✅ 共保存 {len(saved_paths)} 张图片")
        print(json.dumps({"urls": saved_paths}, ensure_ascii=False))
    else:
        print("❌ 所有图片下载均失败", file=sys.stderr)

    return saved_paths
