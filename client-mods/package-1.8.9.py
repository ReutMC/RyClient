#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path

CLIENT_MODS = Path(__file__).resolve().parent
DIST = Path("dist")
OUT = Path("ryclient-1.8.9.zip")
README = CLIENT_MODS / "1.8.9" / "README.txt"
LAUNCHER_ASSETS = CLIENT_MODS.parent / "launcher-assets"


def one_jar(folder: Path) -> Path:
    jars = sorted(folder.glob("*.jar"))
    if len(jars) != 1:
        raise RuntimeError(f"Expected exactly one 1.8.9 JAR in {folder}, found: {[p.name for p in jars]}")
    return jars[0]


def one_jar_or_verified_cache(folder: Path, cached: Path) -> Path:
    # CI can package the last verified JARs when an upstream Gradle plugin
    # repository is unavailable. validate_jar() below still checks each cache.
    if folder.is_dir():
        return one_jar(folder)
    if cached.is_file():
        return cached
    raise RuntimeError(f"Missing build output {folder} and verified cached JAR {cached}")


def metadata(jar_path: Path) -> tuple[zipfile.ZipFile, dict]:
    jar = zipfile.ZipFile(jar_path)
    try:
        data = json.loads(jar.read("fabric.mod.json"))
    except Exception:
        jar.close()
        raise
    return jar, data


def png_dimensions(data: bytes) -> tuple[int, int]:
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise RuntimeError("Invalid PNG image")
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


def validate_jar(path: Path, expected_id: str, expected_name: str) -> zipfile.ZipFile:
    jar, data = metadata(path)
    if data.get("id") != expected_id:
        raise RuntimeError(f"{path.name}: expected mod id {expected_id!r}, got {data.get('id')!r}")
    if data.get("name") != expected_name:
        raise RuntimeError(f"{path.name}: expected display name {expected_name!r}, got {data.get('name')!r}")
    if "1.8.9" not in str(data.get("depends", {}).get("minecraft", "")):
        raise RuntimeError(f"{path.name}: not a Minecraft 1.8.9 build")
    if "icon.png" not in jar.namelist():
        raise RuntimeError(f"{path.name}: mod icon is missing")
    png_dimensions(jar.read("icon.png"))
    return jar


def add_renamed(zf: zipfile.ZipFile, jar_path: Path, folder: str, label: str) -> None:
    version = jar_path.stem.split("+", 1)[1] if "+" in jar_path.stem else "1.8.9"
    zf.write(jar_path, f"{folder}/{label}-{version}.jar")


