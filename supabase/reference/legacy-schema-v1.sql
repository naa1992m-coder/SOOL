-- WARNING: This schema is for context only and is not meant to be run.
-- Table order and constraints may not be valid for execution.

CREATE TABLE public.roles (
  id USER-DEFINED NOT NULL,
  CONSTRAINT roles_pkey PRIMARY KEY (id)
);
CREATE TABLE public.permissions (
  id text NOT NULL,
  CONSTRAINT permissions_pkey PRIMARY KEY (id)
);
CREATE TABLE public.organizations (
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  name text NOT NULL CHECK (length(TRIM(BOTH FROM name)) >= 2 AND length(TRIM(BOTH FROM name)) <= 180),
  CONSTRAINT organizations_pkey PRIMARY KEY (id)
);
CREATE TABLE public.profiles (
  user_id uuid NOT NULL,
  display_name text NOT NULL,
  CONSTRAINT profiles_pkey PRIMARY KEY (user_id),
  CONSTRAINT profiles_user_id_fkey FOREIGN KEY (user_id) REFERENCES auth.users(id)
);
CREATE TABLE public.user_roles (
  organization_id uuid NOT NULL,
  user_id uuid NOT NULL,
  role USER-DEFINED NOT NULL,
  permissions ARRAY NOT NULL DEFAULT '{}'::text[],
  CONSTRAINT user_roles_pkey PRIMARY KEY (organization_id, user_id),
  CONSTRAINT user_roles_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id),
  CONSTRAINT user_roles_user_id_fkey FOREIGN KEY (user_id) REFERENCES auth.users(id),
  CONSTRAINT user_roles_role_fkey FOREIGN KEY (role) REFERENCES public.roles(id)
);
CREATE TABLE public.charities (
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL UNIQUE,
  name text NOT NULL,
  license text NOT NULL,
  region text NOT NULL,
  city text NOT NULL,
  official_url text NOT NULL CHECK (official_url ~ '^https://[^/@[:space:]]+(/|$)'::text),
  status text NOT NULL DEFAULT 'new'::text CHECK (status = ANY (ARRAY['new'::text, 'contacting'::text, 'negotiating'::text, 'review'::text, 'contracted'::text, 'active'::text, 'paused'::text, 'expired'::text])),
  created_at timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT charities_pkey PRIMARY KEY (id),
  CONSTRAINT charities_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id)
);
CREATE TABLE public.charity_leads (
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  name text NOT NULL,
  license text NOT NULL,
  region text NOT NULL,
  notes text NOT NULL DEFAULT ''::text,
  status text NOT NULL DEFAULT 'new'::text CHECK (status = ANY (ARRAY['new'::text, 'contacting'::text, 'negotiating'::text, 'review'::text, 'contracted'::text, 'closed'::text])),
  created_at timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT charity_leads_pkey PRIMARY KEY (id),
  CONSTRAINT charity_leads_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id)
);
CREATE TABLE public.charity_projects (
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  charity_id uuid,
  name text NOT NULL,
  description text NOT NULL,
  official_url text NOT NULL CHECK (official_url ~ '^https://[^/@[:space:]]+(/|$)'::text),
  status text NOT NULL DEFAULT 'draft'::text CHECK (status = ANY (ARRAY['draft'::text, 'active'::text, 'paused'::text, 'completed'::text, 'cancelled'::text])),
  created_at timestamp with time zone NOT NULL DEFAULT now(),
  commercial_client_id uuid,
  CONSTRAINT charity_projects_pkey PRIMARY KEY (id),
  CONSTRAINT charity_projects_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id),
  CONSTRAINT charity_projects_organization_id_charity_id_fkey FOREIGN KEY (charity_id) REFERENCES public.charities(id),
  CONSTRAINT charity_projects_organization_id_charity_id_fkey FOREIGN KEY (organization_id) REFERENCES public.charities(organization_id),
  CONSTRAINT project_client_scope FOREIGN KEY (commercial_client_id) REFERENCES public.commercial_clients(id),
  CONSTRAINT project_client_scope FOREIGN KEY (organization_id) REFERENCES public.commercial_clients(organization_id)
);
CREATE TABLE public.campaigns (
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  name text NOT NULL,
  platform text NOT NULL CHECK (platform = ANY (ARRAY['Meta'::text, 'Snapchat'::text, 'TikTok'::text, 'Google'::text, 'YouTube'::text, 'X'::text, 'LinkedIn'::text, 'Pinterest'::text, 'WhatsApp'::text, 'Telegram'::text, 'Other'::text])),
  starts_on date NOT NULL,
  ends_on date NOT NULL,
  status text NOT NULL DEFAULT 'draft'::text CHECK (status = ANY (ARRAY['draft'::text, 'active'::text, 'paused'::text, 'scheduled'::text, 'completed'::text])),
  created_at timestamp with time zone NOT NULL DEFAULT now(),
  created_by uuid DEFAULT auth.uid(),
  CONSTRAINT campaigns_pkey PRIMARY KEY (id),
  CONSTRAINT campaigns_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id),
  CONSTRAINT campaigns_organization_id_project_id_fkey FOREIGN KEY (project_id) REFERENCES public.charity_projects(id),
  CONSTRAINT campaigns_organization_id_project_id_fkey FOREIGN KEY (organization_id) REFERENCES public.charity_projects(organization_id),
  CONSTRAINT campaigns_created_by_fkey FOREIGN KEY (created_by) REFERENCES auth.users(id)
);
CREATE TABLE public.audit_logs (
  id bigint GENERATED ALWAYS AS IDENTITY NOT NULL,
  organization_id uuid NOT NULL,
  actor uuid,
  operation text NOT NULL,
  resource text NOT NULL,
  record_id uuid NOT NULL,
  occurred_at timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT audit_logs_pkey PRIMARY KEY (id),
  CONSTRAINT audit_logs_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id)
);
CREATE TABLE public.campaign_permits (
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  project_id uuid NOT NULL,
  permit_number text NOT NULL CHECK (length(TRIM(BOTH FROM permit_number)) >= 2 AND length(TRIM(BOTH FROM permit_number)) <= 180),
  valid_from date NOT NULL,
  valid_until date NOT NULL,
  created_at timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT campaign_permits_pkey PRIMARY KEY (id),
  CONSTRAINT campaign_permits_organization_id_project_id_fkey FOREIGN KEY (project_id) REFERENCES public.charity_projects(id),
  CONSTRAINT campaign_permits_organization_id_project_id_fkey FOREIGN KEY (organization_id) REFERENCES public.charity_projects(organization_id)
);
CREATE TABLE public.campaign_approvals (
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  campaign_id uuid NOT NULL,
  decision text NOT NULL CHECK (decision = ANY (ARRAY['approved'::text, 'rejected'::text])),
  reviewer uuid DEFAULT auth.uid(),
  created_at timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT campaign_approvals_pkey PRIMARY KEY (id),
  CONSTRAINT campaign_approvals_reviewer_fkey FOREIGN KEY (reviewer) REFERENCES auth.users(id),
  CONSTRAINT campaign_approvals_organization_id_campaign_id_fkey FOREIGN KEY (campaign_id) REFERENCES public.campaigns(id),
  CONSTRAINT campaign_approvals_organization_id_campaign_id_fkey FOREIGN KEY (organization_id) REFERENCES public.campaigns(organization_id)
);
CREATE TABLE public.marketing_briefs (
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  campaign_id uuid NOT NULL,
  channel text NOT NULL CHECK (channel = ANY (ARRAY['instagram'::text, 'facebook'::text, 'snapchat'::text, 'tiktok'::text, 'google'::text, 'youtube'::text, 'x'::text, 'linkedin'::text, 'pinterest'::text, 'whatsapp'::text, 'telegram'::text, 'threads'::text, 'other'::text])),
  post_url text NOT NULL CHECK (length(post_url) <= 2048 AND post_url ~ '^https://[^/@?#[:space:][:cntrl:]]+([/?#]|$)'::text),
  permission_url text CHECK (length(permission_url) <= 2048 AND permission_url ~ '^https://[^/@?#[:space:][:cntrl:]]+([/?#]|$)'::text),
  objective text NOT NULL CHECK (objective = ANY (ARRAY['awareness'::text, 'traffic'::text, 'attribution'::text])),
  geographies text NOT NULL CHECK (length(TRIM(BOTH FROM geographies)) >= 2 AND length(TRIM(BOTH FROM geographies)) <= 300),
  languages text NOT NULL CHECK (length(TRIM(BOTH FROM languages)) >= 2 AND length(TRIM(BOTH FROM languages)) <= 100),
  audience_notes text NOT NULL CHECK (length(audience_notes) <= 1200),
  budget_sar numeric NOT NULL CHECK (budget_sar >= 0::numeric),
  referral text NOT NULL CHECK (referral = ''::text OR referral ~ '^[A-Za-z0-9_-]{1,50}$'::text),
  official_destination text NOT NULL,
  created_at timestamp with time zone NOT NULL DEFAULT now(),
  promotion_type text NOT NULL DEFAULT 'content'::text CHECK (promotion_type = ANY (ARRAY['content'::text, 'partnership'::text])),
  CONSTRAINT marketing_briefs_pkey PRIMARY KEY (id),
  CONSTRAINT marketing_briefs_organization_id_campaign_id_fkey FOREIGN KEY (campaign_id) REFERENCES public.campaigns(id),
  CONSTRAINT marketing_briefs_organization_id_campaign_id_fkey FOREIGN KEY (organization_id) REFERENCES public.campaigns(organization_id)
);
CREATE TABLE public.campaign_audiences (
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  campaign_id uuid NOT NULL,
  channel text NOT NULL CHECK (channel = ANY (ARRAY['instagram'::text, 'facebook'::text, 'snapchat'::text, 'tiktok'::text, 'google'::text, 'youtube'::text, 'x'::text, 'linkedin'::text, 'pinterest'::text, 'whatsapp'::text, 'telegram'::text, 'threads'::text, 'other'::text])),
  region text NOT NULL CHECK (length(TRIM(BOTH FROM region)) >= 2 AND length(TRIM(BOTH FROM region)) <= 100),
  language text NOT NULL CHECK (length(TRIM(BOTH FROM language)) >= 2 AND length(TRIM(BOTH FROM language)) <= 50),
  audience_group text NOT NULL CHECK (length(TRIM(BOTH FROM audience_group)) >= 2 AND length(TRIM(BOTH FROM audience_group)) <= 100),
  period_start date NOT NULL,
  period_end date NOT NULL,
  audience_count integer NOT NULL CHECK (audience_count >= 0 AND audience_count <= 100000000),
  impressions integer CHECK (impressions >= 0 AND impressions <= 100000000),
  clicks integer CHECK (clicks >= 0 AND clicks <= 100000000),
  spend_sar numeric CHECK (spend_sar >= 0::numeric),
  confirmed_conversions integer CHECK (confirmed_conversions >= 0 AND confirmed_conversions <= 100000000),
  source_reference text NOT NULL CHECK (length(TRIM(BOTH FROM source_reference)) >= 2 AND length(TRIM(BOTH FROM source_reference)) <= 200),
  created_at timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT campaign_audiences_pkey PRIMARY KEY (id),
  CONSTRAINT campaign_audiences_organization_id_campaign_id_fkey FOREIGN KEY (campaign_id) REFERENCES public.campaigns(id),
  CONSTRAINT campaign_audiences_organization_id_campaign_id_fkey FOREIGN KEY (organization_id) REFERENCES public.campaigns(organization_id)
);
CREATE TABLE public.commercial_clients (
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL UNIQUE,
  name text NOT NULL CHECK (length(TRIM(BOTH FROM name)) >= 2 AND length(TRIM(BOTH FROM name)) <= 180),
  activity text NOT NULL CHECK (length(TRIM(BOTH FROM activity)) >= 2 AND length(TRIM(BOTH FROM activity)) <= 180),
  website_url text NOT NULL CHECK (length(website_url) <= 2048 AND website_url ~ '^https://[^/@?#[:space:][:cntrl:]]+([/?#]|$)'::text),
  objective text NOT NULL CHECK (length(TRIM(BOTH FROM objective)) >= 2 AND length(TRIM(BOTH FROM objective)) <= 600),
  created_at timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT commercial_clients_pkey PRIMARY KEY (id),
  CONSTRAINT commercial_clients_organization_id_fkey FOREIGN KEY (organization_id) REFERENCES public.organizations(id)
);
CREATE TABLE public.advertising_setups (
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL,
  campaign_id uuid NOT NULL,
  brief_id uuid NOT NULL UNIQUE,
  platform_account_id text NOT NULL CHECK (platform_account_id ~ '^[A-Za-z0-9_-]{3,100}$'::text),
  tracking_asset_id text NOT NULL CHECK (tracking_asset_id ~ '^[A-Za-z0-9_-]{3,100}$'::text),
  account_owner text NOT NULL CHECK (account_owner = ANY (ARRAY['client'::text, 'agency'::text])),
  permission_reference text NOT NULL CHECK (length(permission_reference) <= 2048 AND permission_reference ~ '^https://[^/@?#[:space:][:cntrl:]]+([/?#]|$)'::text),
  tracking_tested boolean NOT NULL DEFAULT false,
  billing_confirmed boolean NOT NULL DEFAULT false,
  created_at timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT advertising_setups_pkey PRIMARY KEY (id),
  CONSTRAINT advertising_setups_organization_id_campaign_id_brief_id_fkey FOREIGN KEY (brief_id) REFERENCES public.marketing_briefs(id),
  CONSTRAINT advertising_setups_organization_id_campaign_id_brief_id_fkey FOREIGN KEY (organization_id) REFERENCES public.marketing_briefs(organization_id),
  CONSTRAINT advertising_setups_organization_id_campaign_id_brief_id_fkey FOREIGN KEY (campaign_id) REFERENCES public.marketing_briefs(campaign_id)
);
CREATE TABLE public.campaign_monitors (
  campaign_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  budget_cap_sar numeric NOT NULL CHECK (budget_cap_sar > 0::numeric),
  conversion_goal integer NOT NULL CHECK (conversion_goal >= 0 AND conversion_goal <= 100000000),
  enabled boolean NOT NULL DEFAULT true,
  CONSTRAINT campaign_monitors_pkey PRIMARY KEY (campaign_id),
  CONSTRAINT campaign_monitors_organization_id_campaign_id_fkey FOREIGN KEY (campaign_id) REFERENCES public.campaigns(id),
  CONSTRAINT campaign_monitors_organization_id_campaign_id_fkey FOREIGN KEY (organization_id) REFERENCES public.campaigns(organization_id)
);
CREATE TABLE public.monitor_snapshots (
  id uuid NOT NULL DEFAULT gen_random_uuid(),
  campaign_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  measured_on date NOT NULL,
  spend_sar numeric NOT NULL CHECK (spend_sar >= 0::numeric),
  paid_impressions integer NOT NULL CHECK (paid_impressions >= 0 AND paid_impressions <= 100000000),
  paid_clicks integer NOT NULL,
  documented_conversions integer NOT NULL CHECK (documented_conversions >= 0 AND documented_conversions <= 100000000),
  search_impressions integer CHECK (search_impressions >= 0 AND search_impressions <= 100000000),
  search_clicks integer,
  search_position numeric CHECK (search_position >= 1::numeric),
  source_reference text NOT NULL CHECK (length(TRIM(BOTH FROM source_reference)) >= 2 AND length(TRIM(BOTH FROM source_reference)) <= 160),
  created_at timestamp with time zone NOT NULL DEFAULT now(),
  CONSTRAINT monitor_snapshots_pkey PRIMARY KEY (id),
  CONSTRAINT monitor_snapshots_organization_id_campaign_id_fkey FOREIGN KEY (campaign_id) REFERENCES public.campaigns(id),
  CONSTRAINT monitor_snapshots_organization_id_campaign_id_fkey FOREIGN KEY (organization_id) REFERENCES public.campaigns(organization_id)
);
CREATE TABLE public.monitor_findings (
  campaign_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  checked_at timestamp with time zone NOT NULL,
  snapshot_id uuid,
  flags ARRAY NOT NULL,
  budget_percent numeric,
  goal_percent numeric,
  search_ctr numeric,
  audience_region text,
  audience_language text,
  audience_group text,
  audience_channel text,
  CONSTRAINT monitor_findings_pkey PRIMARY KEY (campaign_id),
  CONSTRAINT monitor_findings_snapshot_id_fkey FOREIGN KEY (snapshot_id) REFERENCES public.monitor_snapshots(id),
  CONSTRAINT monitor_findings_organization_id_campaign_id_fkey FOREIGN KEY (campaign_id) REFERENCES public.campaigns(id),
  CONSTRAINT monitor_findings_organization_id_campaign_id_fkey FOREIGN KEY (organization_id) REFERENCES public.campaigns(organization_id)
);