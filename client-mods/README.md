# RyClient in-game mods

This directory holds the reproducible branding layer for the Minecraft mods that make up the in-game RyClient experience.

## Build pipeline

The GitHub Actions workflow `RyClient Minecraft 1.8.9 Mods` verifies the pinned RyClient JARs, resolves the exact runtime libraries, and assembles a dedicated Minecraft 1.8.9 (Ornithe) profile.

The 1.8.9 pack includes:
- **RyClient Cosmetics** — the in-game cosmetics renderer, wardrobe, lobby and social features, rebranded as RyClient.
- **RyClient NameTags** — player/entity nametag renderer, rebranded as RyClient NameTags with the RyClient cyan accent.
- **OneConfig, PolyCompose, Fabric Language Kotlin and Pylon** — pinned runtime libraries.
- **OSL modules selected for Minecraft 1.8.9** — only the compatible module JARs and their transitive OSL dependencies are included. The universal OSL archive is intentionally excluded because it embeds multiple variants for different historical Minecraft versions.

The classic standalone title-screen menu is built separately but is not included in the full 1.8.9 profile because its mod metadata declares a conflict with the full RyClient mod.

## Compatibility and licensing

Internal mod IDs, Java/Kotlin packages, mixin names and API identifiers are intentionally preserved. Only user-visible names, colors, icons and logos are rebranded. This avoids breaking existing configs and mixin references.

The source projects are pinned to immutable upstream commits and retain their original license and attribution files. The relevant upstream projects are GPL-licensed; their license notices must remain with any redistributed JARs.

## Current integration boundary

The dedicated 1.8.9 ZIP contains every required JAR under `default-mods/` and a README. Copy every JAR from that folder into the instance's `mods` folder. The same profile is also published as a generated MRPack through the launcher's metadata. The PR is still unmerged; the launcher metadata points to this development branch until the change is merged or redirected.

The in-game Cosmetics mod still uses its existing online-service integration for social and multiplayer sync. The RyClient Cloudflare Cosmetics Worker is a separate service and has not yet replaced every game-side cosmetics API call. Do not point the whole PolyPlus API client at the Worker: login, friends, parties and voice use a different protocol.