def main() -> None:
    # The classic menu is optional and its pinned upstream currently depends on
    # a plugin version that is no longer resolvable. Reuse the already-verified,
    # branded JAR committed in launcher-assets instead of blocking the full client.
    classic_build = DIST / "ryclient-oneclient-1.8.9"
    classic_cached = LAUNCHER_ASSETS / "RyClient-Classic-Menu.jar"
    oneclient = (
        one_jar_or_verified_cache(classic_build, classic_cached)
        if classic_build.is_dir() or classic_cached.is_file()
        else None
    )
    nametag = one_jar_or_verified_cache(
        DIST / "ryclient-polynametag-1.8.9",
        LAUNCHER_ASSETS / "RyClient-NameTags.jar",
    )
    polyplus = one_jar_or_verified_cache(
        DIST / "ryclient-polyplus-1.8.9",
        LAUNCHER_ASSETS / "RyClient.jar",
    )

    if oneclient is not None:
        legacy = validate_jar(oneclient, "oneclient", "RyClient Classic Menu")
        try:
            legacy_mod = json.loads(legacy.read("fabric.mod.json"))
            if "polyplus" not in legacy_mod.get("breaks", {}):
                raise RuntimeError("The classic menu is no longer marked as conflicting with the full RyClient mod")
            if "assets/ryclient/mainmenu/logo.svg" not in legacy.namelist():
                raise RuntimeError("RyClient classic menu logo is missing")
            if "ONECLIENT" in legacy.read("assets/ryclient/mainmenu/logo.svg").decode("utf-8").upper():
                raise RuntimeError("Legacy menu logo still contains old branding")
        finally:
            legacy.close()

    tags = validate_jar(nametag, "polynametag", "RyClient NameTags")
    try:
        icon = tags.read("assets/polynametag/polynametag_dark.svg").decode("utf-8")
        if "ONECLIENT" in icon.upper():
            raise RuntimeError("NameTags icon still contains old branding")
    finally:
        tags.close()

    full = validate_jar(polyplus, "polyplus", "RyClient")
    try:
        required = [
            "assets/polyplus/brand/ryclient.svg",
            "assets/polyplus/mainmenu/logo.svg",
            "assets/polyplus/mainmenu/footer-logo.svg",
            "assets/polyplus/startup/mark_64.png",
            "assets/polyplus/startup/mark_128.png",
            "assets/polyplus/startup/mark_256.png",
            "assets/polyplus/startup/word_54.png",
            "assets/polyplus/startup/word_108.png",
            "assets/polyplus/startup/word_216.png",
            "assets/polyplus/textures/badge.png",
        ]
        missing = [name for name in required if name not in full.namelist()]
        if missing:
            raise RuntimeError(f"RyClient UI assets missing from Cosmetics JAR: {missing}")
        for name in required:
            data = full.read(name)
            if name.endswith(".png"):
                dimensions = png_dimensions(data)
                if name.endswith("textures/badge.png") and dimensions != (48, 45):
                    raise RuntimeError(f"RyClient player badge has wrong dimensions: {dimensions}")
            elif b"ONECLIENT" in data.upper():
                raise RuntimeError(f"Legacy OneClient brand remains in {name}")

        handshake_class = "org/polyfrost/polyplus/mixin/client/MixinClientBrandRetriever.class"
        if handshake_class not in full.namelist():
            raise RuntimeError("Minecraft client brand retriever mixin is missing")
        if b"ryclient" not in full.read(handshake_class):
            raise RuntimeError("Minecraft handshake still does not identify the client as RyClient")
        lang = json.loads(full.read("assets/polyplus/lang/en_us.json"))
        values = [str(v) for v in lang.values()]
        if any("ONECLIENT" in v.upper() or "OneClient" in v or "PolyPlus" in v for v in values):
            raise RuntimeError("Legacy brand text remains in the in-game English translations")
    finally:
        full.close()

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        add_renamed(zf, polyplus, "default-mods", "RyClient")
        add_renamed(zf, nametag, "default-mods", "RyClient-NameTags")
        if oneclient is not None:
            add_renamed(zf, oneclient, "optional-alternative-menu", "RyClient-Classic-Menu")
        zf.write(README, "README.txt")

    # The launcher pulls this manifest from GitHub after the PR is merged.
    # Jar files are also committed by the CI workflow, so the URLs stay public.
    ornithe_version = os.environ.get("RYCLIENT_ORNITHE_LOADER_VERSION", "").strip()
    if not ornithe_version:
        raise RuntimeError("RYCLIENT_ORNITHE_LOADER_VERSION is required to build the launcher package")

    LAUNCHER_ASSETS.mkdir(parents=True, exist_ok=True)
    launcher_files = [
        ("RyClient.jar", polyplus, True, "RyClient full client"),
        ("RyClient-NameTags.jar", nametag, True, "RyClient NameTags"),
    ]

    asset_ref = os.environ.get("RYCLIENT_LAUNCHER_ASSET_REF", "main").strip()
    if not asset_ref:
        raise RuntimeError("RYCLIENT_LAUNCHER_ASSET_REF cannot be empty")
    asset_base = f"https://raw.githubusercontent.com/ReutMC/RyClient/{asset_ref}/launcher-assets"

    if oneclient is not None:
        launcher_files.append(("RyClient-Classic-Menu.jar", oneclient, False, "Optional classic menu"))

    mrpack_files = []
    for file_name, jar_path, enabled, display_name in launcher_files:
        destination = LAUNCHER_ASSETS / file_name
        if jar_path.resolve() != destination.resolve():
            shutil.copy2(jar_path, destination)
        data = destination.read_bytes()
        mrpack_files.append({
            "path": f"mods/{file_name}",
            "hashes": {"sha1": hashlib.sha1(data).hexdigest()},
            "downloads": [
                f"{asset_base}/{file_name}"
            ],
            "fileSize": len(data),
            "enabled": enabled,
            "hidden": False,
            "type": "normal",
            "overrides": {"name": display_name, "authors": ["RyClient"]},
        })

    mrpack_manifest = {
        "formatVersion": 1,
        "game": "minecraft",
        "name": "RyClient",
        "versionId": "1.8.9",
        "summary": "RyClient full client for Minecraft 1.8.9 (Ornithe)",
        "category": "client",
        "enabled": True,
        "javaVersionOverride": 25,
        "dependencies": {
            "minecraft": "1.8.9",
            "ornithe": ornithe_version,
        },
        "files": mrpack_files,
    }

    mrpack_path = LAUNCHER_ASSETS / "ryclient-1.8.9.mrpack"
    with zipfile.ZipFile(mrpack_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as pack:
        pack.writestr("modrinth.index.json", json.dumps(mrpack_manifest, indent=2))

    mrpack_sha1 = hashlib.sha1(mrpack_path.read_bytes()).hexdigest()
    launcher_metadata = {
        "versions": {
            "1.8.9": {
                "ornithe": [{
                    "path": f"{asset_base}/ryclient-1.8.9.mrpack",
                    "sha1": mrpack_sha1,
                }]
            }
        }
    }
    (LAUNCHER_ASSETS / "metadata.json").write_text(
        json.dumps(launcher_metadata, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"Created {OUT} ({OUT.stat().st_size} bytes)")
    print(f"Created launcher pack {mrpack_path} ({mrpack_path.stat().st_size} bytes)")
    print(f"Ornithe loader version: {ornithe_version}")
    with zipfile.ZipFile(OUT) as zf:
        print("\n".join(zf.namelist()))


if __name__ == "__main__":
    main()
