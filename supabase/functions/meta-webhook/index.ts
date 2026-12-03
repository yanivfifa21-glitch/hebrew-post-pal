// Instagram + Facebook comment-to-DM bot (ManyChat replacement).
//
// Flow:
//   1. Someone comments on a post that has an active automation.
//   2. We send them a private reply (DM). On Instagram, when "require_follow" is on,
//      the DM asks them to follow and has a button "עקבתי! שלח לי קישור".
//   3. When they press the button we check is_user_follow_business and send the
//      product DM with link buttons (buy / community / coupons).
//
// Required function secrets: META_APP_SECRET, META_VERIFY_TOKEN.

import { serve } from "https://deno.land/std@0.168.0/http/server.ts";
import { createClient, SupabaseClient } from "https://esm.sh/@supabase/supabase-js@2.89.0";

const GRAPH = "https://graph.facebook.com/v23.0";
const BUTTON_TITLE_MAX = 20;
const TEXT_MAX = 640;

const DEFAULTS = {
  opening:
    "היי! 🎉\nהכנו לכם קישור מיוחד לעוקבים שלנו ❤️\n\nכל מה שצריך לעשות הוא לעקוב אחרי העמוד, ומיד נשלח לכם את הקישור כדי שתוכלו להיכנס וליהנות מכל המציאות וההטבות! ✨",
  button: "עקבתי! שלח לי קישור",
  notFollowing: "אופס, נראה שעדיין לא עקבת 🙈\nעקבו אחרי העמוד ולחצו שוב על הכפתור 👇",
  product:
    "היי 😊 מצורף קישור ל{product}.\nמומלץ לשלם בדולר.\nקופונים בדף המכירה להעתקה נוחה בלחיצה.\nלעוד סקירות ודילים נוספים מוזמנים לעקוב אחרינו או להצטרף לקהילה",
  buyLabel: "לרכישה באליאקספרס",
  communityLabel: "לקהילת הדילים שלנו",
  couponsLabel: "לכל הקופונים",
};

type Platform = "instagram" | "facebook";

interface Connection {
  user_id: string;
  page_id: string;
  ig_user_id: string | null;
  page_token: string;
  is_active: boolean;
  default_opening_text: string | null;
  default_button_text: string | null;
  default_not_following_text: string | null;
  default_product_text: string | null;
  default_public_reply: string | null;
  community_url: string | null;
  community_label: string | null;
  coupons_url: string | null;
  coupons_label: string | null;
}

interface Automation {
  id: string;
  user_id: string;
  platform: Platform;
  post_id: string;
  product_id: string | null;
  product_name: string | null;
  link_url: string | null;
  keywords: string[];
  require_follow: boolean;
  opening_text: string | null;
  button_text: string | null;
  product_text: string | null;
  public_reply: string | null;
  is_active: boolean;
}

// ---------- helpers ----------

async function verifySignature(rawBody: string, header: string | null, secret: string): Promise<boolean> {
  if (!header?.startsWith("sha256=")) return false;
  const key = await crypto.subtle.importKey("raw", new TextEncoder().encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  const sig = await crypto.subtle.sign("HMAC", key, new TextEncoder().encode(rawBody));
  const expected = Array.from(new Uint8Array(sig)).map((b) => b.toString(16).padStart(2, "0")).join("");
  const given = header.slice(7);
  if (given.length !== expected.length) return false;
  let diff = 0;
  for (let i = 0; i < expected.length; i++) diff |= expected.charCodeAt(i) ^ given.charCodeAt(i);
  return diff === 0;
}

function fill(template: string, vars: Record<string, string>): string {
  return template.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? vars[k] : m)).slice(0, TEXT_MAX);
}

function buttonTitle(s: string): string {
  return [...s].slice(0, BUTTON_TITLE_MAX).join("");
}

function normalize(s: string): string {
  return s.toLowerCase().replace(/[֑-ׇ]/g, "").replace(/\s+/g, " ").trim();
}

