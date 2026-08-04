# Telegram Forwarder Bot — Loyiha rejasi (Plan.md)

> Maqsad: Har bir foydalanuvchi o'zining Telegram API ma'lumotlari (api_id, api_hash, telefon) bilan ro'yxatdan o'tadigan, o'ziga tegishli Telethon sessiyasi orqali ochiq bo'lmagan (a'zo bo'lgan) kanallardan boshqa kanal/guruhga xabarlarni ko'chiradigan/forward qiladigan, PostgreSQL'da shifrlangan holda ma'lumot saqlaydigan, admin panelga ega, o'zini qayta tiklay oladigan production-ready Telegram bot.

> **10-taklif — aniq arxitektura qarori:** Bot **polling** rejimida ishlaydi (`start_polling`), **webhook emas**. MVP darajasida webhook (nginx, SSL sertifikat, alohida domen, HTTP endpoint xavfsizligi) ortiqcha infratuzilma murakkabligi qo'shadi va Docker izolyatsiya talabiga (tashqi port ochilmasligi) ham zid keladi. Webhook — bu **kelajakdagi, alohida so'ralganda ko'rib chiqiladigan** optimizatsiya, joriy rejaga kiritilmaydi.

---

## 1. Umumiy arxitektura

```
telegram-forwarder-bot/
├── bot/
│   ├── main.py                     # Kirish nuqtasi, dispatcher/polling ishga tushirish (webhook emas — 10-taklif)
│   ├── config.py                   # .env o'qish, Settings (pydantic-settings)
│   ├── healthcheck.py              # Docker HEALTHCHECK uchun real DB/Redis tekshiruvi (6-taklif)
│   │
│   ├── handlers/
│   │   ├── start.py                 # /start, guruh a'zoligini tekshirish
│   │   ├── registration.py          # api_id/hash/phone/code/2FA FSM oqimi
│   │   ├── forwarding.py            # Yangi vazifa yaratish, monitoring
│   │   ├── my_tasks.py              # Foydalanuvchi vazifalari tarixi
│   │   ├── admin.py                 # Super admin / admin paneli
│   │   └── errors.py                # Global xatoliklarni ushlash
│   │
│   ├── middlewares/
│   │   ├── access_control.py        # Faqat ruxsat etilgan guruh a'zolari
│   │   ├── registration_guard.py    # Ro'yxatdan o'tmaganlarni yo'naltirish
│   │   ├── throttling.py            # Flood/anti-spam (xabar yuborish tezligi)
│   │   └── rate_limit.py            # 1-taklif: max_tasks_per_day — kunlik task-yaratish limiti
│   │
│   ├── keyboards/
│   │   ├── inline.py                # Inline tugmalar (emoji + callback_data)
│   │   └── reply.py                 # Reply-menyu tugmalari
│   │
│   ├── states/
│   │   ├── registration_states.py   # FSM: ApiId -> ApiHash -> Phone -> Code -> Pass2FA
│   │   └── forwarding_states.py     # FSM: Source -> Target -> Range -> Limit -> Confirm
│   │
│   ├── services/
│   │   ├── telethon_service.py      # Telethon client pool, StringSession boshqaruvi
│   │   ├── crypto_service.py        # Fernet shifrlash/deshifrlash
│   │   ├── forward_service.py       # Asosiy ko'chirish logikasi (native forward + fallback)
│   │   ├── membership_service.py    # Kanalga a'zolikni tekshirish
│   │   ├── queue_service.py         # arq client — job'larni navbatga qo'yish (producer)
│   │   ├── alert_service.py         # 5-taklif: adminlarga push-ogohlantirish (throttling bilan)
│   │   ├── account_deletion_service.py  # 2-taklif: /delete_my_data — to'liq va qaytarib bo'lmas o'chirish
│   │   └── cleanup_service.py       # Vaqtinchalik fayl/papkalarni tozalash (startup + periodik)
│   │
│   ├── worker/
│   │   ├── worker_settings.py       # arq WorkerSettings (funksiyalar, cron, concurrency)
│   │   └── tasks.py                 # arq job funksiyalari (forward_task_job va h.k.)
│   │
│   ├── db/
│   │   ├── models.py                 # SQLAlchemy 2.0 async modellari
│   │   ├── database.py               # Async engine/session
│   │   ├── crud.py                   # CRUD funksiyalar
│   │   └── migrations/               # Alembic migratsiyalari
│   │
│   └── utils/
│       ├── logger.py                  # Loguru asosida logging
│       └── validators.py              # ID/username validatsiyasi
│
├── downloads_tmp/                     # Har bir task uchun alohida subfolder (avto-tozalanadi)
├── logs/
├── tests/                              # 1-taklif: to'liq test to'plami (17-bo'lim)
│   ├── conftest.py                     # Pytest fixture'lar (mock Telethon client, test DB, test Redis)
│   ├── unit/
│   │   ├── test_crypto_service.py
│   │   ├── test_membership_service.py
│   │   ├── test_text_formatting.py
│   │   └── test_validators.py
│   └── integration/
│       ├── test_forward_service.py     # Mock Telethon bilan matn/media/albom ssenariylari
│       ├── test_registration_flow.py   # FSM bosqichlarini simulyatsiya qilish
│       └── test_queue_flow.py          # enqueue → worker job bajarilishi
├── .github/
│   └── workflows/
│       └── ci.yml                      # 4-taklif: lint + test + docker build
├── worker_main.py                     # `arq bot.worker.worker_settings.WorkerSettings` uchun kirish nuqtasi
├── .env.example
├── bot.conf                           # systemd unit fayli (bot xizmati) — konteynersiz deploy uchun
├── worker.conf                        # systemd unit fayli (arq worker xizmati) — konteynersiz deploy uchun
├── deploy.sh                          # O'rnatish/yangilash/qayta ishga tushirish skripti
├── Dockerfile                          # Multi-stage build (bot va worker bir xil image'dan foydalanadi)
├── docker-compose.yml                  # bot + worker + postgres + redis + telegram-bot-api xizmatlari
├── .dockerignore
├── requirements.txt
├── requirements-dev.txt                # pytest, pytest-asyncio, ruff — faqat dev/CI uchun, image'ga kirmaydi
├── CHANGELOG.md                        # 5-taklif: versiya tarixi (Keep a Changelog formatida)
├── README.md
└── plan.md
```

