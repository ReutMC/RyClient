#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path
import urllib.request

CLIENT_MODS = Path(__file__).resolve().parent
DIST = Path("dist")
OUT = Path("ryclient-1.8.9.zip")
README = CLIENT_MODS / "1.8.9" / "README.txt"
LAUNCHER_ASSETS = CLIENT_MODS.parent / "launcher-assets"

# Pin libraries tested together for Minecraft 1.8.9 + Ornithe.
# OSL's universal JAR contains many versions of each module; only extract the
# module variants whose Minecraft constraints include 1.8.9.
TARGET_MINECRAFT = "1.8.9"
MODRINTH_DEPENDENCIES = [
    ("OneConfig", "qX0lsG8i", {"oneconfigv1", "oneconfig"}),
    ("PolyCompose", "hexiUoUr", {"polycompose"}),
    ("Fabric Language Kotlin", "SKW1BTL3", {"fabric-language-kotlin"}),
    ("Pylon", "pnIcE2ML", {"pylon"}),
]
OSL_DEPENDENCY = ("Ornithe Standard Libraries", "rbQO9s4r")


def mod_ids_from_jar_bytes(data: bytes, depth: int = 0) -> set[str]:
    """Read mod ids and embedded module ids from a Fabric/Ornithe jar."""
    if depth > 2:
        return set()
    ids: set[str] = set()
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as jar:
            metadata_name = next(
                (name for name in ("fabric.mod.json", "ornithe.mod.json") if name in jar.namelist()),
                None,
            )
            if metadata_name is None:
                return ids
            metadata = json.loads(jar.read(metadata_name))
            mod_id = metadata.get("id")
            if isinstance(mod_id, str):
                ids.add(mod_id)
            for provided in metadata.get("provides", []):
                if isinstance(provided, str):
                    ids.add(provided)
            for nested in metadata.get("jars", []):
                nested_path = nested.get("file") if isinstance(nested, dict) else None
                if isinstance(nested_path, str) and nested_path in jar.namelist():
                    ids.update(mod_ids_from_jar_bytes(jar.read(nested_path), depth + 1))
    except (OSError, zipfile.BadZipFile, json.JSONDecodeError, KeyError):
        return ids
    return ids


