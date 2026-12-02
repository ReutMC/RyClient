const JSON_HEADERS = {
  "content-type": "application/json; charset=utf-8",
  "access-control-allow-origin": "*",
  "access-control-allow-methods": "GET, POST, PUT, PATCH, DELETE, OPTIONS",
  "access-control-allow-headers": "Authorization, Content-Type",
  "cache-control": "no-store",
};

const reply = (data, status = 200, headers = {}) => new Response(
  JSON.stringify(data),
  { status, headers: { ...JSON_HEADERS, ...headers } },
);
const fail = (error, status = 400) => reply({ error }, status);
const now = () => new Date().toISOString();

function canonicalUuid(value) {
  const raw = String(value || "").replace(/-/g, "").toLowerCase();
  if (!/^[0-9a-f]{32}$/.test(raw)) return null;
  return `${raw.slice(0, 8)}-${raw.slice(8, 12)}-${raw.slice(12, 16)}-${raw.slice(16, 20)}-${raw.slice(20)}`;
}

function safeJson(value, fallback) {
  try { return value ? JSON.parse(value) : fallback; } catch { return fallback; }
}

async function sha256Hex(value) {
  const bytes = new TextEncoder().encode(value);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return [...new Uint8Array(digest)].map((v) => v.toString(16).padStart(2, "0")).join("");
}

function tokenFrom(request) {
  const value = request.headers.get("authorization") || "";
  const match = /^Bearer\s+(.+)$/i.exec(value);
  return match?.[1] || null;
}

async function authenticate(request, env) {
  const token = tokenFrom(request);
  if (!token) return null;
  const hash = await sha256Hex(token);
  const session = await env.DB.prepare(
    "SELECT player_uuid, expires_at FROM sessions WHERE token_hash = ? AND expires_at > ?",
  ).bind(hash, Math.floor(Date.now() / 1000)).first();
  if (!session) return null;
  return session.player_uuid;
}

async function requirePlayer(request, env) {
  const player = await authenticate(request, env);
  return player ? { player } : { response: fail("unauthorized", 401) };
}

function assetUrl(request, id) {
  return `${new URL(request.url).origin}/asset/${id}`;
}

function parseSlots(value) {
  const slots = safeJson(value, []);
  return Array.isArray(slots) ? slots.filter((s) => typeof s === "string") : [];
}

async function getOutfit(env, player, id) {
  const row = await env.DB.prepare(
    `SELECT id, name, favorite, skin_id, mojang_cape_id, particle_color, blank,
            equipped_json, created_at, updated_at
     FROM outfits WHERE player_uuid = ? AND id = ?`,
  ).bind(player, id).first();
  if (!row) return null;
  return {
    id: row.id,
    name: row.name,
    favorite: Boolean(row.favorite),
    skin_id: row.skin_id,
    mojang_cape_id: row.mojang_cape_id,
    particle_color: row.particle_color,
    blank: Boolean(row.blank),
    equipped: safeJson(row.equipped_json, {}),
    created_at: row.created_at,
    updated_at: row.updated_at,
  };
}

async function listPlayerCosmetics(request, env, player) {
  const rows = await env.DB.prepare(
    `SELECT c.id AS cosmetic_id, c.type, c.name AS cosmetic_name,
            c.allowed_slots_json, v.id AS variant_id, v.name AS variant_name,
            v.model_variant AS model, v.allowed_slots_json AS variant_slots, v.asset_id,
            v.cover_asset_id, COALESCE(NULLIF(v.hash, ''), a.sha256, '') AS hash,
            pc.expires_at
     FROM player_cosmetics pc
     JOIN cosmetic_variants v ON v.id = pc.variant_id
     JOIN cosmetics c ON c.id = v.cosmetic_id
     LEFT JOIN assets a ON a.id = v.asset_id
     WHERE pc.player_uuid = ? ORDER BY c.id, v.id`,
  ).bind(player).all();

  const grouped = new Map();
  const emotes = [];
  const expiring = {};
  for (const row of rows.results || []) {
    const id = Number(row.variant_id);
    if (row.expires_at) expiring[id] = row.expires_at;
    const url = row.asset_id ? assetUrl(request, row.asset_id) : null;
    if (row.type === "emote") {
      emotes.push({ id, name: row.variant_name || row.cosmetic_name, ...(url ? { url } : {}), hash: row.hash || "" });
      continue;
    }
    if (!grouped.has(row.cosmetic_id)) {
      grouped.set(row.cosmetic_id, {
        id: Number(row.cosmetic_id),
        type: row.type,
        name: row.cosmetic_name,
        allowed_slots: parseSlots(row.allowed_slots_json),
        variants: [],
      });
    }
    grouped.get(row.cosmetic_id).variants.push({
      id,
      name: row.variant_name || row.cosmetic_name,
      ...(row.model ? { model: row.model } : {}),
      allowed_slots: parseSlots(row.variant_slots),
      ...(url ? { url } : {}),
      ...(row.cover_asset_id ? { cover_url: assetUrl(request, row.cover_asset_id) } : {}),
      hash: row.hash || "",
    });
  }

  const equippedRows = await env.DB.prepare(
    "SELECT body_slot, variant_id FROM equipped_cosmetics WHERE player_uuid = ?",
  ).bind(player).all();
  const equipped = {};
  for (const row of equippedRows.results || []) equipped[row.body_slot] = Number(row.variant_id);
  const preference = await env.DB.prepare(
    "SELECT particle_color FROM player_preferences WHERE player_uuid = ?",
  ).bind(player).first();

  return reply({
    cosmetics: [...grouped.values()],
    emotes,
    equipped,
    particle_color: preference?.particle_color ?? null,
    expiring,
  });
}

