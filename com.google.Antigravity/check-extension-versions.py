#!/usr/bin/env python3
"""Check that the manifest's add-extensions versions match the runtime.

An extension is only mounted when its branch equals the `version:` its extension
point declares, and a mismatch is silent: the build passes, the app starts, and
the extension is simply absent -- or, for an auto-downloaded one, comes from a
branch built against a different SDK. Renovate bumps these versions together
with the runtime; this is the check that they did move together.

The expected branch is read from the runtime rather than assumed to equal
runtime-version: it is the version of the runtime's own
org.freedesktop.Sdk.Extension point, which is the freedesktop-sdk branch the
runtime is built on. For org.freedesktop.Sdk that is its own branch; for
org.gnome.Sdk it is not (GNOME 51 is built on 26.08).

An extension the app downloads by itself must also be published on Flathub for
that branch. Extension points with subdirectories (com.visualstudio.code.tool)
name a family rather than one ref, and are opt-in, so there is nothing to look
up for them.

Needs flatpak with a `flathub` remote, and PyYAML; CI runs it in the build
container, which has both.
"""

from __future__ import annotations

import configparser
import subprocess
import sys
from pathlib import Path

try:
    import yaml
except ModuleNotFoundError:
    sys.exit(f"Error: PyYAML is required but is not available to {sys.executable}.")

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / f"{HERE.name}.yaml"
SDK_EXTENSION_POINT = "Extension org.freedesktop.Sdk.Extension"


def flatpak(*args: str) -> str | None:
    result = subprocess.run(["flatpak", *args], capture_output=True, text=True)
    return result.stdout if result.returncode == 0 else None


def runtime_metadata(ref: str) -> str:
    """The runtime's metadata, from the installed copy or else from Flathub."""
    metadata = flatpak("info", "--show-metadata", ref) or flatpak(
        "remote-info", "--show-metadata", "flathub", ref
    )
    if metadata is None:
        sys.exit(f"Error: {ref} is neither installed nor on Flathub.")
    return metadata


def sdk_branch(runtime: str, runtime_version: str) -> str:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    parser.read_string(runtime_metadata(f"{runtime}//{runtime_version}"))
    if not parser.has_section(SDK_EXTENSION_POINT):
        sys.exit(
            f"Error: {runtime}//{runtime_version} has no org.freedesktop.Sdk.Extension"
            " point, so its freedesktop-sdk branch cannot be read from it."
        )
    # Without a version the extension point follows the runtime's own branch.
    return parser.get(SDK_EXTENSION_POINT, "version", fallback=runtime_version)


def main() -> int:
    manifest = yaml.safe_load(MANIFEST.read_text(encoding="utf-8"))
    runtime, runtime_version = manifest["runtime"], str(manifest["runtime-version"])
    expected = sdk_branch(runtime, runtime_version)
    print(f"{runtime}//{runtime_version} is built on freedesktop-sdk {expected}")

    errors = []
    for name, extension in manifest.get("add-extensions", {}).items():
        version = extension.get("version")
        if version != expected:
            errors.append(f"{name}: version is {version!r}, expected {expected!r}")
            continue
        if extension.get("subdirectories") or extension.get("no-autodownload"):
            print(f"{name}: {version}")
        elif flatpak("remote-info", "flathub", f"{name}//{version}") is None:
            errors.append(f"{name}//{version} is not published on Flathub")
        else:
            print(f"{name}: {version}, published on Flathub")

    for error in errors:
        print(f"::error file={MANIFEST.relative_to(HERE.parent)}::{error}", file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
