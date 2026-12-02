# Cosmetics administration

The game client must never receive `ADMIN_TOKEN`. Keep it as a Cloudflare Worker secret and use it only from a trusted admin machine.

## 1. Configure the admin secret

In Cloudflare Dashboard, open **Workers & Pages → ryclient-cosmetics → Settings → Variables and Secrets**. Add a secret named `ADMIN_TOKEN` with a long random value. The current Worker deployment has no secret bound yet, so the admin routes return 401 until you add it. Do not put this value in the client, launcher, Git repository, or a public release.

PowerShell (run in a private terminal) can hold the token for the current session:

```powershell
$env:RYCLIENT_ADMIN_TOKEN = "PASTE_YOUR_ADMIN_TOKEN_HERE"
$api = "https://ryclient-cosmetics.ryclient.workers.dev"
$headers = @{ Authorization = "Bearer $env:RYCLIENT_ADMIN_TOKEN" }
```

## 2. Publish the asset

The current asset endpoint accepts HTTPS download URLs from GitHub Releases (the URL path must contain `/releases/download/`). Upload the archive to a GitHub Release first. The archive must be a valid RyClient cosmetic archive for the selected cosmetic type.

```powershell
$file = "C:\path\to\cape.zip"
$sha256 = (Get-FileHash $file -Algorithm SHA256).Hash.ToLower()
$size = (Get-Item $file).Length

$asset = Invoke-RestMethod -Method Post -Uri "$api/admin/assets" -Headers $headers -ContentType "application/json" -Body (@{
  source_url = "https://github.com/ReutMC/RyClient/releases/download/YOUR_TAG/cape.zip"
  object_key = "cosmetics/capes/founder-cape.zip"
  content_type = "application/zip"
  sha256 = $sha256
  size_bytes = $size
} | ConvertTo-Json)
$asset
```

Keep the returned `asset.id` and the SHA-256 value. The Worker serves the asset at `/asset/{id}`.

## 3. Create a cosmetic and variant

Example for a cape. Slot names use the lowercase API values such as `cape`, `hat`, `glasses`, `backpack`, `wings`, `left_hand`, and `right_hand`.

```powershell
$cosmetic = Invoke-RestMethod -Method Post -Uri "$api/admin/cosmetics" -Headers $headers -ContentType "application/json" -Body (@{
  type = "cape"
  name = "RyClient Founder Cape"
  description = "Founder cosmetic"
  base_price = 0
  asset_id = $asset.id
  allowed_slots = @("cape")
  published = $true
  variants = @(
    @{
      variant_name = "Default"
      name = "RyClient Founder Cape"
      asset_id = $asset.id
      allowed_slots = @("cape")
      hash = $sha256
    }
  )
} | ConvertTo-Json -Depth 10)

$cosmetic
# The response contains id and variant_ids.
```

Use the correct type/slot and archive format for each asset. Do not assume a cape archive is valid for a hat, emote, pet, or another model type.

## 4. Grant the variant to a Minecraft account

The account must first join once using RyClient with a verified online Minecraft session. The Worker registers that username and its Mojang UUID automatically. Then the admin endpoint can look up the UUID by username:

```powershell
$grant = Invoke-RestMethod -Method Post -Uri "$api/admin/grants" -Headers $headers -ContentType "application/json" -Body (@{
  username = "YOUR_EXACT_MINECRAFT_USERNAME"
  variant_ids = @($cosmetic.variant_ids[0])
} | ConvertTo-Json -Depth 5)

$grant
```

The response should contain `success: true` and the number of variants granted. A UUID may also be supplied as `player_uuid` when needed. The player name alone is not enough until that account has logged into RyClient at least once.

The response should contain `success: true` and the number of variants granted. Restart the game or refresh cosmetics; the client reads ownership from `GET /cosmetics/player`.

## Notes

- `/admin/assets`, `/admin/cosmetics`, `/admin/bundles`, and `/admin/grants` all require the Worker secret.
- Never send `ADMIN_TOKEN` to a player or put it in a launcher/mod config.
- The Worker session token used by the game is a separate, short-lived, Mojang-verified player token. It cannot grant cosmetics.
- The player must join an online-mode Minecraft session for the `hasJoined` verification used by `/account/login` to succeed.
- A cosmetic must have a published catalog row, a valid variant, a downloadable asset, and a matching SHA-256 value before the game can render it.