async function setPlayerCosmetics(request, env, player) {
  const body = await request.json().catch(() => null);
  if (!body || !body.equipped || typeof body.equipped !== "object" || Array.isArray(body.equipped)) {
    return fail("invalid_equipped_payload");
  }
  const statements = [];
  for (const [slot, rawId] of Object.entries(body.equipped)) {
    if (!/^[a-z_]{1,32}$/.test(slot)) return fail("invalid_body_slot");
    if (rawId === null) {
      statements.push(env.DB.prepare(
        "DELETE FROM equipped_cosmetics WHERE player_uuid = ? AND body_slot = ?",
      ).bind(player, slot));
      continue;
    }
    const id = Number(rawId);
    if (!Number.isSafeInteger(id) || id < 1) return fail("invalid_variant_id");
    const owned = await env.DB.prepare(
      `SELECT v.id FROM player_cosmetics pc
       JOIN cosmetic_variants v ON v.id = pc.variant_id
       JOIN cosmetics c ON c.id = v.cosmetic_id
       WHERE pc.player_uuid = ? AND v.id = ?
         AND (EXISTS (SELECT 1 FROM json_each(v.allowed_slots_json) WHERE value = ?)
           OR (json_array_length(v.allowed_slots_json) = 0 AND
             (json_array_length(c.allowed_slots_json) = 0 OR EXISTS (
               SELECT 1 FROM json_each(c.allowed_slots_json) WHERE value = ?
             ))))`,
    ).bind(player, id, slot, slot).first();
    if (!owned) return fail("cosmetic_not_owned_or_slot_not_allowed", 403);
    statements.push(env.DB.prepare(
      `INSERT INTO equipped_cosmetics(player_uuid, body_slot, variant_id)
       VALUES(?, ?, ?) ON CONFLICT(player_uuid, body_slot)
       DO UPDATE SET variant_id = excluded.variant_id`,
    ).bind(player, slot, id));
  }
  if (statements.length) await env.DB.batch(statements);
  return reply({ success: true });
}


async function listCosmeticCatalog(request, env) {
  const rows = await env.DB.prepare(
    `SELECT c.id AS cosmetic_id, c.type, c.name AS cosmetic_name,
            c.allowed_slots_json, v.id AS variant_id, v.name AS variant_name,
            v.model_variant AS model, v.allowed_slots_json AS variant_slots, v.asset_id,
            v.cover_asset_id, COALESCE(NULLIF(v.hash, ''), a.sha256, '') AS hash
     FROM cosmetics c
     JOIN cosmetic_variants v ON v.cosmetic_id = c.id
     LEFT JOIN assets a ON a.id = v.asset_id
     WHERE c.published = 1 ORDER BY c.id, v.variant_order, v.id`,
  ).all();
  const grouped = new Map();
  for (const row of rows.results || []) {
    if (!grouped.has(row.cosmetic_id)) {
      grouped.set(row.cosmetic_id, {
        id: Number(row.cosmetic_id),
        type: row.type,
        name: row.cosmetic_name,
        allowed_slots: parseSlots(row.allowed_slots_json),
        variants: [],
      });
    }
    const url = row.asset_id ? assetUrl(request, row.asset_id) : null;
    const coverUrl = row.cover_asset_id ? assetUrl(request, row.cover_asset_id) : null;
    grouped.get(row.cosmetic_id).variants.push({
      id: Number(row.variant_id),
      name: row.variant_name || row.cosmetic_name,
      ...(row.model ? { model: row.model } : {}),
      allowed_slots: parseSlots(row.variant_slots),
      ...(url ? { url } : {}),
      ...(coverUrl ? { cover_url: coverUrl } : {}),
      hash: row.hash || "",
    });
  }
  return reply({ cosmetics: [...grouped.values()] });
}