function matchesKeywords(text: string, keywords: string[]): boolean {
  const clean = keywords.map((k) => normalize(k)).filter(Boolean);
  if (clean.length === 0) return true;
  const t = normalize(text || "");
  return clean.some((k) => t.includes(k));
}

async function graph(path: string, token: string, init: { method?: string; body?: unknown; params?: Record<string, string> } = {}) {
  const url = new URL(`${GRAPH}/${path}`);
  for (const [k, v] of Object.entries(init.params || {})) url.searchParams.set(k, v);
  url.searchParams.set("access_token", token);
  const res = await fetch(url, {
    method: init.method || "GET",
    headers: init.body ? { "Content-Type": "application/json" } : undefined,
    body: init.body ? JSON.stringify(init.body) : undefined,
  });
  const json = await res.json().catch(() => ({}));
  if (!res.ok || json?.error) {
    throw new Error(json?.error?.message || `Graph API ${res.status}`);
  }
  return json;
}

type Recipient = { comment_id: string } | { id: string };

async function sendMessage(conn: Connection, recipient: Recipient, message: unknown) {
  const body: Record<string, unknown> = { recipient, message };
  if ("id" in recipient) body.messaging_type = "RESPONSE";
  return await graph(`${conn.page_id}/messages`, conn.page_token, { method: "POST", body });
}

// Button template; falls back to plain text (links inline) if the template is rejected.
async function sendButtons(
  conn: Connection,
  recipient: Recipient,
  text: string,
  buttons: Array<{ type: "postback"; title: string; payload: string } | { type: "web_url"; title: string; url: string }>,
) {
  const safeButtons = buttons.slice(0, 3).map((b) => ({ ...b, title: buttonTitle(b.title) }));
  try {
    return await sendMessage(conn, recipient, {
      attachment: { type: "template", payload: { template_type: "button", text: text.slice(0, TEXT_MAX), buttons: safeButtons } },
    });
  } catch (err) {
    console.warn("[meta-webhook] button template failed, falling back to text:", (err as Error).message);
    const links = safeButtons
      .filter((b) => b.type === "web_url")
      .map((b) => `${b.title}: ${(b as { url: string }).url}`)
      .join("\n");
    const hasPostback = safeButtons.some((b) => b.type === "postback");
    if (hasPostback) throw err; // a postback button cannot be expressed as text
    return await sendMessage(conn, recipient, { text: `${text}\n\n${links}`.slice(0, 2000) });
  }
}

async function getConnection(supabase: SupabaseClient, platform: Platform, accountId: string): Promise<Connection | null> {
  const { data, error } = await supabase.rpc("get_meta_connection_by_account", platform === "instagram"
    ? { p_ig_user_id: accountId }
    : { p_page_id: accountId });
  if (error || !data || (data as { error?: string }).error) {
    console.warn("[meta-webhook] no connection for", platform, accountId, error?.message || (data as { error?: string })?.error);
    return null;
  }
  const conn = data as Connection;
  return conn.is_active ? conn : null;
}

async function resolveLink(supabase: SupabaseClient, auto: Automation): Promise<{ url: string | null; name: string }> {
  let url = auto.link_url || null;
  let name = auto.product_name || "";
  if (auto.product_id && (!url || !name)) {
    const { data: product } = await supabase
      .from("products")
      .select("title, affiliate_link, original_url")
      .eq("id", auto.product_id)
      .maybeSingle();
    if (product) {
      url = url || product.affiliate_link || product.original_url;
      name = name || product.title;
    }
  }
  return { url, name: name || "המוצר" };
}

async function sendProduct(supabase: SupabaseClient, conn: Connection, auto: Automation, recipient: Recipient, username: string) {
  const { url, name } = await resolveLink(supabase, auto);
  const text = fill(auto.product_text || conn.default_product_text || DEFAULTS.product, { product: name, username });
  const buttons: Array<{ type: "web_url"; title: string; url: string }> = [];
  if (url) buttons.push({ type: "web_url", title: DEFAULTS.buyLabel, url });
  if (conn.community_url) buttons.push({ type: "web_url", title: conn.community_label || DEFAULTS.communityLabel, url: conn.community_url });
  if (conn.coupons_url) buttons.push({ type: "web_url", title: conn.coupons_label || DEFAULTS.couponsLabel, url: conn.coupons_url });
  if (buttons.length === 0) {
    await sendMessage(conn, recipient, { text });
  } else {
    await sendButtons(conn, recipient, text, buttons);
  }
}

