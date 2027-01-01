-- Telegram 通知：在 Supabase → SQL Editor 執行一次
alter table users add column if not exists telegram_chat_id text;
