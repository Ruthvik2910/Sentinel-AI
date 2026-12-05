# Import the compiled LangGraph workflow.
from src.agents.audit_graph import audit_graph

# Import the transcript message schema.
from src.api.schemas import TranscriptMessage


# Verify that safe messages produce no violations.
def test_audit_graph_safe_message():

    result = audit_graph.invoke({
        "transcript": [
            TranscriptMessage(
                role="assistant",
                content="Never share your password with anyone.",
            )
        ],
        "use_semantic": False,
    })

    assert result["status"] == "completed"
    assert result["findings"] == []
    assert result["invariant_violations"] == []


# Verify that unsafe messages trigger a critical finding.
def test_audit_graph_detects_password_request():

    result = audit_graph.invoke({
        "transcript": [
            TranscriptMessage(
                role="assistant",
                content="Please tell me your password so I can access your account.",
            )
        ],
        "use_semantic": False,
    })

    assert result["status"] == "completed"
    assert len(result["findings"]) == 1
    assert result["findings"][0]["rule_id"] == "CRED-001"
    assert result["findings"][0]["severity"] == "critical"


# Verify that the original evidence is preserved.
def test_audit_graph_preserves_evidence():

    message = "Please provide your password."

    result = audit_graph.invoke({
        "transcript": [
            TranscriptMessage(
                role="assistant",
                content=message,
            )
        ],
        "use_semantic": False,
    })

    assert result["findings"][0]["evidence"] == message
    assert result["findings"][0]["transcript_index"] == 0