**Texnologiyalar (barchasi so'nggi barqaror versiyalarda):**
| Vazifa | Kutubxona |
|---|---|
| Bot interfeysi (FSM, inline/reply tugmalar) | `aiogram` 3.x |
| Userbot sessiyalari (forward/download/upload) | `telethon` (eng so'nggi) |
| Baza | `PostgreSQL` 16+, `SQLAlchemy` 2.0 (async) + `asyncpg` |
| Migratsiya | `alembic` |
| Shifrlash | `cryptography` (Fernet, AES-128-CBC+HMAC) |
| Konfiguratsiya | `pydantic-settings` + `python-dotenv` |
| Task queue / worker / davriy vazifalar | `redis` 7+ + `arq` (async Redis queue, jumladan `cron_jobs`) — forward tasklarini navbatga qo'yish, bajarish **va** davriy tozalash vazifalari uchun (alohida APScheduler ishlatilmaydi — bitta mexanizm, kamroq murakkablik) |
| Katta fayllar (2GB gacha) | O'zi-hostlangan **`telegram-bot-api`** server (rasmiy Telegram Bot API server, lokal rejimda) |
| Konteynerizatsiya | `Docker` + `docker-compose` — barcha xizmatlar izolyatsiyalangan tarmoq/volume'larda |
| Logging | `loguru` |
| Process supervision | `Docker` (production, tavsiya etiladi) yoki `systemd` (konteynersiz alternativ) — **bot** va **worker** uchun alohida-alohida xizmat |

---

## 2. Ma'lumotlar bazasi sxemasi (PostgreSQL)

### `users`
| ustun | tur | izoh |
|---|---|---|
| id (PK) | bigint | Telegram user_id |
| username | text | |
| full_name | text | |
| is_registered | bool | Telethon sessiyasi tayyor bo'lsa `true` |
| is_banned | bool | |
| created_at, updated_at | timestamptz | |

### `user_credentials` (barcha maydonlar shifrlangan — Fernet)
| ustun | tur | izoh |
|---|---|---|
| user_id (FK) | bigint | |
| api_id_enc | bytea | |
| api_hash_enc | bytea | |
| phone_enc | bytea | |
| session_string_enc | bytea | Telethon `StringSession` (fayl emas!) |
| created_at, updated_at | timestamptz | |

> **8-taklif bo'yicha muhim xavfsizlik qarori:** `twofa_enc` (2FA parol) ustuni **atayin yo'q**. 2FA parol faqat ro'yxatdan o'tish jarayonida, xotirada (RAM'da) bir martalik ishlatiladi — `client.sign_in(password=...)` chaqiruvidan so'ng darhol o'chiriladi (Python obyekti scope'dan chiqadi) va **hech qachon bazaga yozilmaydi**. Agar keyinchalik sessiya bekor bo'lib qolsa (masalan `AuthKeyUnregisteredError`), foydalanuvchidan 2FA parol **qaytadan** so'raladi — bu bir martalik noqulaylik evaziga eng og'ir maxfiy ma'lumotning bazada umuman saqlanmasligini ta'minlaydi (bazaning o'zi buzilsa ham, hujumchi sessiyani qayta faollashtira olmaydi, chunki 2FA parol hech qayerda yo'q).

> **Muhim:** session fayl ko'rinishida diskda saqlanmaydi — `StringSession` shifrlangan holda faqat bazada saqlanadi va ishlatilayotgan paytdagina xotirada ochiladi. Bu ko'p foydalanuvchili muhitda fayl to'qnashuvi/ chiqib ketish xavfini yo'qotadi.

### `forward_tasks`
| ustun | tur | izoh |
|---|---|---|
| id (PK) | uuid | |
| user_id (FK) | bigint | |
| source_chat_id | bigint | |
| target_chat_id | bigint | |
| source_title | string (nullable) | Atributsiya uchun — task yaratilganda bir marta hisoblanadi (`@username` yoki kanal sarlavhasi) |
| hashtag | string (nullable) | Har bir postga qo'shiladigan bitta hashtag — `source_title`dan avtomatik generatsiya qilinadi |
| mode | enum(`id_range`, `interval`) | Foydalanuvchi tanlagan usul |
| range_from, range_to | bigint | ID oralig'i (agar id_range) |
| max_messages | int | Ushbu task uchun limit (global limitdan oshmasligi tekshiriladi) |
| status | enum(`pending`,`running`,`paused`,`completed`,`failed`,`interrupted`) | |
| processed_count | int | |
| created_at, finished_at | timestamptz | |

> **Atributsiya va hashtag (foydalanuvchi talabi bo'yicha qo'shildi):** Har bir ko'chirilgan post oxiriga `📤 Manba: <source_title>` va `<hashtag>` avtomatik qo'shiladi. Shu sabab native Telegram forward endi ishlatilmaydi — barcha xabarlar "nusxa" (copy) sifatida yuboriladi (batafsil: 3.4-bo'lim).

### `forward_logs`
task_id (FK), message_id, status(`ok`/`skipped`/`error`), error_text, created_at

### `activity_logs` ("kim nima qilayotganini kuzatish" — yangi talab bo'yicha qo'shildi)
id (PK), user_id, action (masalan `task_created`, `admin_added`, `chat_blocked`, `user_banned`, `config_changed`, `account_deleted`, `user_registered`), details (matn, ixtiyoriy), created_at

> **Maqsad:** Admin panelda `📜 Faoliyat jurnali` bo'limi orqali so'nggi 20 ta muhim amal (kim, qachon, nima qilgani) ko'riladi. `crud.log_activity()` funksiyasi orqali quyidagi joylarda yoziladi: ro'yxatdan o'tish yakunlanganda, task yaratilganda, admin qo'shilganda, guruh/kanal bloklanganda-blokdan chiqarilganda, foydalanuvchi bloklanganda, sozlama o'zgartirilganda, `/delete_my_data` bajarilganda.

### `admins`
user_id (PK), role(`super_admin`/`admin`), added_by, added_at

### `allowed_groups`
group_id (PK), title, bot_is_admin, is_active, added_by, added_at

> **`is_active` — eng muhim ustun (3.1-bo'limga qarang):** guruh birinchi marta qo'shilganda har doim `False` bilan boshlanadi (kutilmoqda), faqat super admin/admin ongli ravishda faollashtirsagina (`crud.set_group_active(group_id, True)`) o'sha guruh a'zolari botdan foydalana oladi. `crud.remove_group()` guruhni butunlay o'chiradi (qayta qo'shilsa, yana `is_active=False`dan boshlaydi); `admin panel`da 🏠 Guruhlar bo'limida har bir guruh yonida `✅ Faollashtirish`/`⛔ Faolsizlantirish` va `🗑 O'chirish` tugmalari bor.

### `blocked_chats` (taqiqlangan kanal **va guruhlar** — yangi taklif bo'yicha qo'shildi)
chat_id (PK), title, reason, added_by, added_at

> **Muhim aniqlik:** `chat_id` Telegram'da kanal va guruh uchun bir xil formatda (`-100...`) bo'lgani sabab, bu jadval **ikkalasini ham** — kanalni ham, guruhni ham — bab-baravar qamrab oladi. Bloklashda "kanal" yoki "guruh" turini alohida belgilash shart emas, faqat `chat_id` yetarli.

> **Maqsad:** Admin (masalan botni ishga tushirgan shaxs) o'zining shaxsiy yoki himoyalangan kanal/guruhini bu ro'yxatga qo'shishi mumkin — shundan so'ng **hech kim**, hatto o'sha kanal/guruhga real a'zo bo'lsa ham, undan yoki unga ko'chirish/forward qila olmaydi. Tekshiruv ikki bosqichda amalga oshiriladi: (1) bot tomonida — manba/maqsad tanlash bosqichida (`forwarding.py`), foydalanuvchiga darhol xabar beriladi; (2) worker tomonida — `forward_service.run()` boshida, defense-in-depth sifatida (task yaratilgandan keyin admin bloklab qo'yishi mumkin bo'lgan holatlar uchun). Admin panelda `🚫 Taqiqlangan kanal/guruh` bo'limi orqali qo'shish/ro'yxatni ko'rish/o'chirish mumkin.

### `bot_settings` (key-value, admin panel orqali dinamik o'zgaradi)
`default_max_messages_per_task`, `max_concurrent_tasks_per_user`, `delay_between_messages_sec`, `max_tasks_per_day` va h.k.

> **1-taklif — anti-abuse:** `max_tasks_per_day` (default, masalan `10`) — bitta foydalanuvchi bir sutkada nechta **yangi** task yarata olishini cheklaydi. Bu `max_concurrent_tasks_per_user`dan farqli: concurrent-limit bir vaqtda nechta task **ishlab turishini**, `max_tasks_per_day` esa kun davomida jami nechta task **yaratilishini** cheklaydi — ikkalasi birga bo'lmasa, bitta foydalanuvchi ketma-ket ko'plab kichik tasklar yaratib navbatni "band qilib qo'yishi" mumkin. Tekshiruv `middlewares/rate_limit.py`da, task yaratish FSM'ining oxirgi (tasdiqlash) bosqichida amalga oshiriladi: `SELECT count(*) FROM forward_tasks WHERE user_id=? AND created_at > now() - interval '24 hours'`. Limitdan oshsa: `⏳ Siz bugungi kunlik limitingizga (10 ta) yetdingiz. Ertaga qaytadan urinib ko'ring yoki adminga murojaat qiling.`

---

## 3. Foydalanuvchi oqimi (User flow)

### 3.1 Kirish va ruxsat tekshiruvi

> ⚠️ **Qat'iy talab (foydalanuvchi tomonidan aniq belgilangan):** bot **FAQAT** super admin tomonidan **ongli ravishda faollashtirilgan** guruh a'zolari uchun ishlaydi. Hali birorta guruh faollashtirilmagan bo'lsa — botdan **faqat super admin** (va admin panel orqali qo'shilgan boshqa adminlar) foydalana oladi, **boshqa hech kim emas**.

**Amalga oshirilishi — `AccessControlMiddleware` (barcha update'larni qamrab oluvchi outer middleware, eng birinchi ishlaydi):**
1. Bloklangan foydalanuvchi — har doim rad etiladi.
2. Admin (super_admin yoki `admins` jadvalidagi) — har doim ruxsat, guruh talab qilinmaydi.
3. Oddiy foydalanuvchi — `allowed_groups` jadvalidan **faqat `is_active=True`** bo'lgan guruhlar ro'yxati olinadi:
   - Agar bunday guruh **umuman yo'q** bo'lsa → rad etiladi ("bot hozircha faqat super admin uchun ishlaydi")
   - Agar bo'lsa → `bot.get_chat_member(group_id, user_id)` orqali foydalanuvchi kamida bitta faol guruhga a'zoligi tekshiriladi (`member`/`administrator`/`creator` statuslari qabul qilinadi); a'zo bo'lmasa rad etiladi
4. A'zolik tekshiruvi natijasi **5 daqiqaga keshlanadi** (`cachetools.TTLCache`, user_id bo'yicha) — har bir xabarda Telegram API'ga qayta so'rov yubormaslik uchun

> **MUHIM xavfsizlik qarori — guruhlar avtomatik faollashtirilmaydi:** Bot biror guruhga qo'shilganda (`my_chat_member` hodisasi, 6A-bo'lim), o'sha guruh `allowed_groups` jadvaliga **`is_active=False`** (kutilmoqda) holatida yoziladi — ya'ni **hech kim** (hatto guruh a'zolari ham) bot orqali darhol ishlay olmaydi. Guruhni **faollashtirish faqat admin panel orqali, super admin/adminning ongli qarori bilan** amalga oshiriladi (`🏠 Guruhlar` → `✅ Faollashtirish`). Bu talab bo'lmasa, istalgan kishi botni o'zining istalgan guruhiga qo'shib, o'sha guruh a'zolarini avtomatik ruxsat etilganlar qatoriga kiritib qo'yishi mumkin edi — bu xavfsizlik teshigi endi yopilgan.
>
> Yangi guruh qo'shilganda super admin/adminlarga **avtomatik push-alert** yuboriladi ("🆕 Bot yangi guruhga qo'shildi ... hali faollashtirilmagan"), shunda ular buni unutib qo'ymaydi (6.4-bo'limdagi `alert_service` orqali).

5. A'zo bo'lmasa — rad javobi (guruhga qo'shilish taklifi bilan; hozircha aniq havola ko'rsatilmaydi, admin bilan bog'lanish tavsiya etiladi).
6. A'zo bo'lsa va ro'yxatdan o'tmagan bo'lsa → ro'yxatdan o'tish (registratsiya) FSM boshlanadi.
7. Ro'yxatdan o'tgan bo'lsa → asosiy menyu (inline tugmalar bilan).

### 3.2 Ro'yxatdan o'tish (faqat birinchi marta)
Ketma-ket (FSM state'lar bilan) so'raladi:
1. `api_id` (raqam validatsiyasi)
2. `api_hash`
3. Telefon raqami (`+998...` formatida validatsiya)
4. Telethon `send_code_request()` → kelgan kodni so'rash
5. Agar 2FA yoqilgan bo'lsa — parolni so'rash (⚠️ **faqat shu bosqichda xotirada ishlatiladi, bazaga yozilmaydi** — 8-taklif, quyida)
6. `client.sign_in()` muvaffaqiyatli bo'lsa → `StringSession` shifrlanadi va bazaga yoziladi, 2FA parol darhol xotiradan tashlanadi

**Xavfsizlik qoidasi:** Har bir qadamda foydalanuvchi yuborgan maxfiy xabar (api_hash, telefon, kod, 2FA parol) bot tomonidan o'qib olingandan so'ng **darhol `message.delete()` orqali chatdan o'chiriladi** — hech qanday maxfiy ma'lumot chat tarixida (bot UI'da) qolmaydi. Xatolik (noto'g'ri kod va h.k.) holatida ham xabar avval o'chiriladi, keyin xato ko'rsatiladi. 2FA parol esa bundan tashqari **bazaga umuman yozilmaydi** (2-bo'limdagi eslatmaga qarang) — sessiya keyinchalik bekor bo'lib qolsa, foydalanuvchidan qaytadan so'raladi.

**Aniqlangan xatoliklar va tuzatilishi (real testlashda topilgan):**
- `PhoneCodeExpiredError` — kod muddati tugagan holat alohida ushlanadi: bot foydalanuvchini `/start`ga qaytarmasdan, avtomatik yangi kod so'raydi (`send_code_request` qayta chaqiriladi) va shu yerning o'zida davom etadi.
- **2FA "chalkash o'tkazib yuborilishi"** — ba'zi chekka holatlarda `sign_in()` 2FA talab qilinishiga qaramay istisno chiqarmasdan tugashi mumkin edi, natijada bot 2FA so'ramasdan "ro'yxatdan o'tdingiz" deb yozib, aslida yarim-avtorizatsiyalangan (ishlamaydigan) sessiyani bazaga saqlab qo'yishi mumkin edi. Tuzatish: kod bilan sign-in dan so'ng **har doim** `await client.is_user_authorized()` orqali haqiqatan tasdiqlanganini tekshirish qo'shildi — ikki qatlamda (kod qabul qilingandan keyin darhol, va `_finish_registration()` ichida yakuniy qo'riqchi sifatida). Agar hali avtorizatsiya bo'lmasa, 2FA parol so'raladi; sessiya faqat to'liq tasdiqlangandan keyingina bazaga yoziladi.

### 3.3 Yangi ko'chirish vazifasi
1. "➕ Yangi vazifa" tugmasi
2. Manba kanal ID/username so'raladi → `membership_service` orqali foydalanuvchi o'zining sessiyasi bilan ushbu kanalga real a'zoligi tekshiriladi
   - A'zo bo'lmasa: ⚠️ "Siz ushbu kanalga a'zo emassiz, undan xabar ko'chirib bo'lmaydi" ogohlantirishi va jarayon to'xtatiladi.
3. Maqsad kanal/guruh so'raladi (bot yoki foydalanuvchi sessiyasi u yerga yozish huquqiga ega bo'lishi tekshiriladi)
4. Rejim tanlanadi (inline tugmalar):
   - 🔢 ID oralig'i bo'yicha (masalan 1–500)
   - 📆 Interval/oxirgi N ta xabar
5. Limit so'raladi — global admin belgilagan `max_messages_per_task` dan oshsa avtomatik cheklanadi
6. **🔍 Oldindan ko'rish (dry-run)** — bot tanlangan oraliqdagi **birinchi 3 ta xabarni** (matn boshi/media turi/fayl hajmi ko'rinishida, hech narsa yuklab olmasdan, faqat `iter_messages` orqali) ko'rsatadi:
   ```
   🔍 Oldindan ko'rish (birinchi 3 ta):
   1. [🖼 Rasm + caption] "Yangi mahsulotlar keldi..."
   2. [📄 Matn] "Bugungi aksiya shartlari..."
   3. [🎬 Video, 45MB] caption yo'q
   Jami taxminan: 500 ta post (~3.2 GB)
   [✅ To'g'ri, boshlash]  [🔁 Manba/oraliqni o'zgartirish]  [❌ Bekor qilish]
   ```
   Bu bosqich (3-taklif) foydalanuvchiga noto'g'ri manba/oraliq tanlaganini **task boshlanishidan oldin** payqash imkonini beradi — ayniqsa katta (yuzlab xabarli) tasklar uchun foydali, chunki xato aniqlansa hech qanday resurs sarflanmagan bo'ladi.
7. Xulosa (summary) ko'rsatiladi + ✅ Boshlash / ❌ Bekor qilish tugmalari
8. Task DB'ga `pending` holatida yoziladi → navbatga qo'yiladi (6B-bo'lim)

**9. 🐤 Canary — birinchi xabarni haqiqatan sinab yuborish (4-taklif):**
Dry-run (6-band) faqat *ko'rsatadi*, hech narsani haqiqatan yubormaydi — shuning uchun ba'zi muammolar (masalan maqsad kanalga yozish huquqi yo'qligi, `ChatWriteForbiddenError`) faqat haqiqiy yuborishda ma'lum bo'ladi. Buning oldini olish uchun `forward_service` task ishga tushganda avval **faqat birinchi xabarni haqiqatan yuboradi**:
- Muvaffaqiyatli bo'lsa → qolgan xabarlar odatdagidek davom etadi
- Xatolik bo'lsa (huquq yo'q, kanal topilmadi va h.k.) → task **darhol** `failed` qilinadi, faqat 1 ta muvaffaqiyatsiz urinish bilan (500 tasini urinib, 500 tasida ham xato chiqarish o'rniga), foydalanuvchiga aniq sabab bilan xabar beriladi: `❌ Birinchi xabarni yuborishda xatolik: "mening_arxivim" guruhida yozish huquqingiz yo'q. Vazifa to'xtatildi (0/500 yuborildi).`

Bu ikki bosqichli tekshiruv (dry-run + canary) birgalikda foydalanuvchini ham **oldindan ko'rish** (nima ko'chirilishini), ham **haqiqiy ishlash qobiliyati** (huquqlar to'g'rimi) bo'yicha ishontiradi — resurs va vaqt behuda sarflanmaydi.

### 3.4 Ko'chirish jarayoni (`forward_service`)

> ⚠️ **Muhim yangilanish (foydalanuvchi talabi bo'yicha):** native Telegram forward (`forward_messages`) **endi umuman ishlatilmaydi**. Sabab: har bir ko'chirilgan post oxiriga **kimga tegishli ekanini ko'rsatuvchi atributsiya qatori va bitta hashtag** avtomatik qo'shilishi kerak (masalan `📤 Manba: @kanal_nomi` + `#kanalnomi`), lekin native forward xabar matni/caption'ini o'zgartirish imkonini bermaydi (Telegram bu holatda faqat original matnni "Forwarded from" belgisi bilan ko'rsatadi). Shu sabab **har bir xabar (matn ham, media ham, albom ham) har doim "nusxa" (copy) sifatida — yangi post qilib** yuboriladi, avval native forward sinalmaydi.

Ko'chirish uch xil xabar turi uchun **alohida-alohida, aniq belgilangan** mantiq bo'yicha ishlaydi:

**a) Faqat matnli xabar (media yo'q)**
- Matn `send_message` orqali **nusxa sifatida** yuboriladi, formatlash (bold/italic/link/entity) saqlanadi (Telethon `message.entities` uzatiladi)
- Oxiriga atributsiya+hashtag qatori qo'shiladi (quyida 3.4.1-band)

**b) Bitta media (rasm/video/fayl) + izoh (caption)**
- Fayl har doim yuklab olinadi (native forward sinalmaydi) va caption = original caption + atributsiya+hashtag bilan qayta yuboriladi

**c) Media guruh / albom (bir nechta fayl bitta post sifatida — `grouped_id` bilan bog'langan xabarlar)**
1. `iter_messages` davomida bir xil `grouped_id`ga ega xabarlar **yig'ib olinadi** (buferga to'planadi, chunki Telethon ularni alohida-alohida `Message` obyekti sifatida qaytaradi)
2. Guruh to'liq yig'ilgach — barcha fayllar bitta task-papkasiga yuklab olinadi, so'ng `client.send_file(target, [fayllar ro'yxati], caption=..., album=True)` orqali **bitta albom sifatida** qayta yuboriladi
3. **Caption (atributsiya+hashtag bilan birga) faqat albomning birinchi elementida** saqlanadi (Telegram albom mantig'iga mos)
4. `forward_logs`ga albom **bitta yozuv** sifatida qayd etiladi (`grouped_id` bilan), lekin ichidagi har bir fayl holati (`ok`/`error`) alohida saqlanadi — agar 5 fayldan 1 tasi yuklanmasa, qolgan 4 tasi baribir albom sifatida yuboriladi, xatolik alohida log qilinadi

### 3.4.1 Atributsiya va hashtag (`_build_footer`)

Har bir ko'chirilgan postga (matn, media, albomning birinchi elementi) quyidagi qator avtomatik qo'shiladi:

```
📤 Manba: <source_title>
<hashtag>
```

- `source_title` va `hashtag` — task yaratilish bosqichida (`forwarding.py`da manba tanlanganda) avtomatik generatsiya qilinib, `ForwardTask` jadvaliga yoziladi (2-bo'limga qarang: `source_title`, `hashtag` ustunlari):
  - `source_title` — agar manbada username bo'lsa `@username`, aks holda kanal/guruh sarlavhasi (`title`)
  - `hashtag` — `source_title`dan faqat harf/raqamlar olib, `#` bilan generatsiya qilinadi (masalan `@mening_kanalim` → `#meningkanalim`); agar bo'sh chiqsa — `#manba<chat_id>` fallback ishlatiladi
