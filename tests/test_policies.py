
# Import the policy registry and validator.
from src.policies.policy_definitions import POLICIES, POLICY_VERSION
from src.policies.policy_validator import validate_policy_registry


# Verify that the actual policy registry is valid.
def test_default_policy_registry_is_valid():
    assert validate_policy_registry() == []


# Verify that an empty policy registry is accepted.
def test_empty_policy_registry_is_valid():
    assert validate_policy_registry({}) == []


# Verify that an invalid severity is rejected.
def test_invalid_severity_is_rejected():
    policies = {
        "TEST-001": {
            "name": "Test Policy",
            "description": "Test description",
            "severity": "urgent",
            "category": "test",
        }
    }

    errors = validate_policy_registry(policies)

    assert any("invalid severity" in error for error in errors)


# Verify that missing policy fields are detected.
def test_missing_required_field_is_rejected():
    policies = {
        "TEST-001": {
            "name": "Test Policy",
            "severity": "high",
            "category": "test",
        }
    }

    errors = validate_policy_registry(policies)

    assert any("missing required field 'description'" in error for error in errors)


# Verify that empty policy descriptions are rejected.
def test_empty_description_is_rejected():
    policies = {
        "TEST-001": {
            "name": "Test Policy",
            "description": " ",
            "severity": "high",
            "category": "test",
        }
    }

    errors = validate_policy_registry(policies)

    assert any("'description' must be a non-empty string" in error for error in errors)


# Verify that invalid policy versions are rejected.
def test_empty_policy_version_is_rejected():
    errors = validate_policy_registry(POLICIES, "")

    assert any("Policy version" in error for error in errors)


# Verify that a non-dictionary policy registry is rejected.
def test_non_dictionary_registry_is_rejected():
    errors = validate_policy_registry([])

    assert any("Policy registry must be a dictionary" in error for error in errors)
