"""Domain-isolated retrieval adapter; external retrieval is dependency injected."""
from collections.abc import Callable
from typing import Any

from scripts.knowledge_contract import validate_knowledge_records


def retrieve_knowledge(
    domain_id: str,
    query: str,
    retrieve_candidates: Callable[[str, str], list[dict[str, Any]]],
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Retrieve, validate, and rank candidates from an injected retrieval service."""
    if not isinstance(retrieve_candidates, Callable):
        raise TypeError("retrieve_candidates must be callable")
    if not isinstance(query, str) or not query.strip():
        raise ValueError("query must be non-empty")
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 20:
        raise ValueError("limit must be an integer from 1 to 20")

    candidates = retrieve_candidates(domain_id, query)
    if not isinstance(candidates, list):
        raise ValueError("retrieval service must return a list")
    for index, item in enumerate(candidates):
        if not isinstance(item, dict):
            raise ValueError(f"candidates[{index}] must be a dict")
        if item.get("domain_id") != domain_id:
            raise ValueError(f"candidate {index} belongs to another domain")
    validate_knowledge_records(candidates)

    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in candidates:
        knowledge_id = item["knowledge_id"]
        if knowledge_id in seen:
            continue
        seen.add(knowledge_id)
        ranked = dict(item)
        ranked["retrieval_rank"] = len(result) + 1
        result.append(ranked)
        if len(result) == limit:
            break
    return result