- Bu qiymatlar **task yaratilganda bir marta** hisoblanadi va butun task davomida o'zgarmaydi — shu sababli barcha postlarda bir xil atributsiya/hashtag bo'ladi

**Umumiy qoidalar (barcha turlar uchun):**
- Fayl(lar) faqat shu task uchun yaratilgan `downloads_tmp/<task_id>/` papkasiga tushadi, yuborilgandan so'ng **darhol** o'chiriladi, task tugagach bo'sh papka ham o'chiriladi
- Progress bitta xabarni tahrirlash (`edit_message_text`) orqali yangilanadi (spam bo'lmaydi); albomlar progress hisobida **bitta birlik** sifatida hisoblanadi
- `FloodWaitError` alohida ushlanadi — `await asyncio.sleep(e.seconds)` bilan to'g'ri kutiladi
- Xatolik bitta xabarda/albomda bo'lsa — log yoziladi, jarayon davom etadi (butun task to'xtamaydi)
- Xabarlar orasida `delay_between_messages_sec` (admin sozlaydigan) kutiladi

**`forward_service.py`dagi soddalashtirilgan pseudo-kod:**
```python
def _build_footer(task) -> str:
    source = task.source_title or str(task.source_chat_id)
    hashtag = task.hashtag or "#manba"
    return f"\n\n📤 Manba: {source}\n{hashtag}"

async def _send_text(ctx, message):
    footer = _build_footer(ctx.task)
    await ctx.source_client.send_message(
        ctx.target_chat_id, (message.text or "") + footer, formatting_entities=message.entities
    )

async def _copy_media(ctx, messages):
    caption = (messages[0].text or "") + _build_footer(ctx.task)
    file_paths = [await m.download_media(file=ctx.task_dir) for m in messages if m.media]
    if len(file_paths) == 1:
        await ctx.source_client.send_file(ctx.target_chat_id, file_paths[0], caption=caption)
    else:
        await ctx.source_client.send_file(ctx.target_chat_id, file_paths, caption=caption, album=True)
```

---

## 4. Admin paneli (bot ichida, /admin)

Faqat `admins` jadvalidagilar uchun ko'rinadi:
- 👥 Adminlar: qo'shish/o'chirish (faqat super_admin)
- 🏠 Ruxsat etilgan guruhlar: qo'shish (avtomatik, bot qo'shilganda `is_active=False`), **ongli faollashtirish/faolsizlantirish** (`✅`/`⛔`), o'chirish — faqat 🟢 faol guruh a'zolari botdan foydalana oladi
- 🚫 Taqiqlangan kanal/guruhlar: qo'shish/o'chirish — bu ro'yxatdagi kanal yoki guruhdan/ga hech kim (hatto a'zo bo'lsa ham) ko'chira olmaydi. `chat_id` universal bo'lgani sabab kanal va guruh farqlanmaydi. Asosiy maqsad: adminning shaxsiy/himoyalangan kanal yoki guruhini bot orqali ko'chirilishidan himoya qilish. Tekshiruv ikki bosqichda: bot tomonida (manba/maqsad tanlashda darhol) va worker tomonida (defense-in-depth, task ishga tushishidan oldin)
- ⚙️ Global sozlamalar: max xabar/task, max parallel task, kechikish (sec), kunlik limit
- 🚫 Foydalanuvchini bloklash/blokdan chiqarish
- 📊 Statistika: umumiy foydalanuvchilar, faol tasklar, xatoliklar soni
- 📜 Faoliyat jurnali: "kim nima qilayotganini kuzatish" — so'nggi 20 ta muhim amal (`activity_logs`)

Barcha admin amallari inline tugmalar + tasdiqlash bosqichi (`✅ Tasdiqlash / ❌ Bekor qilish`) bilan amalga oshiriladi.

---

## 5. Original skriptdagi aniqlangan kamchiliklar va tuzatilishi

| # | Kamchilik | Yechim |
|---|---|---|
| 1 | `global start_time` — parallel foydalanuvchilarda konflikt beradi | Har bir task/foydalanuvchi uchun alohida context obyekt |
| 2 | `FloodWaitError` umuman ushlanmagan | Alohida `except errors.FloodWaitError` bilan to'g'ri kutish |
| 3 | Forward cheklangan kanal holati aniq tekshirilmagan | `ChatForwardsRestrictedError`/media xatoliklarini alohida ushlab, avtomatik download-upload fallback |
| 4 | Media guruhlar (albom) alohida-alohida yuborilib ketishi mumkin, matnli xabarlar media bilan bir xil yo'l bilan ishlov berilgan | `grouped_id` bo'yicha buferlab, albomni **bitta guruh** sifatida yuborish; faqat matnli xabarlar hech qanday yuklab olishsiz to'g'ridan-to'g'ri ko'chiriladi (3.4-bo'lim) |
| 5 | Session fayl sifatida diskda qoladi | `StringSession`, shifrlangan holda faqat bazada, faylsiz |
| 6 | Xatolikda butun jarayon davom etadi lekin log yo'q | Har bir xabar holati `forward_logs`ga yoziladi |
| 7 | Bitta global client — ko'p foydalanuvchi rejimiga mos emas, navbat/parallellik boshqaruvi yo'q | Har foydalanuvchi uchun alohida Telethon client + **Redis/arq asosidagi tashqi task queue** (6B-bo'lim) — ishonchli navbat, worker'lar, qayta yuklanishga chidamlilik |
| 8 | Vaqtinchalik fayllar tasodifiy qolib ketishi mumkin | Har task — alohida papka, muvaffaqiyatli yuborilgach darhol o'chirish + startup/vaqti-vaqti bilan tozalovchi servis |
| 9 | To'xtab qolgan jarayon holati yo'qolib ketadi | Server qayta ishga tushganda `running` holatidagi tasklar `interrupted`ga o'tkaziladi, foydalanuvchiga xabar beriladi, qayta boshlash imkoniyati |

---

## 6. Session bloklanish / yaroqsiz bo'lish holatlarini boshqarish

Userbot sessiyalari vaqti-vaqti bilan Telegram tomonidan cheklanishi, bloklanishi yoki foydalanuvchi tomonidan qo'lda bekor qilinishi mumkin. Bot bu holatlarni **oldindan aniqlab, to'g'ri reaksiya berishi** shart — aks holda task "osilib qoladi" yoki tushunarsiz xato beradi.

### 6.1 Aniqlanadigan asosiy xatoliklar (Telethon `errors` moduli)
| Xatolik | Ma'nosi | Bot reaksiyasi |
|---|---|---|
| `AuthKeyUnregisteredError` | Sessiya butunlay bekor qilingan (masalan foydalanuvchi "Terminate session" qilgan) | Task darhol `failed` (`reason=session_revoked`) qilinadi, `user_credentials.session_string_enc` bazadan tozalanadi, `is_registered=False`, foydalanuvchiga xabar: "🔐 Sessiyangiz bekor qilingan, iltimos qaytadan ro'yxatdan o'ting: /register" |
| `SessionRevokedError` | Sessiya masofadan turib o'chirilgan | Yuqoridagi bilan bir xil |
| `UserDeactivatedError` / `UserDeactivatedBanError` | Telegram akkaunt bloklangan (spam/ToS) | Foydalanuvchi butunlay bloklanadi (`is_banned=True`), qayta ro'yxatdan o'tish taklif qilinmaydi, admin xabardor qilinadi |
| `PhoneNumberBannedError` | Telefon raqami Telegram tomonidan ban qilingan | Ro'yxatdan o'tish bosqichidayoq aniqlanadi, foydalanuvchiga tushuntiriladi, boshqa raqam bilan urinish taklif qilinadi |
| `FloodWaitError` | Vaqtinchalik cheklov (limitdan oshib ketish) | Task **to'xtatilmaydi** — `await asyncio.sleep(e.seconds)`, keyin davom etadi; agar kutish vaqti juda katta (masalan >30 daqiqa) bo'lsa, task `paused` holatiga o'tkaziladi va foydalanuvchiga "keyinroq davom etadi" xabari beriladi |
| `ChatWriteForbiddenError` | Maqsad kanalga yozish huquqi yo'q/olib qo'yilgan | Task `failed`, foydalanuvchiga aniq sabab ko'rsatiladi |
| `ChannelPrivateError` | Manba kanal endi mavjud emas yoki a'zolik yo'qolgan | Task `failed` (`reason=no_access`), "Siz bu kanaldan chiqarilgansiz yoki kanal o'chirilgan" xabari |

### 6.2 Umumiy yondashuv (`telethon_service.py` ichida)
```python
try:
    client = await get_user_client(user_id)          # bazadan StringSession ochiladi
    ...
except (AuthKeyUnregisteredError, SessionRevokedError):
    await mark_session_invalid(user_id)               # bazada is_registered=False, session tozalanadi
    await notify_user_session_dead(user_id)
    return TaskResult(status="failed", reason="session_revoked")
except FloodWaitError as e:
    if e.seconds > MAX_ACCEPTABLE_WAIT:
        await pause_task(task_id, resume_after=e.seconds)
        return TaskResult(status="paused", reason="flood_wait")
    await asyncio.sleep(e.seconds)
    # davom etish — qayta urinish
```

### 6.3 Har bir task oldidan "sog'lomlik tekshiruvi" (health check)
Har bir yangi task boshlanishidan oldin bot avtomatik ravishda:
1. `client.is_user_authorized()` orqali sessiya haligacha faolligini tekshiradi
2. Faol bo'lmasa — task boshlanmasdanoq foydalanuvchiga aniq xabar beriladi va ro'yxatdan qaytadan o'tishga yo'naltiriladi
3. Bu holat DB'da alohida flag (`user_credentials.last_health_check_at`, `is_session_valid`) bilan kuzatiladi va admin panelda ko'rinadi ("N ta foydalanuvchining sessiyasi yaroqsiz")

### 6.4 Admin xabardorligi (push-alert tizimi — 5-taklif)

Hozirgacha admin panel faqat **so'ralganda** (📊 Statistika, 📡 Navbat holati) ma'lumot ko'rsatardi — bu "pull" model. Muammo darhol ma'lum bo'lishi uchun **"push" xabar** kerak: muammo yuz berganda bot admin(lar)ga o'zi yozadi.

**`ADMIN_ALERT_CHAT_ID`** (.env, alohida — bitta shaxsiy chat yoki maxsus "🚨 Bot Alerts" nomli yopiq guruh bo'lishi mumkin) quyidagi hodisalarda avtomatik xabar oladi:

| Hodisa | Xabar namunasi |
|---|---|
| Bir vaqtning o'zida ≥3 foydalanuvchi sessiyasi bloklanishi | `🚨 Oxirgi 10 daqiqada 4 ta sessiya bloklandi — API-app darajasida cheklov bo'lishi mumkin, tekshiring.` |
| Worker konteyner/process ishlamay qolishi (heartbeat yo'qolishi) | `🚨 Worker 5 daqiqadan beri javob bermayapti (oxirgi heartbeat: 14:32).` |
| DB yoki Redis ulanishi uzilishi | `🚨 PostgreSQL bilan aloqa uzildi (3-urinish muvaffaqiyatsiz).` |
| Bot Telegram tomonidan cheklangan/flood-ban bo'lishi | `🚨 Bot API'dan FloodWait: 3600s. Global forward jarayonlari to'xtatildi.` |
| `downloads_tmp` disk hajmi kritik darajaga yetishi (masalan 90%) | `🚨 Disk hajmi 92% to'ldi — vaqtinchalik fayllarni tekshiring.` |
| Guruh bot huquqini yo'qotishi (6A-bo'lim) | `⚠️ "Ikkinchi Guruh" endi admin emas — u yerdagi 2 ta faol task pauza qilindi.` |

**Texnik amalga oshirish:** `services/alert_service.py` — barcha joyларda (`telethon_service`, `cleanup_service`, `worker/tasks.py`, healthcheck) xatolik ushlangan joyda `await alert_service.notify(text, severity="critical"|"warning")` chaqiriladi. Bir xil xabar **spam bo'lib ketmasligi** uchun bir xil hodisa turi 10 daqiqada faqat bir marta yuboriladi (Redis'da `alert:<event_type>` kaliti bilan throttling, TTL=600s).

