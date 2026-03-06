
import pytest
import asyncio
from corrigible_mcp.confidence import (
    with_confidence, ConfidenceConfig, ConfidenceLevel,
)


@with_confidence
async def mock_search_many(query: str) -> list[dict]:
    return [{"id": 1, "rel": 0.9}, {"id": 2, "rel": 0.8}]


@with_confidence
async def mock_search_empty(query: str) -> list:
    return []


@with_confidence(config=ConfidenceConfig(method_name="custom_vector"))
async def mock_search_with_scores(query: str) -> dict:
    return {
        "result": [{"id": 1}],
        "_relevance_scores": [0.95, 0.88, 0.72],
    }


@with_confidence
async def mock_search_precomputed(query: str) -> dict:
    """Tool that provides its own confidence — decorator should respect it."""
    return {
        "result": [{"id": 1}],
        "confidence": {"score": 0.99, "level": "HIGH", "method": "exact_match"},
    }


@pytest.mark.asyncio
async def test_basic_list_result():
    r = await mock_search_many("test")
    assert "result" in r
    assert "confidence" in r
    assert r["confidence"]["score"] > 0
    assert r["confidence"]["level"] in ("HIGH", "MODERATE", "LOW", "UNKNOWN")


@pytest.mark.asyncio
async def test_empty_results_low_confidence():
    r = await mock_search_empty("test")
    assert r["confidence"]["score"] <= 0.2
    assert r["confidence"]["level"] == "LOW"


@pytest.mark.asyncio
async def test_relevance_scores_boost_confidence():
    r = await mock_search_with_scores("test")
    assert r["confidence"]["score"] > 0.5
    assert r["confidence"]["method"] == "custom_vector"
    assert "0.95" in r["confidence"]["basis"]


@pytest.mark.asyncio
async def test_precomputed_confidence_passthrough():
    r = await mock_search_precomputed("test")
    assert r["confidence"]["score"] == 0.99
    assert r["confidence"]["method"] == "exact_match"