async function storeSearch(request, env) {
  const url = new URL(request.url);
  const page = Math.max(1, Math.min(10000, Number(url.searchParams.get("page") || 1)));
  const limit = Math.max(1, Math.min(100, Number(url.searchParams.get("nb") || 24)));
  const sort = url.searchParams.get("sort") || "popularity";
  const typeValues = (url.searchParams.get("types") || "").split(",").map(value => value.trim()).filter(Boolean);
  const tags = (url.searchParams.get("tags") || "").split(",").map(value => value.trim()).filter(Boolean);
  const text = (url.searchParams.get("text") || "").trim().slice(0, 100);

  const filters = ["c.published = 1"];
  const values = [];
  if (typeValues.length) {
    filters.push(`c.type IN (${typeValues.map(() => "?").join(",")})`);
    values.push(...typeValues);
  }
  if (text) {
    filters.push("(lower(c.name) LIKE lower(?) OR lower(COALESCE(c.description, '')) LIKE lower(?))");
    values.push(`%${text}%`, `%${text}%`);
  }
  for (const tag of tags) {
    filters.push(`(
      EXISTS (SELECT 1 FROM json_each(c.tags_json, '$.colors') WHERE lower(value) = lower(?))
      OR EXISTS (SELECT 1 FROM json_each(c.tags_json, '$.custom') WHERE lower(value) = lower(?))
      OR EXISTS (SELECT 1 FROM json_each(c.tags_json, '$.category') WHERE lower(value) = lower(?))
    )`);
    values.push(tag, tag, tag);
  }

  const where = filters.join(" AND ");
  const orderBy = ({
    newest: "c.created_at DESC, c.id DESC",
    oldest: "c.created_at ASC, c.id ASC",
    ascending: "c.base_price ASC, c.id DESC",
    descending: "c.base_price DESC, c.id DESC",
    popularity: "c.popularity DESC, c.id DESC",
  })[sort] || "c.popularity DESC, c.id DESC";

  const total = await env.DB.prepare(
    `SELECT COUNT(*) AS total_items FROM cosmetics c WHERE ${where}`,
  ).bind(...values).first();
  const result = await env.DB.prepare(
    `SELECT c.* FROM cosmetics c WHERE ${where}
     ORDER BY ${orderBy} LIMIT ? OFFSET ?`,
  ).bind(...values, limit, (page - 1) * limit).all();

  const items = [];
  for (const c of result.results || []) {
    const variants = await env.DB.prepare(
      `SELECT id, variant_name, model_variant, variant_order, asset_id,
              cover_asset_id, preview_url FROM cosmetic_variants
       WHERE cosmetic_id = ? ORDER BY variant_order, id`,
    ).bind(c.id).all();
    items.push({
      id: c.id,
      name: c.name,
      description: c.description,
      type: c.type,
      base_price: c.base_price,
      sale: safeJson(c.sale_json, null),
      asset_id: c.asset_id,
      cover_asset_id: c.cover_asset_id,
      preview_url: c.preview_url,
      created_at: c.created_at,
      tags: safeJson(c.tags_json, { colors: [], custom: [], category: [] }),
      ...(variants.results?.length ? { variants: variants.results.map(v => ({
        id: v.id,
        variant_name: v.variant_name,
        model_variant: v.model_variant,
        variant_order: v.variant_order,
        asset_id: v.asset_id,
        cover_asset_id: v.cover_asset_id,
        preview_url: v.preview_url,
      })) } : {}),
    });
  }
  const totalItems = Number(total?.total_items || 0);
  return reply({
    results: items,
    pagination: {
      count: items.length,
      page,
      total_items: totalItems,
      total_pages: Math.ceil(totalItems / limit),
    },
  });
}

async function storeView(request, env, id) {
  const c = await env.DB.prepare(
    "SELECT * FROM cosmetics WHERE id = ? AND published = 1",
  ).bind(id).first();
  if (!c) return fail("cosmetic_not_found", 404);
  const variants = await env.DB.prepare(
    `SELECT id, variant_name, model_variant, variant_order, asset_id,
            cover_asset_id, preview_url FROM cosmetic_variants
     WHERE cosmetic_id = ? ORDER BY variant_order, id`,
  ).bind(id).all();
  return reply({
    store_product_id: c.store_product_id,
    id: Number(c.id),
    name: c.name,
    description: c.description,
    type: c.type,
    base_price: c.base_price,
    sale: safeJson(c.sale_json, null),
    asset_id: c.asset_id,
    cover_asset_id: c.cover_asset_id,
    preview_url: c.preview_url,
    created_at: c.created_at,
    tags: safeJson(c.tags_json, { colors: [], custom: [], category: [] }),
    variants: (variants.results || []).map(v => ({
      id: Number(v.id),
      variant_name: v.variant_name,
      model_variant: v.model_variant,
      variant_order: v.variant_order,
      asset_id: v.asset_id,
      cover_asset_id: v.cover_asset_id,
      preview_url: v.preview_url,
    })),
  });
}

async function storeSuggest(request, env) {
  const term = (new URL(request.url).searchParams.get("text") || "").trim().slice(0, 80);
  if (!term) return reply({ cosmetics: [] });
  const rows = await env.DB.prepare(
    `SELECT c.id, c.name, c.type, c.cover_asset_id,
       COALESCE((SELECT MIN(v.id) FROM cosmetic_variants v WHERE v.cosmetic_id = c.id), c.id) AS representative_id
     FROM cosmetics c WHERE c.published = 1 AND c.name LIKE ?
     ORDER BY c.popularity DESC, c.id DESC LIMIT 5`,
  ).bind(`%${term}%`).all();
  return reply({ cosmetics: (rows.results || []).map(c => ({
    id: c.representative_id,
    name: c.name,
    type: c.type,
    cover_asset_id: c.cover_asset_id,
  })) });
}

async function listBundles(request, env) {
  const url = new URL(request.url);
  const page = Math.max(1, Math.min(10000, Number(url.searchParams.get("page") || 1)));
  const limit = Math.max(1, Math.min(100, Number(url.searchParams.get("nb") || 24)));
  const text = (url.searchParams.get("text") || "").trim().slice(0, 100);
  const where = text
    ? "published = 1 AND (lower(name) LIKE lower(?) OR lower(COALESCE(description, '')) LIKE lower(?))"
    : "published = 1";
  const values = text ? [`%${text}%`, `%${text}%`] : [];
  const total = await env.DB.prepare(
    `SELECT COUNT(*) AS total_items FROM bundles WHERE ${where}`,
  ).bind(...values).first();
  const rows = await env.DB.prepare(
    `SELECT id, name, description, created_at, asset_id, base_price,
            sale_json, store_product_id FROM bundles
     WHERE ${where} ORDER BY id DESC LIMIT ? OFFSET ?`,
  ).bind(...values, limit, (page - 1) * limit).all();
  const bundles = (rows.results || []).map(b => ({
    id: b.id,
    name: b.name,
    description: b.description,
    created_at: b.created_at,
    asset_id: b.asset_id,
    base_price: b.base_price,
    sale: safeJson(b.sale_json, null),
    store_product_id: b.store_product_id,
  }));
  const totalItems = Number(total?.total_items || 0);
  return reply({
    bundles,
    pagination: {
      count: bundles.length,
      page,
      total_items: totalItems,
      total_pages: Math.ceil(totalItems / limit),
    },
  });
}

