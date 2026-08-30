from scripts.generate_sbom import _license_name


def test_license_name_prefers_a_short_license_classifier() -> None:
    assert (
        _license_name(
            "a long license body",
            ["License :: OSI Approved :: Apache Software License"],
        )
        == "Apache Software License"
    )


def test_license_name_reports_unknown_metadata() -> None:
    assert _license_name("", []) == "Unknown"