async function updateLog(supabase: SupabaseClient, logId: string, status: string, error?: string) {
  await supabase.from("meta_dm_log").update({ status, error: error ?? null, updated_at: new Date().toISOString() }).eq("id", logId);
}

// ---------- event handlers ----------

async function handleComment(
  supabase: SupabaseClient,
  platform: Platform,
  accountId: string,
  c: { commentId: string; postId: string; text: string; fromId: string; fromName: string },
) {
  const conn = await getConnection(supabase, platform, accountId);
  if (!conn) return;

  // Ignore our own comments/replies
  if (c.fromId === conn.page_id || (conn.ig_user_id && c.fromId === conn.ig_user_id)) return;

  const { data: auto } = await supabase
    .from("meta_automations")
    .select("*")
    .eq("user_id", conn.user_id)
    .eq("platform", platform)
    .eq("post_id", c.postId)
    .eq("is_active", true)
    .maybeSingle();
  if (!auto) return;
  const automation = auto as Automation;

  if (!matchesKeywords(c.text, automation.keywords || [])) return;

  // Insert log row first: the unique comment_id makes webhook retries idempotent.
  const { data: log, error: logErr } = await supabase
    .from("meta_dm_log")
    .insert({
      user_id: conn.user_id,
      automation_id: automation.id,
      platform,
      comment_id: c.commentId,
      commenter_id: c.fromId,
      commenter_name: c.fromName,
      comment_text: (c.text || "").slice(0, 500),
    })
    .select("id")
    .single();
  if (logErr || !log) {
    if (logErr?.code !== "23505") console.error("[meta-webhook] log insert failed:", logErr?.message);
    return; // duplicate delivery
  }

  const recipient = { comment_id: c.commentId };
  try {
    // Follow gate exists only on Instagram (Messenger has no "does this user follow the page" field).
    if (platform === "instagram" && automation.require_follow) {
      const text = fill(automation.opening_text || conn.default_opening_text || DEFAULTS.opening, { username: c.fromName });
      const title = automation.button_text || conn.default_button_text || DEFAULTS.button;
      await sendButtons(conn, recipient, text, [{ type: "postback", title, payload: `LINK:${automation.id}:${log.id}` }]);
      await updateLog(supabase, log.id, "opening_sent");
    } else {
      await sendProduct(supabase, conn, automation, recipient, c.fromName);
      await updateLog(supabase, log.id, "link_sent");
    }
  } catch (err) {
    console.error("[meta-webhook] private reply failed:", (err as Error).message);
    await updateLog(supabase, log.id, "failed", (err as Error).message);
    return;
  }

  // Optional public reply under the comment
  const publicReply = automation.public_reply ?? conn.default_public_reply;
  if (publicReply && publicReply.trim()) {
    try {
      const path = platform === "instagram" ? `${c.commentId}/replies` : `${c.commentId}/comments`;
      await graph(path, conn.page_token, { method: "POST", params: { message: fill(publicReply, { username: c.fromName }) } });
    } catch (err) {
      console.warn("[meta-webhook] public reply failed:", (err as Error).message);
    }
  }
}

