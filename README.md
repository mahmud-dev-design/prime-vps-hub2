# PRIME VPS HUB

Premium Telegram Mini App + FastAPI backend for KidsVPS reseller API and Free Pay checkout.

## Important status

This is a new integration starter. It is **not live-ready until credentials, package prices, webhook and provider/payment tests are completed**. Never put secrets in GitHub. Set them only in Render Environment.

## Deploy

1. Create a Render PostgreSQL database (if a free database is offered on your account/region) and copy its **Internal Database URL** into the web service `DATABASE_URL`.
2. Create a Render Web Service from this GitHub repository. Render can use `render.yaml`; choose the Free plan for initial testing.
3. Set the environment variables listed below.
4. After deploy, check `https://YOUR-SERVICE.onrender.com/health`.
5. Set `PUBLIC_BASE_URL` to the exact HTTPS service URL, and `MINI_APP_URL` to the same URL (the Mini App is served from `/`).
6. In BotFather, configure the Mini App URL as `https://YOUR-SERVICE.onrender.com/`.
7. Set the Telegram webhook:
   `https://api.telegram.org/bot<YOUR_BOT_TOKEN>/setWebhook?url=https://YOUR-SERVICE.onrender.com/telegram/webhook&secret_token=<TELEGRAM_WEBHOOK_SECRET>`
   Use a URL-encoded secret if it contains special characters. Prefer calling setWebhook from a secure local terminal, not sharing the token in chat.
8. Open `/admin`, enter `ADMIN_KEY`, and set a selling price for each exact package name returned by the provider.
9. Test with a small permitted test payment / sandbox credentials first. Verify Free Pay's live credentials and merchant permissions with its provider.

## Render environment variables

- `DATABASE_URL`: Render PostgreSQL Internal Database URL. SQLite fallback is for local development only; Render's filesystem is ephemeral.
- `TELEGRAM_BOT_TOKEN`: token from BotFather.
- `TELEGRAM_WEBHOOK_SECRET`: random secret used to authenticate Telegram webhook requests.
- `MINI_APP_URL`: deployed Mini App URL.
- `PUBLIC_BASE_URL`: deployed service base URL, e.g. `https://prime-vps-hub.onrender.com`.
- `ADMIN_KEY`: long random admin password.
- `KIDSVPS_API_KEY`: reseller API bearer key.
- `FREEPAY_API_KEY`, `FREEPAY_SECRET_KEY`, `FREEPAY_BRAND_KEY`: credentials issued by Free Pay.

## Features

- Telegram Mini App UI with package list, checkout, VPS list, power actions and order history.
- Telegram `/start` webhook sends an Open Mini App button.
- Free Pay create + server-side verify.
- Payment verification checks `COMPLETED`, exact amount, transaction ID, order code and Telegram ID before provisioning.
- KidsVPS package listing and VPS provisioning with stable idempotency key.
- Admin summary, recent orders and package selling price management.

## API behavior notes

- KidsVPS provider paths and request fields follow `https://api.reseller.wabsite.top/docs`.
- Free Pay create/verify follows `https://free-pay.bdwab.top/developers/docs`.
- Free Pay docs show a metadata naming inconsistency (`meta_data` in parameter table, `metadata` in examples). This app sends `metadata` and accepts either name in verification. Confirm with Free Pay support that metadata is returned unchanged before going live.
- Provisioning failure after verified payment is recorded as `paid_provision_failed`; do not manually mark such orders unpaid. Investigate and retry using the same order/idempotency key.
- Provider package schemas and Free Pay response behavior can vary; inspect live sandbox responses before production.

## Free Render limitations

Free web services can sleep when idle and cold-start on the next request. This can delay bot webhook handling, payment returns and VPS provisioning. A free database may have plan-specific expiry/storage limits. Check current Render plan details before launch. Do not use SQLite on Render for production because local filesystem data may be lost on redeploy/restart.

## Security checklist before launch

- Keep all API keys in Render Environment, never commit them.
- Use a strong unique `ADMIN_KEY`.
- Use HTTPS.
- Do not trust a browser success parameter; verify every payment server-side.
- Keep Telegram Mini App initData validation enabled.
- Test duplicate payment return and duplicate VPS provisioning.
- Configure a support contact and refund/manual review process before accepting customer payments.


## Flat GitHub upload layout
All application files are at repository root to simplify upload from mobile. The backend serves only the three approved static assets (`style.css`, `app.js`, `admin.js`) through `/static/`. Do not upload `.pyc`, `__pycache__`, or an extra `app/` folder.
