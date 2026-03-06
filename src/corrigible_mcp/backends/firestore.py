
"""
Firestore audit logger — lightweight, local-first audit trail.

Better fit than BigQuery for:
  - ADK agents in development
  - Local/on-device deployments (LocalCowork)
  - Vertex AI Agent Engine with Firestore session state
  - Quick iteration where BigQuery overhead isn't justified

Collection structure:
    tool_audit_log/
      {entry_id}/
        tool_name: str
        timestamp: datetime
        args_summary: map
        result_summary: map
        elapsed_ms: float
        success: bool
        alternatives: array
        chosen_method: str
        confidence_score: float
        ...
"""

from typing import Optional

from corrigible_mcp.core.audit import AuditLogger, AuditEntry


class FirestoreAuditLogger(AuditLogger):
    """
    Writes audit entries to a Firestore collection.

    Lazy-loads the Firestore client on first use so the module
    can be imported without google-cloud-firestore installed.
    """

    def __init__(
        self,
        project: str,
        collection: str = "tool_audit_log",
        database: str = "(default)",
    ):
        self.project = project
        self.collection = collection
        self.database = database
        self._client = None

    def _get_client(self):
        if self._client is None:
            from google.cloud import firestore
            self._client = firestore.AsyncClient(
                project=self.project,
                database=self.database,
            )
        return self._client

    async def log(self, entry: AuditEntry) -> None:
        client = self._get_client()
        doc_ref = client.collection(self.collection).document(entry.entry_id)
        await doc_ref.set(entry.to_dict())

    async def query(
        self,
        tool_name: Optional[str] = None,
        limit: int = 100,
    ) -> list[AuditEntry]:
        client = self._get_client()
        query = client.collection(self.collection)
        if tool_name:
            query = query.where("tool_name", "==", tool_name)
        query = query.order_by("timestamp", direction="DESCENDING").limit(limit)
        docs = await query.get()
        return [doc.to_dict() for doc in docs]