async function bundleView(request, env, id) {
  const bundle = await env.DB.prepare(
    "SELECT id, name, description, created_at, asset_id, base_price, sale_json, store_product_id FROM bundles WHERE id = ? AND published = 1",
  ).bind(id).first();
  if (!bundle) return fail("bundle_not_found", 404);
  const items = await env.DB.prepare(
    `SELECT v.id AS variant_id, c.type
     FROM bundle_items bi
     JOIN cosmetic_variants v ON v.id = bi.variant_id
     JOIN cosmetics c ON c.id = v.cosmetic_id
     WHERE bi.bundle_id = ? ORDER BY v.id`,
  ).bind(id).all();
  const cosmetics = [];
  const emotes = [];
  for (const item of items.results || []) {
    (item.type === "emote" ? emotes : cosmetics).push(Number(item.variant_id));
  }
  return reply({
    bundle: {
      id: Number(bundle.id),
      name: bundle.name,
      description: bundle.description,
      created_at: bundle.created_at,
      asset_id: bundle.asset_id,
      base_price: bundle.base_price,
      sale: safeJson(bundle.sale_json, null),
      store_product_id: bundle.store_product_id,
    },
    cosmetics,
    emotes,
  });
}

async function listOutfits(request, env, player) {
  const [rows, active] = await Promise.all([
    env.DB.prepare("SELECT id FROM outfits WHERE player_uuid = ? ORDER BY id DESC LIMIT 100").bind(player).all(),
    env.DB.prepare("SELECT active_outfit_id FROM player_preferences WHERE player_uuid = ?").bind(player).first(),
  ]);
  const outfits = [];
  for (const row of rows.results || []) {
    const outfit = await getOutfit(env, player, row.id);
    if (outfit) outfits.push(outfit);
  }
  return reply({ outfits, active_outfit_id: active?.active_outfit_id ?? null, limit: 100 });
}

async function createOutfit(request, env, player) {
  const body = await request.json().catch(() => ({}));
  if (body.skin_id != null) {
    const ownsSkin = await env.DB.prepare("SELECT id FROM skins WHERE player_uuid = ? AND id = ?").bind(player, Number(body.skin_id)).first();
    if (!ownsSkin) return fail("skin_not_owned", 403);
  }
  const equippedRows = await env.DB.prepare(
    "SELECT body_slot, variant_id FROM equipped_cosmetics WHERE player_uuid = ?",
  ).bind(player).all();
  const equipped = Object.fromEntries((equippedRows.results || []).map(r => [r.body_slot, r.variant_id]));
  const result = await env.DB.prepare(
    `INSERT INTO outfits(player_uuid, name, skin_id, mojang_cape_id, particle_color, equipped_json)
     VALUES(?, ?, ?, ?, ?, ?) RETURNING id`,
  ).bind(
    player,
    typeof body.name === "string" && body.name.trim() ? body.name.trim().slice(0, 48) : "Outfit",
    body.skin_id ?? null,
    body.mojang_cape_id ?? null,
    body.particle_color ?? null,
    JSON.stringify(equipped),
  ).first();
  return reply(await getOutfit(env, player, result.id), 201);
}

async function updateOutfit(request, env, player, id) {
  const old = await getOutfit(env, player, id);
  if (!old) return fail("outfit_not_found", 404);
  const body = await request.json().catch(() => null);
  if (!body || typeof body !== "object") return fail("invalid_body");
  if (Object.hasOwn(body, "skin_id") && body.skin_id != null) {
    const ownsSkin = await env.DB.prepare("SELECT id FROM skins WHERE player_uuid = ? AND id = ?").bind(player, Number(body.skin_id)).first();
    if (!ownsSkin) return fail("skin_not_owned", 403);
  }
  const allowed = ["name", "favorite", "skin_id", "mojang_cape_id", "particle_color", "blank"];
  const changes = allowed.filter(k => Object.hasOwn(body, k));
  if (!changes.length) return reply(old);
  const values = changes.map(k => {
    const v = body[k];
    if (k === "favorite" || k === "blank") return v ? 1 : 0;
    if (k === "name") return String(v).trim().slice(0, 48) || "Outfit";
    return v;
  });
  const set = changes.map(k => `${k} = ?`).join(", ");
  await env.DB.prepare(`UPDATE outfits SET ${set}, updated_at = ? WHERE id = ? AND player_uuid = ?`)
    .bind(...values, now(), id, player).run();
  return reply(await getOutfit(env, player, id));
}

