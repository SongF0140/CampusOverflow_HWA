"""计划工具契约：Agent 与后端审计共用同一份清单，禁止在此手写第二份枚举。"""
import json
from functools import lru_cache
from pathlib import Path

PLAN_TOOLS_PATH = Path(__file__).with_name("plan_tools.json")


@lru_cache(maxsize=1)
def plan_tool_names() -> frozenset[str]:
    """读取并校验契约文件；缺失或格式错误时启动即失败，避免静默放宽。"""
    raw = json.loads(PLAN_TOOLS_PATH.read_text(encoding="utf-8"))
    if (
        not isinstance(raw, list)
        or not raw
        or not all(isinstance(item, str) for item in raw)
        or len(raw) != len(set(raw))
    ):
        raise RuntimeError("plan_tools.json 必须是无重复的工具名数组")
    return frozenset(raw)


# 模块导入即校验一次：契约文件缺失或损坏时让服务启动失败，不静默放宽审计。
PLAN_TOOL_NAMES = plan_tool_names()
