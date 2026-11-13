create extension if not exists vector with schema extensions;

create schema if not exists private;
revoke all on schema private from public, anon, authenticated;
grant usage on schema private to authenticated, service_role;

create table public.campaigns (
  id uuid primary key default gen_random_uuid(),
  name text not null check (char_length(trim(name)) between 2 and 80),
  owner_id uuid not null references auth.users(id) on delete cascade,
  system_name text,
  edition text,
  system_confirmed_at timestamptz,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (id, owner_id)
);

create table public.campaign_members (
  campaign_id uuid not null references public.campaigns(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  role text not null check (role in ('gm', 'player')),
  joined_at timestamptz not null default now(),
  primary key (campaign_id, user_id)
);

create table public.campaign_invites (
  id uuid primary key default gen_random_uuid(),
  campaign_id uuid not null references public.campaigns(id) on delete cascade,
  token_hash text not null unique,
  created_by uuid not null references auth.users(id) on delete cascade,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null default (now() + interval '7 days'),
  revoked_at timestamptz
);

create table public.ai_data_consents (
  user_id uuid not null references auth.users(id) on delete cascade,
  consent_version text not null,
  accepted_at timestamptz not null default now(),
  primary key (user_id, consent_version)
);

create table public.documents (
  id uuid primary key default gen_random_uuid(),
  campaign_id uuid not null references public.campaigns(id) on delete cascade,
  uploaded_by uuid references auth.users(id) on delete set null,
  file_name text not null,
  file_extension text not null check (file_extension in ('pdf', 'doc', 'docx')),
  original_storage_path text not null,
  normalized_pdf_path text,
  status text not null default 'processing'
    check (status in ('processing', 'awaiting_system_confirmation', 'indexing', 'ready', 'failed')),
  detected_system text,
  detected_edition text,
  detection_confidence real check (detection_confidence between 0 and 1),
  page_count integer check (page_count is null or page_count > 0),
  processing_ms integer check (processing_ms is null or processing_ms >= 0),
  indexing_ms integer check (indexing_ms is null or indexing_ms >= 0),
  warning_message text,
  error_message text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (id, campaign_id)
);

create table public.document_chunks (
  id uuid primary key default gen_random_uuid(),
  document_id uuid not null,
  campaign_id uuid not null,
  page_number integer not null check (page_number > 0),
  chunk_index integer not null check (chunk_index >= 0),
  content text not null check (char_length(content) > 0),
  embedding extensions.vector(1536) not null,
  search_vector tsvector generated always as (to_tsvector('simple', content)) stored,
  created_at timestamptz not null default now(),
  foreign key (document_id, campaign_id)
    references public.documents(id, campaign_id) on delete cascade,
  unique (document_id, page_number, chunk_index)
);

create table public.search_history (
  id uuid primary key default gen_random_uuid(),
  campaign_id uuid not null references public.campaigns(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  question text not null check (char_length(trim(question)) between 2 and 1000),
  answer text not null,
  is_not_found boolean not null default false,
  citation_validation_failed boolean not null default false,
  citations jsonb not null default '[]'::jsonb check (jsonb_typeof(citations) = 'array'),
  generation_model text not null,
  latency_ms integer not null check (latency_ms >= 0),
  created_at timestamptz not null default now()
);

create table public.answer_feedback (
  id uuid primary key default gen_random_uuid(),
  search_history_id uuid not null references public.search_history(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  helpful boolean not null,
  created_at timestamptz not null default now(),
  unique (search_history_id, user_id)
);

create index campaigns_owner_id_idx on public.campaigns(owner_id);
create index campaign_members_user_id_idx on public.campaign_members(user_id, campaign_id);
create index campaign_invites_campaign_id_idx on public.campaign_invites(campaign_id, expires_at)
  where revoked_at is null;
create index documents_campaign_status_idx on public.documents(campaign_id, status, created_at desc);
create index document_chunks_campaign_idx on public.document_chunks(campaign_id, document_id);
create index document_chunks_search_vector_idx on public.document_chunks using gin(search_vector);
create index document_chunks_embedding_hnsw_idx
  on public.document_chunks using hnsw (embedding extensions.vector_cosine_ops);
create index search_history_user_created_idx on public.search_history(user_id, created_at desc);
create index search_history_campaign_idx on public.search_history(campaign_id, user_id, created_at desc);
create index answer_feedback_user_id_idx on public.answer_feedback(user_id, created_at desc);

create or replace function private.is_campaign_member(p_campaign_id uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1
    from public.campaign_members cm
    where cm.campaign_id = p_campaign_id
      and cm.user_id = (select auth.uid())
  );
$$;

create or replace function private.is_campaign_gm(p_campaign_id uuid)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1
    from public.campaign_members cm
    where cm.campaign_id = p_campaign_id
      and cm.user_id = (select auth.uid())
      and cm.role = 'gm'
  );
$$;

revoke execute on function private.is_campaign_member(uuid) from public, anon;
revoke execute on function private.is_campaign_gm(uuid) from public, anon;
grant execute on function private.is_campaign_member(uuid) to authenticated;
grant execute on function private.is_campaign_gm(uuid) to authenticated;

create or replace function private.add_campaign_owner()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
  insert into public.campaign_members (campaign_id, user_id, role)
  values (new.id, new.owner_id, 'gm');
  return new;
end;
$$;

revoke execute on function private.add_campaign_owner() from public, anon, authenticated;
create trigger campaigns_add_owner_member
  after insert on public.campaigns
  for each row execute function private.add_campaign_owner();

create or replace function public.hybrid_search_chunks(
  p_campaign_id uuid,
  p_query text,
  p_query_embedding extensions.vector(1536),
  p_match_count integer default 8
)
returns table (
  chunk_id uuid,
  document_id uuid,
  file_name text,
  page_number integer,
  content text,
  rank_score double precision
)
language sql
stable
security invoker
set search_path = ''
set hnsw.ef_search = 100
as $$
  with semantic as (
    select c.id,
    row_number() over (order by c.embedding OPERATOR(extensions.<=>) p_query_embedding) as position
    from public.document_chunks c
    join public.documents d on d.id = c.document_id and d.campaign_id = c.campaign_id
    where c.campaign_id = p_campaign_id and d.status = 'ready'
    order by c.embedding OPERATOR(extensions.<=>) p_query_embedding
    limit least(greatest(p_match_count, 1), 20)
  ), lexical as (
    select c.id,
      row_number() over (
        order by ts_rank_cd(c.search_vector, plainto_tsquery('simple', p_query)) desc
      ) as position
    from public.document_chunks c
    join public.documents d on d.id = c.document_id and d.campaign_id = c.campaign_id
    where c.campaign_id = p_campaign_id
      and d.status = 'ready'
      and c.search_vector @@ plainto_tsquery('simple', p_query)
    order by ts_rank_cd(c.search_vector, plainto_tsquery('simple', p_query)) desc
    limit least(greatest(p_match_count, 1), 20)
  ), fused as (
    select coalesce(s.id, l.id) as id,
      coalesce(1.0::double precision / (60 + s.position), 0.0)
        + coalesce(1.0::double precision / (60 + l.position), 0.0) as score
    from semantic s
    full outer join lexical l on l.id = s.id
  )
  select c.id, c.document_id, d.file_name, c.page_number, c.content, f.score
  from fused f
  join public.document_chunks c on c.id = f.id
  join public.documents d on d.id = c.document_id
  where d.status = 'ready'
  order by f.score desc
  limit least(greatest(p_match_count, 1), 20);
$$;

revoke execute on function public.hybrid_search_chunks(uuid, text, extensions.vector, integer)
  from public, anon, authenticated;
grant execute on function public.hybrid_search_chunks(uuid, text, extensions.vector, integer)
  to service_role;

alter table public.campaigns enable row level security;
alter table public.campaign_members enable row level security;
alter table public.campaign_invites enable row level security;
alter table public.ai_data_consents enable row level security;
alter table public.documents enable row level security;
alter table public.document_chunks enable row level security;
alter table public.search_history enable row level security;
alter table public.answer_feedback enable row level security;

create policy campaigns_member_select on public.campaigns
  for select to authenticated using ((select private.is_campaign_member(id)));
create policy campaigns_owner_insert on public.campaigns
  for insert to authenticated with check (owner_id = (select auth.uid()));
create policy campaigns_gm_update on public.campaigns
  for update to authenticated
  using ((select private.is_campaign_gm(id)) and owner_id = (select auth.uid()))
  with check ((select private.is_campaign_gm(id)) and owner_id = (select auth.uid()));
create policy campaigns_gm_delete on public.campaigns
  for delete to authenticated using ((select private.is_campaign_gm(id)));

create policy campaign_members_select on public.campaign_members
  for select to authenticated using ((select private.is_campaign_member(campaign_id)));
create policy documents_member_select on public.documents
  for select to authenticated using ((select private.is_campaign_member(campaign_id)));
create policy history_owner_select on public.search_history
  for select to authenticated
  using (user_id = (select auth.uid()) and (select private.is_campaign_member(campaign_id)));
create policy feedback_owner_select on public.answer_feedback
  for select to authenticated using (user_id = (select auth.uid()));
create policy feedback_owner_insert on public.answer_feedback
  for insert to authenticated with check (
    user_id = (select auth.uid())
    and exists (
      select 1 from public.search_history sh
      where sh.id = search_history_id and sh.user_id = (select auth.uid())
    )
  );
create policy consent_owner_select on public.ai_data_consents
  for select to authenticated using (user_id = (select auth.uid()));
create policy consent_owner_insert on public.ai_data_consents
  for insert to authenticated with check (user_id = (select auth.uid()));

grant select, insert, update, delete on public.campaigns to authenticated;
grant select on public.campaign_members, public.documents, public.search_history,
  public.answer_feedback, public.ai_data_consents to authenticated;
grant insert on public.answer_feedback, public.ai_data_consents to authenticated;
grant all on public.campaigns, public.campaign_members, public.campaign_invites,
  public.ai_data_consents, public.documents, public.document_chunks,
  public.search_history, public.answer_feedback to service_role;

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values (
  'rpg-rulebooks',
  'rpg-rulebooks',
  false,
  52428800,
  array[
    'application/pdf',
    'application/msword',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'application/octet-stream'
  ]
)
on conflict (id) do update
set public = false,
    file_size_limit = excluded.file_size_limit,
    allowed_mime_types = excluded.allowed_mime_types;

create policy campaign_members_read_rulebooks on storage.objects
  for select to authenticated
  using (
    bucket_id = 'rpg-rulebooks'
    and (select private.is_campaign_member((storage.foldername(name))[1]::uuid))
  );
