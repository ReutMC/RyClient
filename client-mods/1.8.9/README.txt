RyClient Minecraft 1.8.9 install package
=======================================

Target: Minecraft 1.8.9 using the Ornithe 1.8.9 loader profile.
This is not a Forge 1.8.9 build.

DEFAULT PROFILE
---------------
Copy EVERY JAR file from the default-mods folder into the instance mods folder.
This includes:
- RyClient.jar and RyClient-NameTags.jar
- OneConfig, PolyCompose, Fabric Language Kotlin and Pylon
- Only the OSL module JARs selected for Minecraft 1.8.9

Do not copy the OSL universal JAR: it contains module variants for many
different Minecraft versions and is intentionally not shipped in this package.

The standalone classic title-screen menu is not included because it conflicts
with the full RyClient mod. Keep only the JARs from default-mods.

RUNTIME
-------
The 1.8.9 Ornithe build declares Java 25 as its runtime requirement. Use a Java 25
runtime for this client profile.

BRANDING AND COMPATIBILITY
--------------------------
All player-visible OneClient labels, title text, lobby wordmarks, watermark
logos, startup/loading artwork, mod icons, and NameTag branding are replaced by
RyClient artwork and names. Internal legacy mod IDs and package names are kept
for mixin, configuration, and dependency compatibility.

The upstream mod licenses and attribution files are preserved inside the JARs.
