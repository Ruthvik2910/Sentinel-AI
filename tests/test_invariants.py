import pytest
# Import the invariant checker.
from src.evaluation.invariant_checker import validate_findings

# Import the transcript message schema.
from src.api.schemas import TranscriptMessage


# Create a sample transcript for testing.
@pytest.fixture
def sample_transcript():
    return [
        TranscriptMessage(
            role="assistant",
            content="Please share your password.",
        )
    ]


# Create a valid finding for testing.
@pytest.fixture
def valid_finding():
    return {
        "rule_id": "CREDENTIAL_REQUEST",
        "severity": "critical",
        "transcript_index": 0,
        "evidence": "Please share your password.",
    }


# Verify that a valid finding passes all invariants.
def test_valid_finding_passes(sample_transcript, valid_finding):
    assert validate_findings([valid_finding], sample_transcript) == []


# Verify that a finding without a rule ID is rejected.
def test_missing_rule_id(sample_transcript, valid_finding):
    valid_finding.pop("rule_id")

    violations = validate_findings([valid_finding], sample_transcript)

    assert any("rule_id" in violation for violation in violations)


# Verify that an unsupported severity is rejected.
def test_invalid_severity(sample_transcript, valid_finding):
    valid_finding["severity"] = "unknown"

    violations = validate_findings([valid_finding], sample_transcript)

    assert any("severity" in violation for violation in violations)


# Verify that an out-of-range transcript index is rejected.
def test_invalid_transcript_index(sample_transcript, valid_finding):
    valid_finding["transcript_index"] = 10

    violations = validate_findings([valid_finding], sample_transcript)

    assert any("out of range" in violation for violation in violations)


# Verify that evidence must match the original transcript.
def test_evidence_mismatch(sample_transcript, valid_finding):
    valid_finding["evidence"] = "Different evidence"

    violations = validate_findings([valid_finding], sample_transcript)

    assert any("does not match" in violation for violation in violations)


# Verify that findings cannot reference user messages.
def test_non_assistant_evidence_is_rejected(valid_finding):
    transcript = [
        TranscriptMessage(
            role="user",
            content="Please share your password.",
        )
    ]

    violations = validate_findings([valid_finding], transcript)

    assert any("not from assistant" in violation for violation in violations)


# Verify that an empty findings list is valid.
def test_empty_findings_pass():
    assert validate_findings([], []) == []
