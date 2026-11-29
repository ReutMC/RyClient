#!/usr/bin/env python3
"""Apply RyClient branding to pinned upstream Minecraft client mods.

Upstream project code is fetched at fixed commit SHAs by GitHub Actions.
Internal mod IDs, packages, mixin names and service identifiers are deliberately
kept intact for compatibility; only displayed product branding and visual assets
are changed. Original GPL notices and LICENSE files remain in each project.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MARK = (ROOT / "ryclient-mark.svg").read_text(encoding="utf-8")
WORDMARK = (ROOT / "ryclient-wordmark.svg").read_text(encoding="utf-8")


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def replace(path: Path, old: str, new: str, *, required: bool = True) -> None:
    if not path.is_file():
        raise FileNotFoundError(path)
    text = path.read_text(encoding="utf-8")
    if old not in text:
        if new in text:
            return  # idempotent
        if required:
            raise RuntimeError(f"Expected branding marker not found in {path}: {old!r}")
        return
    write(path, text.replace(old, new))


def generate_icon(project: Path) -> None:
    import cairosvg

    icon_svg = (ROOT / "ryclient-icon.svg").read_text(encoding="utf-8")
    target = project / "src/main/resources/icon.png"
    target.parent.mkdir(parents=True, exist_ok=True)
    cairosvg.svg2png(
        bytestring=icon_svg.encode("utf-8"),
        write_to=str(target),
        output_width=128,
        output_height=128,
    )


def patch_oneclient(project: Path) -> None:
    replace(project / "stonecutter.properties.toml",
            'mod.name = "OneClient"', 'mod.name = "RyClient"')
    replace(project / "settings.gradle.kts",
            'rootProject.name = "OneClient"', 'rootProject.name = "RyClient"')
    replace(project / "src/main/kotlin/org/polyfrost/oneclient/OneClientConfig.kt",
            '"OneClient",', '"RyClient",')
    screen = project / "src/main/kotlin/org/polyfrost/oneclient/gui/OneClientMenuScreen.kt"
    replace(screen, '"ONECLIENT"', '"RYCLIENT"')
    replace(screen, 'append("ONECLIENT")', 'append("RYCLIENT")')
    replace(project / "src/main/kotlin/org/polyfrost/oneclient/gui/MenuBackgroundPass.kt",
            "Color(0xFF1878F1)", "Color(0xFF00BFFF)", required=False)
    replace(project / "build.gradle.kts",
            '"The OneClient main menu, without the rest of PolyPlus"',
            '"The RyClient main menu"', required=False)
    readme = project / "README.md"
    if readme.exists():
        source = readme.read_text(encoding="utf-8")
        source = source.replace("OneClient", "RyClient")
        write(readme, source)

    assets = project / "src/main/resources/assets/oneclient/mainmenu"
    write(assets / "logo.svg", MARK.replace("#00BFFF", "#FFFFFF"))
    write(assets / "footer-logo.svg", MARK.replace('viewBox="0 0 128 128"', 'viewBox="0 0 128 128"'))
    generate_icon(project)


def patch_polynametag(project: Path) -> None:
    replace(project / "stonecutter.properties.toml",
            'mod.name = "PolyNametag"', 'mod.name = "RyClient NameTags"')
    replace(project / "settings.gradle.kts",
            'rootProject.name = "PolyNametag"', 'rootProject.name = "RyClient NameTags"')
    config = project / "src/main/kotlin/org/polyfrost/polynametag/client/PolyNametagConfig.kt"
    replace(config, "PolyColor(0x3F000000)", "PolyColor(0x9900BFFF.toInt())")
    replace(config,
            '"PolyNametag",',
            '"RyClient NameTags",',
            required=False)

    constants = project / "src/main/kotlin/org/polyfrost/polynametag/PolyNametagConstants.kt"
    replace(constants, 'const val NAME = "@MOD_NAME@"',
            'const val NAME = "@MOD_NAME@"', required=False)

    resources = project / "src/main/resources"
    icon = resources / "assets/polynametag/polynametag_dark.svg"
    write(icon, MARK)
    metadata = resources / "fabric.mod.json"
    replace(metadata, '"description": ""',
            '"description": "RyClient-styled player and entity nametags."')
    replace(metadata, '"authors": [\n\t\t"Polyfrost"\n\t],',
            '"authors": [\n\t\t"Polyfrost",\n\t\t"RyClient contributors"\n\t],',
            required=False)
    readme = project / "README.md"
    if readme.exists():
        replace(readme, "# PolyNametag", "# RyClient NameTags", required=False)
        replace(readme, "PolyNametag restyles", "RyClient NameTags restyles", required=False)
    generate_icon(project)


def patch_polyplus(project: Path) -> None:
    replace(project / "stonecutter.properties.toml",
            'mod.name = "PolyPlus"', 'mod.name = "RyClient"')
    replace(project / "settings.gradle.kts",
            'rootProject.name = "PolyPlus"', 'rootProject.name = "RyClient"')
    constants = project / "src/main/kotlin/org/polyfrost/polyplus/PolyPlusConstants.kt"
    replace(constants, 'const val NAME = "PolyPlus"', 'const val NAME = "RyClient"')

    cosmetics_config = project / "src/main/kotlin/org/polyfrost/polyplus/client/PolyPlusCosmeticsConfig.kt"
    replace(cosmetics_config, '"Cosmetics (RyClient)"', '"RyClient Cosmetics"', required=False)
    replace(cosmetics_config, '"Cosmetics (OneClient)"', '"RyClient Cosmetics"', required=False)

    # Change only quoted user-facing string literals in Kotlin/Java; keep package,
    # class, API, mixin and config IDs unchanged.
    for path in list((project / "src/main").rglob("*.kt")) + list((project / "src/main").rglob("*.java")):
        original = path.read_text(encoding="utf-8")
        updated = re.sub(
            r'"((?:\\\\.|[^"\\\\\\n])*)"',
            lambda match: '"' + match.group(1)
                .replace("OneClient", "RyClient")
                .replace("PolyPlus", "RyClient") + '"',
            original,
        )
        if updated != original:
            write(path, updated)

    # Localized labels are user-visible values; internal translation keys remain stable.
    lang = project / "src/main/resources/assets/polyplus/lang/en_us.json"
    replace(lang, "OneClient", "RyClient", required=False)
    replace(lang, "PolyPlus", "RyClient", required=False)

    # Replace the old blue brand colors in UI resources and source literals.
    for path in list((project / "src/main").rglob("*.svg")) + list((project / "src/main").rglob("*.kt")) + list((project / "src/main").rglob("*.json")):
        original = path.read_text(encoding="utf-8")
        updated = (original
                   .replace("#5187F1", "#00BFFF")
                   .replace("#1878F1", "#00BFFF")
                   .replace("0xFF5187F1", "0xFF00BFFF")
                   .replace("0xFF1878F1", "0xFF00BFFF"))
        if updated != original:
            write(path, updated)

    replace(project / "build.gradle.kts", '"mod_description" to "Various expansions for the OneClient \'modpack\'"', '"mod_description" to "RyClient in-game features and cosmetics"', required=False)
    replace(project / "build.gradle.kts", '"mod_description" to "The PolyPlus companion mod for OneClient"', '"mod_description" to "RyClient in-game features and cosmetics"', required=False)
    replace(project / "build.gradle.kts", '"mod_description" to "The PolyPlus companion mod for OneClient."', '"mod_description" to "RyClient in-game features and cosmetics"', required=False)

    readme = project / "README.md"
    if readme.exists():
        source = readme.read_text(encoding="utf-8")
        source = source.replace("# PolyPlus", "# RyClient")
        source = source.replace("PolyPlus is the companion mod for OneClient.", "RyClient adds in-game social and cosmetic features.")
        source = source.replace("OneClient's online features", "RyClient's online features")
        source = source.replace("OneClient mods", "RyClient mods")
        write(readme, source)

    resources = project / "src/main/resources/assets/polyplus"
    write(resources / "brand/oneclient.svg", WORDMARK)
    write(resources / "mainmenu/logo.svg", MARK.replace("#00BFFF", "#FFFFFF"))
    write(resources / "mainmenu/footer-logo.svg", MARK.replace("#00BFFF", "#FFFFFF"))
    write(resources / "modicons/polyplus.svg", MARK)
    metadata = project / "src/main/resources/fabric.mod.json"
    replace(metadata, '"authors": [\n        "Polyfrost"\n    ],',
            '"authors": [\n        "Polyfrost",\n        "RyClient contributors"\n    ],',
            required=False)
    generate_icon(project)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mod", choices=("oneclient", "polynametag", "polyplus"), required=True)
    parser.add_argument("--project", type=Path, required=True)
    args = parser.parse_args()
    project = args.project.resolve()
    if args.mod == "oneclient":
        patch_oneclient(project)
    elif args.mod == "polynametag":
        patch_polynametag(project)
    else:
        patch_polyplus(project)
    print(f"Applied RyClient branding to {args.mod}: {project}")


if __name__ == "__main__":
    main()
