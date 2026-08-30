"""Generate deterministic dependency and license evidence for a release candidate."""

from __future__ import annotations

import json
import tomllib
from collections.abc import Iterable
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SBOM_PATH = ROOT / "sbom.json"
LICENSE_PATH = ROOT / "license_summary.json"


def _license_name(license_text: str | None, classifiers: Iterable[str]) -> str:
    """Return a compact declared license without copying arbitrary license bodies."""
    for classifier in classifiers:
        if classifier.startswith("License :: "):
            return classifier.rsplit(" :: ", 1)[-1]

    declared = " ".join((license_text or "").split())
    if not declared:
        return "Unknown"
    return declared if len(declared) <= 120 else "Declared license (see package metadata)"


def _project_version() -> str:
    with (ROOT / "pyproject.toml").open("rb") as handle:
        return str(tomllib.load(handle)["project"]["version"])


def build_reports(
    distributions: Iterable[metadata.Distribution] | None = None,
) -> tuple[dict[str, object], dict[str, list[str]]]:
    """Build sorted CycloneDX-style and license-summary reports."""
    installed = distributions if distributions is not None else metadata.distributions()
    components: list[dict[str, str]] = []
    for distribution in installed:
        package_name = distribution.metadata.get("Name")
        if not package_name:
            continue
        license_value = _license_name(
            distribution.metadata.get("License"),
            distribution.metadata.get_all("Classifier") or [],
        )
        components.append(
            {
                "name": package_name,
                "version": distribution.version,
                "license": license_value,
                "summary": distribution.metadata.get("Summary", ""),
            }
        )

    components.sort(key=lambda component: (component["name"].casefold(), component["version"]))
    license_summary: dict[str, list[str]] = {}
    for component in components:
        license_summary.setdefault(component["license"], []).append(component["name"])
    for package_names in license_summary.values():
        package_names.sort(key=str.casefold)

    sbom: dict[str, object] = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": "urn:uuid:automail-release-sbom",
        "version": 1,
        "metadata": {
            "component": {
                "name": "AutoMail",
                "version": _project_version(),
                "type": "application",
            }
        },
        "components": components,
    }
    return sbom, license_summary


def write_reports() -> None:
    sbom, license_summary = build_reports()
    SBOM_PATH.write_text(json.dumps(sbom, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    LICENSE_PATH.write_text(
        json.dumps(license_summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"wrote {SBOM_PATH}")
    print(f"wrote {LICENSE_PATH}")


if __name__ == "__main__":
    write_reports()
