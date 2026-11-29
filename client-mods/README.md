# RyClient in-game mods

This directory holds the reproducible branding layer for the Minecraft mods that make up the in-game RyClient experience.

## Build pipeline

The GitHub Actions workflow `RyClient Minecraft Mods` checks out pinned upstream source revisions for:

- **Main Menu** — OneClient's Minecraft title-screen replacement, rebranded as RyClient.
- **NameTags** — player/entity nametag renderer, rebranded as RyClient NameTags and using the RyClient cyan accent.
- **Cosmetics** — PolyPlus's in-game cosmetics renderer and wardrobe features, rebranded as RyClient Cosmetics.

The workflow applies `branding/apply-branding.py`, runs each upstream Gradle `check` and `buildAndCollect` tasks, uploads per-mod JAR artifacts, and packages them together as `ryclient-in-game-mods.zip`.

## Compatibility and licensing

Internal mod IDs, Java/Kotlin packages, mixin names and API identifiers are intentionally preserved. Only user-visible names, colors, icons and logos are rebranded. This avoids breaking existing configs and mixin references.

The source projects are pinned to immutable upstream commits and retain their original license and attribution files. The relevant upstream projects are GPL-licensed; their license notices must remain with any redistributed JARs.

## Current integration boundary

These are built JAR artifacts; this workflow does **not** yet add them to the launcher's default mod bundle or publish a stable release. The launcher bundle catalog still needs a RyClient-owned distribution entry before these mods replace the current bundled ones automatically.

The in-game Cosmetics mod still uses its existing online-service integration for social and multiplayer sync. The RyClient Cloudflare Cosmetics Worker is a separate service and has not yet replaced every game-side cosmetics API call. Do not point the whole PolyPlus API client at the Worker: login, friends, parties and voice use a different protocol.