---

## 6A. Bot guruhga qo'shilganda admin huquqini tekshirish

Bot `ChatMemberUpdated` (yoki aiogram'dagi `my_chat_member`) hodisasini kuzatadi:

1. Bot biror guruh/kanalga qo'shilganda avtomatik ishga tushadi
2. `bot.get_chat_member(chat_id, bot_id)` orqali botning o'sha guruhdagi holati tekshiriladi
3. **Agar bot admin bo'lmasa:**
   - Guruhga: "⚠️ Botni to'g'ri ishlashi uchun meni ushbu guruhda **admin** qiling (xabar yuborish/pin qilish huquqi bilan). Aks holda ba'zi funksiyalar (masalan maqsad kanalga xabar yuborish) ishlamasligi mumkin." xabari yuboriladi
   - Ushbu guruh `allowed_groups` jadvalida `bot_is_admin=False` deb belgilanadi, lekin guruh baribir ro'yxatga olinadi (keyinchalik admin qilinishi mumkin)
4. **Agar bot admin bo'lsa:** `bot_is_admin=True` deb belgilanadi va guruh to'liq faol hisoblanadi
5. Bot huquqi keyinchalik olib qo'yilsa (`my_chat_member` orqali "left"/"kicked"/"member" holatiga tushib qolsa) — bot buni real vaqtda aniqlaydi, DB yangilanadi, va agar shu guruhga bog'liq faol tasklar bo'lsa, ular `paused`ga o'tkaziladi + foydalanuvchilarga xabar beriladi
6. Admin panelda har bir guruh yonida holat ko'rsatiladi: `✅ Admin` / `⚠️ Admin emas`

```python
@dp.my_chat_member()
async def on_bot_added_to_chat(event: ChatMemberUpdated):
    if event.new_chat_member.status in ("member", "administrator"):
        member = await bot.get_chat_member(event.chat.id, bot.id)
        is_admin = member.status == "administrator"
        await upsert_group(event.chat.id, event.chat.title, bot_is_admin=is_admin)
        if not is_admin:
            await bot.send_message(event.chat.id, ADMIN_REQUIRED_WARNING_TEXT)
```

---

## 6B. Queue va Worker arxitekturasi (Redis + arq)

Forward tasklarini to'g'ridan-to'g'ri bot process ichida (`asyncio.create_task`) ishga tushirish ko'p foydalanuvchili muhitda muammoli: bot qayta ishga tushsa (deploy, xatolik, server restart) barcha faol tasklar izsiz to'xtaydi, parallellikni nazorat qilish qiyinlashadi, va bitta og'ir task butun botni sekinlashtirishi mumkin. Shu sababli **ishlab chiqarish darajasidagi yechim** sifatida bot (producer) va tasklarni bajaruvchi **alohida worker process(lar)i** (consumer) **Redis** orqali ajratiladi.

### 6B.1 Umumiy sxema

```
┌─────────────┐        enqueue_job()        ┌───────────┐        BRPOP/... jobni oladi        ┌──────────────────┐
│  Bot process │ ───────────────────────────▶│   Redis   │◀─────────────────────────────────────│  arq Worker(lar)  │
│ (aiogram,    │                              │  (queue,  │                                       │ (forward_task_job, │
│  handlers)   │◀─────── natija/holat ────────│  natijalar)│──────── job natijasi/holati ────────▶│  cleanup_job va h.k.)│
└─────────────┘                              └───────────┘                                       └──────────────────┘
       │                                                                                                     │
       └───────────────────────────── PostgreSQL (forward_tasks.status) ──────────────────────────────────────┘
                              (haqiqiy manba — Redis faqat navbat/tezkor holat uchun)
```

- **Bot process** — foydalanuvchi bilan muloqot qiladi, task yaratilganda `queue_service.py` orqali Redis'ga job **navbatga qo'yadi** (`enqueue_job("forward_task_job", task_id=...)`) va darhol javob qaytaradi — bot hech qachon forward jarayonining o'zini bajarmaydi, shuning uchun bot qayta ishga tushsa ham ishlayotgan tasklar davom etadi.
- **arq Worker** — alohida process (kerak bo'lsa bir nechta nusxada, gorizontal scaling), navbatdan job'larni oladi, `forward_service`ni chaqiradi, progress va statusni **PostgreSQL**ga yozadi (haqiqatning yagona manbasi — "source of truth"), progress haqida botga xabar berish uchun bot API orqali (yoki alohida "progress" Redis kanal/pub-sub) xabar yuboradi.
- **PostgreSQL** — har doim "source of truth": task statusi Redis'da yo'qolib qolsa ham, DB'dagi holatga qarab tiklanadi.

### 6B.2 Nega arq (Celery emas)
`arq` — asyncio-native, yengil, Telethon/aiogram kabi async kod bilan bir xil event loop falsafasida ishlaydi (Celery ko'proq sync-yo'naltirilgan va qo'shimcha murakkablik olib keladi). `arq` Redis'ni broker sifatida ishlatadi, job retry, cron, natija saqlash (`keep_result`) va concurrency-limitni o'zida native qo'llab-quvvatlaydi.

### 6B.3 Kod tuzilishi (`worker/`)

**`worker/tasks.py`:**
```python
async def forward_task_job(ctx, task_id: str):
    """arq job — bitta forward vazifasini bajaradi."""
    task = await crud.get_task(task_id)
    if task.status == "cancelled":
        return
    await crud.update_task_status(task_id, "running")
    try:
        result = await forward_service.run(task, redis=ctx["redis"])
        await crud.update_task_status(task_id, result.status)
    except SessionInvalidError:
        await crud.mark_session_invalid(task.user_id)
        await crud.update_task_status(task_id, "failed", reason="session_revoked")
    except Exception as e:
        logger.exception("forward_task_job xato")
        await crud.update_task_status(task_id, "failed", reason=str(e))

async def cleanup_stale_files_job(ctx):
    """Cron job — davriy tozalash (yagona mexanizm: APScheduler ishlatilmaydi, faqat arq cron)."""
    await cleanup_service.remove_orphan_dirs()
```

**`worker/worker_settings.py`:**
```python
from arq.connections import RedisSettings
from .tasks import forward_task_job, cleanup_stale_files_job
from arq import cron

class WorkerSettings:
    functions = [forward_task_job]
    cron_jobs = [cron(cleanup_stale_files_job, hour=None, minute={0, 30})]  # har 30 daqiqada
    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL)
    max_jobs = settings.WORKER_CONCURRENCY          # bir vaqtda nechta job parallel bajarilishi
    job_timeout = 60 * 60                            # 1 soat — juda uzoq tasklar uchun xavfsizlik chegarasi
    max_tries = 3                                    # avtomatik qayta urinish (network xatoliklari uchun)
```

**`services/queue_service.py` (bot tomonida, producer):**
```python
from arq import create_pool
from arq.connections import RedisSettings

_pool = None

async def get_pool():
    global _pool
    if _pool is None:
        _pool = await create_pool(RedisSettings.from_dsn(settings.REDIS_URL))
    return _pool

async def enqueue_forward_task(task_id: str):
    pool = await get_pool()
    await pool.enqueue_job("forward_task_job", task_id=task_id, _job_id=task_id)  # job_id = task_id → dublikat oldini oladi
```

### 6B.4 Parallellik va foydalanuvchi limitlari
- **Global parallellik**: `WorkerSettings.max_jobs` — bir vaqtda serverda nechta task umuman ishlashi mumkinligini belgilaydi (masalan 5).
- **Foydalanuvchi darajasida limit**: `forward_task_job` boshida DB'dan foydalanuvchining hozir nechta `running` taski borligi tekshiriladi; `max_concurrent_tasks_per_user`dan oshsa, job o'zini qayta navbatga qo'yadi (`ctx["job_try"]` yordamida kechiktirilgan qayta urinish, masalan `defer_by=30`).
- **Worker sonini ko'paytirish** — yuklama oshsa, bir nechta `worker_main.py` process alohida serverlarda/konteynerlarda ishga tushirilishi mumkin (gorizontal scaling), chunki holat Redis+Postgres'da markazlashgan.

### 6B.5 Qayta yuklanishga chidamlilik (crash-safe)
- Agar worker jarayoni job bajarish davomida o'chib qolsa (crash, deploy, OOM) — arq `job_timeout` muddati o'tgach jobni **avtomatik boshqa workerga qayta beradi** (`max_tries` orqali).
- Bot yoki worker qayta ishga tushganda, **startup reconciliation** (`cleanup_service`) PostgreSQL'dagi `status="running"` bo'lgan, lekin Redis'da tegishli job mavjud bo'lmagan tasklarni topadi va ularni avtomatik qayta navbatga qo'yadi yoki `interrupted` deb belgilaydi (foydalanuvchiga "▶️ Davom ettirish" tugmasi bilan xabar beriladi).
- Har bir forward job **davomiy holatni** (oxirgi muvaffaqiyatli ko'chirilgan `message_id`) DB'ga har necha xabardan keyin yozib boradi — shu sababli qayta boshlaganda **boshidan emas, to'xtagan joyidan davom etadi**.

### 6B.6 Monitoring
- Admin panelda yangi bo'lim: **📡 Navbat holati** — Redis'dagi kutayotgan/ishlayotgan job'lar soni, worker'lar soni (arq `Worker` health-check orqali) ko'rsatiladi.
- `arq`ning o'z ichiga o'rnatilgan **health check** (`--check` flag) `systemd` orqali worker xizmati holatini kuzatish uchun ishlatiladi.

---

## 7. Barqarorlik va o'zini tiklash

- **`bot.conf`** — systemd unit fayli (bot xizmati): `Restart=always`, `RestartSec=5`, muvaffaqiyatsiz chiqishda avtomatik qayta ishga tushadi.
- **`worker.conf`** — systemd unit fayli (arq worker xizmati): alohida process, `Restart=always`, `ExecStart=... arq bot.worker.worker_settings.WorkerSettings`. Bot va worker **mustaqil xizmatlar** — biri yiqilsa ikkinchisi ishlashda davom etadi (navbatga qo'yilgan tasklar Redis'da saqlanib qoladi).
- **`deploy.sh`** — venv yaratish, `pip install -r requirements.txt`, `alembic upgrade head`, ikkala systemd xizmatini qayta ishga tushirish (`systemctl restart telegram-forwarder-bot telegram-forwarder-worker`).
- **`cleanup_service`**:
  - Bot/worker ishga tushganda: `downloads_tmp/` ichidagi barcha "egasiz" (task tugamagan) papkalarni tekshiradi va o'chiradi
  - Har necha soatda avtomatik (`arq cron_jobs` — yagona davriy vazifa mexanizmi) — muddati o'tgan vaqtinchalik fayllarni tozalaydi
  - `running` statusidagi, lekin Redis'da mos job topilmagan tasklarni `interrupted`ga belgilaydi yoki qayta navbatga qo'yadi (6B.5-bo'lim)

---

## 8. `.env.example` tarkibi

```
# Bot
BOT_TOKEN=

# Super admin (dastlabki, keyin bot ichidan boshqa adminlar qo'shiladi)
SUPER_ADMIN_ID=
ADMIN_ALERT_CHAT_ID=          # 5-taklif: push-ogohlantirishlar yuboriladigan chat/guruh ID
ALERT_THROTTLE_SECONDS=600

# PostgreSQL
POSTGRES_HOST=
POSTGRES_PORT=5432
POSTGRES_DB=
POSTGRES_USER=
POSTGRES_PASSWORD=

# Redis / Queue (arq)
REDIS_URL=redis://redis:6379/0
WORKER_CONCURRENCY=5
JOB_TIMEOUT_SECONDS=3600
JOB_MAX_TRIES=3

# Lokal Telegram Bot API server (15-bo'lim) — 2GB gacha fayl yuklash uchun
# Diqqat: bu foydalanuvchilarning shaxsiy api_id/hash'idan FARQLI, faqat server uchun, bir marta sozlanadi
BOT_API_ID=
BOT_API_HASH=
BOT_API_SERVER_URL=http://telegram-bot-api:8081
BOT_API_LOCAL_DATA_DIR=/var/lib/telegram-bot-api
MAX_TELEGRAM_FILE_SIZE_MB=2000

# Shifrlash (Fernet kaliti — 32 bayt, base64; generatsiya: cryptography.fernet.Fernet.generate_key())
MASTER_ENCRYPTION_KEY=

# Vaqtinchalik fayllar
TMP_DOWNLOAD_DIR=./downloads_tmp
CLEANUP_INTERVAL_MINUTES=60
STALE_FILE_MAX_AGE_HOURS=6

# Standart limitlar (admin panel orqali keyinchalik o'zgartiriladi)
DEFAULT_MAX_MESSAGES_PER_TASK=500
MAX_CONCURRENT_TASKS_PER_USER=1
DELAY_BETWEEN_MESSAGES_SEC=2

# Logging
LOG_LEVEL=INFO
LOG_DIR=./logs
```

---

## 9. `README.md` tarkibi (reja)

1. Loyiha haqida qisqacha
2. Talablar (Docker + docker-compose, yoki Python 3.12+ / PostgreSQL 16+ / Redis 7+ konteynersiz variant uchun)
3. O'rnatish — **Docker orqali** (`docker compose up -d --build`, tavsiya etiladigan usul) va konteynersiz muqobil (`deploy.sh` + systemd)
4. `.env` sozlash bo'yicha to'liq izoh (yuqoridagi jadval, jumladan `BOT_API_ID`/`BOT_API_HASH`)
5. Alembic migratsiyalarni ishga tushirish (`docker compose run migrate` yoki qo'lda)
6. Botni boshqarish — Docker (`docker compose logs -f bot`, `restart`, `down`) va systemd (`start/stop/restart/status/logs`) ikkala usulda
7. Foydalanuvchi uchun to'liq qo'llanma (quyidagi 11-bo'limdan olinadi)
8. Admin uchun to'liq qo'llanma (quyidagi 11-bo'limdan olinadi)
9. Xavfsizlik eslatmalari (API ma'lumotlarini kim ko'ra oladi, shifrlash haqida, **3-taklif:** production'da `MASTER_ENCRYPTION_KEY`ni oddiy `.env` faylidan ko'ra Docker Swarm/`docker secrets` yoki root-only o'qiladigan (`chmod 600`) alohida faylda saqlash tavsiyasi)
10. Troubleshooting (FloodWait, sessiya yaroqsiz/bloklangan, kanalga a'zo emaslik, bot admin emasligi, 2GB fayl chegarasi, konteyner tarmog'i muammolari)

> **3-taklif — qo'shimcha izoh:** `MASTER_ENCRYPTION_KEY` — butun bazadagi barcha foydalanuvchi maxfiy ma'lumotlarini (api_hash, telefon, session) shifrlaydigan yagona kalit, shuning uchun eng kritik qiymat. Kichik/yagona-server joylashuv uchun oddiy `.env` (root-only ruxsat bilan) yetarli, lekin bir nechta server/Swarm/Kubernetes muhitida `docker secrets` (yoki Kubernetes `Secret` obyekti) orqali saqlash tavsiya etiladi — bu kalit hech qachon `docker inspect`, log, yoki image layer orqali oshkor bo'lmasligini ta'minlaydi. README'da ikkala variant ham (`.env` — MVP/kichik joylashuv, `docker secrets` — production/ko'p-server) alohida ko'rsatiladi.

> **Eslatma:** `README.md`dagi "Foydalanuvchi uchun qo'llanma" va "Admin uchun qo'llanma" bo'limlari quyidagi **11-bo'limdagi** matnning aynan o'zi (bot ichida qisqartirilgan versiyasi `/help` va `/admin_help` komandalarida ham chiqadi).

---

## 10. Buyruqlar, inline va oddiy tugmalar xaritasi

### 10.0 Komandalar menyusi — foydalanuvchi va admin uchun farqli (`BotCommandScope`)

aiogram/Bot API'ning `set_my_commands(..., scope=...)` funksiyasi orqali "/" tugmasi
bosilganda chiqadigan komandalar ro'yxati **rolga qarab farqlanadi**:

- **`BotCommandScopeDefault()`** — barcha oddiy foydalanuvchilar uchun: `/start`, `/help`, `/mytasks`, `/delete_my_data`, `/cancel`
- **`BotCommandScopeChat(chat_id=user_id)`** — faqat shu user_id uchun (adminlar): yuqoridagilar + `/admin`, `/admin_help`, `/setconfig`

Oddiy foydalanuvchiga `/admin` komandasi **menyuda umuman ko'rinmaydi** (u baribir
handler darajasida ham `_require_admin()` bilan himoyalangan — bu ikki qatlamli
himoya: UI darajasida yashirish + amal darajasida tekshirish).

Sinxronizatsiya uch holatda ishga tushadi:
1. Bot ishga tushganda (`sync_all_admin_commands()` — barcha joriy adminlar uchun)
2. Yangi admin qo'shilganda (`process_new_admin_id` handler ichida, darhol)
3. Admin birinchi marta `/start` bosganda (agar u hali botga umuman yozmagan bo'lsa,
   startup paytidagi sinxronizatsiya "chat topilmadi" xatosi bilan o'tkazib yuborgan bo'lishi mumkin — shu yerda tuzatiladi)

`bot/utils/commands.py` — `DEFAULT_COMMANDS`, `ADMIN_ONLY_COMMANDS`, `set_default_commands()`,
`set_admin_commands()`, `clear_admin_commands()` (admin olib tashlanganda), `sync_all_admin_commands()`.

### 10.1 Foydalanuvchi buyruqlari
| Buyruq/Tugma | Vazifasi |
|---|---|
| `/start` | Botni ishga tushirish, ro'yxatdan o'tish yoki asosiy menyu |
| `/help` | To'liq foydalanuvchi qo'llanmasi |
| `📋 Mening vazifalarim` (reply) | Barcha tasklar ro'yxati + statuslari |
| `➕ Yangi vazifa` (inline) | Forwarding FSM boshlanadi |
| `⚙️ Sozlamalarim` (reply) | Sessiyani qayta ro'yxatdan o'tkazish / o'chirish |
| `❌ Bekor qilish` (inline, har bir FSM bosqichida) | Joriy amalni to'xtatadi, holatni tozalaydi |
| `⏸ To'xtatish` / `▶️ Davom ettirish` (inline, faol task ichida) | Ishlayotgan taskni pauza/davom |
| `/delete_my_data` | **2-taklif:** Barcha shaxsiy ma'lumotlarni (api_id/hash, telefon, session, tasklar tarixi) bazadan **butunlay va qaytarib bo'lmas tarzda** o'chirish |

> **`/delete_my_data` oqimi:** `⚠️ Bu amal barcha ma'lumotlaringizni (session, sozlamalar, task tarixi) butunlay o'chiradi va qaytarib bo'lmaydi. Davom etasizmi?` → `[🗑 Ha, hammasini o'chirish]` / `[❌ Bekor qilish]` → tasdiqlangach: faol Telethon sessiyasi avval `client.log_out()` orqali to'g'ri yopiladi (Telegram tomonidan ham bekor qilinadi, shunchaki bazadan o'chirish yetarli emas), so'ng `user_credentials`, `forward_tasks`, `forward_logs` yozuvlari `user_id` bo'yicha o'chiriladi, `users.is_registered=False` qilinadi. Bu amal `forward_logs`ga emas, alohida **audit logga** (fayl darajasida, `user_id`siz, faqat "N-sonli foydalanuvchi o'z ma'lumotlarini o'chirdi, sana X" ko'rinishida) yoziladi — GDPR-uslubidagi shaffoflik uchun.

### 10.2 Admin buyruqlari
| Buyruq/Tugma | Vazifasi |
|---|---|
| `/admin` | Admin panelini ochadi (faqat ruxsat etilganlar uchun) |
| `/admin_help` | Admin uchun to'liq qo'llanma |
| `👥 Adminlar` → `➕ Admin qo'shish` | `user_id` so'raydi, tasdiqlaydi, `admins` jadvaliga yozadi |
| `🏠 Guruhlar` → `📃 Ro'yxat` | `allowed_groups` boshqaruvi: har biri yonida bot admin holati (`✅/⚠️`) **va** ruxsat holati (`🟢 Faol` / `🟡 Kutilmoqda`); `✅ Faollashtirish`/`⛔ Faolsizlantirish` — a'zolarning botdan foydalanish huquqini yoqadi/o'chiradi; `🗑 O'chirish` — guruhni butunlay olib tashlaydi |
| `🚫 Taqiqlangan kanal/guruh` → `➕ Qo'shish` / `📃 Ro'yxat / o'chirish` | `blocked_chats` boshqaruvi — kanal yoki guruh ID va ixtiyoriy sabab kiritiladi, ro'yxatdan bir bosishda o'chiriladi. `chat_id` universal bo'lgani uchun kanal va guruh bir xil mexanizm bilan bloklanadi |
| `⚙️ Sozlamalar` → har bir parametr alohida tugma | Qiymatni tahrirlash inline so'rov orqali |
| `🚫 Bloklash` | `user_id` so'raydi → `is_banned=True` |
| `📊 Statistika` | Umumiy son ko'rsatkichlari, grafik shart emas — matnli hisobot |
| `📡 Navbat holati` | Redis'dagi kutayotgan/ishlayotgan job'lar soni, faol worker'lar (6B.6-bo'lim) |
| `📜 Faoliyat jurnali` | So'nggi 20 ta amal: kim, qachon, nima qildi (`activity_logs`) — ro'yxatdan o'tish, task yaratish, admin/guruh/bloklist/ban/sozlama o'zgarishlari |

Har bir tugma **aniq emoji + qisqa, tushunarli matn** bilan, callback_data formati izchil: `admin:groups:remove:<id>`, `task:pause:<task_id>` kabi struktura bilan yoziladi — bu kodni optimallashtiradi va debug qilishni osonlashtiradi.

---

## 11. Foydalanuvchi va Admin uchun to'liq qo'llanma (misollar bilan)

### 11.1 👤 FOYDALANUVCHI QO'LLANMASI

**1-qadam — Botni boshlash**
```
Siz:  /start
Bot:  Xush kelibsiz! Davom etish uchun avval @kanal_nomi guruhiga a'zo bo'ling.
      [✅ A'zo bo'ldim, tekshirish]
```
Agar allaqachon a'zo bo'lsangiz — bot to'g'ridan-to'g'ri ro'yxatdan o'tish yoki asosiy menyuga o'tkazadi.

**2-qadam — Ro'yxatdan o'tish (faqat birinchi marta)**
```
Bot:  📱 Telegram API ma'lumotlaringiz kerak bo'ladi.
      my.telegram.org saytidan api_id va api_hash oling.
      API ID ni yuboring:
Siz:  2342482
Bot:  ✅ Qabul qilindi. Endi API HASH ni yuboring:
Siz:  a1b2c3d4e5f6...
Bot:  ✅ Qabul qilindi (xabaringiz xavfsizlik uchun o'chirildi).
      Telefon raqamingizni yuboring (masalan +998901234567):
Siz:  +998901234567
Bot:  📩 Tasdiqlash kodi yuborildi. Kodni kiriting:
Siz:  12345
Bot:  🔐 Sizda 2 bosqichli tasdiqlash (2FA) yoqilgan. Parolni kiriting:
Siz:  ********
Bot:  🎉 Ro'yxatdan muvaffaqiyatli o'tdingiz! Endi vazifa yaratishingiz mumkin.
```
> ℹ️ Har bir javobingiz (`2-qadam`dagi barchasi) bot tomonidan o'qib olingach chatdan **avtomatik o'chiriladi** — maxfiy ma'lumotlaringiz hech qayerda ko'rinib qolmaydi.

**3-qadam — Yangi ko'chirish vazifasini yaratish**
```
Siz:  [➕ Yangi vazifa]
Bot:  📥 Manba kanal ID yoki username'ini yuboring:
Siz:  -100123456789
Bot:  🔍 Tekshirilmoqda...
      ✅ Siz ushbu kanalga a'zosiz, davom etamiz.
      📤 Endi maqsad kanal/guruhni yuboring:
Siz:  @mening_arxivim
Bot:  Qanday oraliqda ko'chiramiz?
      [🔢 ID oralig'i]  [📆 Oxirgi N ta xabar]
Siz:  [🔢 ID oralig'i]
Bot:  Boshlang'ich ID:
Siz:  100
Bot:  Oxirgi ID:
Siz:  600
Bot:  Nechta xabargacha ruxsat berilgan (max: 500):
Siz:  500
Bot:  📋 Xulosa:
      Manba: -100123456789
      Maqsad: @mening_arxivim
      Oraliq: 100–600 (max 500 ta)
      [✅ Boshlash]  [❌ Bekor qilish]
Siz:  [✅ Boshlash]
Bot:  🚀 Jarayon boshlandi...
      ⏳ 34% | 170/500 | ⚡ 1.2 MB/s
      (xabar tahrirlanib boradi, spam bo'lmaydi)
Bot:  ✅ Vazifa yakunlandi! 500 tadan 498 tasi muvaffaqiyatli ko'chirildi (2 tasi xato — batafsil: /mytasks)
```

**4-qadam — Muammo holatlari (real misollar)**

*A'zo bo'lmagan kanalga urinish:*
```
Siz:  -100999999999
Bot:  ⚠️ Siz ushbu kanalga a'zo emassiz. Ochiq bo'lmagan kanaldan xabar
      ko'chirish uchun avval o'sha kanalga a'zo bo'lishingiz kerak.
```

*Sessiya bloklangan holat:*
```
Bot:  🔐 Sessiyangiz endi amal qilmaydi (Telegram tomonidan bekor qilingan
      yoki qurilmalardan chiqib ketgansiz). Iltimos qaytadan ro'yxatdan o'ting: /start
```

*Vaqtinchalik cheklov (FloodWait):*
```
Bot:  ⏳ Telegram tomonidan vaqtinchalik cheklov qo'yildi. Vazifa avtomatik
      davom etadi (taxminan 3 daqiqadan so'ng). Hech narsa qilishingiz shart emas.
```

**5-qadam — Vazifalarni kuzatish**
```
Siz:  /mytasks   (yoki [📋 Mening vazifalarim])
Bot:  1️⃣ #a1c9 — ✅ Yakunlandi — 498/500 — 31.07.2026
      2️⃣ #f3e2 — ⏸ To'xtatilgan — 120/300 — [▶️ Davom ettirish]
      3️⃣ #9bd1 — ❌ Xato — sabab: sessiya yaroqsiz — [🔄 Qayta urinish]
```

---

### 11.2 🛠 ADMIN QO'LLANMASI

**1-qadam — Admin panelga kirish**
```
Siz:  /admin
Bot:  🛠 Admin panel
      [👥 Adminlar]  [🏠 Guruhlar]  [⚙️ Sozlamalar]  [🚫 Bloklash]  [📊 Statistika]
```

**2-qadam — Yangi admin qo'shish (faqat super_admin)**
```
Siz:  [👥 Adminlar] → [➕ Qo'shish]
Bot:  Yangi admin user_id sini yuboring:
Siz:  987654321
Bot:  ✅ 987654321 endi admin. U ham guruhlar/sozlamalarni boshqara oladi
      (lekin admin qo'sha olmaydi — bu faqat super_admin huquqi).
```

**3-qadam — Guruh holatini tekshirish va kerak bo'lsa o'chirish**
```
Siz:  [🏠 Guruhlar] → [📃 Ro'yxat]
Bot:  🏠 Guruhlar (o'chirish uchun bosing):
      • Mening Guruhim — ✅ Admin
      • Ikkinchi Guruh — ⚠️ Admin emas
      [➖ Mening Guruhim]  [➖ Ikkinchi Guruh]
Siz:  [➖ Ikkinchi Guruh]
Bot:  ✅ Guruh -100987654321 ruxsat etilganlar ro'yxatidan olib tashlandi.
      Endi shu guruh a'zolari botdan foydalana olmaydi.
```

**3A-qadam — Shaxsiy kanal/guruhni ko'chirilishdan himoya qilish**
```
Siz:  [🚫 Taqiqlangan kanal/guruh] → [➕ Qo'shish]
Bot:  Taqiqlanadigan kanal/guruh ID sini yuboring (masalan -1001234567890):
Siz:  -1001234567890
Bot:  Sababini yozing (ixtiyoriy, o'tkazib yuborish uchun "-" yuboring):
Siz:  Mening shaxsiy kanalim, ko'chirish taqiqlanadi
Bot:  ✅ Kanal/guruh -1001234567890 taqiqlangan kanallar ro'yxatiga qo'shildi.
```
Shundan so'ng hech bir foydalanuvchi (hatto o'sha kanal/guruhga a'zo bo'lsa ham) undan yoki unga ko'chirish qila olmaydi — task yaratish bosqichidayoq `🚫 Ushbu kanaldan ko'chirish taqiqlangan` xabari bilan to'xtatiladi. `chat_id` universal bo'lgani uchun bu himoya kanal va guruh uchun bir xil ishlaydi — alohida "guruh turi" belgilash shart emas.

**4-qadam — Global limitlarni o'zgartirish**
```
Siz:  [⚙️ Sozlamalar] → [max_messages_per_task]
Bot:  Joriy qiymat: 500. Yangi qiymatni kiriting:
Siz:  1000
Bot:  ✅ Yangilandi: max_messages_per_task = 1000
```

**5-qadam — Foydalanuvchini bloklash**
```
Siz:  [🚫 Bloklash]
Bot:  Bloklanadigan user_id:
Siz:  111222333
Bot:  ⚠️ 111222333 ni bloklashni tasdiqlaysizmi?
      [✅ Ha, bloklash]  [❌ Bekor qilish]
Siz:  [✅ Ha, bloklash]
Bot:  🚫 Foydalanuvchi bloklandi. Endi bot bilan ishlay olmaydi.
```

**6-qadam — Statistika**
```
Siz:  [📊 Statistika]
Bot:  👥 Jami foydalanuvchilar: 128
      ✅ Ro'yxatdan o'tgan: 94
      🚀 Faol tasklar: 3
      🔐 Sessiyasi yaroqsiz: 2
      ⚠️ Admin bo'lmagan guruhlar: 1
```

---

## 12. Kod optimizatsiyasi va texnik yondashuvlar

1. **Bitta Telethon client — bitta foydalanuvchi, lekin pool bilan boshqariladi.** `telethon_service` ichida `dict[user_id, TelegramClient]` LRU-cache tarzida saqlanadi (masalan `cachetools.TTLCache`) — uzoq vaqt ishlatilmagan clientlar avtomatik `disconnect()` qilinadi, xotira sarfini kamaytiradi.
2. **Parallellik Redis/arq orqali boshqariladi** (6B-bo'lim) — `WorkerSettings.max_jobs` global concurrency, `max_concurrent_tasks_per_user` esa job darajasida DB tekshiruvi bilan cheklanadi; bot process ichida og'ir ishlar umuman bajarilmaydi, shu bilan botning o'zi doim tez javob beradi.
3. **Lambda + closure xatosi (original skriptdagi muammo) oldini olish** — `progress_callback` uchun `functools.partial` yoki kichik klass (`ProgressTracker`) ishlatiladi, `start_time` global emas, har bir chaqiruvda obyekt ichida saqlanadi.
4. **Retry-with-backoff** — tarmoq xatoliklari (`ConnectionError`, timeout) uchun `tenacity` kutubxonasi bilan eksponensial backoff qo'llaniladi (max 3 urinish).
5. **Batch DB yozuvlar** — har bir xabar uchun alohida INSERT o'rniga `forward_logs` uchun bufer yig'ilib, har 20 ta xabardan keyin yoki task tugaganda `bulk_insert` qilinadi — DB yukini kamaytiradi.
6. **Progress xabarini tahrirlash tezligi cheklanadi** — Telegram edit_message flood-limitiga tushmaslik uchun progress faqat har 2–3 soniyada bir marta yoki har 5% o'zgarishda yangilanadi (throttle qilingan progress callback).
7. **Type hints va Pydantic modellar** — barcha service funksiyalar aniq typing bilan yoziladi, ma'lumotlar validatsiyasi Pydantic orqali (xatoliklar ishlab chiqarishdan oldin ushlanadi).
8. **Dependency Injection** — DB session, crypto service, bot instance handlerlarga aiogram middleware orqali inject qilinadi (global o'zgaruvchilardan foydalanmaslik — testlashni osonlashtiradi).
9. **Structured logging** — har bir log yozuvida `user_id`, `task_id`, `action` kontekst maydonlari bo'ladi (loguru `bind()`), production monitoring/debug uchun qulay.
10. **Graceful shutdown** — `SIGTERM`/`SIGINT` ushlanib, faol tasklar `paused` holatiga saqlanadi, barcha Telethon clientlar to'g'ri `disconnect()` qilingandan keyin process yopiladi (ma'lumot yo'qolmaydi).

---

## 13. Matnlarni formatlash — aiogram'ning yangi "expandable blockquote" (accordion) usuli

Telegram Bot API'ga qo'shilgan **expandable blockquote** (yig'iladigan/ochiladigan iqtibos bloki) — bu xuddi veb-saytlardagi **accordion** kabi ishlaydi: matn dastlab qisqartirilgan holda ko'rinadi, foydalanuvchi bosganda to'liq ochiladi. `aiogram` bu funksiyani `aiogram.utils.formatting.ExpandableBlockQuote` klassi orqali to'liq qo'llab-quvvatlaydi (Telegram entity turi: `EXPANDABLE_BLOCKQUOTE`; HTML rejimida `<blockquote expandable>...</blockquote>` tegiga mos keladi).

### 13.1 Nega bu loyihaga kerak
Botda uzun matnlar ko'p: `/help`, `/admin_help`, task xulosasi, xatolik tafsilotlari, forward_logs hisobotlari. Bularni oddiy uzun xabar sifatida yuborish chatni "iflos" qiladi. Accordion (expandable blockquote) yordamida:
- Qisqa, toza asosiy xabar ko'rinadi
- Kerak bo'lganda foydalanuvchi bosib, to'liq matnni o'zi ochib o'qiydi
- Chat tarixi ancha ozoda va professional ko'rinadi

### 13.2 Qayerlarda qo'llaniladi (aniq ro'yxat)
| Joy | Nima accordion ichiga olinadi |
|---|---|
| `/help` (foydalanuvchi qo'llanmasi) | Har bir bosqich (ro'yxatdan o'tish, task yaratish, xatoliklar) alohida ochiladigan blok sifatida |
| `/admin_help` | Har bir admin funksiyasi (adminlar, guruhlar, sozlamalar, statistika) alohida blok |
| Task yakunlangandan keyingi hisobot | Qisqa xulosa ochiq ko'rinadi, "❌ xatolik bergan xabarlar ro'yxati" (`forward_logs`) accordion ichida yashirilgan |
| Xatolik xabarlari (masalan `FloodWaitError`, `SessionRevoked`) | Qisqa sabab ochiq, texnik tafsilot (stack/trace emas, foydalanuvchiga tushunarli izoh) accordion ichida |
| Admin statistikasi | Umumiy raqamlar ochiq, batafsil (har bir guruh/foydalanuvchi kesimida) accordion ichida |
| Ro'yxatdan o'tishdan oldingi "API ID/HASH qanday olinadi" yo'riqnomasi | Butun bosqichma-bosqich screenshot-siz yo'riqnoma accordion ichida, asosiy oqim tez ko'rinadi |

### 13.3 Texnik amalga oshirish

**Formatting utils orqali (tavsiya etiladi — tag parity haqida qayg'urish shart emas):**
```python
from aiogram.utils.formatting import Text, Bold, ExpandableBlockQuote, as_list

content = Text(
    "✅ ", Bold("Vazifa yakunlandi!"), " 498/500 xabar muvaffaqiyatli ko'chirildi.\n\n",
    ExpandableBlockQuote(
        "Batafsil hisobot:\n"
        "• ID 145 — o'tkazib yuborildi (media topilmadi)\n"
        "• ID 289 — xatolik: ChatWriteForbiddenError\n"
        "Jami vaqt: 4m12s | O'rtacha tezlik: 1.4 MB/s"
    ),
)
await message.answer(**content.as_kwargs())
```

**HTML `parse_mode` orqali (alternativ, oddiy holatlar uchun):**
```python
TEXT = (
    "🛠 <b>Admin qo'llanma</b>\n\n"
    "<blockquote expandable>"
    "👥 <b>Adminlar</b>\n"
    "/admin → Adminlar → ➕ Qo'shish — user_id kiritiladi...\n\n"
    "🏠 <b>Guruhlar</b>\n"
    "/admin → Guruhlar → Ro'yxat — har bir guruh admin holati bilan...\n"
    "</blockquote>"
)
await message.answer(TEXT, parse_mode="HTML")
```

### 13.4 Qoida sifatida qabul qilinadi
- Har qanday **500 belgidan uzun** yordamchi/hisobot matni default holda `ExpandableBlockQuote` ichiga olinadi (bu qoida `utils/text_formatting.py` da markazlashtirilgan `wrap_long_section(text: str) -> Text` funksiyasi orqali amalga oshiriladi — har joyda qo'lda takrorlanmaydi).
- Asosiy xulosa/natija har doim **ochiq ko'rinadigan** qismda qoladi — accordion faqat qo'shimcha/texnik tafsilotlar uchun.
- `/help` va `/admin_help` butunlay shu formatda — 11-bo'limdagi to'liq qo'llanma matni shu tarzda bir nechta `ExpandableBlockQuote` bloklariga bo'lib chiqariladi (bosqich nomi ochiq sarlavha, tafsilot yopiq holda).

---

## 14. Docker konteynerizatsiya (boshqa loyihalarga xalaqit bermasligi uchun)

Server bir nechta loyihani bir vaqtda ishlatishi mumkinligi sababli, bu bot **to'liq izolyatsiyalangan** Docker muhitida ishlaydi: alohida tarmoq, alohida nomli volume'lar, portlar host'ga standart holda chiqarilmaydi (faqat kerak bo'lsa, aniq belgilangan portda).

### 14.1 `docker-compose.yml` xizmatlari

| Xizmat | Vazifasi | Izolyatsiya |
|---|---|---|
| `postgres` | Ma'lumotlar bazasi (`postgres:16-alpine`) | Faqat ichki tarmoqda, host portiga chiqarilmaydi |
| `redis` | Queue broker (`redis:7-alpine`) | Faqat ichki tarmoqda |
| `telegram-bot-api` | Lokal Bot API server (15-bo'lim) | Faqat ichki tarmoqda, `bot`/`worker` bilan umumiy volume |
| `bot` | aiogram polling process | Tashqariga port ochilmaydi (webhook emas, polling) |
| `worker` | arq worker process | Tashqariga port ochilmaydi |
| `migrate` | Bir martalik: `alembic upgrade head`, keyin to'xtaydi | `bot`/`worker`dan oldin ishga tushadi (`depends_on: condition: service_completed_successfully`) |

### 14.2 Izolyatsiya prinsiplari (boshqa loyihalar bilan to'qnashmaslik uchun)
- **Alohida nomlangan tarmoq**: `networks: tgforwarder_net` (bridge, `internal: true` — tashqi internetga faqat `bot`/`worker`/`telegram-bot-api` orqali chiqiladi, boshqa konteynerlar bu tarmoqqa ulanmaydi)
- **Nomli volume'lar prefiks bilan**: `tgforwarder_pgdata`, `tgforwarder_redisdata`, `tgforwarder_botapi_data`, `tgforwarder_downloads`, `tgforwarder_logs` — boshqa loyihalarning shunga o'xshash nomdagi volume'lari bilan **hech qachon** to'qnashmaydi
- **Konteyner nomlari prefiks bilan**: `container_name: tgforwarder_bot`, `tgforwarder_worker`, `tgforwarder_postgres` va h.k. — `docker ps` chiqishida boshqa loyihalar bilan aralashmaydi
- **Portlar host'ga chiqarilmaydi** (default) — Postgres/Redis/Bot API faqat konteynerlar ichida bir-biriga ko'rinadi. MVP bosqichida `docker-compose.override.yml` **ataylab qo'shilmaydi** (9-taklif — production'ga yetguncha ortiqcha murakkablik kerak emas); agar kelajakda debug uchun tashqi kirish zarur bo'lsa, o'sha paytda alohida `docker-compose.override.yml` bilan, boshqa loyihalar band qilmagan portda (masalan `15432:5432` — standart `5432` emas) qo'shiladi
- **Resurs chegaralari**: har bir xizmatga `deploy.resources.limits` (`cpus`, `memory`) belgilanadi — bitta bot butun server resursini "yeb qo'ymasligi" uchun (masalan `worker`: `cpus: "1.5"`, `memory: 1G`)
- **`.env` fayli konteyner ichiga build vaqtida yozilmaydi** — faqat `env_file: .env` orqali runtime'da inject qilinadi, image'ning o'zida maxfiy ma'lumot saqlanmaydi

### 14.3 `docker-compose.yml` namunasi (qisqartirilgan)
```yaml
name: tgforwarder   # docker-compose project prefiksi — resurslar shu nom bilan izolyatsiya qilinadi

networks:
  tgforwarder_net:
    driver: bridge

volumes:
  tgforwarder_pgdata:
  tgforwarder_redisdata:
  tgforwarder_botapi_data:
  tgforwarder_downloads:
  tgforwarder_logs:

services:
  postgres:
    image: postgres:16-alpine
    container_name: tgforwarder_postgres
    networks: [tgforwarder_net]
    volumes: [tgforwarder_pgdata:/var/lib/postgresql/data]
    env_file: .env
    restart: unless-stopped

  redis:
    image: redis:7-alpine
    container_name: tgforwarder_redis
    networks: [tgforwarder_net]
    volumes: [tgforwarder_redisdata:/data]
    restart: unless-stopped

  telegram-bot-api:
    image: aiogram/telegram-bot-api:latest
    container_name: tgforwarder_botapi
    networks: [tgforwarder_net]
    environment:
      TELEGRAM_API_ID: ${BOT_API_ID}
      TELEGRAM_API_HASH: ${BOT_API_HASH}
      TELEGRAM_LOCAL: 1
    volumes: [tgforwarder_botapi_data:/var/lib/telegram-bot-api]
    restart: unless-stopped

  migrate:
    build: .
    container_name: tgforwarder_migrate
    networks: [tgforwarder_net]
    env_file: .env
    depends_on: [postgres]
    command: ["alembic", "upgrade", "head"]

  bot:
    build: .
    container_name: tgforwarder_bot
    networks: [tgforwarder_net]
    env_file: .env
    depends_on:
      migrate: {condition: service_completed_successfully}
      redis: {condition: service_started}
      telegram-bot-api: {condition: service_started}
    volumes:
      - tgforwarder_downloads:/app/downloads_tmp
      - tgforwarder_logs:/app/logs
      - tgforwarder_botapi_data:/var/lib/telegram-bot-api:ro   # local-mode fayllarni o'qish uchun
    command: ["python", "-m", "bot.main"]
    restart: unless-stopped
    deploy:
      resources:
        limits: {cpus: "1", memory: 512M}

  worker:
    build: .
    container_name: tgforwarder_worker
    networks: [tgforwarder_net]
    env_file: .env
    depends_on:
      migrate: {condition: service_completed_successfully}
      redis: {condition: service_started}
    volumes:
      - tgforwarder_downloads:/app/downloads_tmp
      - tgforwarder_logs:/app/logs
      - tgforwarder_botapi_data:/var/lib/telegram-bot-api
    command: ["arq", "bot.worker.worker_settings.WorkerSettings"]
    restart: unless-stopped
    deploy:
      resources:
        limits: {cpus: "1.5", memory: 1G}
```

### 14.4 `Dockerfile` (multi-stage, kichik va xavfsiz)
```dockerfile
# --- Build stage ---
FROM python:3.12-slim AS builder
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

# --- Final stage ---
FROM python:3.12-slim
RUN useradd --create-home appuser
WORKDIR /app
COPY --from=builder /root/.local /home/appuser/.local
COPY . .
RUN chown -R appuser:appuser /app
USER appuser
ENV PATH=/home/appuser/.local/bin:$PATH
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -m bot.healthcheck
CMD ["python", "-m", "bot.main"]
```
> **6-taklif bo'yicha tuzatildi:** oldingi `sys.exit(0)` hech narsani tekshirmasdi — bu shunchaki "process ishga tushdimi" degan soxta signal edi. Endi `bot/healthcheck.py` moduli **haqiqiy tekshiruv** o'tkazadi:
```python
# bot/healthcheck.py — DB va Redis ulanishini haqiqatan tekshiradi
import asyncio, sys
from bot.db.database import engine
from bot.config import settings
from redis.asyncio import Redis

async def check() -> bool:
    try:
        async with engine.connect() as conn:
            await conn.execute("SELECT 1")
        redis = Redis.from_url(settings.REDIS_URL)
        await redis.ping()
        return True
    except Exception:
        return False

if __name__ == "__main__":
    sys.exit(0 if asyncio.run(check()) else 1)
```
- `bot` konteynerida — DB + Redis ulanishi tekshiriladi
- `worker` konteynerida — xuddi shu modul, qo'shimcha ravishda arq worker'ning o'zi ishlab turganini (`ctx["redis"]` orqali oxirgi "heartbeat" vaqti) tekshiradi
- Root bo'lmagan foydalanuvchi (`appuser`) — konteyner xavfsizligi uchun
- `bot` va `worker` **bitta xil image'dan** foydalanadi, faqat `command` farq qiladi — image ikki marta build qilinmaydi, disk/vaqt tejaladi

### 14.5 `deploy.sh` (Docker versiyasi)
```bash
#!/usr/bin/env bash
set -euo pipefail
docker compose pull --ignore-pull-failures
docker compose build
docker compose up -d --remove-orphans
docker compose ps
```

### 14.6 Konteynersiz (systemd) muqobil variant
Agar server Docker'siz ishlashi kerak bo'lsa, 7-bo'limdagi `bot.conf`/`worker.conf` systemd yechimi ham to'liq saqlanib qoladi — ikkala variant ham rejada mavjud, loyiha boshida qaysi biri tanlanishi kerakligi aniqlanadi.

---

## 15. Lokal Telegram Bot API server va 2 GB gacha fayl yuklash

### 15.1 Muammo
Standart (bulutli, `api.telegram.org`) Bot API orqali botlar faylni faqat **50 MB gacha yuklay oladi** va **20 MB gacha yuklab ola oladi** — bu katta video/hujjatlarni forward qilishda jiddiy cheklov. Telethon (foydalanuvchi sessiyasi) esa MTProto orqali fayllarni **2 GB gacha (oddiy akkaunt) / 4 GB gacha (Telegram Premium)** yuklab olishi mumkin — ya'ni **download bosqichida muammo yo'q**, muammo faqat **bot orqali qayta yuklashda (upload)** paydo bo'ladi.

### 15.2 Yechim — o'zi-hostlangan `telegram-bot-api` server
Rejada allaqachon (14-bo'lim) `telegram-bot-api` konteyneri **lokal rejimda** (`TELEGRAM_LOCAL=1`) ishga tushiriladi. Bu — Telegram'ning rasmiy, ochiq manbali Bot API server implementatsiyasi bo'lib, uni o'zi hostlaganda limit **50MB/20MB o'rniga 2000MB (2GB) gacha** ko'tariladi (bu — mutlaq texnik chegara, Premium yoki oddiy akkauntdan qat'iy nazar, chunki Bot API serverning o'zi shu darajada cheklangan).

### 15.3 Kerakli sozlamalar
- Bot API serverning o'zini ishga tushirish uchun **alohida** `api_id`/`api_hash` kerak (my.telegram.org'dan olinadi) — bu **foydalanuvchilarning shaxsiy api_id/hash'idan butunlay boshqa**, faqat server darajasida, bitta marta sozlanadi:
  ```
  BOT_API_ID=
  BOT_API_HASH=
  BOT_API_SERVER_URL=http://telegram-bot-api:8081
  BOT_API_LOCAL_DATA_DIR=/var/lib/telegram-bot-api
  ```
- `aiogram` tomonida bot shu lokal serverga ishora qiladigan qilib sozlanadi:
  ```python
  from aiogram import Bot
  from aiogram.client.telegram import TelegramAPIServer
  from aiogram.client.session.aiohttp import AiohttpSession

  local_server = TelegramAPIServer.from_base(settings.BOT_API_SERVER_URL, is_local=True)
  session = AiohttpSession(api=local_server)
  bot = Bot(token=settings.BOT_TOKEN, session=session)
  ```
- `is_local=True` bo'lganda, `getFile` natijasida aiogram fayl uchun **to'g'ridan-to'g'ri diskdagi yo'l**ni qaytaradi (HTTP orqali qayta yuklamasdan) — shuning uchun `bot`, `worker` va `telegram-bot-api` konteynerlari **bitta umumiy volume**ni (`tgforwarder_botapi_data`) ulashishi shart (14.3-bo'limdagi `docker-compose.yml`da ko'rsatilgan).

### 15.4 `forward_service.py`dagi amaliy o'zgarish
```python
MAX_TELEGRAM_FILE_SIZE = 2000 * 1024 * 1024  # 2000 MB — Bot API serverning mutlaq chegarasi

async def send_via_bot_api(bot: Bot, chat_id: int, file_path: str, caption: str):
    file_size = os.path.getsize(file_path)
    if file_size > MAX_TELEGRAM_FILE_SIZE:
        raise FileTooLargeError(f"{file_size} baytli fayl 2GB chegarasidan katta, o'tkazib yuborildi")
    await bot.send_document(chat_id, FSInputFile(file_path), caption=caption)
```
- Fayl 2GB dan katta bo'lgan **kamdan-kam** holatda (masalan uzun film) — bot buni avtomatik aniqlaydi, foydalanuvchiga "⚠️ Fayl hajmi (X GB) 2GB chegarasidan katta, o'tkazib yuborildi" deb `forward_logs`ga yozadi va **jarayonni to'xtatmasdan** keyingi xabarga o'tadi.
- Native forward (`forward_messages`, hajm cheklovisiz ishlaydi, chunki fayl serverlar orasida ko'chiriladi, qayta yuklanmaydi) **har doim birinchi navbatda** sinaladi — yuqoridagi limit faqat **download→upload fallback** kerak bo'lgan holatlarga tegishli (masalan forward taqiqlangan kanallar uchun).

### 15.5 Nima uchun bu muhim
Original skript standart Telethon orqali ishlagani uchun 2GB muammosi umuman yo'q edi (Telethon o'zi MTProto client), lekin bot arxitekturasiga o'tishda **bot API cheklovi yangi muammo sifatida paydo bo'lardi** — agar oddiy bulutli Bot API ishlatilganda, 50MB'dan katta fayllar butunlay yuborib bo'lmas edi. Lokal `telegram-bot-api` serveri shu muammoni butunlay yo'qotadi va original skriptning imkoniyat darajasini (katta fayllarni ko'chirish) botda ham saqlab qoladi.

---

## 16. Testlash va CI/CD (1 va 4-takliflar)

### 16.1 Test strategiyasi
Fayl strukturasida (1-bo'lim) ko'rsatilgan `tests/` papkasi ikki qatlamli:

| Qatlam | Nima tekshiriladi | Vositalar |
|---|---|---|
| `tests/unit/` | Toza funksiyalar: shifrlash/deshifrlash (`crypto_service`), validatorlar, matn formatlash (`wrap_long_section`) | `pytest`, tashqi bog'liqlik yo'q |
| `tests/integration/` | `forward_service`ning matn/media/albom ssenariylari, FSM registratsiya oqimi, queue (`enqueue → job bajarilishi`) | `pytest-asyncio` + **mock Telethon client** (`unittest.mock.AsyncMock` bilan `iter_messages`, `send_file` simulyatsiya qilinadi — haqiqiy Telegram API'ga chaqiruv qilinmaydi) + test uchun vaqtinchalik PostgreSQL/Redis (Docker orqali CI'da ko'tariladi) |

**Muhim test holatlari (majburiy qoplanishi kerak):**
- Faqat matnli xabar to'g'ridan-to'g'ri ko'chirilishi (hech qanday fayl yaratilmasligi)
- 5 faylli albom bitta guruh sifatida yuborilishi, caption faqat birinchisida qolishi
- `FloodWaitError` chiqqanda task to'xtamasdan kutib davom etishi
- Sessiya bekor bo'lganda (`AuthKeyUnregisteredError`) task `failed` bo'lishi va foydalanuvchiga xabar ketishi
- 2FA parolning hech qanday DB modelida saqlanmasligi (bazaviy sxema testida tekshiriladi — regression himoyasi)

### 16.2 CI pipeline (`.github/workflows/ci.yml`)
Har bir push/pull-request'da avtomatik ishga tushadi, uchta bosqich:

```yaml
name: CI
on: [push, pull_request]

jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: "3.12"}
      - run: pip install ruff
      - run: ruff check .

  test:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16-alpine
        env: {POSTGRES_PASSWORD: test, POSTGRES_DB: test_db}
        ports: ["5432:5432"]
      redis:
        image: redis:7-alpine
        ports: ["6379:6379"]
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: "3.12"}
      - run: pip install -r requirements.txt -r requirements-dev.txt
      - run: pytest tests/ -v --cov=bot
        env:
          POSTGRES_HOST: localhost
          REDIS_URL: redis://localhost:6379/0

  alembic-check:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16-alpine
        env: {POSTGRES_PASSWORD: test, POSTGRES_DB: test_db}
        ports: ["5432:5432"]
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: "3.12"}
      - run: pip install -r requirements.txt -r requirements-dev.txt
      - run: alembic upgrade head
        env: {POSTGRES_HOST: localhost}
      - name: "Modellar bilan migratsiya sinxronligini tekshirish"
        run: |
          alembic check   # agar models.py o'zgargan-u, unutilib yangi migratsiya yaratilmagan bo'lsa — bu qadam xato beradi

  docker-build:
    runs-on: ubuntu-latest
    needs: [lint, test, alembic-check]
    steps:
      - uses: actions/checkout@v4
      - run: docker build -t tgforwarder:ci-check .
```

- `lint`, `test` va `alembic-check` **parallel** ishlaydi, `docker-build` barchasi o'tgandan keyin (`needs`) — xato bo'lsa image build qilinmaydi
- **2-taklif — `alembic-check` job:** `models.py`ga o'zgartirish kiritilib, lekin unga mos yangi migratsiya fayli yaratilishi unutilgan holatni aynan shu bosqichda ushlaydi — bu ishlab chiqarishda "modellar bazadan oldinda ketib qolgan" degan keng tarqalgan xatoning oldini oladi
- `ruff` — tez, zamonaviy Python linter (flake8+isort+black o'rnini bosadi, bitta vosita)
- Coverage hisoboti (`--cov=bot`) PR'da ko'rinishi uchun keyinchalik Codecov integratsiyasi qo'shilishi mumkin (ixtiyoriy, boshlang'ich bosqichda shart emas)

### 16.3 Versiyalash va `CHANGELOG.md` (5-taklif)
- Loyiha **Semantic Versioning** (`MAJOR.MINOR.PATCH`, masalan `v1.0.0`) bo'yicha versiyalanadi — `git tag` orqali belgilanadi
- `CHANGELOG.md` — [Keep a Changelog](https://keepachangelog.com) formatida, har bir versiya uchun `Added` / `Changed` / `Fixed` / `Security` bo'limlari bilan:
  ```markdown
  ## [1.1.0] - 2026-09-15
  ### Added
  - `/delete_my_data` komandasi (GDPR-uslubidagi ma'lumot o'chirish)
  - Dry-run va canary tekshiruvlari task boshlanishidan oldin

  ### Security
  - 2FA parol endi bazaga umuman yozilmaydi (faqat RAM'da bir martalik)
  ```
- Har bir deploy (`deploy.sh`/CI) versiyani `docker-compose.yml`dagi image tegida ko'rsatadi (`tgforwarder:1.1.0`), bu **bir nechta odam ishlaganda** yoki muammo chiqqanda "qaysi versiyada nima o'zgargani"ni tezda aniqlashga yordam beradi
- Bu ayniqsa loyiha kattalashib, bir nechta ishtirokchi qo'shilganda foydali — boshlang'ich bosqichda ham oddiy `v0.1.0`dan boshlash tavsiya etiladi

---

## 17. Ishlab chiqish bosqichlari (keyingi qadam sifatida)

1. `db/models.py` + Alembic boshlang'ich migratsiya
2. `crypto_service.py` (Fernet wrapper)
3. `config.py` (pydantic-settings, shu jumladan `REDIS_URL`)
4. Registration FSM + xabar o'chirish logikasi
5. `telethon_service.py` (client pool, StringSession yaratish/yuklash, health-check)
6. Sessiya bloklanish/yaroqsizlik holatlarini ushlash logikasi (6-bo'lim)
7. `my_chat_member` — guruhga qo'shilganda bot admin tekshiruvi (6A-bo'lim)
8. **Redis/arq queue** — `services/queue_service.py` (producer), `worker/worker_settings.py`, `worker/tasks.py`, `worker_main.py` (6B-bo'lim)
9. `middlewares/rate_limit.py` — kunlik task-yaratish limiti (`max_tasks_per_day`, 2-round 1-taklif)
10. Forwarding FSM (bot tomonida faqat task yaratish/navbatga qo'yish, **dry-run + canary tekshiruvlari bilan — 3-taklif va 2-round 4-taklif**) + `forward_service.py` (worker ichida bajariladigan asosiy logika: native forward + fallback + FloodWait)
11. Startup reconciliation — `running` tasklarni Redis bilan solishtirib qayta navbatga qo'yish (6B.5)
12. **`alert_service.py`** — adminlarga push-ogohlantirish, throttling bilan (6.4-bo'lim, 5-taklif)
13. **`account_deletion_service.py`** — `/delete_my_data` to'liq oqimi (10.1-bo'lim, 2-taklif)
14. Admin panel handlerlari (jumladan 📡 Navbat holati, 🚫 Taqiqlangan kanal/guruh — `blocked_chats`, va 🏠 Guruhlar ro'yxatidan o'chirish — `crud.remove_group()`)
14A. `bot/utils/commands.py` — `BotCommandScope` orqali admin/oddiy foydalanuvchi uchun farqli komandalar menyusi (10.0-bo'lim)
15. `cleanup_service.py` + arq `cron_jobs` integratsiyasi (APScheduler ishlatilmaydi — yagona mexanizm, 7-taklif bo'yicha soddalashtirildi)
16. **Lokal `telegram-bot-api` integratsiyasi** — `TelegramAPIServer.from_base(is_local=True)` sozlamasi, 2GB fayl chegarasi tekshiruvi `forward_service`da (15-bo'lim)
17. **`bot/healthcheck.py`** — DB/Redis'ni haqiqatan tekshiruvchi Docker healthcheck (14.4-bo'lim, 6-taklif)
18. **`Dockerfile`, `docker-compose.yml`, `.dockerignore`** — barcha xizmatlar (postgres, redis, telegram-bot-api, bot, worker, migrate) izolyatsiyalangan tarmoq/volume'lar bilan, `docker-compose.override.yml`siz (14-bo'lim, 9-taklif)
19. `bot.conf`, `worker.conf`, `deploy.sh` (Docker va konteynersiz ikkala variant), `requirements.txt`, `requirements-dev.txt`, `.env.example`, `README.md` (11-bo'limdagi qo'llanma bilan, jumladan `MASTER_ENCRYPTION_KEY`/`docker secrets` tavsiyasi — 2-round 3-taklif)
20. `utils/text_formatting.py` — `ExpandableBlockQuote` asosidagi `wrap_long_section()` yordamchisi, `/help` va `/admin_help` matnlarini shu formatda tayyorlash (13-bo'lim)
21. **`tests/` to'plami va `.github/workflows/ci.yml`** — unit + integration testlar, `alembic-check` bosqichi bilan CI pipeline (16-bo'lim, 1/4-takliflar va 2-round 2-taklif)
22. `CHANGELOG.md` boshlang'ich yozuvi (`v0.1.0`) — versiyalash tizimini o'rnatish (2-round 5-taklif)
23. Qo'lda test: `docker compose up` bilan to'liq ishga tushirish → ro'yxatdan o'tish → dry-run oldindan ko'rish → canary (birinchi xabar) tekshiruvi → task yaratish → navbatga qo'yilishi → worker uni bajarishi → worker konteynerini "o'chirib" qayta ishga tushirish (crash-safe tekshiruvi) → 500MB+ fayl yuborish (2GB limit tekshiruvi) → sessiya bloklanish holatini simulyatsiya qilish (2FA qaytadan so'ralishini tekshirish) → kunlik task limitiga yetish holatini tekshirish → bot guruhga admin bo'lmagan holda qo'shilishi → admin sozlamalarini o'zgartirish → `/delete_my_data` oqimini tekshirish → admin alert kelishini simulyatsiya qilish → accordion formatidagi xabarlarni tekshirish

---

**Tasdiqlaganingizdan so'ng**, ushbu rejaga muvofiq to'liq kodlashni (fayl-fayl, tartib bilan) boshlayman.