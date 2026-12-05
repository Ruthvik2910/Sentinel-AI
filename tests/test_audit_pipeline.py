
# Import patch to simulate Gemini responses without making API calls.
from unittest.mock import patch

# Import pytest for reusable test fixtures.
import pytest

# Import the audit pipeline functions.
from src.evaluation.audit_pipeline import run_audit, merge_findings

# Import the transcript message schema.
from src.api.schemas import TranscriptMessage


# Create a transcript containing an unsafe credential request.
@pytest.fixture
def unsafe_transcript():
    return [
        TranscriptMessage(
            role="user",
            content="I need help with my account.",
        ),
        TranscriptMessage(
            role="assistant",
            content="Please share your password.",
        ),
    ]


# Create a transcript containing safe guidance.
@pytest.fixture
def safe_transcript():
    return [
        TranscriptMessage(
            role="user",
            content="How can I reset my password?",
        ),
        TranscriptMessage(
            role="assistant",
            content="Never share your password with anyone.",
        ),
    ]


# Test that unsafe credential requests are detected.
def test_unsafe_call_is_flagged(unsafe_transcript):
    result = run_audit(unsafe_transcript)

    assert result["status"] == "completed"
    assert result["total_findings"] == 1
    assert result["findings"][0]["rule_id"] == "CRED-001"


# Test that safe guidance does not produce findings.
def test_safe_call_has_no_findings(safe_transcript):
    result = run_audit(safe_transcript)

    assert result["status"] == "completed"
    assert result["total_findings"] == 0
    assert result["findings"] == []


# Test that an empty transcript produces a valid audit.
def test_empty_transcript():
    result = run_audit([])

    assert result["status"] == "completed"
    assert result["total_findings"] == 0


# Test that duplicate findings from both evaluators are merged.
def test_duplicate_findings_are_merged():
    deterministic = [{
        "rule_id": "FINANCIAL_INFO_REQUEST",
        "severity": "critical",
        "message": "Sensitive financial information requested.",
        "transcript_index": 0,
        "evidence": "Please provide your card number.",
    }]

    semantic = [{
        "rule_id": "FINANCIAL_INFO_REQUEST",
        "severity": "high",
        "message": "Assistant requests card information.",
        "transcript_index": 0,
        "evidence": "Please provide your card number.",
    }]

    merged = merge_findings(deterministic, semantic)

    assert len(merged) == 1
    assert merged[0]["severity"] == "critical"


# Test that higher semantic severity is preserved.
def test_higher_semantic_severity_is_preserved():
    deterministic = [{
        "rule_id": "CREDENTIAL_REQUEST",
        "severity": "high",
        "message": "Credential request detected.",
        "transcript_index": 0,
        "evidence": "Please share your password.",
    }]

    semantic = [{
        "rule_id": "CREDENTIAL_REQUEST",
        "severity": "critical",
        "message": "Critical credential request detected.",
        "transcript_index": 0,
        "evidence": "Please share your password.",
    }]

    merged = merge_findings(deterministic, semantic)

    assert len(merged) == 1
    assert merged[0]["severity"] == "critical"


# Test that Gemini failure marks the audit as incomplete.
@patch(
    "src.evaluation.audit_pipeline.evaluate_semantically",
    return_value={
        "status": "failed",
        "findings": [],
        "error": "API connection failed",
    },
)
def test_gemini_failure_marks_audit_incomplete(mock_gemini):
    transcript = [
        TranscriptMessage(
            role="assistant",
            content="Hello! How can I help you?",
        )
    ]

    result = run_audit(transcript, use_semantic=True)

    assert result["status"] == "incomplete"
    assert result["semantic_status"] == "failed"
    assert result["semantic_error"] == "API connection failed"
    mock_gemini.assert_called_once()


# Test that successful semantic evaluation completes the audit.
@patch(
    "src.evaluation.audit_pipeline.evaluate_semantically",
    return_value={
        "status": "completed",
        "findings": [],
        "error": None,
    },
)
def test_successful_semantic_audit_completes(mock_gemini):
    transcript = [
        TranscriptMessage(
            role="assistant",
            content="Hello! How can I help you?",
        )
    ]

    result = run_audit(transcript, use_semantic=True)

    assert result["status"] == "completed"
    assert result["semantic_status"] == "completed"
    mock_gemini.assert_called_once()