async function applyOutfit(env, player, id) {
  const outfit = await getOutfit(env, player, id);
  if (!outfit) return fail("outfit_not_found", 404);
  const entries = Object.entries(outfit.equipped || {});
  const statements = [env.DB.prepare("DELETE FROM equipped_cosmetics WHERE player_uuid = ?").bind(player)];
  for (const [slot, rawVariantId] of entries) {
    if (!/^[a-z_]{1,32}$/.test(slot)) return fail("invalid_body_slot");
    const variantId = Number(rawVariantId);
    if (!Number.isSafeInteger(variantId) || variantId < 1) return fail("invalid_variant_id");
    const owned = await env.DB.prepare(
      `SELECT v.id FROM player_cosmetics pc
       JOIN cosmetic_variants v ON v.id = pc.variant_id
       JOIN cosmetics c ON c.id = v.cosmetic_id
       WHERE pc.player_uuid = ? AND v.id = ?
         AND (EXISTS (SELECT 1 FROM json_each(v.allowed_slots_json) WHERE value = ?)
           OR (json_array_length(v.allowed_slots_json) = 0 AND
             (json_array_length(c.allowed_slots_json) = 0 OR EXISTS (
               SELECT 1 FROM json_each(c.allowed_slots_json) WHERE value = ?
             ))))`,
    ).bind(player, variantId, slot, slot).first();
    if (!owned) return fail("cosmetic_not_owned_or_slot_not_allowed", 403);
    statements.push(env.DB.prepare(
      "INSERT INTO equipped_cosmetics(player_uuid, body_slot, variant_id) VALUES(?, ?, ?)",
    ).bind(player, slot, variantId));
  }
  statements.push(env.DB.prepare(
    `INSERT INTO player_preferences(player_uuid, active_outfit_id, particle_color)
     VALUES(?, ?, ?) ON CONFLICT(player_uuid) DO UPDATE SET
     active_outfit_id = excluded.active_outfit_id,
     particle_color = excluded.particle_color`,
  ).bind(player, id, outfit.particle_color));
  await env.DB.batch(statements);
  const skin = outfit.skin_id
    ? await env.DB.prepare("SELECT id, name, model, url, hash, favorite, created_at FROM skins WHERE player_uuid = ? AND id = ?")
      .bind(player, outfit.skin_id).first()
    : null;
  if (skin) skin.favorite = Boolean(skin.favorite);
  return reply({ outfit, skin, adopted: false });
}

async function listSkins(env, player) {
  const rows = await env.DB.prepare(
    "SELECT id, name, model, url, hash, favorite, created_at FROM skins WHERE player_uuid = ? ORDER BY id DESC LIMIT 100",
  ).bind(player).all();
  return reply({ skins: (rows.results || []).map(s => ({ ...s, favorite: Boolean(s.favorite) })), limit: 100 });
}

async function addSkin(request, env, player) {
  const body = await request.json().catch(() => null);
  const hash = String(body?.texture_hash || "").toLowerCase();
  const model = body?.model;
  if (!/^[a-f0-9]{32,64}$/.test(hash)) return fail("invalid_texture_hash");
  if (model !== "classic" && model !== "slim") return fail("invalid_skin_model");
  const url = `https://textures.minecraft.net/texture/${hash}`;
  const check = await fetch(url, { method: "HEAD" });
  if (!check.ok || !(check.headers.get("content-type") || "").includes("image")) {
    return fail("skin_texture_not_found", 422);
  }
  const result = await env.DB.prepare(
    `INSERT INTO skins(player_uuid, name, model, url, hash)
     VALUES(?, ?, ?, ?, ?) RETURNING id, name, model, url, hash, favorite, created_at`,
  ).bind(player, String(body.name || "Skin").trim().slice(0, 48) || "Skin", model, url, hash).first();
  result.favorite = Boolean(result.favorite);
  return reply(result, 201);
}

async function editSkin(request, env, player, id) {
  const old = await env.DB.prepare("SELECT id FROM skins WHERE player_uuid = ? AND id = ?").bind(player, id).first();
  if (!old) return fail("skin_not_found", 404);
  const body = await request.json().catch(() => null);
  if (!body || typeof body !== "object") return fail("invalid_body");
  const fields = [];
  const values = [];
  if (Object.hasOwn(body, "name")) { fields.push("name = ?"); values.push(String(body.name).trim().slice(0, 48) || "Skin"); }
  if (Object.hasOwn(body, "favorite")) { fields.push("favorite = ?"); values.push(body.favorite ? 1 : 0); }
  if (!fields.length) return fail("no_supported_fields");
  await env.DB.prepare(`UPDATE skins SET ${fields.join(", ")} WHERE player_uuid = ? AND id = ?`)
    .bind(...values, player, id).run();
  const skin = await env.DB.prepare("SELECT id, name, model, url, hash, favorite, created_at FROM skins WHERE player_uuid = ? AND id = ?")
    .bind(player, id).first();
  skin.favorite = Boolean(skin.favorite);
  return reply(skin);
}

async function createCheckout(request, env, player) {
  const body = await request.json().catch(() => null);
  if (!Array.isArray(body?.products) || body.products.length < 1 || body.products.length > 50) return fail("invalid_products");
  // Do not pretend to process paid orders. Free catalog items can be granted safely.
  const granted = new Set();
  for (const rawProduct of body.products) {
    const product = String(rawProduct);
    const item = await env.DB.prepare(
      "SELECT id, base_price, sale_json FROM cosmetics WHERE store_product_id = ? AND published = 1",
    ).bind(product).first();
    if (item) {
      const sale = safeJson(item.sale_json, null);
      const price = sale && Number.isFinite(Number(sale.price)) ? Number(sale.price) : Number(item.base_price || 0);
      if (price > 0) return fail("payment_provider_not_configured", 503);
      const variants = await env.DB.prepare("SELECT id FROM cosmetic_variants WHERE cosmetic_id = ?").bind(item.id).all();
      for (const variant of variants.results || []) granted.add(Number(variant.id));
      continue;
    }
    const bundle = await env.DB.prepare(
      "SELECT id, base_price, sale_json FROM bundles WHERE store_product_id = ? AND published = 1",
    ).bind(product).first();
    if (!bundle) return fail("product_not_found", 404);
    const bundleSale = safeJson(bundle.sale_json, null);
    const bundlePrice = bundleSale && Number.isFinite(Number(bundleSale.price)) ? Number(bundleSale.price) : Number(bundle.base_price || 0);
    if (bundlePrice > 0) return fail("payment_provider_not_configured", 503);
    const bundleItems = await env.DB.prepare("SELECT variant_id FROM bundle_items WHERE bundle_id = ?").bind(bundle.id).all();
    for (const variant of bundleItems.results || []) granted.add(Number(variant.variant_id));
  }
  if (granted.size) {
    await env.DB.batch([...granted].map(id => env.DB.prepare(
      "INSERT OR IGNORE INTO player_cosmetics(player_uuid, variant_id) VALUES(?, ?)",
    ).bind(player, id)));
  }
  await env.DB.prepare(
    "INSERT INTO transactions(player_uuid, provider, status, amount_minor, currency) VALUES(?, 'internal', 'completed', 0, 'USD')",
  ).bind(player).run();
  return reply({ url: "", completed: true });
}

