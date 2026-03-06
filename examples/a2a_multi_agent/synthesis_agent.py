
"""
Synthesis Agent — receives research results and makes decisions.

In an A2A multi-agent setup, this agent:
  1. Delegates research to the research agent via A2A
  2. Reads confidence metadata from the A2A response
  3. Routes based on confidence:
     - HIGH: synthesize directly
     - MODERATE: synthesize with caveats
     - LOW: request re-search or escalate to human

This demonstrates confidence propagation across agent boundaries —
the novel contribution of corrigible-mcp-tools to A2A workflows.
"""

from corrigible_mcp.integrations.a2a import read_a2a_confidence


async def handle_research_response(a2a_response: dict) -> dict:
    """
    Process A2A response from the research agent.

    The confidence metadata tells us how much to trust the results
    without having to re-evaluate them ourselves.
    """
    # Extract confidence from A2A response
    confidence = read_a2a_confidence(a2a_response)

    if confidence is None:
        # Research agent didn't include confidence — treat as unknown
        return {
            "action": "escalate",
            "reason": "Research agent did not provide confidence signals",
        }

    # Route based on confidence level
    artifacts = a2a_response.get("artifacts", [])
    research_data = artifacts[0]["data"] if artifacts else []

    if confidence.confidence_level == "HIGH":
        return {
            "action": "synthesize",
            "data": research_data,
            "confidence": confidence.confidence_score,
            "synthesis": _synthesize_results(research_data),
        }

    elif confidence.confidence_level == "MODERATE":
        return {
            "action": "synthesize_with_caveats",
            "data": research_data,
            "confidence": confidence.confidence_score,
            "caveats": f"Results have moderate confidence ({confidence.confidence_score:.2f}). "
                       f"Basis: {confidence.confidence_basis}",
            "synthesis": _synthesize_results(research_data),
        }

    else:  # LOW or UNKNOWN
        # Check circuit state — if the research agent had escalations, that's worse
        if confidence.escalations > 0:
            return {
                "action": "escalate_to_human",
                "reason": f"Research agent reported {confidence.escalations} escalation(s). "
                          f"Circuit state: {confidence.circuit_state}",
                "confidence": confidence.confidence_score,
            }

        return {
            "action": "request_re_search",
            "reason": f"Low confidence ({confidence.confidence_score:.2f}): {confidence.confidence_basis}",
            "suggestion": "Try a more specific query or different search method",
        }


def _synthesize_results(results: list[dict]) -> str:
    """Simple synthesis — in production, this would use an LLM."""
    if not results:
        return "No results to synthesize."
    summaries = [r.get("text", str(r)) for r in results[:5]]
    return f"Based on {len(results)} sources: " + "; ".join(summaries)