async function handlePostback(supabase: SupabaseClient, platform: Platform, accountId: string, senderId: string, payload: string) {
  const m = /^LINK:([0-9a-f-]{36}):([0-9a-f-]{36})$/i.exec(payload || "");
  if (!m) return;
  const [, automationId, logId] = m;

  const conn = await getConnection(supabase, platform, accountId);
  if (!conn) return;

  const { data: auto } = await supabase
    .from("meta_automations")
    .select("*")
    .eq("id", automationId)
    .eq("user_id", conn.user_id)
    .maybeSingle();
  if (!auto) return;
  const automation = auto as Automation;
  const recipient = { id: senderId };

  try {
    let username = "";
    if (platform === "instagram" && automation.require_follow) {
      const profile = await graph(senderId, conn.page_token, { params: { fields: "username,is_user_follow_business" } });
      username = profile?.username || "";
      if (profile?.is_user_follow_business !== true) {
        const title = automation.button_text || conn.default_button_text || DEFAULTS.button;
        await sendButtons(
          conn,
          recipient,
          fill(conn.default_not_following_text || DEFAULTS.notFollowing, { username }),
          [{ type: "postback", title, payload }],
        );
        await updateLog(supabase, logId, "not_following");
        return;
      }
    }
    await sendProduct(supabase, conn, automation, recipient, username);
    await updateLog(supabase, logId, "link_sent");
  } catch (err) {
    console.error("[meta-webhook] postback handling failed:", (err as Error).message);
    await updateLog(supabase, logId, "failed", (err as Error).message);
  }
}

// deno-lint-ignore no-explicit-any
async function processPayload(supabase: SupabaseClient, body: any) {
  const platform: Platform | null = body?.object === "instagram" ? "instagram" : body?.object === "page" ? "facebook" : null;
  if (!platform) return;

  for (const entry of body.entry || []) {
    const accountId = String(entry.id);

    for (const change of entry.changes || []) {
      const v = change.value || {};
      if (platform === "instagram" && change.field === "comments" && v.id && v.media?.id) {
        await handleComment(supabase, platform, accountId, {
          commentId: v.id,
          postId: v.media.id,
          text: v.text || "",
          fromId: v.from?.id || "",
          fromName: v.from?.username || "",
        });
      } else if (platform === "facebook" && change.field === "feed" && v.item === "comment" && v.verb === "add" && v.comment_id) {
        await handleComment(supabase, platform, accountId, {
          commentId: v.comment_id,
          postId: v.post_id,
          text: v.message || "",
          fromId: v.from?.id || "",
          fromName: v.from?.name || "",
        });
      }
    }

    for (const ev of entry.messaging || []) {
      if (ev.message?.is_echo) continue;
      const payload = ev.postback?.payload || ev.message?.quick_reply?.payload;
      if (payload && ev.sender?.id) {
        await handlePostback(supabase, platform, accountId, ev.sender.id, payload);
      }
    }
  }
}

// ---------- entry point ----------

serve(async (req) => {
  const url = new URL(req.url);

  // Webhook verification handshake from Meta
  if (req.method === "GET") {
    const mode = url.searchParams.get("hub.mode");
    const token = url.searchParams.get("hub.verify_token");
    const challenge = url.searchParams.get("hub.challenge");
    const expected = Deno.env.get("META_VERIFY_TOKEN");
    if (mode === "subscribe" && expected && token === expected && challenge) {
      return new Response(challenge, { status: 200 });
    }
    return new Response("Forbidden", { status: 403 });
  }

  if (req.method !== "POST") return new Response("Method not allowed", { status: 405 });

  const rawBody = await req.text();
  const appSecret = Deno.env.get("META_APP_SECRET");
  if (!appSecret || !(await verifySignature(rawBody, req.headers.get("x-hub-signature-256"), appSecret))) {
    console.warn("[meta-webhook] invalid signature");
    return new Response("Invalid signature", { status: 401 });
  }

  let body: unknown;
  try {
    body = JSON.parse(rawBody);
  } catch {
    return new Response("Bad JSON", { status: 400 });
  }

  const supabase = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!);
  const work = processPayload(supabase, body).catch((err) => console.error("[meta-webhook] processing error:", err));

  // Answer Meta quickly; keep working in the background when the runtime allows it.
  // deno-lint-ignore no-explicit-any
  const edgeRuntime = (globalThis as any).EdgeRuntime;
  if (edgeRuntime?.waitUntil) {
    edgeRuntime.waitUntil(work);
  } else {
    await work;
  }
  return new Response("EVENT_RECEIVED", { status: 200 });
});
