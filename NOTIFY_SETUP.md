# 通知設定

提醒由 `notify.py` 寄出（GitHub Actions 每 10 分鐘執行一次）。帳號有登記哪種就寄哪種，兩種都有就都寄。

## Gmail
- GitHub Secrets：`GMAIL_USER`、`GMAIL_APP_PASSWORD`（應用程式密碼）
- Streamlit Secrets：`[gmail]` 區塊的 `user`、`app_password`

## Telegram
1. 在 Telegram 找 `@BotFather`，送出 `/newbot`，照指示建立，取得 bot token。
2. Supabase → SQL Editor 執行 `telegram_setup.sql`。
3. GitHub → Settings → Secrets and variables → Actions，新增 `TELEGRAM_BOT_TOKEN`。
4. Streamlit Cloud → App settings → Secrets，加入：

   ```toml
   [telegram]
   bot_token = "你的 token"
   ```
5. 在 app 的「⚙ 設定 → 通知」按「開啟 Telegram 綁定」，在 Telegram 按 Start，回到 app 按「完成綁定」。

token 不要寫進程式或 commit。
