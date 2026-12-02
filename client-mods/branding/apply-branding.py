#!/usr/bin/env python3
"""Apply reproducible RyClient branding to pinned upstream Minecraft client mods."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MARK = (ROOT / "ryclient-mark.svg").read_text(encoding="utf-8")
ICON = (ROOT / "ryclient-icon.svg").read_text(encoding="utf-8")
WORDMARK = (ROOT / "ryclient-wordmark.svg").read_text(encoding="utf-8")
STARTUP_WORDMARK = (ROOT / "ryclient-startup-word.svg").read_text(encoding="utf-8")


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def replace(path: Path, old: str, new: str, *, required: bool = True) -> None:
    if not path.is_file():
        raise FileNotFoundError(path)
    text = path.read_text(encoding="utf-8")
    if old not in text:
        if new in text:
            return
        if required:
            raise RuntimeError(f"Expected branding marker not found in {path}: {old!r}")
        return
    write(path, text.replace(old, new))


def brand_text(value: str) -> str:
    # Preserve Kotlin string-template expressions such as ${PolyPlusConstants.NAME}.
    # They are code references inside strings, not user-visible text.
    templates: list[str] = []

    def preserve(match: re.Match[str]) -> str:
        templates.append(match.group(0))
        return f"RYCLIENTTEMPLATE{len(templates) - 1}TOKEN"

    value = re.sub(r"\$\{[^}]+\}|\$[A-Za-z_][A-Za-z0-9_.]*", preserve, value)

    # Keep translation keys, resource identifiers, and protocol IDs stable.
    if (
        "://" in value
        or value.startswith(("/assets/", "assets/", "polyplus.", "oneclient:"))
        or (re.fullmatch(r"[A-Za-z][A-Za-z0-9_.:/-]*", value) and any(mark in value for mark in (".", ":", "/")))
    ):
        result = value
    else:
        result = (value
                  .replace("ONECLIENT", "RYCLIENT")
                  .replace("OneClient", "RyClient")
                  .replace("PolyPlus", "RyClient"))

    for index, template in enumerate(templates):
        result = result.replace(f"RYCLIENTTEMPLATE{index}TOKEN", template)
    return result


def patch_source_strings(project: Path, relative_paths: list[str]) -> None:
    for relative in relative_paths:
        path = project / relative
        if not path.is_file():
            raise FileNotFoundError(path)
        original = path.read_text(encoding="utf-8")
        updated = re.sub(
            r'"((?:\\.|[^"\\])*)"',
            lambda match: '"' + brand_text(match.group(1)) + '"',
            original,
        )
        if updated != original:
            write(path, updated)


def patch_language(project: Path) -> None:
    path = project / "src/main/resources/assets/polyplus/lang/en_us.json"
    if not path.is_file():
        raise FileNotFoundError(path)

    def rewrite(value):
        if isinstance(value, str):
            return brand_text(value)
        if isinstance(value, list):
            return [rewrite(item) for item in value]
        if isinstance(value, dict):
            # Translation IDs are implementation keys; only visible values change.
            return {key: rewrite(item) for key, item in value.items()}
        return value

    data = json.loads(path.read_text(encoding="utf-8"))
    write(path, json.dumps(rewrite(data), ensure_ascii=False, indent=2) + "\n")


def render_svg(svg: str, target: Path, width: int, height: int) -> None:
    import cairosvg

    target.parent.mkdir(parents=True, exist_ok=True)
    cairosvg.svg2png(
        bytestring=svg.encode("utf-8"),
        write_to=str(target),
        output_width=width,
        output_height=height,
    )


def generate_icon(project: Path) -> None:
    render_svg(ICON, project / "src/main/resources/icon.png", 128, 128)


def patch_oneclient(project: Path) -> None:
    replace(project / "stonecutter.properties.toml",
            'mod.name = "OneClient"', 'mod.name = "RyClient Classic Menu"')
    replace(project / "settings.gradle.kts",
            'rootProject.name = "OneClient"', 'rootProject.name = "RyClient Classic Menu"')

    # Keep the old config filename and mod ID so existing profiles and mixins
    # continue to load; the visible config name is RyClient.
    config = project / "src/main/kotlin/org/polyfrost/oneclient/OneClientConfig.kt"
    replace(config, '"OneClient",', '"RyClient",')
    replace(config,
            "instead of the OneClient main menu.",
            "instead of the RyClient main menu.",
            required=False)

    assets_root = project / "src/main/resources/assets"
    old_assets = assets_root / "oneclient"
    new_assets = assets_root / "ryclient"
    if old_assets.exists() and not new_assets.exists():
        old_assets.rename(new_assets)
    elif old_assets.exists() and new_assets.exists():
        raise RuntimeError("Both legacy and RyClient OneClient asset directories exist")

    screen = project / "src/main/kotlin/org/polyfrost/oneclient/gui/OneClientMenuScreen.kt"
    replace(screen, '"assets/oneclient/mainmenu/"', '"assets/ryclient/mainmenu/"')
    patch_source_strings(project, [
        "src/main/kotlin/org/polyfrost/oneclient/OneClientConfig.kt",
        "src/main/kotlin/org/polyfrost/oneclient/gui/OneClientMenuScreen.kt",
    ])

    build = project / "build.gradle.kts"
    replace(build,
            '"The OneClient main menu, without the rest of PolyPlus"',
            '"The RyClient classic main menu"',
            required=False)

    readme = project / "README.md"
    if readme.exists():
        source = readme.read_text(encoding="utf-8")
        source = source.replace("ONECLIENT", "RYCLIENT").replace("OneClient", "RyClient")
        write(readme, source)

    assets = new_assets / "mainmenu"
    write(assets / "logo.svg", MARK)
    write(assets / "footer-logo.svg", MARK)
    generate_icon(project)


def patch_polynametag(project: Path) -> None:
    replace(project / "stonecutter.properties.toml",
            'mod.name = "PolyNametag"', 'mod.name = "RyClient NameTags"')
    replace(project / "settings.gradle.kts",
            'rootProject.name = "PolyNametag"', 'rootProject.name = "RyClient NameTags"')

    config = project / "src/main/kotlin/org/polyfrost/polynametag/client/PolyNametagConfig.kt"
    replace(config,
            "PolyColor(0x3F000000)",
            "PolyColor(0x9900BFFF.toInt())")

    metadata = project / "src/main/resources/fabric.mod.json"
    replace(metadata, '"description": ""',
            '"description": "RyClient player and entity NameTags with the RyClient cyan accent."')

    readme = project / "README.md"
    if readme.exists():
        source = readme.read_text(encoding="utf-8")
        source = source.replace("# PolyNametag", "# RyClient NameTags")
        source = source.replace("PolyNametag", "RyClient NameTags")
        write(readme, source)

    icon = project / "src/main/resources/assets/polynametag/polynametag_dark.svg"
    write(icon, MARK)
    generate_icon(project)


def patch_polyplus(project: Path) -> None:
    replace(project / "stonecutter.properties.toml",
            'mod.name = "PolyPlus"', 'mod.name = "RyClient"')
    replace(project / "settings.gradle.kts",
            'rootProject.name = "PolyPlus"', 'rootProject.name = "RyClient"')

    # Keep OneClient/PolyPlus loader IDs and Java/Kotlin packages for compatibility,
    # but rename all player-visible product text.
    constants = project / "src/main/kotlin/org/polyfrost/polyplus/PolyPlusConstants.kt"
    replace(constants, 'const val NAME = "PolyPlus"', 'const val NAME = "RyClient"', required=False)

    # Rebrand every player-facing source area. Network protocol classes and server API
    # adapters are excluded because their identifiers must remain compatible.
    ui_sources = []
    client_root = project / "src/main/kotlin/org/polyfrost/polyplus/client"
    for folder in [
        client_root / "gui",
        client_root / "status",
        client_root / "features",
        client_root / "featured",
        client_root / "legal",
        client_root / "launcher",
        client_root / "lobby",
        client_root / "privacy",
        client_root / "party",
        client_root / "social",
    ]:
        if folder.exists():
            for source in list(folder.rglob("*.kt")) + list(folder.rglob("*.java")):
                if "network" in source.parts or "serverapi" in source.parts:
                    continue
                # These strings are registered Microsoft app-directory names, not UI labels.
                if source.name == "LauncherAccountStore.kt":
                    continue
                ui_sources.append(source.relative_to(project).as_posix())
    ui_sources.extend([
        "src/main/kotlin/org/polyfrost/polyplus/client/OneClientWindowTitle.kt",
        "src/main/kotlin/org/polyfrost/polyplus/client/PolyPlusConfig.kt",
        "src/main/kotlin/org/polyfrost/polyplus/client/PolyPlusCosmeticsConfig.kt",
        "src/main/kotlin/org/polyfrost/polyplus/client/PolyPlusMainMenuConfig.kt",
        "src/main/kotlin/org/polyfrost/polyplus/client/PolyPlusScreensConfig.kt",
        "src/main/kotlin/org/polyfrost/polyplus/client/PolyPlusPartyConfig.kt",
        "src/main/kotlin/org/polyfrost/polyplus/client/PolyPlusPauseConfig.kt",
        "src/main/kotlin/org/polyfrost/polyplus/client/PolyPlusLobbyConfig.kt",
        "src/main/kotlin/org/polyfrost/polyplus/client/PolyPlusClient.kt",
        "src/main/kotlin/org/polyfrost/polyplus/client/PolyPlusCommands.kt",
        "src/main/kotlin/org/polyfrost/polyplus/client/CosmeticCommands.kt",
        "src/main/kotlin/org/polyfrost/polyplus/privacy/LauncherEnvironment.kt",
    ])
    patch_source_strings(project, sorted(set(ui_sources)))
    patch_language(project)

    # New and old marker values are both accepted during launcher migration.
    environment = project / "src/main/kotlin/org/polyfrost/polyplus/privacy/LauncherEnvironment.kt"
    replace(environment, '"oneclient" -> true', '"ryclient", "oneclient" -> true', required=False)

    # Prefer RyClient launcher data folders while continuing to import old OneClient profiles.
    account_store = project / "src/main/kotlin/org/polyfrost/polyplus/client/launcher/LauncherAccountStore.kt"
    replace(
        account_store,
        'return listOf("OneClient", "OneClient-dev").map { app ->',
        'return listOf("RyClient", "RyClient-dev", "OneClient", "OneClient-dev").map { app ->',
    )
    replace(account_store, '"PolyPlus/Accounts"', '"RyClient/Accounts"', required=False)

    # Expose the RyClient command namespace and retain /polyplus as a compatibility alias.
    commands = project / "src/main/kotlin/org/polyfrost/polyplus/client/PolyPlusCommands.kt"
    replace(commands, 'dispatcher.register(buildFabricRoot())',
            'dispatcher.register(buildFabricRoot(PolyPlusConstants.ID))\n            dispatcher.register(buildFabricRoot("ryclient"))')
    replace(commands, 'private fun buildFabricRoot():',
            'private fun buildFabricRoot(command: String):')
    replace(commands, 'commands.literal(PolyPlusConstants.ID)',
            'commands.literal(command)')
    replace(commands, '"RyClient Client refresh triggered via command."',
            '"RyClient refresh triggered via command."', required=False)
    replace(commands, '"RyClient Client version: ',
            '"RyClient version: ', required=False)

    cosmetic_commands = project / "src/main/kotlin/org/polyfrost/polyplus/client/CosmeticCommands.kt"
    replace(cosmetic_commands, 'Use /polyplus cosmetics equip',
            'Use /ryclient cosmetics equip', required=False)
    # User-facing configuration headers should use one RyClient name, without duplicate branding.
    main_config = project / "src/main/kotlin/org/polyfrost/polyplus/client/PolyPlusConfig.kt"
    replace(main_config,
            '"${PolyPlusConstants.NAME} (OneClient)"',
            '"${PolyPlusConstants.NAME}"', required=False)
    replace(main_config,
            '"${PolyPlusConstants.NAME} (RyClient)"',
            '"${PolyPlusConstants.NAME}"', required=False)
    replace(main_config,
            "The URL used for the RyClient API. Only change if you know what you're doing.",
            "The URL used for online services. Only change if you know what you're doing.",
            required=False)

    cosmetics_config = project / "src/main/kotlin/org/polyfrost/polyplus/client/PolyPlusCosmeticsConfig.kt"
    replace(cosmetics_config, '"Cosmetics (RyClient)"', '"RyClient Cosmetics"', required=False)

    client_entry = project / "src/main/kotlin/org/polyfrost/polyplus/client/PolyPlusClient.kt"
    replace(client_entry, '"oneclient settings"', '"RyClient settings"', required=False)
    replace(client_entry, '"oneclient server api"', '"RyClient server API"', required=False)

    # Give the client cosmetics API its own Cloudflare token and endpoint. The
    # main PolyPlus API remains in place for chat, friends, parties and WebSocket.
    auth_source = '''package org.polyfrost.polyplus.client.cosmetics

import org.apache.logging.log4j.LogManager
import org.polyfrost.polyplus.client.PolyPlusClient
import org.polyfrost.polyplus.client.network.http.PolyAuthorization
import org.polyfrost.polyplus.client.network.http.bodyOrThrow
import org.polyfrost.polyplus.client.network.http.responses.AuthResponse
import org.polyfrost.polyplus.libs.ktor.client.plugins.expectSuccess
import org.polyfrost.polyplus.libs.ktor.client.request.parameter
import org.polyfrost.polyplus.libs.ktor.client.request.post

object RyClientCosmeticsAuth {
    const val API_URL = "https://ryclient-cosmetics.ryclient.workers.dev"
    private val LOGGER = LogManager.getLogger("RyClient/CosmeticsAuth")

    @Volatile private var cachedToken: String? = null
    @Volatile private var expiresAtMs: Long = 0L

    suspend fun authenticate(serverId: String, playerName: String) {
        try {
            val response = PolyPlusClient.HTTP
                .post("$API_URL/account/login") {
                    expectSuccess = true
                    parameter("server_id", serverId)
                    parameter("username", playerName)
                }
                .bodyOrThrow<AuthResponse>()
            cachedToken = response.token
            expiresAtMs = System.currentTimeMillis() + 90L * 60L * 1000L
            LOGGER.info("RyClient cosmetics service authenticated")
        } catch (error: Exception) {
            cachedToken = null
            expiresAtMs = 0L
            LOGGER.warn("Could not authenticate with RyClient cosmetics service", error)
        }
    }

    suspend fun token(): String {
        cachedToken?.takeIf { System.currentTimeMillis() < expiresAtMs }?.let { return it }
        // Force a fresh Mojang session join. PolyAuthorization invokes
        // authenticate() again with the newly generated server ID.
        PolyAuthorization.refresh()
        return cachedToken?.takeIf { System.currentTimeMillis() < expiresAtMs }
            ?: throw IllegalStateException("RyClient cosmetics authentication is unavailable")
    }
}
'''
    write(project / "src/main/kotlin/org/polyfrost/polyplus/client/cosmetics/RyClientCosmeticsAuth.kt", auth_source)

    authorization = project / "src/main/kotlin/org/polyfrost/polyplus/client/network/http/PolyAuthorization.kt"
    replace(
        authorization,
        "package org.polyfrost.polyplus.client.network.http\n",
        "package org.polyfrost.polyplus.client.network.http\n\n"
        "import org.polyfrost.polyplus.client.cosmetics.RyClientCosmeticsAuth\n",
    )
    replace(
        authorization,
        '        LOGGER.info("Successfully authorized as $playerName")',
        '        RyClientCosmeticsAuth.authenticate(serverId, playerName)\n'
        '        LOGGER.info("Successfully authorized as $playerName")',
    )

    # Only cosmetics REST calls use the RyClient Worker. The PolyPlus backend
    # remains the transport for friends, parties, chat, lobby and live WebSocket.
    cosmetics_api_files = [
        "src/main/kotlin/org/polyfrost/polyplus/client/cosmetics/CosmeticCatalog.kt",
        "src/main/kotlin/org/polyfrost/polyplus/client/cosmetics/CosmeticStore.kt",
        "src/main/kotlin/org/polyfrost/polyplus/client/cosmetics/BundleCatalog.kt",
        "src/main/kotlin/org/polyfrost/polyplus/client/cosmetics/BillingService.kt",
        "src/main/kotlin/org/polyfrost/polyplus/client/cosmetics/outfits/OutfitApi.kt",
        "src/main/kotlin/org/polyfrost/polyplus/client/gui/CoverImageCache.kt",
    ]
    for relative in cosmetics_api_files:
        path = project / relative
        original = path.read_text(encoding="utf-8")
        updated = original.replace("${PolyPlusConfig.apiUrl}", "${RyClientCosmeticsAuth.API_URL}")
        if updated != original:
            write(path, updated)

    # CoverImageCache is in the gui package, not the cosmetics package.
    # It uses the Worker URL directly and therefore needs an explicit import.
    cover_cache = project / "src/main/kotlin/org/polyfrost/polyplus/client/gui/CoverImageCache.kt"
    replace(
        cover_cache,
        "package org.polyfrost.polyplus.client.gui\n",
        "package org.polyfrost.polyplus.client.gui\n\n"
        "import org.polyfrost.polyplus.client.cosmetics.RyClientCosmeticsAuth\n",
    )

    # Route authorized requests to the Worker with its separate Mojang-verified token.
    outfit_api = project / "src/main/kotlin/org/polyfrost/polyplus/client/cosmetics/outfits/OutfitApi.kt"
    replace(
        outfit_api,
        "import org.polyfrost.polyplus.client.cosmetics.MojangSkinException",
        "import org.polyfrost.polyplus.client.cosmetics.MojangSkinException\n"
        "import org.polyfrost.polyplus.client.cosmetics.RyClientCosmeticsAuth",
    )

    http_utils = project / "src/main/kotlin/org/polyfrost/polyplus/client/network/http/utils.kt"
    replace(
        http_utils,
        'import org.polyfrost.polyplus.client.utils.runSuspendCatching',
        'import org.polyfrost.polyplus.client.utils.runSuspendCatching\n'
        'import org.polyfrost.polyplus.client.cosmetics.RyClientCosmeticsAuth',
    )
    replace(
        http_utils,
        '''suspend inline fun HttpClient.requestAuthorized(url: String, method: HttpMethod, noinline block: HttpRequestBuilder.() -> Unit = {}): HttpResponse {
    return requestAuthorized {
        this.url(url)
        this.method = method
        apply(block)
    }
}''',
        '''suspend inline fun HttpClient.requestAuthorized(url: String, method: HttpMethod, noinline block: HttpRequestBuilder.() -> Unit = {}): HttpResponse {
    val ryClientCosmetics = url.startsWith(RyClientCosmeticsAuth.API_URL, ignoreCase = true)
    val token = if (ryClientCosmetics) RyClientCosmeticsAuth.token() else PolyAuthorization.current()
    val response = request {
        bearerAuth(token)
        this.url(url)
        this.method = method
        apply(block)
    }
    if (response.status != HttpStatusCode.Unauthorized) return response
    val refreshed = if (ryClientCosmetics) {
        PolyAuthorization.refresh()
        RyClientCosmeticsAuth.token()
    } else {
        PolyAuthorization.refresh()
    }
    return request {
        bearerAuth(refreshed)
        this.url(url)
        this.method = method
        apply(block)
    }
}''',
    )

    # The SVG is referenced from several GUI screens; update every resource reference.
    for source in list((project / "src/main/kotlin").rglob("*.kt")) + list((project / "src/main/java").rglob("*.java")):
        original = source.read_text(encoding="utf-8")
        changed = original.replace("oneclient.svg", "ryclient.svg")
        if changed != original:
            write(source, changed)

    # Replace the old asset path with a RyClient-named path.
    watermark = project / "src/main/kotlin/org/polyfrost/polyplus/client/gui/ClientWatermark.kt"
    replace(watermark,
            '"assets/polyplus/brand/oneclient.svg"',
            '"assets/polyplus/brand/ryclient.svg"')

    # Give the former OneClient v1 title-screen option a neutral RyClient name.
    for relative in [
        "src/main/kotlin/org/polyfrost/polyplus/client/PolyPlusMainMenuConfig.kt",
        "src/main/kotlin/org/polyfrost/polyplus/client/gui/lobbyshell/LobbyChrome.kt",
    ]:
        path = project / relative
        source = path.read_text(encoding="utf-8")
        source = source.replace('"RyClient v1"', '"RyClient Classic"')
        source = source.replace(
            '"Switch to RyClient v1 main menu"',
            '"Switch to RyClient classic main menu"',
        )
        write(path, source)

    # The Minecraft handshake brand is also visible to servers (F3/debug details).
    # Retain the legacy channel and mod IDs, but publish the RyClient client brand.
    client_brand = project / "src/main/java/org/polyfrost/polyplus/mixin/client/MixinClientBrandRetriever.java"
    replace(client_brand, '"oneclient"', '"ryclient"')
    replace(client_brand, '"oneclient (fabric)"', '"ryclient (fabric)"')

    # Replace the old blue brand accent only in the client UI source and SVG assets.
    for folder in [
        project / "src/main/kotlin/org/polyfrost/polyplus/client/gui",
        project / "src/main/kotlin/org/polyfrost/polyplus/client/lobby",
    ]:
        for path in list(folder.rglob("*.kt")) + list(folder.rglob("*.java")) + list(folder.rglob("*.svg")):
            original = path.read_text(encoding="utf-8")
            updated = (original
                       .replace("#5187F1", "#00BFFF")
                       .replace("#1878F1", "#00BFFF")
                       .replace("0xFF5187F1", "0xFF00BFFF")
                       .replace("0xFF1878F1", "0xFF00BFFF"))
            if updated != original:
                write(path, updated)

    build = project / "build.gradle.kts"
    replace(build,
            '"mod_description" to "Various expansions for the OneClient \'modpack\'"',
            '"mod_description" to "RyClient in-game menu, cosmetics, social and gameplay features"')

    readme = project / "README.md"
    if readme.exists():
        source = readme.read_text(encoding="utf-8")
        source = source.replace("OneClient", "RyClient").replace("ONECLIENT", "RYCLIENT")
        source = source.replace("PolyPlus", "RyClient")
        source = source.replace("/polyplus sharepack", "/ryclient sharepack")
        write(readme, source)

    resources = project / "src/main/resources/assets/polyplus"
    write(resources / "brand/ryclient.svg", WORDMARK)
    write(resources / "mainmenu/logo.svg", MARK)
    write(resources / "mainmenu/footer-logo.svg", MARK)
    write(resources / "modicons/polyplus.svg", MARK)
    old_wordmark = resources / "brand/oneclient.svg"
    if old_wordmark.exists():
        old_wordmark.unlink()

    # The in-game player-list indicator uses a fixed 48x45 texture atlas slot.
    # Reuse the RyClient mark at the exact original dimensions.
    render_svg(MARK, resources / "textures/badge.png", 48, 45)

    # Startup uses pre-rendered PNGs rather than the SVG logos above.
    for name, size in [("mark_64", 64), ("mark_128", 128), ("mark_256", 256)]:
        render_svg(ICON, resources / f"startup/{name}.png", size, size)
    for name, width, height in [
        ("word_54", 289, 54),
        ("word_108", 577, 108),
        ("word_216", 1154, 216),
    ]:
        render_svg(STARTUP_WORDMARK, resources / f"startup/{name}.png", width, height)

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
