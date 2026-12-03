-- Instagram / Facebook comment-to-DM bot (ManyChat replacement)

-- 1. Connected Facebook page (+ linked Instagram professional account) per user
CREATE TABLE IF NOT EXISTS public.meta_connections (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL UNIQUE,
  page_id text NOT NULL UNIQUE,
  page_name text,
  ig_user_id text UNIQUE,
  ig_username text,
  encrypted_page_token bytea NOT NULL,
  is_active boolean NOT NULL DEFAULT true,
  -- Defaults used by every automation unless overridden
  default_opening_text text,
  default_button_text text,
  default_not_following_text text,
  default_product_text text,
  default_public_reply text,
  community_url text,
  community_label text,
  coupons_url text,
  coupons_label text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.meta_connections ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users view own meta connection" ON public.meta_connections
  FOR SELECT TO authenticated USING (auth.uid() = user_id);
CREATE POLICY "Users update own meta connection" ON public.meta_connections
  FOR UPDATE TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
CREATE POLICY "Users delete own meta connection" ON public.meta_connections
  FOR DELETE TO authenticated USING (auth.uid() = user_id);
-- Inserts are done only by the meta-admin edge function (service role).

-- The encrypted token must never be readable or writable from the client
REVOKE SELECT, UPDATE, INSERT ON public.meta_connections FROM anon, authenticated;
GRANT SELECT (id, user_id, page_id, page_name, ig_user_id, ig_username, is_active,
  default_opening_text, default_button_text, default_not_following_text, default_product_text,
  default_public_reply, community_url, community_label, coupons_url, coupons_label,
  created_at, updated_at) ON public.meta_connections TO authenticated;
GRANT UPDATE (is_active, default_opening_text, default_button_text, default_not_following_text,
  default_product_text, default_public_reply, community_url, community_label, coupons_url,
  coupons_label, updated_at) ON public.meta_connections TO authenticated;

-- 2. Automation per post: which product to send when someone comments
CREATE TABLE IF NOT EXISTS public.meta_automations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL,
  platform text NOT NULL CHECK (platform IN ('instagram', 'facebook')),
  post_id text NOT NULL,
  post_permalink text,
  post_thumbnail text,
  post_caption text,
  product_id uuid REFERENCES public.products(id) ON DELETE SET NULL,
  product_name text,            -- shown in the DM ("מצורף קישור ל...")
  link_url text,                -- overrides the product affiliate link when set
  keywords text[] NOT NULL DEFAULT '{}',   -- empty = any comment triggers
  require_follow boolean NOT NULL DEFAULT true,
  opening_text text,
  button_text text,
  product_text text,
  public_reply text,
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, platform, post_id)
);

ALTER TABLE public.meta_automations ENABLE ROW LEVEL SECURITY;
CREATE POLICY "Users manage own meta automations" ON public.meta_automations
  FOR ALL TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);

CREATE INDEX IF NOT EXISTS idx_meta_automations_lookup
  ON public.meta_automations (platform, post_id) WHERE is_active;

-- 3. Log of every conversation the bot handled (also prevents double sends)
CREATE TABLE IF NOT EXISTS public.meta_dm_log (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL,
  automation_id uuid REFERENCES public.meta_automations(id) ON DELETE SET NULL,
  platform text NOT NULL,
  comment_id text NOT NULL UNIQUE,
  commenter_id text,
  commenter_name text,
  comment_text text,
  status text NOT NULL DEFAULT 'received',
  -- received | opening_sent | not_following | link_sent | failed | skipped
  error text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.meta_dm_log ENABLE ROW LEVEL SECURITY;
CREATE POLICY "Users view own meta dm log" ON public.meta_dm_log
  FOR SELECT TO authenticated USING (auth.uid() = user_id);

CREATE INDEX IF NOT EXISTS idx_meta_dm_log_user_created ON public.meta_dm_log (user_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_meta_dm_log_automation_commenter ON public.meta_dm_log (automation_id, commenter_id);

-- 4. Token helpers (service role only)
CREATE OR REPLACE FUNCTION public.upsert_meta_connection(
  p_user_id uuid,
  p_page_id text,
  p_page_name text,
  p_ig_user_id text,
  p_ig_username text,
  p_page_token text
)
RETURNS json
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'public'
AS $$
DECLARE
  jwt_role text;
  enc_key text;
BEGIN
  BEGIN
    jwt_role := (current_setting('request.jwt.claims', true)::json ->> 'role');
  EXCEPTION WHEN OTHERS THEN
    jwt_role := NULL;
  END;
  IF jwt_role IS DISTINCT FROM 'service_role' THEN
    RETURN json_build_object('error', 'forbidden');
  END IF;

  enc_key := public.get_encryption_key();

  INSERT INTO public.meta_connections (user_id, page_id, page_name, ig_user_id, ig_username, encrypted_page_token, is_active)
  VALUES (p_user_id, p_page_id, p_page_name, NULLIF(p_ig_user_id, ''), NULLIF(p_ig_username, ''),
          extensions.pgp_sym_encrypt(p_page_token, enc_key), true)
  ON CONFLICT (user_id) DO UPDATE SET
    page_id = EXCLUDED.page_id,
    page_name = EXCLUDED.page_name,
    ig_user_id = EXCLUDED.ig_user_id,
    ig_username = EXCLUDED.ig_username,
    encrypted_page_token = EXCLUDED.encrypted_page_token,
    is_active = true,
    updated_at = now();

  RETURN json_build_object('success', true);
EXCEPTION WHEN OTHERS THEN
  RETURN json_build_object('error', SQLERRM);
END;
$$;

CREATE OR REPLACE FUNCTION public.get_meta_connection_by_account(p_page_id text DEFAULT NULL, p_ig_user_id text DEFAULT NULL)
RETURNS json
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'public'
AS $$
DECLARE
  jwt_role text;
  enc_key text;
  rec record;
BEGIN
  BEGIN
    jwt_role := (current_setting('request.jwt.claims', true)::json ->> 'role');
  EXCEPTION WHEN OTHERS THEN
    jwt_role := NULL;
  END;
  IF jwt_role IS DISTINCT FROM 'service_role' THEN
    RETURN json_build_object('error', 'forbidden');
  END IF;

  enc_key := public.get_encryption_key();

  SELECT c.*, extensions.pgp_sym_decrypt(c.encrypted_page_token, enc_key) AS page_token
  INTO rec
  FROM public.meta_connections c
  WHERE (p_page_id IS NOT NULL AND c.page_id = p_page_id)
     OR (p_ig_user_id IS NOT NULL AND c.ig_user_id = p_ig_user_id)
  LIMIT 1;

  IF NOT FOUND THEN RETURN json_build_object('error', 'not_found'); END IF;

  RETURN (row_to_json(rec)::jsonb - 'encrypted_page_token')::json;
EXCEPTION WHEN OTHERS THEN
  RETURN json_build_object('error', 'Decryption failed');
END;
$$;

REVOKE EXECUTE ON FUNCTION public.upsert_meta_connection(uuid, text, text, text, text, text) FROM anon, authenticated, public;
REVOKE EXECUTE ON FUNCTION public.get_meta_connection_by_account(text, text) FROM anon, authenticated, public;
GRANT EXECUTE ON FUNCTION public.upsert_meta_connection(uuid, text, text, text, text, text) TO service_role;
GRANT EXECUTE ON FUNCTION public.get_meta_connection_by_account(text, text) TO service_role;
