
"""
BigQuery audit logger — production-grade audit trail.

Writes audit entries to a BigQuery table via streaming inserts.

Table schema (create this in your dataset):

    CREATE TABLE IF NOT EXISTS `{project}.{dataset}.tool_audit_log` (
        entry_id STRING NOT NULL,
        tool_name STRING NOT NULL,
        timestamp TIMESTAMP NOT NULL,
        args_summary JSON,
        result_summary JSON,
        elapsed_ms FLOAT64,
        success BOOL,
        error STRING,
        alternatives JSON,
        chosen_method STRING,
        choice_rationale STRING,
        confidence_score FLOAT64,
        circuit_state STRING,
        consequence_level STRING,
        parent_call_id STRING,
        session_id STRING
    )
    PARTITION BY DATE(timestamp);
"""

import json
from typing import Optional

from corrigible_mcp.core.audit import AuditLogger, AuditEntry


class BigQueryAuditLogger(AuditLogger):
    """
    Production logger — writes audit entries to a BigQuery table.
    """

    def __init__(self, project: str, dataset: str, table: str = "tool_audit_log"):
        self.table_ref = f"{project}.{dataset}.{table}"
        self._client = None

    def _get_client(self):
        if self._client is None:
            from google.cloud import bigquery
            self._client = bigquery.Client()
        return self._client

    async def log(self, entry: AuditEntry) -> None:
        client = self._get_client()
        rows = [entry.to_dict()]
        # Add result_summary separately (may need JSON serialization)
        rows[0]["result_summary"] = json.dumps(entry.result_summary, default=str)
        rows[0]["args_summary"] = json.dumps(entry.args_summary, default=str)
        if entry.alternatives:
            rows[0]["alternatives"] = json.dumps(rows[0].get("alternatives", []))
        errors = client.insert_rows_json(self.table_ref, rows)
        if errors:
            raise RuntimeError(f"BigQuery audit insert failed: {errors}")

    async def query(self, tool_name: Optional[str] = None, limit: int = 100) -> list[AuditEntry]:
        from google.cloud import bigquery

        client = self._get_client()
        # Values go as parameters, never into the text: a tool name may come from outside
        where = "WHERE tool_name = @tool_name" if tool_name else ""
        values = [bigquery.ScalarQueryParameter("tool_name", "STRING", tool_name)] if tool_name else []
        sql = f"""
            SELECT * FROM `{self.table_ref}`
            {where}
            ORDER BY timestamp DESC
            LIMIT {int(limit)}
        """
        config = bigquery.QueryJobConfig(query_parameters=values)
        results = client.query(sql, job_config=config).result()
        # Simplified — production code would hydrate full AuditEntry objects
        return [dict(row) for row in results]
