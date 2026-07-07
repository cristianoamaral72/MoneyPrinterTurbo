create table if not exists public.app_secrets (
    key text primary key,
    value jsonb not null,
    updated_at timestamptz not null default now()
);

alter table public.app_secrets enable row level security;
