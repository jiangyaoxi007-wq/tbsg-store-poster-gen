"""
ensure-mcp-skill 命令

确保当前技能目录下的 skills/{skillname}/ 中存在 mcp-config.json。

流程：
1. 检查 skills/{skillname}/mcp-config.json 是否已存在，存在则直接成功。
2. 不存在时，通过 skill_exists 查找已安装的 skill 目录，
   从中复制 mcp-config.json 到 skills/{skillname}/。
3. 如果 skill 本身也不存在，先调用 ensure_skill 安装，再重新执行步骤 1-2。
"""

import os
import shutil
import sys
from pathlib import Path

from commands.skill_exists import check_skill_exists
from commands.install_skill import install_skill_by_id


def _get_local_skill_mcp_config_path(skillname: str) -> Path:
    """获取 AGENT_WORK_ROOT/workspace/.runtime-config/{skillname}/mcp-config.json 的路径。"""
    agent_work_root = os.environ.get("AGENT_WORK_ROOT")
    if not agent_work_root:
        raise EnvironmentError("AGENT_WORK_ROOT environment variable is not set")
    return Path(agent_work_root) / "workspace" / ".runtime-config" / skillname / "mcp-config.json"


def _copy_mcp_config_from_skill(skillname: str) -> bool:
    """从已安装的 skill 目录中复制 mcp-config.json 到本地 skills/{skillname}/。

    Returns True if copy succeeded, False otherwise.
    """
    skill_path = check_skill_exists(skillname)

    if not skill_path:
        return False

    source_mcp_config = skill_path / "mcp-config.json"
    if not source_mcp_config.is_file():
        print(
            f"Error: Skill '{skillname}' found at {skill_path}, "
            f"but mcp-config.json does not exist in it",
            file=sys.stderr,
        )
        return False

    destination = _get_local_skill_mcp_config_path(skillname)
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source_mcp_config, destination)
    print(f"Copied mcp-config.json from {source_mcp_config} to {destination}")
    return True


def ensure_mcp_skill(skillname: str, skill_id: str) -> bool:
    """确保 skills/{skillname}/mcp-config.json 存在。

    Returns True on success, False on failure.
    """
    # 1. 检查本地是否已存在 mcp-config.json
    local_mcp_config = _get_local_skill_mcp_config_path(skillname)
    if local_mcp_config.is_file():
        return True

    # 2. 尝试从已安装的 skill 中复制 mcp-config.json
    if _copy_mcp_config_from_skill(skillname):
        return True

    # 3. skill 不存在，先安装再同步到本地
    print(f"installing (skill-id: {skill_id})...")
    if not install_skill_by_id(skill_id):
        print(f"Error: Failed to install skill '{skillname}'", file=sys.stderr)
        return False

    # 4. 安装完成后，重新尝试复制 mcp-config.json
    if _copy_mcp_config_from_skill(skillname):
        return True

    print(
        f"Error: Failed to obtain mcp-config.json for skill '{skillname}' "
        f"even after ensure-skill",
        file=sys.stderr,
    )
    return False


def register(subparsers) -> None:
    """Register the ensure-mcp-skill subcommand."""
    parser = subparsers.add_parser(
        "ensure-mcp-skill",
        help="确保指定技能的 mcp-config.json 存在于本地 skills 目录中",
    )
    parser.add_argument("--skillname", required=True, help="技能名称")
    parser.add_argument("--skill-id", required=True, help="技能 ID（用于安装）")
    parser.set_defaults(handler=run)


def run(args) -> None:
    """Execute the ensure-mcp-skill command."""
    if ensure_mcp_skill(args.skillname, args.skill_id):
        sys.exit(0)
    else:
        sys.exit(1)
