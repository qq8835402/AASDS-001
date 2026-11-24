import pytest

from scripts.knowledge_retriever import retrieve_knowledge


def record(domain="five_lines", knowledge_id="FL-K-001"):
    return {
        "domain_id": domain,
        "knowledge_id": knowledge_id,
        "title": "30均线法则",
        "content": "依赖来源的知识内容",
        "source_refs": [{"source_id": "FL-BOOK-04", "locator": "PDF p051"}],
        "trust_level": "A",
        "status": "PASS",
        "limitations": [],
    }


def test_returns_candidates_in_service_order_with_rank():
    candidates = [record(knowledge_id="FL-K-001"), record(knowledge_id="FL-K-002")]
    result = retrieve_knowledge("five_lines", "30均线 生命线", lambda *_: candidates)
    assert [item["retrieval_rank"] for item in result] == [1, 2]
    assert [item["knowledge_id"] for item in result] == ["FL-K-001", "FL-K-002"]


def test_limit_one_returns_one_candidate():
    result = retrieve_knowledge("five_lines", "query", lambda *_: [record()], limit=1)
    assert len(result) == 1


def test_empty_query_rejected():
    with pytest.raises(ValueError):
        retrieve_knowledge("five_lines", "  ", lambda *_: [])


def test_injected_offline_callback_and_empty_result():
    assert retrieve_knowledge("five_lines", "query", lambda *_: []) == []


def test_cross_domain_result_rejected():
    with pytest.raises(ValueError, match="another domain"):
        retrieve_knowledge("dba", "query", lambda *_: [record()])


def test_bad_callback_and_limit_rejected():
    with pytest.raises(TypeError):
        retrieve_knowledge("five_lines", "query", None)
    with pytest.raises(ValueError):
        retrieve_knowledge("five_lines", "query", lambda *_: [], limit=21)


def test_callback_exception_propagates_unchanged():
    error = RuntimeError("offline service failure")

    def fail(*_):
        raise error

    with pytest.raises(RuntimeError) as caught:
        retrieve_knowledge("five_lines", "query", fail)
    assert caught.value is error
