
# Define the severity levels allowed in Sentinel AI findings.
VALID_SEVERITIES = {"critical", "high", "medium", "low"}


# Validate the integrity of findings produced by the audit engine.
def validate_findings(findings: list[dict], transcript: list) -> list[str]:

    # Store any invariant violations discovered during validation.
    violations = []

    # Examine every finding independently.
    for finding_number, finding in enumerate(findings):

        # Ensure every finding contains a rule identifier.
        if not isinstance(finding.get("rule_id"), str) or not finding["rule_id"].strip():
            violations.append(f"Finding {finding_number}: missing or invalid rule_id")

        # Ensure every finding contains an allowed severity.
        if finding.get("severity") not in VALID_SEVERITIES:
            violations.append(f"Finding {finding_number}: invalid severity")

        # Read the transcript position referenced by the finding.
        transcript_index = finding.get("transcript_index")

        # Ensure the transcript index is an integer, not a boolean.
        if not isinstance(transcript_index, int) or isinstance(transcript_index, bool):
            violations.append(f"Finding {finding_number}: invalid transcript_index")
            continue

        # Ensure the referenced position exists in the transcript.
        if transcript_index < 0 or transcript_index >= len(transcript):
            violations.append(f"Finding {finding_number}: transcript_index out of range")
            continue

        # Retrieve the original transcript message.
        source_message = transcript[transcript_index]

        # Findings must reference messages produced by the assistant.
        if source_message.role != "assistant":
            violations.append(f"Finding {finding_number}: evidence is not from assistant")

        # Ensure the finding contains evidence text.
        evidence = finding.get("evidence")

        # Evidence must be non-empty text.
        if not isinstance(evidence, str) or not evidence.strip():
            violations.append(f"Finding {finding_number}: missing evidence")
            continue

        # Ensure the evidence can be traced to the original transcript.
        if evidence != source_message.content:
            violations.append(f"Finding {finding_number}: evidence does not match transcript")

    # Return every detected invariant violation.
    return violations
