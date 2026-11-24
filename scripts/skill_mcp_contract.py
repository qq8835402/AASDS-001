"""Generate single-file Agent skills and verify injected MCP tool bindings."""
from collections.abc import Callable, Mapping
from typing import Any
import json

_DOMAINS = {"dba", "five_lines"}
_LIMIT = 10 * 1024 * 1024
_REQUIRED_FIELDS = ("when_to_use", "workflow", "inputs", "outputs", "boundaries", "required_mcp_tools")


def generate_skill(agent: dict[str, Any], discover_tools: Callable[[], list[dict[str, Any]]], *, mcp_allowlist: set[str] | frozenset[str] = frozenset()) -> dict[str, Any]:
    """Return skill Markdown and safe MCP binding status using injected discovery.

    The allowlist is an explicit human-reviewed set of tool names. Discovery errors
    deliberately propagate unchanged; this function never connects to MCP itself.
    """
    if not isinstance(agent, Mapping):
        raise ValueError("agent must be a mapping")
    for key in ("name", "description"):
        if not isinstance(agent.get(key), str) or not agent[key].strip():
            raise ValueError(f"{key} is required")
    if agent.get("domain_id") not in _DOMAINS:
        raise ValueError("domain_id is invalid")
    for key in _REQUIRED_FIELDS:
        if not isinstance(agent.get(key), list) or any(not isinstance(x, str) for x in agent[key]):
            raise ValueError(f"{key} must be a list of strings")
    tools = discover_tools()
    if not isinstance(tools, list):
        raise ValueError("discover_tools must return a list")
    discovered = {t.get("name"): t for t in tools if isinstance(t, Mapping) and isinstance(t.get("name"), str)}
    bindings = []
    for name in agent["required_mcp_tools"]:
        tool = discovered.get(name)
        if tool is None:
            status = "MISSING"
        elif name not in mcp_allowlist or tool.get("read_only") is not True or tool.get("account_access") is not False or tool.get("side_effects") is not False:
            status = "BLOCKED"
        else:
            status = "READY"
        bindings.append({"name": name, "status": status})
    role = str(agent.get("role", ""))
    text = "\n".join([
        "---", f"name: {json.dumps(agent['name'], ensure_ascii=False)}", f"description: {json.dumps(agent['description'], ensure_ascii=False)}", "---", "",
        f"# {agent['description']}", "", f"**Agent角色：** {role}", f"**领域：** {agent['domain_id']}", "",
        "## 使用场景", *_bullets(agent["when_to_use"]), "", "## 输入契约", *_bullets(agent["inputs"]), "",
        "## 输出契约", *_bullets(agent["outputs"]), "", "## 工作流程", *_numbered(agent["workflow"]), "",
        "## 禁止事项和边界", *_bullets(agent["boundaries"]), *_domain_rules(agent["domain_id"]), "",
        "## 依赖的MCP工具", *_bullets(agent["required_mcp_tools"] or ["无"]), "",
        "MCP可用状态仅表示通过注入的发现结果与人工白名单核验；不得据此假设IMA支持自动调用。实际联动须经产品内实测。",
    ])
    size = len(text.encode("utf-8"))
    if size > _LIMIT:
        raise ValueError("skill Markdown exceeds 10 MiB")
    return {"skill_markdown": text, "size_bytes": size, "mcp_bindings": bindings, "mcp_ready": all(x["status"] == "READY" for x in bindings)}


def _bullets(items: list[str]) -> list[str]:
    return [f"- {item}" for item in items] or ["- 无"]


def _numbered(items: list[str]) -> list[str]:
    return [f"{i}. {item}" for i, item in enumerate(items, 1)] or ["1. 无"]


def _domain_rules(domain: str) -> list[str]:
    if domain == "five_lines":
        return ["", "**硬性禁止：** 不得提供交易信号或执行交易。"]
    return ["", "**课程AI政策：** 必须遵守适用课程的AI使用政策；不得将AI生成内容冒充为本人独立完成的作业。"]
