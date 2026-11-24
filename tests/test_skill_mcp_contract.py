import pytest

from scripts.skill_mcp_contract import generate_skill


def agent(**changes):
    value = {
        "name": "dba_literature_researcher", "description": "DBA文献研究员", "domain_id": "dba",
        "role": "文献研究", "when_to_use": ["文献检索", "文献综述"], "workflow": ["检索", "筛选", "评价"],
        "inputs": ["研究主题", "研究问题"], "outputs": ["文献矩阵", "研究缺口"], "boundaries": ["必须提供来源"],
        "required_mcp_tools": ["search_academic_papers"],
    }
    value.update(changes)
    return value


def good_tool(**changes):
    result = {"name": "search_academic_papers", "read_only": True, "account_access": False, "side_effects": False}
    result.update(changes)
    return result


def test_standard_skill_frontmatter_and_content():
    result = generate_skill(agent(), lambda: [good_tool()], mcp_allowlist={"search_academic_papers"})
    assert result["skill_markdown"].startswith('---\nname: "dba_literature_researcher"\ndescription:')
    assert "输入契约" in result["skill_markdown"] and "课程AI政策" in result["skill_markdown"]
    assert result["mcp_bindings"] == [{"name": "search_academic_papers", "status": "READY"}]
    assert result["mcp_ready"] is True


def test_no_tools_needed_is_ready():
    result = generate_skill(agent(required_mcp_tools=[]), lambda: [])
    assert result["mcp_ready"] is True


def test_missing_description_rejected():
    item = agent()
    del item["description"]
    with pytest.raises(ValueError):
        generate_skill(item, lambda: [])


def test_injected_discovery_and_dangerous_tool_blocked():
    for changes in ({"account_access": True}, {"side_effects": True}):
        result = generate_skill(agent(), lambda changes=changes: [good_tool(**changes)], mcp_allowlist={"search_academic_papers"})
        assert result["mcp_bindings"][0]["status"] == "BLOCKED"


def test_missing_tool_marked_missing():
    result = generate_skill(agent(), lambda: [], mcp_allowlist={"search_academic_papers"})
    assert result["mcp_bindings"][0]["status"] == "MISSING"


def test_non_allowlisted_tool_blocked_and_discovery_error_propagates():
    assert generate_skill(agent(), lambda: [good_tool()])["mcp_bindings"][0]["status"] == "BLOCKED"
    error = RuntimeError("offline")
    def fail():
        raise error
    with pytest.raises(RuntimeError) as caught:
        generate_skill(agent(), fail)
    assert caught.value is error


def test_invalid_domain_and_field_type_rejected():
    with pytest.raises(ValueError):
        generate_skill(agent(domain_id="unknown"), lambda: [])
    with pytest.raises(ValueError):
        generate_skill(agent(workflow="检索"), lambda: [])


def test_five_lines_forbids_signals_and_execution():
    result = generate_skill(agent(domain_id="five_lines"), lambda: [])
    assert "禁止" in result["skill_markdown"] and "交易信号" in result["skill_markdown"] and "执行交易" in result["skill_markdown"]
