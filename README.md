# Telegram Forwarder Bot

Har bir foydalanuvchi o'zining Telegram API ma'lumotlari bilan ro'yxatdan o'tib,
o'ziga tegishli Telethon sessiyasi orqali a'zo bo'lgan (ochiq bo'lmagan) kanallardan
boshqa kanal/guruhga xabar ko'chiradigan/forward qiladigan production-ready bot.

To'liq arxitektura tafsilotlari uchun [`plan.md`](./plan.md) ga qarang.

## 1. Talablar

**Docker orqali (tavsiya etiladi):**
- Docker 24+ va Docker Compose plugin

**Konteynersiz (systemd) muqobil variant:**
- Python 3.12+
- PostgreSQL 16+
- Redis 7+

## 2. O'rnatish

### 2.1 Docker orqali (tavsiya etiladi)

```bash
git clone <repo-url> telegram-forwarder-bot
cd telegram-forwarder-bot
cp .env.example .env
# .env faylini to'ldiring (pastdagi 4-bo'limga qarang)

./deploy.sh docker
```

Bu buyruq `postgres`, `redis`, `telegram-bot-api`, `migrate`, `bot`, `worker`
xizmatlarini alohida, izolyatsiyalangan tarmoq/volume'larda ishga tushiradi —
serverdagi boshqa loyihalarga xalaqit bermaydi (batafsil: `plan.md` 14-bo'lim).

### 2.2 Konteynersiz (systemd)

```bash
cp .env.example .env
# .env faylini to'ldiring

./deploy.sh systemd
```

## 3. Migratsiyalarni ishga tushirish

Docker'da avtomatik (`migrate` xizmati orqali). Qo'lda ishga tushirish kerak bo'lsa:

```bash
docker compose run --rm migrate
# yoki konteynersiz:
alembic upgrade head
```

## 4. `.env` sozlash bo'yicha to'liq izoh

`.env.example` faylini nusxalab, quyidagilarni to'ldiring:

| O'zgaruvchi | Izoh |
|---|---|
| `BOT_TOKEN` | @BotFather'dan olingan bot tokeni |
| `SUPER_ADMIN_ID` | Sizning Telegram user_id'ingiz (boshlang'ich super admin) |
| `ADMIN_ALERT_CHAT_ID` | Push-ogohlantirishlar yuboriladigan chat/guruh ID (ixtiyoriy) |
| `POSTGRES_*` | PostgreSQL ulanish ma'lumotlari |
| `REDIS_URL` | Redis ulanish manzili |
| `BOT_API_ID` / `BOT_API_HASH` | **Faqat lokal Bot API server uchun** — my.telegram.org'dan olinadi, foydalanuvchilarning shaxsiy ma'lumotlaridan farqli |
| `MASTER_ENCRYPTION_KEY` | Fernet kaliti — `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` orqali generatsiya qilinadi |
| `DEFAULT_MAX_MESSAGES_PER_TASK`, `MAX_TASKS_PER_DAY` va h.k. | Standart limitlar — keyinchalik admin panel orqali (`/setconfig`) dinamik o'zgartiriladi |

> ⚠️ **Xavfsizlik:** `MASTER_ENCRYPTION_KEY` — butun bazadagi barcha foydalanuvchi
> maxfiy ma'lumotlarini shifrlaydigan yagona kalit. Kichik/yagona-server joylashuv
> uchun `.env` (root-only o'qiladigan, `chmod 600`) yetarli. Bir nechta
> server/Swarm/Kubernetes muhitida `docker secrets` yoki Kubernetes `Secret`
> orqali saqlash tavsiya etiladi — bu kalit hech qachon `docker inspect`, log,
> yoki image layer orqali oshkor bo'lmasligini ta'minlaydi.

## 5. Xizmatlarni boshqarish

**Docker:**
```bash
docker compose logs -f bot       # bot loglarini kuzatish
docker compose logs -f worker    # worker loglarini kuzatish
docker compose restart bot worker
docker compose down              # to'xtatish
```

**systemd:**
```bash
sudo systemctl status telegram-forwarder-bot telegram-forwarder-worker
sudo systemctl restart telegram-forwarder-bot telegram-forwarder-worker
sudo journalctl -u telegram-forwarder-bot -f
```

## 6. Foydalanuvchi va admin qo'llanmasi

Botning o'zida `/help` va `/admin_help` (faqat adminlar uchun) komandalari
to'liq, bosqichma-bosqich qo'llanmani accordion (ochiladigan/yopiladigan)
formatda ko'rsatadi. To'liq misollar bilan qo'llanma `plan.md`ning 11-bo'limida.

Qisqacha:
- `/start` — ro'yxatdan o'tish yoki asosiy menyu
- `➕ Yangi vazifa` — manba/maqsad kanal, oraliq, limit; oldindan ko'rish (dry-run) va canary tekshiruvi bilan
- `/mytasks` — vazifalar tarixi, ⏸/▶️ boshqarish
- `/delete_my_data` — barcha shaxsiy ma'lumotlarni butunlay o'chirish
- `/admin` — admin panel (adminlar, guruhlar, sozlamalar, bloklash, statistika, navbat holati)

## 7. Xavfsizlik eslatmalari

- Barcha maxfiy ma'lumotlar (api_id, api_hash, telefon, Telethon session) Fernet
  bilan shifrlangan holda saqlanadi.
- **2FA parol hech qachon bazaga yozilmaydi** — faqat ro'yxatdan o'tish
  jarayonida, RAM'da bir martalik ishlatiladi.
- Foydalanuvchi yuborgan har bir maxfiy xabar (api_hash, telefon, kod, 2FA)
  bot tomonidan o'qib olingach darhol chatdan o'chiriladi.
- `/delete_my_data` orqali foydalanuvchi istalgan vaqtda barcha ma'lumotlarini
  o'chira oladi (Telethon sessiyasi ham to'g'ri `log_out()` qilinadi).

## 8. Troubleshooting

| Muammo | Yechim |
|---|---|
| `FloodWaitError` doim chiqadi | Bot avtomatik kutadi, hech narsa qilish shart emas. Agar 30 daqiqadan uzoq bo'lsa, task `paused`ga o'tadi. |
| "Sessiyangiz endi amal qilmaydi" | Foydalanuvchi qaytadan `/start` orqali ro'yxatdan o'tishi kerak. |
| "Siz ushbu kanalga a'zo emassiz" | Ochiq bo'lmagan kanaldan ko'chirish uchun avval o'sha kanalga a'zo bo'lish shart. |
| Bot guruhga qo'shildi, lekin ishlamayapti | Botni o'sha guruhda **admin** qiling — bot buni avtomatik aniqlab ogohlantiradi. |
| 500MB+ fayl yuborilmayapti | `BOT_API_SERVER_URL` to'g'ri sozlanganini va `telegram-bot-api` konteyneri ishlab turganini tekshiring. |
| Konteynerlar boshqa loyiha bilan to'qnashyapti | Barcha resurslar `tgforwarder_*` prefiksi bilan izolyatsiya qilingan — `docker ps`/`docker volume ls` orqali tekshiring. |

## 9. Loyiha strukturasi va rivojlantirish

To'liq arxitektura, DB sxemasi, xavfsizlik qarorlari va rivojlantirish
bosqichlari uchun [`plan.md`](./plan.md) ga qarang. Test va CI haqida
`plan.md` 16-bo'lim.
