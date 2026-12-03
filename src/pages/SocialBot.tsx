import { useCallback, useEffect, useMemo, useState } from "react";
import { supabase } from "@/integrations/supabase/client";
import { MainLayout } from "@/components/layout/MainLayout";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { toast } from "@/hooks/use-toast";
import { Bot, Copy, ExternalLink, Instagram, Facebook, Loader2, RefreshCw, Trash2, CheckCircle2 } from "lucide-react";
import type { Tables } from "@/integrations/supabase/types";

type Connection = Tables<"meta_connections">;
type Automation = Tables<"meta_automations">;
type LogRow = Tables<"meta_dm_log">;
type Platform = "instagram" | "facebook";

interface MetaPost {
  id: string;
  caption: string;
  thumbnail: string | null;
  permalink: string;
  timestamp: string;
}

interface ProductOption {
  id: string;
  title: string;
  affiliate_link: string | null;
  image_url: string | null;
}

// The encrypted token column is not readable from the client, so columns are listed explicitly.
const CONNECTION_COLUMNS =
  "id, user_id, page_id, page_name, ig_user_id, ig_username, is_active, default_opening_text, default_button_text, default_not_following_text, default_product_text, default_public_reply, community_url, community_label, coupons_url, coupons_label, created_at, updated_at";

const WEBHOOK_URL = `${import.meta.env.VITE_SUPABASE_URL}/functions/v1/meta-webhook`;

const PLACEHOLDERS = {
  opening: "היי! 🎉\nהכנו לכם קישור מיוחד לעוקבים שלנו ❤️\n\nכל מה שצריך לעשות הוא לעקוב אחרי העמוד, ומיד נשלח לכם את הקישור...",
  button: "עקבתי! שלח לי קישור",
  notFollowing: "אופס, נראה שעדיין לא עקבת 🙈\nעקבו אחרי העמוד ולחצו שוב על הכפתור 👇",
  product: "היי 😊 מצורף קישור ל{product}.\nמומלץ לשלם בדולר.\nקופונים בדף המכירה להעתקה נוחה בלחיצה...",
};

const STATUS_LABELS: Record<string, { label: string; variant: "default" | "secondary" | "destructive" | "outline" }> = {
  received: { label: "התקבל", variant: "outline" },
  opening_sent: { label: "נשלחה הודעת פתיחה", variant: "secondary" },
  not_following: { label: "עוד לא עוקב/ת", variant: "outline" },
  link_sent: { label: "קישור נשלח", variant: "default" },
  failed: { label: "נכשל", variant: "destructive" },
};

async function invokeAdmin<T = Record<string, unknown>>(body: Record<string, unknown>): Promise<T> {
  const { data, error } = await supabase.functions.invoke("meta-admin", { body });
  if (error) {
    // Try to surface the function's own error message
    const ctx = (error as { context?: Response }).context;
    const parsed = ctx ? await ctx.json().catch(() => null) : null;
    throw new Error(parsed?.error || error.message);
  }
  if (!data?.success) throw new Error(data?.error || "שגיאה");
  return data as T;
}

