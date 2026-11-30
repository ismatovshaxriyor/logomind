# Deploy — LogoMind API

Bitta VPS (O'zbekistondagi hosting), Docker Compose: `web` (gunicorn),
`db` (PostgreSQL 16), `caddy` (avtomatik HTTPS). Redis, Celery, tashqi
monitoring/analytics yo'q. Uchinchi tomon faqat ikkita: **hosting** va
**Eskiz.uz** (SMS).

## 1. Birinchi ishga tushirish

```bash
git clone <repo> /opt/logomind && cd /opt/logomind
cp .env.example .env && chmod 600 .env
```

`.env` ichida albatta (prod):

| O'zgaruvchi | Qiymat |
|---|---|
| `DJANGO_SETTINGS_MODULE` | `config.settings.prod` |
| `SECRET_KEY` | `python -c "import secrets; print(secrets.token_urlsafe(64))"` (>= 50 belgi) |
| `ALLOWED_HOSTS` | `api.example.uz` (aniq domen; `*` rad etiladi) |
| `CSRF_TRUSTED_ORIGINS` | `https://api.example.uz` |
| `DOMAIN` | `api.example.uz` (Caddy shu uchun sertifikat oladi) |
| `POSTGRES_PASSWORD` | kuchli parol (`db` tashqariga ochilmaydi) |
| `SMS_BACKEND` | `apps.accounts.sms.EskizSmsBackend` |
| `ESKIZ_EMAIL`, `ESKIZ_PASSWORD`, `ESKIZ_SENDER` | Eskiz kabinetidan |
| `REVIEW_PHONE`, `REVIEW_OTP` | faqat App Review paytida (6 xonali kod); aks holda **bo'sh** |

DNS: `A` yozuvi serverga qaratilgan, 80 va 443 portlar ochiq bo'lsin.

```bash
docker compose -f docker-compose.yml up -d --build
```

> `docker-compose.override.yml` (dev) prod'da ishlatilmaydi — shuning uchun
> `-f docker-compose.yml` ni aniq ko'rsating.

`web` konteyneri ishga tushganda `migrate`, `createcachetable` va
`collectstatic` ni o'zi bajaradi (`RUN_MIGRATIONS=true`).

Tekshiruv:

```bash
curl -fsS https://api.example.uz/api/v1/health/        # {"status":"ok"}
docker compose exec web python manage.py check --deploy  # "no issues"
docker compose exec web python manage.py createsuperuser # admin uchun (logoped roli)
```

Admin (`/admin/`) faqat `User` (o'qish + bloklash), `ContentPack` va
`Exercise` ni ko'rsatadi. Bola, sessiya, javob va eslatmalar admin'da
**yo'q** — operator bola ma'lumotini ko'rmasligi kerak.

## 2. Xavfsizlik

- `DEBUG=False`, `SECRET_KEY` va `ALLOWED_HOSTS` bo'lmasa prod ishga tushmaydi.
- HTTPS yo'naltirish, HSTS (1 yil, subdomain, preload), `nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, secure cookie'lar.
  Health yo'llari HTTP'dan ham ochiq (konteyner probe'i uchun).
- Server cheti: faqat 22 (kalit bilan), 80, 443 ochiq. `db` porti compose
  tarmog'idan tashqariga chiqarilmagan.
- Loglar: telefon maskalanadi (`+99890***4567`); OTP, invite kodi, bola ismi,
  eslatma matni va request body hech qachon yozilmaydi.
- OTP va invite kodlari bazada faqat HMAC-hash ko'rinishida.
- `MEDIA_ROOT` yo'q, ommaviy fayl yo'q. Yagona istisno — bolalar ovoz yozuvlari
  (B9): serverning yopiq diskida (`recordings` volume, `0700`), faqat 10
  daqiqalik imzolangan havola orqali beriladi, bola/akkaunt o'chganda o'chadi,
  `RECORDINGS_RETENTION_DAYS` (180) dan keyin `purge_expired` o'chiradi. Admin'da
  ko'rinmaydi. Caddy yuklashni 2 MB bilan cheklaydi.

## 3. Kunlik tozalash (cron)

Muddati o'tgan OTP, invite va JWT blacklist yozuvlarini o'chiradi:

```cron
15 3 * * *  cd /opt/logomind && docker compose exec -T web python manage.py purge_expired >> /var/log/logomind-purge.log 2>&1
```

## 4. Zaxira (kunlik, shifrlangan, 30 kun)

`scripts/backup.sh` — `pg_dump` → gzip → `gpg` (AES256) va 30 kundan
eskilarini o'chiradi.

```bash
# bir marta:
openssl rand -base64 32 > /root/.logomind-backup-key && chmod 600 /root/.logomind-backup-key
#   !!! kalit nusxasini SERVERDAN TASHQARIDA ham saqlang — disk yo'qolsa
#   kalitsiz zaxira ochilmaydi.

# cron:
30 3 * * *  BACKUP_PASSPHRASE_FILE=/root/.logomind-backup-key /opt/logomind/scripts/backup.sh >> /var/log/logomind-backup.log 2>&1
```

Tiklash:

```bash
gpg --batch --passphrase-file /root/.logomind-backup-key -d /var/backups/logomind/logomind-2026-12-01.sql.gz.gpg \
  | gunzip | docker compose exec -T db psql -U logomind logomind
```

Zaxira nusxasini boshqa mashinaga ko'chirish — alohida qaror (yangi uchinchi
tomon bo'lmasligi uchun avval so'rang). **Tiklashni kamida bir marta
sinab ko'ring** — sinalmagan zaxira zaxira emas.

## 4a. Ovoz yozuvlari (B9)

Fayllar `recordings` Docker volume'ida (`/data/recordings`). Zaxira skripti
ularni ham shifrlab oladi (`logomind-recordings-*.tar.gz.gpg`, 30 kun). Disk
hajmini kuzating: bitta yozuv ~20–50 KB, bola uchun chegara 1000 ta.

Retention'ni o'zgartirish: `.env` da `RECORDINGS_RETENTION_DAYS` (`0` — hech
qachon o'chirmaslik). Bu **maxfiylik siyosati** bilan mos bo'lishi shart:
siyosatda yozuvlar necha kun saqlanishi aniq yozilsin.

## 5. Media arxivlari (B2)

Rasm va audio arxivlari oddiy statik fayllar: Django ularni bermaydi ham,
qabul ham qilmaydi. Caddy `/packs/*` ni `./packs` papkasidan beradi
(`Range` qo'llab-quvvatlanadi — yuklash davom ettiriladi).

`.env` da: `PACKS_BASE_URL=https://api.example.uz/packs`

```bash
# serverga (scp/rsync) — Django'dan tashqarida:
#   packs/stable/5/media.zip  audio-uz.zip  audio-ru.zip  audio-en.zip
docker compose exec web python manage.py import_content pack.json --set-current   # paket (bir marta)
docker compose exec web python manage.py publish_media 5                          # hajm + sha256 yoziladi
curl -I https://api.example.uz/packs/stable/5/media.zip                           # 200 va Content-Length
```

Fayl almashtirilsa `publish_media` ni qayta ishga tushiring (hajm va hash
yangilanadi). Arxivlar hamma uchun bir xil, shaxsiy ma'lumot emas — shuning
uchun ular zaxira (4-bo'lim) ga kirmaydi; manba nusxasi sizda qolsin.

## 6. Yangilash

```bash
cd /opt/logomind && git pull
docker compose -f docker-compose.yml up -d --build   # migratsiyalar avtomatik
```

Migratsiya xato bersa `web` ko'tarilmaydi va eski konteyner ishlashda qoladi
(healthcheck) — avval `docker compose logs web` ni o'qing.

## 7. Eskiz.uz bo'yicha eslatma

- SMS matni o'zbekcha; Eskiz'da shablon moderatsiyadan o'tgan bo'lishi shart.
  Shablonni o'zgartirsangiz, `apps/accounts/sms.py` dagi matn shablonga
  **aynan** mos bo'lsin.
- Eskiz'ga ulanish `apps.accounts.sms.EskizSmsBackend` ichida; token 25 kun
  keshlanadi, 401 bo'lsa bir marta yangilanadi. SMS yuborilmasa API `503`
  qaytaradi (OTP yaratilmaydi).
- Eskiz API detallarini ishga tushirishdan oldin rasmiy hujjat bilan
  **solishtiring** (kod uchinchi tomon SDK'lariga qarab yozilgan).

## 8. Heroku (hozirgi production)

Hozir ilova Heroku'da (`logomind-api`, eu). Bu kodga o'tishda:

1. `Procfile` allaqachon `release: migrate && createcachetable` ni bajaradi;
   `web` dyno `gunicorn`. **Worker dyno kerak emas** — o'chiring:
   `heroku ps:scale worker=0`.
2. Config: `heroku config:set DJANGO_SETTINGS_MODULE=config.settings.prod SMS_BACKEND=apps.accounts.sms.EskizSmsBackend ESKIZ_EMAIL=… ESKIZ_PASSWORD=…`
   (`SECRET_KEY`, `ALLOWED_HOSTS`, `DATABASE_URL` allaqachon bor; `ALLOWED_HOSTS`
   da `*` bo'lmasin — `logomind.ismatov.uz,logomind-api-885c9b36decb.herokuapp.com`).
3. Eski `REDIS_URL`/Celery o'zgaruvchilari va qolib ketgan jadvallar
   (auditlog, celery) bo'lsa — ularni qo'lda tozalang; yangi kod ularni
   ishlatmaydi. Jadvallarni o'chirishdan oldin zaxira oling:
   `heroku pg:backups:capture`.
4. Heroku Postgres avtomatik zaxirasini yoqing (`heroku pg:backups:schedule`).
5. **B9 Heroku'da o'chirilsin**: `heroku config:set RECORDINGS_ENABLED=false` — dyno diski
   vaqtinchalik, yuklangan yozuv restartda yo'qolar, ilova esa uni "yuborildi"
   deb qurilmadan o'chirardi. O'chiq holatda yuklash `503` beradi va yozuv
   telefonda qoladi.
6. **B2 Heroku'da ishlamaydi**: dyno diski vaqtinchalik va Caddy yo'q. Arxivlarni
   shu yerda berish uchun tashqi saqlash kerak (yangi uchinchi tomon) —
   VPS'ga o'tishgacha `archives` bo'sh qoladi (`null`).
7. Deploy: `git push heroku <branch>:main` — faqat testlar yashil bo'lgach.
