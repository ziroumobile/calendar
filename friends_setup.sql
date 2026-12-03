-- 好友功能：在 Supabase → SQL Editor 執行一次
create table if not exists friendships (
  id text primary key,
  requester text not null,          -- 送出邀請的帳號
  addressee text not null,          -- 被邀請的帳號
  status text not null default 'pending',   -- pending / accepted
  created_at timestamptz default now(),
  unique (requester, addressee)
);
create index if not exists friendships_addressee_idx on friendships (addressee);

-- 若你的其他資料表有開 RLS，這張請比照辦理（App 用的是同一把 key，所以保持與 events 一致即可）
-- alter table friendships disable row level security;
