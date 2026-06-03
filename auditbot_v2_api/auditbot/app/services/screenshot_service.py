"""
app/services/screenshot_service.py — Screenshot Capture Service

Thin wrapper around core/screenshot_capture.py.
Gracefully no-ops if Pillow / the module is unavailable.
"""

import os
import sys
import logging
from config import SCREENSHOTS_DIR

AUDITBOT_PATH = r"C:\AuditBot"
log = logging.getLogger(__name__)


def take_screenshots(
    evidence        : list,
    cloud_provider  : str,
    service_type    : str,
    framework       : str = "",
    control_id      : str = "",
    auditor         : str = "AuditBot",
) -> list:
    """
    Capture silent cloud portal screenshots for each resource in evidence.
    Returns list of PNG file paths. Empty list on any failure.
    """
    os.makedirs(SCREENSHOTS_DIR, exist_ok=True)

    # Build resource list from evidence
    resources = _extract_resources(evidence, cloud_provider)
    if not resources:
        log.warning("No resources extracted from evidence for screenshots")
        return []

    try:
        _inject_path()
        from screenshot_capture import capture_and_compile

        pdf_path = capture_and_compile(
            resources      = resources,
            cloud          = cloud_provider,
            service_type   = service_type,
            framework      = framework,
            control_id     = control_id,
            auditor        = auditor,
            audit_data     = evidence,      # pass pre-fetched data → PDF == Excel
        )

        # Collect PNGs from screenshots dir
        pngs = [
            os.path.join(SCREENSHOTS_DIR, f)
            for f in os.listdir(SCREENSHOTS_DIR)
            if f.endswith(".png")
        ]
        log.info("Screenshots captured: %d PNG(s)", len(pngs))
        return sorted(pngs)

    except ImportError:
        log.debug("screenshot_capture not available — skipping screenshots")
        return []
    except Exception as exc:
        log.error("Screenshot error: %s", exc)
        return []


def _extract_resources(evidence: list, cloud_provider: str) -> list:
    """
    Build a deduplicated resource list from the evidence dicts.
    Handles Azure (vault_name / account_name), AWS (bucket_name / key_id), GCP.
    """
    seen      = set()
    resources = []

    for entry in evidence:
        # Try common resource name keys
        name = (
            entry.get("vault_name") or
            entry.get("account_name") or
            entry.get("bucket_name") or
            entry.get("key_id") or
            entry.get("Resource_Name") or
            entry.get("resource_name") or
            ""
        )
        if not name or name in seen:
            continue
        seen.add(name)

        if cloud_provider.lower() == "azure":
            resources.append({
                "vault_name"      : name,
                "resource_group"  : entry.get("resource_group", entry.get("Resource_Group", "")),
                "subscription_id" : entry.get("subscription_id", ""),
                "vault_uri"       : entry.get("vault_url", entry.get("Vault_URL", "")),
            })
        elif cloud_provider.lower() == "aws":
            resources.append({
                "key_id"      : entry.get("key_id", name),
                "bucket_name" : entry.get("bucket_name", name),
                "region"      : entry.get("region", "us-east-1"),
            })
        elif cloud_provider.lower() == "gcp":
            resources.append({
                "keyring_name" : name,
                "project_id"   : entry.get("project_id", ""),
            })

    return resources


def _inject_path():
    if AUDITBOT_PATH not in sys.path:
        sys.path.insert(0, AUDITBOT_PATH)
