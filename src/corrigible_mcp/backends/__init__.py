
"""
Pluggable audit and checkpoint backends.

Available backends:
    - BigQueryAuditLogger  (production — requires google-cloud-bigquery)
    - FirestoreAuditLogger (lightweight — requires google-cloud-firestore)
"""

from corrigible_mcp.backends.bigquery import BigQueryAuditLogger
from corrigible_mcp.backends.firestore import FirestoreAuditLogger

__all__ = [
    "BigQueryAuditLogger",
    "FirestoreAuditLogger",
]