const SocialBot = () => {
  const [loading, setLoading] = useState(true);
  const [connection, setConnection] = useState<Connection | null>(null);
  const [automations, setAutomations] = useState<Automation[]>([]);
  const [logs, setLogs] = useState<LogRow[]>([]);

  const load = useCallback(async () => {
    const [{ data: conn }, { data: autos }, { data: logRows }] = await Promise.all([
      supabase.from("meta_connections").select(CONNECTION_COLUMNS).maybeSingle(),
      supabase.from("meta_automations").select("*").order("created_at", { ascending: false }),
      supabase.from("meta_dm_log").select("*").order("created_at", { ascending: false }).limit(100),
    ]);
    setConnection(conn ?? null);
    setAutomations(autos ?? []);
    setLogs(logRows ?? []);
    setLoading(false);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <MainLayout>
      <div className="space-y-6" dir="rtl">
        <div className="flex items-center gap-3">
          <Bot className="h-7 w-7 text-primary" />
          <div>
            <h1 className="text-2xl font-bold">בוט אינסטגרם ופייסבוק</h1>
            <p className="text-sm text-muted-foreground">מגיבים על פוסט ומקבלים את הקישור בהודעה פרטית</p>
          </div>
        </div>

        {loading ? (
          <div className="flex justify-center py-12"><Loader2 className="h-6 w-6 animate-spin" /></div>
        ) : (
          <Tabs defaultValue={connection ? "posts" : "connect"}>
            <TabsList className="flex-wrap h-auto">
              <TabsTrigger value="connect">חיבור</TabsTrigger>
              <TabsTrigger value="posts" disabled={!connection}>פוסטים</TabsTrigger>
              <TabsTrigger value="messages" disabled={!connection}>נוסחי הודעות</TabsTrigger>
              <TabsTrigger value="log" disabled={!connection}>יומן</TabsTrigger>
            </TabsList>

            <TabsContent value="connect">
              <ConnectTab connection={connection} onChanged={load} />
            </TabsContent>
            <TabsContent value="posts">
              {connection && <PostsTab connection={connection} automations={automations} onChanged={load} />}
            </TabsContent>
            <TabsContent value="messages">
              {connection && <MessagesTab connection={connection} onChanged={load} />}
            </TabsContent>
            <TabsContent value="log">
              <LogTab logs={logs} automations={automations} onRefresh={load} />
            </TabsContent>
          </Tabs>
        )}
      </div>
    </MainLayout>
  );
};

// ---------------- Connect ----------------

const ConnectTab = ({ connection, onChanged }: { connection: Connection | null; onChanged: () => void }) => {
  const [userToken, setUserToken] = useState("");
  const [pages, setPages] = useState<Array<{ id: string; name: string; igUserId: string | null; igUsername: string | null }>>([]);
  const [busy, setBusy] = useState(false);

  const findPages = async () => {
    setBusy(true);
    try {
      const res = await invokeAdmin<{ pages: typeof pages }>({ action: "list_pages", userToken });
      setPages(res.pages);
      if (res.pages.length === 0) toast({ title: "לא נמצאו דפים בטוקן הזה", variant: "destructive" });
    } catch (e) {
      toast({ title: "שגיאה", description: (e as Error).message, variant: "destructive" });
    } finally {
      setBusy(false);
    }
  };

  const connect = async (pageId: string) => {
    setBusy(true);
    try {
      const res = await invokeAdmin<{ pageName: string; igUsername: string | null }>({ action: "connect", userToken, pageId });
      toast({ title: "מחובר!", description: `${res.pageName}${res.igUsername ? ` + @${res.igUsername}` : ""}` });
      setUserToken("");
      setPages([]);
      onChanged();
    } catch (e) {
      toast({ title: "החיבור נכשל", description: (e as Error).message, variant: "destructive" });
    } finally {
      setBusy(false);
    }
  };

  const check = async () => {
    setBusy(true);
    try {
      await invokeAdmin({ action: "check" });
      toast({ title: "החיבור תקין ✅" });
    } catch (e) {
      toast({ title: "החיבור לא תקין", description: (e as Error).message, variant: "destructive" });
    } finally {
      setBusy(false);
    }
  };

  const toggleActive = async (value: boolean) => {
    if (!connection) return;
    const { error } = await supabase.from("meta_connections").update({ is_active: value }).eq("id", connection.id);
    if (error) toast({ title: "שגיאה", description: error.message, variant: "destructive" });
    onChanged();
  };

  return (
    <div className="space-y-4">
      {connection && (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2"><CheckCircle2 className="h-5 w-5 text-green-500" /> מחובר</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex flex-wrap gap-2">
              <Badge variant="secondary" className="gap-1"><Facebook className="h-3 w-3" />{connection.page_name}</Badge>
              {connection.ig_username ? (
                <Badge variant="secondary" className="gap-1"><Instagram className="h-3 w-3" />@{connection.ig_username}</Badge>
              ) : (
                <Badge variant="destructive">לדף לא מקושר אינסטגרם מקצועי</Badge>
              )}
            </div>
            <div className="flex items-center gap-2">
              <Switch checked={connection.is_active} onCheckedChange={toggleActive} />
              <Label>הבוט פעיל</Label>
            </div>
            <Button variant="outline" size="sm" onClick={check} disabled={busy}>בדיקת חיבור</Button>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle>{connection ? "חיבור מחדש / החלפת דף" : "חיבור דף פייסבוק + אינסטגרם"}</CardTitle>
          <CardDescription>
            יוצרים טוקן משתמש ב-Graph API Explorer של האפליקציה שלך (לפי המדריך), מדביקים כאן ובוחרים דף.
            הטוקן מומר אוטומטית לטוקן דף שלא פג תוקף.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <div className="space-y-1">
            <Label>כתובת ה-Webhook (להדבקה בהגדרות האפליקציה ב-Meta)</Label>
            <div className="flex gap-2">
              <Input value={WEBHOOK_URL} readOnly dir="ltr" className="font-mono text-xs" />
              <Button variant="outline" size="icon" onClick={() => { navigator.clipboard.writeText(WEBHOOK_URL); toast({ title: "הועתק" }); }}>
                <Copy className="h-4 w-4" />
              </Button>
            </div>
          </div>
          <div className="space-y-1">
            <Label>טוקן משתמש (User Access Token)</Label>
            <Textarea value={userToken} onChange={(e) => setUserToken(e.target.value)} dir="ltr" rows={3} className="font-mono text-xs" placeholder="EAAB..." />
          </div>
          <Button onClick={findPages} disabled={busy || !userToken.trim()}>
            {busy && <Loader2 className="h-4 w-4 animate-spin ml-2" />}מצא דפים
          </Button>
          {pages.length > 0 && (
            <div className="space-y-2">
              {pages.map((p) => (
                <div key={p.id} className="flex items-center justify-between rounded-md border p-3 gap-2">
                  <div className="min-w-0">
                    <div className="font-medium truncate">{p.name}</div>
                    <div className="text-xs text-muted-foreground">{p.igUsername ? `אינסטגרם: @${p.igUsername}` : "ללא אינסטגרם מקושר"}</div>
                  </div>
                  <Button size="sm" onClick={() => connect(p.id)} disabled={busy}>חבר</Button>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
};

// ---------------- Posts ----------------

const PostsTab = ({ connection, automations, onChanged }: { connection: Connection; automations: Automation[]; onChanged: () => void }) => {
  const [platform, setPlatform] = useState<Platform>(connection.ig_user_id ? "instagram" : "facebook");
  const [posts, setPosts] = useState<MetaPost[]>([]);
  const [loadingPosts, setLoadingPosts] = useState(false);
  const [editing, setEditing] = useState<MetaPost | null>(null);

  const loadPosts = useCallback(async () => {
    setLoadingPosts(true);
    try {
      const res = await invokeAdmin<{ posts: MetaPost[] }>({ action: "list_posts", platform });
      setPosts(res.posts);
    } catch (e) {
      setPosts([]);
      toast({ title: "טעינת הפוסטים נכשלה", description: (e as Error).message, variant: "destructive" });
    } finally {
      setLoadingPosts(false);
    }
  }, [platform]);

  useEffect(() => {
    loadPosts();
  }, [loadPosts]);

  const byPost = useMemo(() => {
    const map = new Map<string, Automation>();
    automations.filter((a) => a.platform === platform).forEach((a) => map.set(a.post_id, a));
    return map;
  }, [automations, platform]);

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2 flex-wrap">
        <Button variant={platform === "instagram" ? "default" : "outline"} size="sm" onClick={() => setPlatform("instagram")} disabled={!connection.ig_user_id}>
          <Instagram className="h-4 w-4 ml-1" />אינסטגרם
        </Button>
        <Button variant={platform === "facebook" ? "default" : "outline"} size="sm" onClick={() => setPlatform("facebook")}>
          <Facebook className="h-4 w-4 ml-1" />פייסבוק
        </Button>
        <Button variant="ghost" size="sm" onClick={loadPosts} disabled={loadingPosts}>
          <RefreshCw className={`h-4 w-4 ${loadingPosts ? "animate-spin" : ""}`} />
        </Button>
      </div>
      {platform === "facebook" && (
        <p className="text-xs text-muted-foreground">בפייסבוק אין אפשרות לבדוק אם המגיב עוקב אחרי הדף, ולכן הקישור נשלח מיד אחרי התגובה.</p>
      )}

      {loadingPosts ? (
        <div className="flex justify-center py-12"><Loader2 className="h-6 w-6 animate-spin" /></div>
      ) : (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3">
          {posts.map((p) => {
            const auto = byPost.get(p.id);
            return (
              <button key={p.id} onClick={() => setEditing(p)} className="text-right rounded-lg border overflow-hidden hover:ring-2 hover:ring-primary transition">
                <div className="aspect-square bg-muted relative">
                  {p.thumbnail && <img src={p.thumbnail} alt="" className="w-full h-full object-cover" loading="lazy" />}
                  {auto && (
                    <Badge className="absolute top-2 right-2" variant={auto.is_active ? "default" : "secondary"}>
                      {auto.is_active ? "בוט פעיל" : "מושהה"}
                    </Badge>
                  )}
                </div>
                <div className="p-2 text-xs line-clamp-2 min-h-[2.5rem]">{p.caption || "ללא כיתוב"}</div>
              </button>
            );
          })}
          {posts.length === 0 && <p className="col-span-full text-center text-muted-foreground py-8">לא נמצאו פוסטים</p>}
        </div>
      )}

      {editing && (
        <AutomationDialog
          platform={platform}
          post={editing}
          existing={byPost.get(editing.id) ?? null}
          onClose={() => setEditing(null)}
          onSaved={() => { setEditing(null); onChanged(); }}
        />
      )}
    </div>
  );
};

const AutomationDialog = ({ platform, post, existing, onClose, onSaved }: {
  platform: Platform;
  post: MetaPost;
  existing: Automation | null;
  onClose: () => void;
  onSaved: () => void;
}) => {
  const [products, setProducts] = useState<ProductOption[]>([]);
  const [search, setSearch] = useState("");
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState({
    product_id: existing?.product_id ?? null as string | null,
    product_name: existing?.product_name ?? "",
    link_url: existing?.link_url ?? "",
    keywords: (existing?.keywords ?? []).join(", "),
    require_follow: existing?.require_follow ?? true,
    opening_text: existing?.opening_text ?? "",
    button_text: existing?.button_text ?? "",
    product_text: existing?.product_text ?? "",
    public_reply: existing?.public_reply ?? "",
    is_active: existing?.is_active ?? true,
  });

  useEffect(() => {
    supabase
      .from("products")
      .select("id, title, affiliate_link, image_url")
      .order("created_at", { ascending: false })
      .limit(300)
      .then(({ data }) => setProducts(data ?? []));
  }, []);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (q ? products.filter((p) => p.title.toLowerCase().includes(q)) : products).slice(0, 30);
  }, [products, search]);

  const selected = products.find((p) => p.id === form.product_id);
  const set = <K extends keyof typeof form>(k: K, v: (typeof form)[K]) => setForm((f) => ({ ...f, [k]: v }));

  const save = async () => {
    if (!form.product_id && !form.link_url.trim()) {
      toast({ title: "בחר מוצר או הדבק קישור", variant: "destructive" });
      return;
    }
    setSaving(true);
    const { data: session } = await supabase.auth.getSession();
    const row = {
      user_id: session.session!.user.id,
      platform,
      post_id: post.id,
      post_permalink: post.permalink,
      post_thumbnail: post.thumbnail,
      post_caption: post.caption.slice(0, 500),
      product_id: form.product_id,
      product_name: form.product_name.trim() || null,
      link_url: form.link_url.trim() || null,
      keywords: form.keywords.split(/[,\n]/).map((k) => k.trim()).filter(Boolean),
      require_follow: form.require_follow,
      opening_text: form.opening_text.trim() || null,
      button_text: form.button_text.trim() || null,
      product_text: form.product_text.trim() || null,
      public_reply: form.public_reply.trim() || null,
      is_active: form.is_active,
      updated_at: new Date().toISOString(),
    };
    const { error } = await supabase.from("meta_automations").upsert(row, { onConflict: "user_id,platform,post_id" });
    setSaving(false);
    if (error) {
      toast({ title: "השמירה נכשלה", description: error.message, variant: "destructive" });
      return;
    }
    toast({ title: "נשמר ✅" });
    onSaved();
  };

  const remove = async () => {
    if (!existing) return;
    const { error } = await supabase.from("meta_automations").delete().eq("id", existing.id);
    if (error) toast({ title: "המחיקה נכשלה", description: error.message, variant: "destructive" });
    else onSaved();
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-lg max-h-[90vh] overflow-y-auto" dir="rtl">
        <DialogHeader>
          <DialogTitle>בוט לפוסט</DialogTitle>
          <DialogDescription className="line-clamp-2">{post.caption || "ללא כיתוב"}</DialogDescription>
        </DialogHeader>

        <div className="space-y-4">
          <a href={post.permalink} target="_blank" rel="noreferrer" className="text-xs text-primary inline-flex items-center gap-1">
            פתח את הפוסט <ExternalLink className="h-3 w-3" />
          </a>

          <div className="flex items-center gap-2">
            <Switch checked={form.is_active} onCheckedChange={(v) => set("is_active", v)} />
            <Label>פעיל</Label>
          </div>

          <div className="space-y-2">
            <Label>מוצר</Label>
            {selected ? (
              <div className="flex items-center gap-2 rounded-md border p-2">
                {selected.image_url && <img src={selected.image_url} alt="" className="h-10 w-10 rounded object-cover" />}
                <div className="flex-1 text-sm line-clamp-2">{selected.title}</div>
                <Button size="sm" variant="ghost" onClick={() => set("product_id", null)}>החלף</Button>
              </div>
            ) : (
              <>
                <Input placeholder="חיפוש מוצר..." value={search} onChange={(e) => setSearch(e.target.value)} />
                <div className="max-h-48 overflow-y-auto rounded-md border divide-y">
                  {filtered.map((p) => (
                    <button key={p.id} className="flex w-full items-center gap-2 p-2 text-right hover:bg-muted" onClick={() => set("product_id", p.id)}>
                      {p.image_url && <img src={p.image_url} alt="" className="h-8 w-8 rounded object-cover" />}
                      <span className="text-sm line-clamp-1">{p.title}</span>
                    </button>
                  ))}
                  {filtered.length === 0 && <p className="p-3 text-sm text-muted-foreground">לא נמצאו מוצרים</p>}
                </div>
              </>
            )}
          </div>

          <div className="space-y-1">
            <Label>שם המוצר בהודעה (מחליף את {"{product}"})</Label>
            <Input value={form.product_name} onChange={(e) => set("product_name", e.target.value)} placeholder={selected?.title ? "ריק = שם המוצר מהמערכת" : "למשל: מכונת השטיפה האלחוטית של Xiaomi"} />
          </div>

          <div className="space-y-1">
            <Label>קישור (אופציונלי, אחרת קישור השותפים של המוצר)</Label>
            <Input value={form.link_url} onChange={(e) => set("link_url", e.target.value)} dir="ltr" placeholder="https://s.click.aliexpress.com/..." />
          </div>

          <div className="space-y-1">
            <Label>מילות מפתח (מופרדות בפסיק; ריק = כל תגובה)</Label>
            <Input value={form.keywords} onChange={(e) => set("keywords", e.target.value)} placeholder="לינק, קישור, רוצה" />
          </div>

          {platform === "instagram" && (
            <div className="flex items-center gap-2">
              <Switch checked={form.require_follow} onCheckedChange={(v) => set("require_follow", v)} />
              <Label>לשלוח קישור רק לעוקבים (עם כפתור "עקבתי")</Label>
            </div>
          )}

          <details className="rounded-md border p-3">
            <summary className="cursor-pointer text-sm font-medium">נוסחים מותאמים לפוסט הזה (ריק = ברירת המחדל)</summary>
            <div className="space-y-3 pt-3">
              {platform === "instagram" && form.require_follow && (
                <>
                  <div className="space-y-1">
                    <Label>הודעת פתיחה</Label>
                    <Textarea rows={4} value={form.opening_text} onChange={(e) => set("opening_text", e.target.value)} placeholder={PLACEHOLDERS.opening} />
                  </div>
                  <div className="space-y-1">
                    <Label>טקסט הכפתור (עד 20 תווים)</Label>
                    <Input maxLength={20} value={form.button_text} onChange={(e) => set("button_text", e.target.value)} placeholder={PLACEHOLDERS.button} />
                  </div>
                </>
              )}
              <div className="space-y-1">
                <Label>הודעת המוצר</Label>
                <Textarea rows={4} value={form.product_text} onChange={(e) => set("product_text", e.target.value)} placeholder={PLACEHOLDERS.product} />
              </div>
              <div className="space-y-1">
                <Label>תגובה פומבית מתחת לתגובה (אופציונלי)</Label>
                <Input value={form.public_reply} onChange={(e) => set("public_reply", e.target.value)} placeholder="שלחתי לך בפרטי 🙌" />
              </div>
            </div>
          </details>
        </div>

        <DialogFooter className="gap-2 sm:justify-between">
          {existing ? (
            <Button variant="ghost" className="text-destructive" onClick={remove}><Trash2 className="h-4 w-4 ml-1" />הסר בוט</Button>
          ) : <span />}
          <Button onClick={save} disabled={saving}>{saving && <Loader2 className="h-4 w-4 animate-spin ml-2" />}שמור</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

// ---------------- Default messages ----------------

const MessagesTab = ({ connection, onChanged }: { connection: Connection; onChanged: () => void }) => {
  const [saving, setSaving] = useState(false);
  const [form, setForm] = useState({
    default_opening_text: connection.default_opening_text ?? "",
    default_button_text: connection.default_button_text ?? "",
    default_not_following_text: connection.default_not_following_text ?? "",
    default_product_text: connection.default_product_text ?? "",
    default_public_reply: connection.default_public_reply ?? "",
    community_label: connection.community_label ?? "",
    community_url: connection.community_url ?? "",
    coupons_label: connection.coupons_label ?? "",
    coupons_url: connection.coupons_url ?? "",
  });
  const set = (k: keyof typeof form, v: string) => setForm((f) => ({ ...f, [k]: v }));

  const save = async () => {
    setSaving(true);
    const payload = Object.fromEntries(Object.entries(form).map(([k, v]) => [k, v.trim() || null]));
    const { error } = await supabase
      .from("meta_connections")
      .update({ ...payload, updated_at: new Date().toISOString() })
      .eq("id", connection.id);
    setSaving(false);
    if (error) toast({ title: "השמירה נכשלה", description: error.message, variant: "destructive" });
    else { toast({ title: "נשמר ✅" }); onChanged(); }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>נוסחי ברירת מחדל</CardTitle>
        <CardDescription>
          משמשים בכל הפוסטים, אלא אם הוגדר נוסח אחר לפוסט. אפשר להשתמש ב-{"{product}"} (שם המוצר) וב-{"{username}"}. שדה ריק = הנוסח המוצג באפור.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="space-y-1">
          <Label>הודעת פתיחה (אינסטגרם, לפני בדיקת עוקב)</Label>
          <Textarea rows={5} value={form.default_opening_text} onChange={(e) => set("default_opening_text", e.target.value)} placeholder={PLACEHOLDERS.opening} />
        </div>
        <div className="space-y-1">
          <Label>טקסט הכפתור (עד 20 תווים)</Label>
          <Input maxLength={20} value={form.default_button_text} onChange={(e) => set("default_button_text", e.target.value)} placeholder={PLACEHOLDERS.button} />
        </div>
        <div className="space-y-1">
          <Label>הודעה למי שלחץ אבל עוד לא עוקב</Label>
          <Textarea rows={3} value={form.default_not_following_text} onChange={(e) => set("default_not_following_text", e.target.value)} placeholder={PLACEHOLDERS.notFollowing} />
        </div>
        <div className="space-y-1">
          <Label>הודעת המוצר</Label>
          <Textarea rows={5} value={form.default_product_text} onChange={(e) => set("default_product_text", e.target.value)} placeholder={PLACEHOLDERS.product} />
        </div>
        <div className="space-y-1">
          <Label>תגובה פומבית מתחת לתגובה (ריק = בלי)</Label>
          <Input value={form.default_public_reply} onChange={(e) => set("default_public_reply", e.target.value)} placeholder="שלחתי לך בפרטי 🙌" />
        </div>

        <div className="rounded-md border p-3 space-y-3">
          <p className="text-sm font-medium">כפתורים נוספים בהודעת המוצר (מלבד "לרכישה באליאקספרס")</p>
          <div className="grid sm:grid-cols-2 gap-2">
            <Input maxLength={20} value={form.community_label} onChange={(e) => set("community_label", e.target.value)} placeholder="לקהילת הדילים שלנו" />
            <Input dir="ltr" value={form.community_url} onChange={(e) => set("community_url", e.target.value)} placeholder="https://chat.whatsapp.com/..." />
            <Input maxLength={20} value={form.coupons_label} onChange={(e) => set("coupons_label", e.target.value)} placeholder="לכל הקופונים" />
            <Input dir="ltr" value={form.coupons_url} onChange={(e) => set("coupons_url", e.target.value)} placeholder="https://..." />
          </div>
          <p className="text-xs text-muted-foreground">כפתור בלי קישור לא יוצג.</p>
        </div>

        <Button onClick={save} disabled={saving}>{saving && <Loader2 className="h-4 w-4 animate-spin ml-2" />}שמור</Button>
      </CardContent>
    </Card>
  );
};

// ---------------- Log ----------------

const LogTab = ({ logs, automations, onRefresh }: { logs: LogRow[]; automations: Automation[]; onRefresh: () => void }) => {
  const autoById = useMemo(() => new Map(automations.map((a) => [a.id, a])), [automations]);
  const sent = logs.filter((l) => l.status === "link_sent").length;

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between">
        <div>
          <CardTitle>יומן שיחות</CardTitle>
          <CardDescription>{logs.length} תגובות אחרונות · {sent} קישורים נשלחו</CardDescription>
        </div>
        <Button variant="ghost" size="icon" onClick={onRefresh}><RefreshCw className="h-4 w-4" /></Button>
      </CardHeader>
      <CardContent className="space-y-2">
        {logs.map((l) => {
          const s = STATUS_LABELS[l.status] ?? { label: l.status, variant: "outline" as const };
          const auto = l.automation_id ? autoById.get(l.automation_id) : undefined;
          return (
            <div key={l.id} className="flex items-start gap-3 rounded-md border p-2">
              {auto?.post_thumbnail && <img src={auto.post_thumbnail} alt="" className="h-10 w-10 rounded object-cover shrink-0" />}
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  {l.platform === "instagram" ? <Instagram className="h-3 w-3" /> : <Facebook className="h-3 w-3" />}
                  <span className="text-sm font-medium">{l.commenter_name || l.commenter_id}</span>
                  <Badge variant={s.variant}>{s.label}</Badge>
                </div>
                <p className="text-xs text-muted-foreground line-clamp-1">{l.comment_text}</p>
                {l.error && <p className="text-xs text-destructive line-clamp-2" dir="ltr">{l.error}</p>}
              </div>
              <span className="text-xs text-muted-foreground shrink-0">{new Date(l.created_at).toLocaleString("he-IL", { dateStyle: "short", timeStyle: "short" })}</span>
            </div>
          );
        })}
        {logs.length === 0 && <p className="text-center text-muted-foreground py-6">עדיין אין תגובות</p>}
      </CardContent>
    </Card>
  );
};

export default SocialBot;
