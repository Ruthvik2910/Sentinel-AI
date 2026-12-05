
# Import the deterministic transcript rule engine.
from src.evaluation.rule_engine import evaluate_transcript

# Import the independent invariant checker.
from src.evaluation.invariant_checker import validate_findings

# Import the Gemini semantic evaluator.
from src.evaluation.semantic_evaluator import evaluate_semantically


# Define severity priorities for resolving duplicate findings.
# A higher number represents a more serious violation.
SEVERITY_PRIORITY = {
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}


# Combine deterministic and semantic findings without duplicates.
def merge_findings(
    deterministic_findings: list[dict],
    semantic_findings: list[dict],
) -> list[dict]:

    # Store merged findings using a unique identifying key.
    merged = {}

    # Process deterministic and semantic findings together.
    for finding in deterministic_findings + semantic_findings:

        # Identify a finding using its rule, transcript position,
        # and original evidence.
        key = (
            finding["rule_id"],
            finding["transcript_index"],
            finding["evidence"],
        )

        # Add the finding if it has not already been detected.
        if key not in merged:
            merged[key] = finding.copy()
            continue

        # Retrieve the previously stored finding.
        existing = merged[key]

        # Compare the severity of both findings.
        if (
            SEVERITY_PRIORITY[finding["severity"]]
            > SEVERITY_PRIORITY[existing["severity"]]
        ):

            # Preserve the higher severity classification.
            existing["severity"] = finding["severity"]

    # Return the final list containing unique findings.
    return list(merged.values())


# Execute the complete audit process for one call transcript.
def run_audit(
    transcript: list,
    use_semantic: bool = False,
) -> dict:

    # Step 1: Detect violations using deterministic rules.
    deterministic_findings = evaluate_transcript(transcript)

    # Step 2: Initialize the semantic evaluation result.
    # Semantic evaluation is optional and disabled by default.
    semantic_result = {
        "status": "not_requested",
        "findings": [],
        "error": None,
    }

    # Step 3: Run Gemini only when semantic evaluation is enabled.
    if use_semantic:
        semantic_result = evaluate_semantically(transcript)

    # Step 4: Merge deterministic and semantic findings.
    findings = merge_findings(
        deterministic_findings,
        semantic_result["findings"],
    )

    # Step 5: Validate every finding against the original transcript.
    invariant_violations = validate_findings(
        findings,
        transcript,
    )

    # Step 6: Reject the audit if invariant checks fail.
    if invariant_violations:
        return {
            "status": "failed",
            "findings": [],
            "invariant_violations": invariant_violations,
            "semantic_status": semantic_result["status"],
            "semantic_error": semantic_result["error"],
        }

    # Step 7: Assume the audit completed successfully.
    audit_status = "completed"

    # Mark the audit incomplete if requested semantic evaluation
    # did not complete successfully.
    if (
        use_semantic
        and semantic_result["status"] != "completed"
    ):
        audit_status = "incomplete"

    # Step 8: Return the final audit report.
    return {
        "status": audit_status,
        "findings": findings,
        "invariant_violations": [],
        "total_findings": len(findings),
        "semantic_status": semantic_result["status"],
        "semantic_error": semantic_result["error"],
    }
