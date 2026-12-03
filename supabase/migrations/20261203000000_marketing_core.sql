-- أثر: مكتب المسوّق لحملات التبرع
-- الجداول تبدأ بـ mk_ حتى لا تتعارض مع جداول النسخة السابقة.
-- كل صف مملوك لمستخدم واحد (owner_id) ومحمي بسياسات RLS.

begin;

create table if not exists public.mk_charities (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  name text not null check (length(trim(name)) between 2 and 160),
  license_no text check (license_no is null or length(license_no) <= 60),
  city text check (city is null or length(city) <= 80),
  contact_name text check (contact_name is null or length(contact_name) <= 120),
  contact_phone text check (contact_phone is null or length(contact_phone) <= 30),
  donation_platform text check (donation_platform is null or length(donation_platform) <= 120),
  notes text check (notes is null or length(notes) <= 2000),
  created_at timestamptz not null default now()
);

create table if not exists public.mk_authorizations (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  charity_id uuid not null references public.mk_charities(id) on delete cascade,
  platform text not null check (platform in ('meta','tiktok','snapchat','google','x','youtube','other')),
  content_url text check (content_url is null or content_url ~* '^https://'),
  auth_code text check (auth_code is null or length(auth_code) <= 300),
  starts_on date not null default current_date,
  ends_on date not null,
  notes text check (notes is null or length(notes) <= 1000),
  created_at timestamptz not null default now(),
  check (ends_on >= starts_on)
);

create table if not exists public.mk_campaigns (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  charity_id uuid not null references public.mk_charities(id) on delete cascade,
  title text not null check (length(trim(title)) between 2 and 160),
  platform text not null check (platform in ('meta','tiktok','snapchat','google','x','youtube','other')),
  donation_url text not null check (donation_url ~* '^https://'),
  target_amount numeric(14,2) not null check (target_amount > 0),
  budget numeric(14,2) not null default 0 check (budget >= 0),
  fee_type text not null default 'none' check (fee_type in ('none','percent','fixed')),
  fee_value numeric(14,2) not null default 0 check (fee_value >= 0),
  starts_on date not null default current_date,
  ends_on date,
  status text not null default 'active' check (status in ('draft','active','paused','completed')),
  notes text check (notes is null or length(notes) <= 2000),
  created_at timestamptz not null default now(),
  check (ends_on is null or ends_on >= starts_on),
  check (fee_type <> 'percent' or fee_value <= 100)
);

create table if not exists public.mk_results (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  campaign_id uuid not null references public.mk_campaigns(id) on delete cascade,
  day date not null,
  spend numeric(14,2) not null default 0 check (spend >= 0),
  impressions integer not null default 0 check (impressions >= 0),
  clicks integer not null default 0 check (clicks >= 0),
  donations integer not null default 0 check (donations >= 0),
  donation_amount numeric(14,2) not null default 0 check (donation_amount >= 0),
  created_at timestamptz not null default now(),
  unique (campaign_id, day)
);

create table if not exists public.mk_links (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null default auth.uid() references auth.users(id) on delete cascade,
  campaign_id uuid references public.mk_campaigns(id) on delete cascade,
  label text not null check (length(trim(label)) between 1 and 160),
  url text not null check (url ~* '^https://' and length(url) <= 2000),
  created_at timestamptz not null default now()
);

create index if not exists mk_charities_owner_idx on public.mk_charities(owner_id);
create index if not exists mk_authorizations_charity_idx on public.mk_authorizations(charity_id);
create index if not exists mk_authorizations_owner_ends_idx on public.mk_authorizations(owner_id, ends_on);
create index if not exists mk_campaigns_owner_idx on public.mk_campaigns(owner_id, status);
create index if not exists mk_campaigns_charity_idx on public.mk_campaigns(charity_id);
create index if not exists mk_results_campaign_idx on public.mk_results(campaign_id, day);
create index if not exists mk_results_owner_idx on public.mk_results(owner_id);
create index if not exists mk_links_owner_idx on public.mk_links(owner_id);
create index if not exists mk_links_campaign_idx on public.mk_links(campaign_id);

alter table public.mk_charities enable row level security;
alter table public.mk_authorizations enable row level security;
alter table public.mk_campaigns enable row level security;
alter table public.mk_results enable row level security;
alter table public.mk_links enable row level security;

-- الجمعيات
create policy mk_charities_owner on public.mk_charities
  for all to authenticated
  using (owner_id = (select auth.uid()))
  with check (owner_id = (select auth.uid()));

-- التفويضات: المالك نفسه ومرتبطة بجمعية يملكها
create policy mk_authorizations_owner on public.mk_authorizations
  for all to authenticated
  using (owner_id = (select auth.uid()))
  with check (
    owner_id = (select auth.uid())
    and exists (select 1 from public.mk_charities c where c.id = charity_id and c.owner_id = (select auth.uid()))
  );

-- الحملات
create policy mk_campaigns_owner on public.mk_campaigns
  for all to authenticated
  using (owner_id = (select auth.uid()))
  with check (
    owner_id = (select auth.uid())
    and exists (select 1 from public.mk_charities c where c.id = charity_id and c.owner_id = (select auth.uid()))
  );

-- النتائج اليومية
create policy mk_results_owner on public.mk_results
  for all to authenticated
  using (owner_id = (select auth.uid()))
  with check (
    owner_id = (select auth.uid())
    and exists (select 1 from public.mk_campaigns m where m.id = campaign_id and m.owner_id = (select auth.uid()))
  );

-- روابط التتبع
create policy mk_links_owner on public.mk_links
  for all to authenticated
  using (owner_id = (select auth.uid()))
  with check (
    owner_id = (select auth.uid())
    and (campaign_id is null or exists (select 1 from public.mk_campaigns m where m.id = campaign_id and m.owner_id = (select auth.uid())))
  );

revoke all on public.mk_charities, public.mk_authorizations, public.mk_campaigns, public.mk_results, public.mk_links from anon;
grant select, insert, update, delete on public.mk_charities, public.mk_authorizations, public.mk_campaigns, public.mk_results, public.mk_links to authenticated;

commit;
