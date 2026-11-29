RyClient Minecraft 1.8.9 install package
=======================================

Target: Minecraft 1.8.9 using the Ornithe 1.8.9 loader profile.
This is not a Forge 1.8.9 build.

DEFAULT PROFILE
---------------
Copy both JAR files from default-mods into the instance mods folder:
- RyClient-*.jar
- RyClient-NameTags-*.jar

These provide the RyClient in-game client UI, cosmetics/social/wardrobe features,
and RyClient player NameTags.

OPTIONAL ALTERNATIVE MENU
-------------------------
The optional-alternative-menu folder contains the classic standalone RyClient
title-screen mod. It is an alternative to the main RyClient mod, not an extra mod.

Do NOT copy this JAR into the default profile together with RyClient: its legacy
mod metadata explicitly declares a conflict with the cosmetics/lobby mod. Use it
only in a separate profile where the default RyClient JAR is not installed.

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
