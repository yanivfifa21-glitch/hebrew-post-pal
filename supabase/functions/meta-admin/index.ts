// Management API for the Instagram/Facebook bot, called from the "בוט אינסטגרם ופייסבוק" page.
//
// Actions:
//   list_pages   { userToken }            -> pages the token can manage (+ linked Instagram)
//   connect      { userToken, pageId }    -> stores a non-expiring page token, subscribes the page to webhooks
//   list_posts   { platform }             -> recent Instagram media / Facebook page posts
//   check                                 -> verifies the stored token still works
//
// Required function secrets: META_APP_ID, META_APP_SECRET.

import { serve } from "https://deno.land/std@0.168.0/http/server.ts";
import { createClient } from "https://esm.sh/@supabase/supabase-js@2.89.0";

const GRAPH = "https://graph.facebook.com/v23.0";

const corsHeaders = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Headers":
    "authorization, x-client-info, apikey, content-type, x-supabase-client-platform, x-supabase-client-platform-version, x-supabase-client-runtime, x-supabase-client-runtime-version",
};

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: { ...corsHeaders, "Content-Type": "application/json" } });
}

async function graph(path: string, params: Record<string, string>, method = "GET") {
  const url = new URL(`${GRAPH}/${path}`);
  for (const [k, v] of Object.entries(params)) url.searchParams.set(k, v);
  const res = await fetch(url, { method });
  const body = await res.json().catch(() => ({}));
  if (!res.ok || body?.error) throw new Error(body?.error?.message || `Graph API ${res.status}`);
  return body;
}

async function longLivedUserToken(userToken: string): Promise<string> {
  const appId = Deno.env.get("META_APP_ID");
  const appSecret = Deno.env.get("META_APP_SECRET");
  if (!appId || !appSecret) throw new Error("חסרים הסודות META_APP_ID / META_APP_SECRET ב-Supabase");
  const res = await graph("oauth/access_token", {
    grant_type: "fb_exchange_token",
    client_id: appId,
    client_secret: appSecret,
    fb_exchange_token: userToken,
  });
  return res.access_token as string;
}

interface PageInfo {
  id: string;
  name: string;
  access_token: string;
  instagram_business_account?: { id: string; username?: string };
}

async function listPages(longToken: string): Promise<PageInfo[]> {
  const res = await graph("me/accounts", {
    fields: "id,name,access_token,instagram_business_account{id,username}",
    limit: "100",
    access_token: longToken,
  });
  return (res.data || []) as PageInfo[];
}

serve(async (req) => {
  if (req.method === "OPTIONS") return new Response(null, { headers: corsHeaders });

  try {
    const supabaseUrl = Deno.env.get("SUPABASE_URL")!;
    const anonKey = Deno.env.get("SUPABASE_ANON_KEY")!;
    const serviceKey = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!;

    const authHeader = req.headers.get("Authorization");
    if (!authHeader?.startsWith("Bearer ")) return json({ success: false, error: "Unauthorized" }, 401);
    const supabaseAuth = createClient(supabaseUrl, anonKey, { global: { headers: { Authorization: authHeader } } });
    const { data: claimsData, error: claimsError } = await supabaseAuth.auth.getClaims(authHeader.replace("Bearer ", ""));
    if (claimsError || !claimsData?.claims) return json({ success: false, error: "Invalid JWT" }, 401);
    const userId = claimsData.claims.sub as string;

    const admin = createClient(supabaseUrl, serviceKey);
    const body = await req.json().catch(() => ({}));
    const action = String(body?.action || "");

    if (action === "list_pages") {
      const userToken = String(body?.userToken || "").trim();
      if (!userToken) return json({ success: false, error: "חסר טוקן" }, 400);
      const pages = await listPages(await longLivedUserToken(userToken));
      return json({
        success: true,
        pages: pages.map((p) => ({
          id: p.id,
          name: p.name,
          igUserId: p.instagram_business_account?.id || null,
          igUsername: p.instagram_business_account?.username || null,
        })),
      });
    }

    if (action === "connect") {
      const userToken = String(body?.userToken || "").trim();
      const pageId = String(body?.pageId || "").trim();
      if (!userToken || !pageId) return json({ success: false, error: "חסר טוקן או דף" }, 400);

      // A page token derived from a long-lived user token does not expire.
      const pages = await listPages(await longLivedUserToken(userToken));
      const page = pages.find((p) => p.id === pageId);
      if (!page) return json({ success: false, error: "הדף לא נמצא בטוקן הזה" }, 404);

      // Subscribe the page to this app's webhooks (Facebook comments + Messenger/Instagram DMs).
      await graph(`${page.id}/subscribed_apps`, {
        subscribed_fields: "feed,messages,messaging_postbacks",
        access_token: page.access_token,
      }, "POST");

      const { data, error } = await admin.rpc("upsert_meta_connection", {
        p_user_id: userId,
        p_page_id: page.id,
        p_page_name: page.name,
        p_ig_user_id: page.instagram_business_account?.id || "",
        p_ig_username: page.instagram_business_account?.username || "",
        p_page_token: page.access_token,
      });
      if (error || (data as { error?: string })?.error) {
        const msg = error?.message || (data as { error?: string }).error || "";
        if (msg.includes("duplicate key")) {
          return json({ success: false, error: "הדף או חשבון האינסטגרם כבר מחוברים למשתמש אחר במערכת" }, 409);
        }
        throw new Error(msg);
      }
      return json({ success: true, pageName: page.name, igUsername: page.instagram_business_account?.username || null });
    }

    // Actions below need the stored connection
    const { data: own } = await admin.from("meta_connections").select("page_id").eq("user_id", userId).maybeSingle();
    if (!own) return json({ success: false, error: "אין חיבור לדף" }, 404);
    const { data: conn, error: connErr } = await admin.rpc("get_meta_connection_by_account", { p_page_id: own.page_id });
    if (connErr || !conn || conn.error) throw new Error(connErr?.message || conn?.error || "connection error");
    const pageToken = conn.page_token as string;

    if (action === "check") {
      const me = await graph("me", { fields: "id,name", access_token: pageToken });
      return json({ success: true, page: me });
    }

    if (action === "list_posts") {
      const platform = body?.platform === "facebook" ? "facebook" : "instagram";
      if (platform === "instagram") {
        if (!conn.ig_user_id) return json({ success: false, error: "לדף לא מקושר חשבון אינסטגרם מקצועי" }, 400);
        const res = await graph(`${conn.ig_user_id}/media`, {
          fields: "id,caption,media_type,media_url,thumbnail_url,permalink,timestamp",
          limit: "30",
          access_token: pageToken,
        });
        return json({
          success: true,
          posts: (res.data || []).map((m: Record<string, string>) => ({
            id: m.id,
            caption: m.caption || "",
            thumbnail: m.media_type === "VIDEO" ? m.thumbnail_url || null : m.media_url || null,
            permalink: m.permalink,
            timestamp: m.timestamp,
          })),
        });
      }
      const res = await graph(`${conn.page_id}/posts`, {
        fields: "id,message,full_picture,permalink_url,created_time",
        limit: "30",
        access_token: pageToken,
      });
      return json({
        success: true,
        posts: (res.data || []).map((p: Record<string, string>) => ({
          id: p.id,
          caption: p.message || "",
          thumbnail: p.full_picture || null,
          permalink: p.permalink_url,
          timestamp: p.created_time,
        })),
      });
    }

    return json({ success: false, error: "Unknown action" }, 400);
  } catch (err) {
    console.error("[meta-admin]", err);
    return json({ success: false, error: (err as Error).message }, 500);
  }
});