def mod_metadata_from_jar_bytes(data: bytes) -> dict | None:
    """Read the root Fabric/Ornithe mod metadata from one JAR."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as jar:
            for metadata_name in ("fabric.mod.json", "ornithe.mod.json"):
                if metadata_name in jar.namelist():
                    return json.loads(jar.read(metadata_name))
    except (OSError, zipfile.BadZipFile, json.JSONDecodeError):
        pass
    return None


def _minecraft_version_tuple(value: str) -> tuple[int, int, int] | None:
    # OSL metadata uses release versions and snapshot/pre-release labels such
    # as 1.8-alpha.14.27.a. For 1.8.9 selection, the numeric release prefix is
    # sufficient: 1.8 snapshots precede 1.8.9 and 1.9 snapshots follow it.
    match = __import__("re").match(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?", value)
    if not match:
        return None
    return tuple(int(part or 0) for part in match.groups())


def minecraft_constraint_supports(expression: str, target: str = TARGET_MINECRAFT) -> bool:
    target_version = _minecraft_version_tuple(target)
    if target_version is None:
        raise RuntimeError(f"Invalid target Minecraft version: {target}")
    if not expression or expression == "*":
        return True
    predicates = __import__("re").findall(r"(>=|<=|>|<|=)\s*([^\s]+)", expression)
    if not predicates:
        parsed = _minecraft_version_tuple(expression)
        return parsed == target_version
    for operator, version_text in predicates:
        version = _minecraft_version_tuple(version_text)
        if version is None:
            raise RuntimeError(f"Cannot parse Minecraft constraint: {expression}")
        if operator == ">=" and not target_version >= version:
            return False
        if operator == "<=" and not target_version <= version:
            return False
        if operator == ">" and not target_version > version:
            return False
        if operator == "<" and not target_version < version:
            return False
        if operator == "=" and not target_version == version:
            return False
    return True


def extract_compatible_osl_modules(osl_bundle: dict, required_ids: set[str]) -> list[dict]:
    """Extract only the OSL nested module variants compatible with 1.8.9."""
    bundle_bytes = osl_bundle["path"].read_bytes()
    candidates: dict[str, list[tuple[str, bytes, dict]]] = {}
    try:
        with zipfile.ZipFile(io.BytesIO(bundle_bytes)) as bundle:
            root_metadata = mod_metadata_from_jar_bytes(bundle_bytes)
            if not root_metadata or root_metadata.get("id") != "osl":
                raise RuntimeError("The downloaded OSL archive does not have root mod id 'osl'")
            for nested in root_metadata.get("jars", []):
                nested_path = nested.get("file") if isinstance(nested, dict) else None
                if not nested_path or nested_path not in bundle.namelist():
                    continue
                nested_bytes = bundle.read(nested_path)
                metadata = mod_metadata_from_jar_bytes(nested_bytes)
                if not metadata:
                    continue
                mod_id = metadata.get("id")
                if not isinstance(mod_id, str) or not mod_id.startswith("osl-"):
                    continue
                minecraft = str(metadata.get("depends", {}).get("minecraft", "*"))
                if minecraft_constraint_supports(minecraft):
                    candidates.setdefault(mod_id, []).append((nested_path, nested_bytes, metadata))
    except (OSError, zipfile.BadZipFile) as exc:
        raise RuntimeError(f"Could not inspect the OSL archive: {exc}") from exc

    selected: dict[str, tuple[str, bytes, dict]] = {}
    pending = list(required_ids)
    while pending:
        mod_id = pending.pop()
        if mod_id in selected:
            continue
        options = candidates.get(mod_id, [])
        if len(options) != 1:
            found = [
                (item[2].get("version"), item[0])
                for item in options
            ]
            raise RuntimeError(
                f"Expected exactly one OSL {mod_id} module for Minecraft {TARGET_MINECRAFT}; "
                f"found {found}"
            )
        selected[mod_id] = options[0]
        metadata = options[0][2]
        for dependency_id in metadata.get("depends", {}):
            if dependency_id.startswith("osl-") and dependency_id not in selected:
                pending.append(dependency_id)

    dependency_dir = DIST / "ryclient-dependencies-1.8.9"
    dependency_dir.mkdir(parents=True, exist_ok=True)
    modules = []
    for mod_id, (nested_path, data, metadata) in sorted(selected.items()):
        filename = Path(nested_path).name
        destination = dependency_dir / filename
        destination.write_bytes(data)
        modules.append({
            "label": f"OSL {mod_id}",
            "version": metadata.get("version", ""),
            "filename": filename,
            "path": destination,
            "sha1": hashlib.sha1(data).hexdigest(),
            "size": len(data),
            "mod_ids": [mod_id],
            "hosted_in_launcher": True,
        })
    return modules


def download_modrinth_dependency(label: str, version_id: str, expected_ids: set[str]) -> dict:
    """Download a pinned Modrinth release and verify its published SHA-1."""
    request = urllib.request.Request(
        f"https://api.modrinth.com/v2/version/{version_id}",
        headers={"User-Agent": "RyClient/1.0 (1.8.9 dependency packaging)"},
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        metadata = json.load(response)
    if metadata.get("id") != version_id:
        raise RuntimeError(f"{label}: Modrinth returned the wrong version id")
    files = metadata.get("files") or []
    candidates = [item for item in files if str(item.get("filename", "")).lower().endswith(".jar")]
    if not candidates:
        raise RuntimeError(f"{label}: Modrinth version {version_id} has no JAR file")
    selected = next((item for item in candidates if item.get("primary")), candidates[0])
    url = selected.get("url")
    expected_sha1 = (selected.get("hashes") or {}).get("sha1")
    expected_size = int(selected.get("size") or 0)
    filename = Path(selected.get("filename") or "").name
    if not url or not expected_sha1 or not filename:
        raise RuntimeError(f"{label}: incomplete Modrinth file metadata")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "RyClient/1.0 (1.8.9 dependency packaging)"},
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        data = response.read()
    actual_sha1 = hashlib.sha1(data).hexdigest()
    if actual_sha1.lower() != expected_sha1.lower():
        raise RuntimeError(f"{label}: SHA-1 mismatch for {filename}")
    if expected_size and len(data) != expected_size:
        raise RuntimeError(f"{label}: size mismatch for {filename}")
    actual_ids = mod_ids_from_jar_bytes(data)
    if not (actual_ids & expected_ids):
        raise RuntimeError(
            f"{label}: expected mod id(s) {sorted(expected_ids)}, found {sorted(actual_ids)}"
        )
    dependency_dir = DIST / "ryclient-dependencies-1.8.9"
    dependency_dir.mkdir(parents=True, exist_ok=True)
    destination = dependency_dir / filename
    destination.write_bytes(data)
    return {
        "label": label,
        "version": metadata.get("version_number", ""),
        "filename": filename,
        "path": destination,
        "url": url,
        "sha1": actual_sha1,
        "size": len(data),
        "mod_ids": sorted(actual_ids),
    }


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
    nametag = one_jar_or_verified_cache(
        DIST / "ryclient-polynametag-1.8.9",
        LAUNCHER_ASSETS / "RyClient-NameTags.jar",
    )
    polyplus = one_jar_or_verified_cache(
        DIST / "ryclient-polyplus-1.8.9",
        LAUNCHER_ASSETS / "RyClient.jar",
    )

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

    # Resolve OneConfig/PolyCompose's OSL dependencies, then recursively add
    # the exact OSL module variants whose metadata supports Minecraft 1.8.9.
    dependencies = [
        download_modrinth_dependency(label, version_id, expected_ids)
        for label, version_id, expected_ids in MODRINTH_DEPENDENCIES
    ]
    osl_roots: set[str] = set()
    for dependency in dependencies:
        metadata = mod_metadata_from_jar_bytes(dependency["path"].read_bytes())
        if not metadata:
            raise RuntimeError(f"Cannot read metadata from {dependency['filename']}")
        osl_roots.update(
            dependency_id
            for dependency_id in metadata.get("depends", {})
            if dependency_id.startswith("osl-")
        )

    osl_label, osl_version_id = OSL_DEPENDENCY
    osl_bundle = download_modrinth_dependency(osl_label, osl_version_id, {"osl"})
    osl_modules = extract_compatible_osl_modules(osl_bundle, osl_roots)
    dependencies.extend(osl_modules)

    discovered_ids = set().union(*(set(dep["mod_ids"]) for dep in dependencies))
    required_ids = {
        "oneconfigv1", "polycompose", "fabric-language-kotlin", "pylon",
    } | osl_roots
    required_ids.update(
        module_id
        for dependency in osl_modules
        for module_id in dependency["mod_ids"]
    )
    missing_ids = required_ids - discovered_ids
    if missing_ids:
        raise RuntimeError(f"Launcher dependencies are incomplete; missing mod ids: {sorted(missing_ids)}")
    print("Verified Minecraft 1.8.9 dependency mods:")
    for dependency in dependencies:
        print(
            f"  {dependency['label']} {dependency['version']}: "
            f"{dependency['filename']} ({', '.join(dependency['mod_ids'])})"
        )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        add_renamed(zf, polyplus, "default-mods", "RyClient")
        add_renamed(zf, nametag, "default-mods", "RyClient-NameTags")
        for dependency in dependencies:
            zf.write(
                dependency["path"],
                f"default-mods/{dependency['filename']}",
            )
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

    # Retire the conflicting classic menu from the launcher asset set so it
    # cannot be accidentally installed alongside the full RyClient client.
    (LAUNCHER_ASSETS / "RyClient-Classic-Menu.jar").unlink(missing_ok=True)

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

    # Official Modrinth libraries keep their CDN URLs. OSL modules are
    # extracted from its universal archive and hosted as individual 1.8.9-only
    # JARs in launcher-assets to avoid loading incompatible historic variants.
    for dependency in dependencies:
        if dependency.get("hosted_in_launcher"):
            osl_asset_dir = LAUNCHER_ASSETS / "osl"
            osl_asset_dir.mkdir(parents=True, exist_ok=True)
            destination = osl_asset_dir / dependency["filename"]
            if dependency["path"].resolve() != destination.resolve():
                shutil.copy2(dependency["path"], destination)
            download_url = f"{asset_base}/osl/{dependency['filename']}"
        else:
            download_url = dependency["url"]
        mrpack_files.append({
            "path": f"mods/{dependency['filename']}",
            "hashes": {"sha1": dependency["sha1"]},
            "downloads": [download_url],
            "fileSize": dependency["size"],
            "env": {"client": "required", "server": "unsupported"},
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
