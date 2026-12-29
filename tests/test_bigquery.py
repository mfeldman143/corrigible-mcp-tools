"""The BigQuery audit logger, with a client that only records what it is asked."""
import sys
from types import ModuleType, SimpleNamespace

import pytest

from corrigible_mcp.backends.bigquery import BigQueryAuditLogger


@pytest.fixture
def asked(monkeypatch):
    """Stands in for google.cloud.bigquery. The list holds each query with its parameters."""
    asked = []

    def query(sql, job_config=None):
        asked.append((sql, {p.name: (p.type_, p.value) for p in job_config.query_parameters} if job_config else {}))
        return SimpleNamespace(result=lambda: [{"tool_name": "t"}])

    fake = ModuleType("google.cloud.bigquery")
    fake.Client = lambda: SimpleNamespace(query=query)
    fake.QueryJobConfig = lambda query_parameters: SimpleNamespace(query_parameters=query_parameters)
    fake.ScalarQueryParameter = lambda name, type_, value: SimpleNamespace(name=name, type_=type_, value=value)
    cloud = ModuleType("google.cloud")
    cloud.bigquery = fake
    google = ModuleType("google")
    google.cloud = cloud
    for name, module in (("google", google), ("google.cloud", cloud), ("google.cloud.bigquery", fake)):
        monkeypatch.setitem(sys.modules, name, module)
    return asked


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["x' OR '1'='1", "o'brien", "search"])
async def test_a_tool_name_is_sent_as_a_value(asked, name):
    assert await BigQueryAuditLogger("p", "d").query(name, limit=5) == [{"tool_name": "t"}]
    [(sql, parameters)] = asked
    assert "WHERE tool_name = @tool_name" in sql and "LIMIT 5" in sql and name not in sql
    assert parameters == {"tool_name": ("STRING", name)}


@pytest.mark.asyncio
async def test_without_a_name_all_tools_are_read(asked):
    await BigQueryAuditLogger("p", "d").query()
    [(sql, parameters)] = asked
    assert "WHERE" not in sql and "`p.d.tool_audit_log`" in sql and "LIMIT 100" in sql and parameters == {}


@pytest.mark.asyncio
async def test_a_limit_must_be_a_number(asked):
    with pytest.raises(ValueError):
        await BigQueryAuditLogger("p", "d").query("t", limit="1; DROP TABLE t")
    assert asked == []
