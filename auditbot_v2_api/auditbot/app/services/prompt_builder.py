"""
app/services/prompt_builder.py — Structured Prompt Builder

Converts control form inputs into a rich, detailed prompt for Groq.
The better the prompt, the better the generated audit script.
"""

from config import AUDITOR_NAME, ORGANIZATION_NAME


# ── Per-cloud boilerplate injected into every prompt ───────────────────────

_CLOUD_NOTES = {
    "Azure": """
AZURE REQUIREMENTS:
- Authentication : DefaultAzureCredential() from azure.identity (uses existing az login session)
- Subscriptions : discover via azure.mgmt.subscription.SubscriptionClient
- Key Vault     : azure.mgmt.keyvault + azure.keyvault.keys + azure.keyvault.secrets
- Storage       : azure.mgmt.storage.StorageManagementClient
- SQL           : azure.mgmt.sql.SqlManagementClient
- Compute / VM  : azure.mgmt.compute.ComputeManagementClient
- Network       : azure.mgmt.network.NetworkManagementClient
- Monitor / Diag: azure.mgmt.monitor.MonitorManagementClient
- All imports inside try/except ImportError blocks.
""",
    "AWS": """
AWS REQUIREMENTS:
- Authentication : boto3.Session() (uses aws configure / IAM role / SSO already configured)
- KMS keys      : boto3 kms client — list_keys(), describe_key(), get_key_rotation_status()
- S3 buckets    : s3.list_buckets(), get_bucket_encryption(), get_bucket_versioning()
- IAM           : iam.get_account_password_policy(), list_users(), list_mfa_devices()
- CloudTrail    : cloudtrail.describe_trails(), get_trail_status()
- GuardDuty     : guardduty.list_detectors(), get_detector()
- Multi-region  : iterate ec2.describe_regions() to cover every region.
""",
    "GCP": """
GCP REQUIREMENTS:
- Authentication : google.auth.default() (uses gcloud auth application-default login)
- KMS           : google.cloud.kms_v1.KeyManagementServiceClient
- Storage       : google.cloud.storage.Client
- IAM           : google.oauth2 + Resource Manager API
- Logging       : google.cloud.logging_v2.Client
- Use project_id returned by google.auth.default().
""",
}

# ── Per-domain hints to guide script structure ─────────────────────────────

_DOMAIN_HINTS = {
    "Access Control"       : "Check access policies, RBAC assignments, MFA, least-privilege.",
    "Encryption"           : "Check encryption-at-rest, encryption-in-transit, key rotation, TLS versions.",
    "Logging & Monitoring" : "Check diagnostic settings, audit logs, log retention, alerting.",
    "Network Security"     : "Check NSGs, firewall rules, private endpoints, public exposure.",
    "Data Protection"      : "Check soft delete, purge protection, backup policies, retention.",
    "Identity"             : "Check service principals, managed identities, privileged roles.",
    "Vulnerability Mgmt"   : "Check patch compliance, security center findings, scan results.",
    "Incident Response"    : "Check alert policies, runbooks, SIEM integration.",
}


def build_prompt(
    framework      : str,
    cloud_provider : str,
    control_id     : str,
    domain         : str,
    description    : str,
    extra_context  : str = "",
    service_type   : str = "",
) -> str:
    """
    Build a detailed, structured prompt for Groq to generate
    a production-ready Python audit script.
    """
    cloud_note  = _CLOUD_NOTES.get(cloud_provider, "")
    domain_hint = _DOMAIN_HINTS.get(domain, "")
    svc_hint    = f"\nService/Resource Type: {service_type}" if service_type else ""

    prompt = f"""
=== AUDITBOT SCRIPT GENERATION REQUEST ===

ORGANIZATION : {ORGANIZATION_NAME}
AUDITOR      : {AUDITOR_NAME}
FRAMEWORK    : {framework}
CLOUD        : {cloud_provider}
CONTROL ID   : {control_id}
DOMAIN       : {domain}{svc_hint}

CONTROL DESCRIPTION:
{description.strip()}

{f"ADDITIONAL CONTEXT:{chr(10)}{extra_context.strip()}" if extra_context.strip() else ""}

DOMAIN GUIDANCE:
{domain_hint}

{cloud_note}

SCRIPT REQUIREMENTS:
1. Auto-discover ALL {cloud_provider} resources relevant to this control.
   Never hardcode any resource name, subscription ID, or region.

2. For each resource, extract every attribute relevant to control {control_id}.
   Build a list of dicts named `evidence` where each dict has these keys:
   - Framework, Control_ID, Cloud, Resource_Type, Resource_Name
   - Resource_Group (Azure) or Region (AWS/GCP)
   - Attribute, Expected, Actual, Pass (PASS/FAIL/WARN)
   - Notes

3. Pass `evidence` to:
       from report_generator import generate_both_reports
       generate_both_reports(evidence, "{control_id} — {domain}")

4. Also call screenshot_capture.capture_and_compile() if available:
       AUDITBOT_PATH = r'C:\\AuditBot'
       if AUDITBOT_PATH not in sys.path:
           sys.path.insert(0, AUDITBOT_PATH)
       try:
           from screenshot_capture import capture_and_compile
           capture_and_compile(resources, '{cloud_provider}', '{domain}',
                               framework='{framework}', control_id='{control_id}',
                               audit_data=evidence)
       except ImportError:
           pass

5. Print progress with [OK] / [FAIL] / [WARN] prefixes. No emojis.

6. Handle every exception — a failure on one resource must NOT stop the rest.

7. The script must be complete and executable as-is on Windows with Python 3.11+.

Generate the Python script now:
""".strip()

    return prompt