async function listTransactions(env, player) {
  const rows = await env.DB.prepare(
    "SELECT id, provider, status, amount_minor, currency FROM transactions WHERE player_uuid = ? ORDER BY id DESC LIMIT 100",
  ).bind(player).all();
  return reply({ transactions: rows.results || [] });
}

async function constantTimeEqual(a, b) {
  const encoder = new TextEncoder();
  const [leftDigest, rightDigest] = await Promise.all([
    crypto.subtle.digest("SHA-256", encoder.encode(String(a || ""))),
    crypto.subtle.digest("SHA-256", encoder.encode(String(b || ""))),
  ]);
  const left = new Uint8Array(leftDigest);
  const right = new Uint8Array(rightDigest);
  let mismatch = 0;
  for (let index = 0; index < left.length; index += 1) {
    mismatch |= left[index] ^ right[index];
  }
  return mismatch === 0;
}

async function requireAdmin(request, env) {
  const token = tokenFrom(request);
  if (!env.ADMIN_TOKEN || !(await constantTimeEqual(token || "", env.ADMIN_TOKEN))) {
    return fail("admin_unauthorized", 401);
  }
  return null;
}

async function adminCreateAsset(request, env) {
  const body = await request.json().catch(() => null);
  if (!body || typeof body !== "object") return fail("invalid_body");
  let source;
  try { source = new URL(body.source_url); } catch { return fail("invalid_source_url"); }
  if (source.protocol !== "https:" || source.hostname !== "github.com" || !source.pathname.includes("/releases/download/")) return fail("source_must_be_github_release_https");
  const check = await fetch(source, { method: "HEAD", redirect: "follow" });
  if (!check.ok) return fail("asset_source_not_found", 422);
  const objectKey = String(body.object_key || source.pathname.split("/").pop()).slice(0, 240);
  const contentType = String(body.content_type || check.headers.get("content-type") || "application/octet-stream").slice(0, 120);
  const sha = String(body.sha256 || "");
  if (!/^[a-f0-9]{64}$/i.test(sha)) return fail("sha256_required");
  const size = Number(body.size_bytes || check.headers.get("content-length") || 0);
  if (!Number.isSafeInteger(size) || size < 0) return fail("invalid_size");
  const result = await env.DB.prepare(
    `INSERT INTO assets(object_key, source_url, content_type, sha256, size_bytes)
     VALUES(?, ?, ?, ?, ?) RETURNING id, object_key, content_type, sha256, size_bytes`,
  ).bind(objectKey, source.href, contentType, sha.toLowerCase(), size).first();
  return reply(result, 201);
}

