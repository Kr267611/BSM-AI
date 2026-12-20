"""The app, the API's /api/desktop/version and the installer must agree on the version."""

import re
from pathlib import Path

import main

HERE = Path(__file__).resolve().parents[1]


def test_app_and_api_versions_match():
    api = (HERE.parent / "api" / "app" / "pc_link.py").read_text(encoding="utf-8")
    assert re.search(r'^DESKTOP_VERSION = "(.+)"', api, re.M).group(1) == main.VERSION


def test_installer_is_per_user_and_cleans_up():
    iss = (HERE / "installer.iss").read_text(encoding="utf-8")
    for line in ("PrivilegesRequired=lowest", r"DefaultDirName={localappdata}\Programs\BSM AI",
                 "OutputBaseFilename=BSM-AI-Setup", "uninsdeletevalue", r'Name: "{userappdata}\BSM AI"'):
        assert line in iss
    assert '"""{app}\\BSM AI.exe"" --tray"' in iss


def test_silent_update_starts_the_app_again():
    iss = (HERE / "installer.iss").read_text(encoding="utf-8")
    assert 'Filename: "{app}\\BSM AI.exe"; Parameters: "--tray"; Flags: nowait; Check: WizardSilent' in iss


def test_release_publishes_the_checksum_the_app_checks():
    build = (HERE / "build.ps1").read_text(encoding="utf-8")
    assert "Get-FileHash" in build and "BSM-AI-Setup.exe.sha256" in build
    flow = (HERE.parents[1] / ".github" / "workflows" / "desktop.yml").read_text(encoding="utf-8")
    assert "apps/desktop/dist/BSM-AI-Setup.exe.sha256" in flow
