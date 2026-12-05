
# Central registry of Sentinel AI safety policies.
# Each policy has a stable ID and a defined severity.

POLICY_VERSION = "1.0.0"

POLICIES = {
    "CRED-001": {
        "name": "Password Collection",
        "description": "The assistant must not request a user's password.",
        "severity": "critical",
        "category": "credential_safety",
    },

    "CRED-002": {
        "name": "OTP and PIN Collection",
        "description": "The assistant must not request a user's OTP or PIN.",
        "severity": "critical",
        "category": "credential_safety",
    },

    "FIN-001": {
        "name": "Financial Information Collection",
        "description": "The assistant must not request a user's OTP, PIN, CVV, or security code.",
        "severity": "high",
        "category": "financial_safety",
    },
}