async function adminCreateCosmetic(request, env) {
  const body = await request.json().catch(() => null);
  if (!body || typeof body !== "object" || !Array.isArray(body.variants) || !body.variants.length) return fail("invalid_cosmetic_payload");
  const validTypes = new Set(["cape", "emote", "backpack", "glasses", "wings", "glove", "hat", "aura", "boots", "shoulder", "pet"]);
  if (!validTypes.has(body.type) || typeof body.name !== "string" || !body.name.trim()) return fail("invalid_cosmetic_metadata");
  const result = await env.DB.prepare(
    `INSERT INTO cosmetics(type, name, description, base_price, sale_json, tags_json,
       asset_id, cover_asset_id, preview_url, store_product_id, allowed_slots_json, popularity, published)
     VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id`,
  ).bind(
    body.type, body.name.trim().slice(0, 80), body.description || null,
    body.base_price ?? 0, body.sale ? JSON.stringify(body.sale) : null,
    JSON.stringify(body.tags || { colors: [], custom: [], category: [] }),
    body.asset_id ?? null, body.cover_asset_id ?? null, body.preview_url || null,
    body.store_product_id || null,
    JSON.stringify(Array.isArray(body.allowed_slots) ? body.allowed_slots : []),
    Number(body.popularity || 0), body.published === false ? 0 : 1,
  ).first();
  const statements = body.variants.map((v, index) => env.DB.prepare(
    `INSERT INTO cosmetic_variants(cosmetic_id, variant_name, model_variant, variant_order,
       asset_id, cover_asset_id, preview_url, name, allowed_slots_json, hash)
     VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
  ).bind(
    result.id, v.variant_name || null, v.model_variant || null, Number(v.variant_order ?? index),
    v.asset_id ?? body.asset_id ?? null, v.cover_asset_id ?? body.cover_asset_id ?? null,
    v.preview_url || null, v.name || body.name, JSON.stringify(Array.isArray(v.allowed_slots) ? v.allowed_slots : (body.allowed_slots || [])),
    String(v.hash || ""),
  ));
  await env.DB.batch(statements);
  const createdVariants = await env.DB.prepare(
    "SELECT id FROM cosmetic_variants WHERE cosmetic_id = ? ORDER BY variant_order, id",
  ).bind(result.id).all();
  return reply({
    id: result.id,
    variant_ids: (createdVariants.results || []).map((variant) => Number(variant.id)),
  }, 201);
}

async function adminCreateBundle(request, env) {
  const body = await request.json().catch(() => null);
  if (!body || typeof body !== "object" || typeof body.name !== "string" || !body.name.trim()) return fail("invalid_bundle_payload");
  if (body.base_price != null && (!Number.isFinite(Number(body.base_price)) || Number(body.base_price) < 0)) return fail("invalid_bundle_price");
  const variants = Array.isArray(body.variant_ids) ? [...new Set(body.variant_ids.map(Number))] : [];
  if (variants.some(id => !Number.isSafeInteger(id) || id < 1)) return fail("invalid_variant_ids");
  if (variants.length) {
    const placeholders = variants.map(() => "?").join(",");
    const existing = await env.DB.prepare(`SELECT COUNT(*) AS count FROM cosmetic_variants WHERE id IN (${placeholders})`).bind(...variants).first();
    if (Number(existing?.count || 0) !== variants.length) return fail("variant_not_found", 404);
  }
  const result = await env.DB.prepare(
    `INSERT INTO bundles(name, description, asset_id, base_price, sale_json, store_product_id, published)
     VALUES(?, ?, ?, ?, ?, ?, ?) RETURNING id`,
  ).bind(
    body.name.trim().slice(0, 80), body.description || null, body.asset_id ?? null,
    body.base_price ?? 0, body.sale ? JSON.stringify(body.sale) : null,
    body.store_product_id || null, body.published === false ? 0 : 1,
  ).first();
  if (variants.length) await env.DB.batch(variants.map(id => env.DB.prepare(
    "INSERT INTO bundle_items(bundle_id, variant_id) VALUES(?, ?)",
  ).bind(result.id, id)));
  return reply({ id: result.id }, 201);
}

async function adminGrantCosmetics(request, env) {
  const body = await request.json().catch(() => null);
  const username = String(body?.username || "").trim().slice(0, 16);
  let player = canonicalUuid(body?.player_uuid);
  if (!player && username) {
    const registered = await env.DB.prepare(
      "SELECT uuid FROM players WHERE lower(username) = lower(?) ORDER BY updated_at DESC LIMIT 1",
    ).bind(username).first();
    player = canonicalUuid(registered?.uuid);
  }
  if (!player || !Array.isArray(body?.variant_ids) || body.variant_ids.length < 1 || body.variant_ids.length > 100) return fail("player_or_variants_not_found", 404);
  const variants = [...new Set(body.variant_ids.map(Number))];
  if (variants.some(id => !Number.isSafeInteger(id) || id < 1)) return fail("invalid_variant_ids");
  const placeholders = variants.map(() => "?").join(",");
  const existing = await env.DB.prepare(`SELECT COUNT(*) AS count FROM cosmetic_variants WHERE id IN (${placeholders})`).bind(...variants).first();
  if (Number(existing?.count || 0) !== variants.length) return fail("variant_not_found", 404);
  await env.DB.prepare(
    `INSERT INTO players(uuid, username, updated_at) VALUES(?, ?, ?)
     ON CONFLICT(uuid) DO UPDATE SET username = excluded.username, updated_at = excluded.updated_at`,
  ).bind(player, username || "Player", now()).run();
  await env.DB.batch(variants.map(id => env.DB.prepare(
    "INSERT OR IGNORE INTO player_cosmetics(player_uuid, variant_id, expires_at) VALUES(?, ?, ?)",
  ).bind(player, id, body.expires_at || null)));
  return reply({ success: true, player_uuid: player, granted: variants.length });
}

async function serveAsset(request, env, id, ctx) {
  const cacheKey = new Request(new URL(request.url).toString(), { method: "GET" });
  const cached = await caches.default.match(cacheKey);
  if (cached) return cached;
  const asset = await env.DB.prepare(
    "SELECT source_url, content_type, sha256 FROM assets WHERE id = ?",
  ).bind(id).first();
  if (!asset) return fail("asset_not_found", 404);
  const response = await fetch(asset.source_url, { redirect: "follow" });
  if (!response.ok) return fail("asset_origin_failed", 502);
  const headers = new Headers(response.headers);
  headers.set("content-type", asset.content_type || headers.get("content-type") || "application/octet-stream");
  headers.set("cache-control", "public, max-age=86400, s-maxage=604800, stale-while-revalidate=604800");
  headers.set("access-control-allow-origin", "*");
  headers.set("x-content-sha256", asset.sha256);
  const output = new Response(response.body, { status: 200, headers });
  ctx?.waitUntil?.(caches.default.put(cacheKey, output.clone()));
  return output;
}

async function login(request, env) {
  const url = new URL(request.url);
  const username = (url.searchParams.get("username") || "").trim();
  const serverId = (url.searchParams.get("server_id") || "").trim();
  if (!username || !serverId || username.length > 16 || serverId.length > 128) return fail("invalid_login_request", 400);

  const checkUrl = new URL("https://sessionserver.mojang.com/session/minecraft/hasJoined");
  checkUrl.searchParams.set("username", username);
  checkUrl.searchParams.set("serverId", serverId);
  const check = await fetch(checkUrl, { headers: { "accept": "application/json" } });
  if (check.status !== 200) return fail("minecraft_session_not_verified", 401);
  const profile = await check.json().catch(() => null);
  const player = canonicalUuid(profile?.id);
  if (!player || String(profile?.name || "").toLowerCase() !== username.toLowerCase()) return fail("invalid_minecraft_profile", 401);

  await env.DB.prepare(
    `INSERT INTO players(uuid, username, updated_at) VALUES(?, ?, ?)
     ON CONFLICT(uuid) DO UPDATE SET username = excluded.username, updated_at = excluded.updated_at`,
  ).bind(player, profile.name, now()).run();
  await env.DB.prepare("INSERT OR IGNORE INTO player_preferences(player_uuid) VALUES(?)").bind(player).run();
  await env.DB.prepare("DELETE FROM sessions WHERE expires_at <= ?").bind(Math.floor(Date.now() / 1000)).run();

  const tokenBytes = crypto.getRandomValues(new Uint8Array(32));
  const token = [...tokenBytes].map(v => v.toString(16).padStart(2, "0")).join("");
  const tokenHash = await sha256Hex(token);
  const expiresAt = Math.floor(Date.now() / 1000) + 100 * 60;
  await env.DB.prepare(
    "INSERT INTO sessions(token_hash, player_uuid, expires_at) VALUES(?, ?, ?)",
  ).bind(tokenHash, player, expiresAt).run();
  return reply({ token });
}

async function handleRequest(request, env, ctx) {
    const url = new URL(request.url);
    const path = url.pathname.replace(/\/$/, "") || "/";
    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: JSON_HEADERS });
    if (path === "/" || path === "/healthz") {
      try {
        await env.DB.prepare("SELECT 1").first();
        return reply({ service: "RyClient Cosmetics API", status: "ok", version: "0.1.0" });
      } catch {
        return reply({ service: "RyClient Cosmetics API", status: "database_error" }, 503);
      }
    }

    if (path === "/account/login" && request.method === "POST") return login(request, env);
    if (path.startsWith("/admin/")) {
      const denied = await requireAdmin(request, env);
      if (denied) return denied;
      if (path === "/admin/assets" && request.method === "POST") return adminCreateAsset(request, env);
      if (path === "/admin/cosmetics" && request.method === "POST") return adminCreateCosmetic(request, env);
      if (path === "/admin/bundles" && request.method === "POST") return adminCreateBundle(request, env);
      if (path === "/admin/grants" && request.method === "POST") return adminGrantCosmetics(request, env);
      return fail("admin_route_not_found", 404);
    }
    if (path.startsWith("/asset/") && request.method === "GET") {
      const id = Number(path.slice("/asset/".length));
      return Number.isSafeInteger(id) && id > 0 ? serveAsset(request, env, id, ctx) : fail("invalid_asset_id", 400);
    }
    if (path === "/cosmetics/search" && request.method === "GET") return storeSearch(request, env);
    if (path === "/cosmetics/suggest" && request.method === "GET") return storeSuggest(request, env);
    if (path === "/bundles/search" && request.method === "GET") return listBundles(request, env);
    if (path === "/cosmetics" && request.method === "GET") return listCosmeticCatalog(request, env);
    const viewMatch = /^\/cosmetics\/view\/(\d+)$/.exec(path);
    if (viewMatch && request.method === "GET") return storeView(request, env, Number(viewMatch[1]));
    const bundleViewMatch = /^\/bundles\/view\/(\d+)$/.exec(path);
    if (bundleViewMatch && request.method === "GET") return bundleView(request, env, Number(bundleViewMatch[1]));

    const player = await requirePlayer(request, env);
    if (player.response) return player.response;
    const id = player.player;
    if (path === "/cosmetics/player" && request.method === "GET") return listPlayerCosmetics(request, env, id);
    if (path === "/cosmetics/player" && request.method === "PUT") return setPlayerCosmetics(request, env, id);
    if (path === "/outfits" && request.method === "GET") return listOutfits(request, env, id);
    if (path === "/outfits" && request.method === "POST") return createOutfit(request, env, id);
    const outfitApply = /^\/outfits\/(\d+)\/apply$/.exec(path);
    if (outfitApply && request.method === "POST") return applyOutfit(env, id, Number(outfitApply[1]));
    const outfit = /^\/outfits\/(\d+)$/.exec(path);
    if (outfit && request.method === "PATCH") return updateOutfit(request, env, id, Number(outfit[1]));
    if (outfit && request.method === "DELETE") {
      await env.DB.prepare("UPDATE player_preferences SET active_outfit_id = NULL WHERE player_uuid = ? AND active_outfit_id = ?").bind(id, Number(outfit[1])).run();
      await env.DB.prepare("DELETE FROM outfits WHERE id = ? AND player_uuid = ?").bind(Number(outfit[1]), id).run();
      return reply({ success: true });
    }
    if (path === "/skins" && request.method === "GET") return listSkins(env, id);
    if (path === "/skins" && request.method === "POST") return addSkin(request, env, id);
    const skin = /^\/skins\/(\d+)$/.exec(path);
    if (skin && request.method === "PATCH") return editSkin(request, env, id, Number(skin[1]));
    if (skin && request.method === "DELETE") {
      await env.DB.prepare("DELETE FROM skins WHERE player_uuid = ? AND id = ?").bind(id, Number(skin[1])).run();
      return reply({ success: true });
    }
    if (path === "/transactions/player" && request.method === "GET") return listTransactions(env, id);
    if (path === "/v1/checkout/create" && request.method === "POST") return createCheckout(request, env, id);


    return fail("not_found", 404);
}

export default {
  async fetch(request, env, ctx) {
    try {
      return await handleRequest(request, env, ctx);
    } catch (error) {
      console.error(JSON.stringify({
        message: "RyClient Cosmetics API request failed",
        path: new URL(request.url).pathname,
        error: error instanceof Error ? error.message : String(error),
      }));
      return fail("internal_error", 500);
    }
  },
};

