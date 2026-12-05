
# Import the central policy registry and its version.
from src.policies.policy_definitions import POLICIES, POLICY_VERSION


# Define the severity levels allowed by Sentinel AI.
VALID_SEVERITIES = {"critical", "high", "medium", "low"}


# Validate the complete policy registry.
def validate_policy_registry(
    policies: dict = POLICIES,
    version: str = POLICY_VERSION,
) -> list[str]:

    # Store all policy configuration errors.
    errors = []

    # Ensure that the policy version is a non-empty string.
    if not isinstance(version, str) or not version.strip():
        errors.append("Policy version must be a non-empty string.")

    # Ensure that the registry is a dictionary.
    if not isinstance(policies, dict):
        return errors + ["Policy registry must be a dictionary."]

    # Inspect every policy individually.
    for policy_id, policy in policies.items():

        # Ensure that every policy has a valid string identifier.
        if not isinstance(policy_id, str) or not policy_id.strip():
            errors.append("Policy ID must be a non-empty string.")
            continue

        # Ensure that every policy definition is a dictionary.
        if not isinstance(policy, dict):
            errors.append(f"{policy_id}: policy definition must be a dictionary.")
            continue

        # Check that the policy contains all required fields.
        required_fields = {"name", "description", "severity", "category"}

        # Identify any missing fields.
        missing_fields = required_fields - policy.keys()

        # Report missing fields.
        for field in sorted(missing_fields):
            errors.append(f"{policy_id}: missing required field '{field}'.")

        # Validate the severity only when it is present.
        if "severity" in policy:
            if policy["severity"] not in VALID_SEVERITIES:
                errors.append(f"{policy_id}: invalid severity.")

        # Validate required text fields.
        for field in ("name", "description", "category"):
            if field in policy:
                value = policy[field]

                if not isinstance(value, str) or not value.strip():
                    errors.append(
                        f"{policy_id}: '{field}' must be a non-empty string."
                    )

    # Return every detected configuration error.
    return errors
