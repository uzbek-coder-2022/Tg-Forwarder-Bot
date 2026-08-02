# Changelog

Bu loyiha [Semantic Versioning](https://semver.org)ga amal qiladi.
Format: [Keep a Changelog](https://keepachangelog.com).

## [0.1.0] - 2026-08-02
### Added
- Boshlang'ich loyiha skeleti: aiogram 3 bot, Telethon userbot sessiyalari, PostgreSQL + Redis/arq queue
- Ro'yxatdan o'tish FSM (api_id/hash/telefon/kod/2FA — 2FA bazaga yozilmaydi)
- Forwarding FSM: dry-run oldindan ko'rish + canary (birinchi xabarni haqiqatan sinash)
- `forward_service`: matn/media/albom uch xil ko'chirish mantiqi, FloodWait, 2GB fayl chegarasi
- Admin panel: adminlar, guruhlar, sozlamalar, bloklash, statistika, navbat holati
- `/delete_my_data` — GDPR-uslubidagi to'liq ma'lumot o'chirish
- Docker konteynerizatsiya (postgres, redis, telegram-bot-api, bot, worker, migrate)
- Lokal Telegram Bot API server integratsiyasi (2GB gacha fayl)
- CI pipeline: lint, test, alembic-check, docker-build
- `ExpandableBlockQuote` (accordion) asosidagi `/help` va `/admin_help`

### Security
- 2FA parol hech qachon bazaga yozilmaydi — faqat RAM'da bir martalik
- Barcha maxfiy ma'lumotlar (api_id, api_hash, telefon, session) Fernet bilan shifrlangan
