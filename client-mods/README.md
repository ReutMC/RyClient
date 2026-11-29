# RyClient in-game mods

This directory holds the reproducible branding layer for the Minecraft mods that make up the in-game RyClient experience.

## Build pipeline

The GitHub Actions workflow `RyClient Minecraft Mods` checks out pinned upstream source revisions for:

- **Main Menu** — the optional classic Minecraft title screen, rebranded as RyClient Classic Menu.
- **NameTags** — player/entity nametag renderer, rebranded as RyClient NameTags and using the RyClient cyan accent.
- **Cosmetics** — the in-game cosmetics renderer, wardrobe, lobby and social features, rebranded as RyClient.

The workflow applies `branding/apply-branding.py`, runs each upstream Gradle `check` and `buildAndCollect` tasks, uploads per-mod JAR artifacts, and packages them together as `ryclient-in-game-mods.zip`. It also extracts and verifies the Minecraft 1.8.9 Ornithe JAR from each mod build and creates a dedicated `ryclient-1.8.9.zip`.

## Compatibility and licensing

Internal mod IDs, Java/Kotlin packages, mixin names and API identifiers are intentionally preserved. Only user-visible names, colors, icons and logos are rebranded. This avoids breaking existing configs and mixin references.

The source projects are pinned to immutable upstream commits and retain their original license and attribution files. The relevant upstream projects are GPL-licensed; their license notices must remain with any redistributed JARs.

## Current integration boundary

The dedicated 1.8.9 ZIP contains a `default-mods` folder with the RyClient client and NameTags, plus an `optional-alternative-menu` folder for the separate classic title-screen mod. The classic menu conflicts with the full client mod and must not be installed beside it. The package is a manually installable profile; it does **not** yet replace the launcher's default mod bundle or publish a stable release.

The in-game Cosmetics mod still uses its existing online-service integration for social and multiplayer sync. The RyClient Cloudflare Cosmetics Worker is a separate service and has not yet replaced every game-side cosmetics API call. Do not point the whole PolyPlus API client at the Worker: login, friends, parties and voice use a different protocol.
