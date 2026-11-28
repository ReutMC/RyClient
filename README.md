# RyClient

**An independent, open-source Minecraft launcher and client.**

RyClient is a separately maintained project built from the source code of [Polyfrost OneClient / OneLauncher](https://github.com/Polyfrost/OneLauncher). This repository has its own commit history and product identity; it is not a GitHub fork.

## First targets

- Windows x64
- Minecraft Java Edition 1.8.9 and 1.21.x, with per-version validation
- A branded launcher, instance management, Java management and mod management
- Original RyClient features developed independently

## Upstream, licensing and attribution

The upstream workspace declares **GNU GPL v3 only (GPL-3.0-only)**. RyClient retains the upstream license and attribution in [LICENSE](./LICENSE) and [ATTRIBUTION.md](./ATTRIBUTION.md). Distribution of covered binaries requires providing the corresponding source and preserving applicable notices.

Polyfrost and OneClient trademarks, logos, artwork and reserved branding are not RyClient assets. RyClient uses original branding and does not imply endorsement by Polyfrost.

## Current status

The Rust workspace, application code, database migrations, text resources and generic SVG UI icons have been imported. Windows product metadata and RyClient branding are being applied. Original binary fonts, screenshots and loader artwork were not copied; the app currently uses Windows system-font fallbacks.

The project has not yet passed a clean Windows build or Minecraft launch test. The first validation targets are Windows x64, Minecraft 1.8.9 and selected 1.21.x releases.

## Build

The upstream workspace targets Rust 1.97 or later.

```powershell
cargo check -p oneclient_app
cargo build --release -p oneclient_app
cargo install cargo-packager --locked
cargo packager --release -p oneclient_app --formats nsis
```

The internal Rust crate names remain unchanged for compatibility with the imported workspace; the desktop product and installer are branded RyClient.
