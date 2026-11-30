# LogoMind API — hujjatlar

Interaktiv (jonli) hujjat: **Swagger UI** — `/api/docs/`, OpenAPI sxema —
`/api/schema/`. Ushbu papka esa oflayn, konseptual ma'lumotnoma.

Har bir jadval nima uchunligi va nima hali qurilmaganini bilish uchun avval
[`backend-map.md`](backend-map.md)ni o'qing — bu fayl API'ning *nima*sini,
u esa *nega*sini tushuntiradi.

## Asoslar

|                      |                                                                       |
| -------------------- | --------------------------------------------------------------------- |
| **Bazaviy URL**      | `/api/v1/`                                                            |
| **Format**           | JSON (UTF-8)                                                          |
| **Autentifikatsiya** | JWT — `Authorization: Bearer <access_token>`                          |
| **Sahifalash**       | `?page=` (sahifa hajmi 20); javob: `{count, next, previous, results}` |
| **Til**              | Xabarlar o'zbekcha; maydon nomlari original Postgres ustunlariga mos  |

## Bo'limlar

| Bo'lim | Bazaviy yo'l | Endpointlar |
|---|---|---|
| [Auth](accounts.md) | `/api/v1/auth/` | ro'yxatdan o'tish, kirish, telefon OTP, JWT, profil |
| [Children](children.md) | `/api/v1/` | bolalarni push qilish, o'chirish, invite/redeem/access, caseload |
| [Content](content.md) | `/api/v1/content/` | joriy kontent paketi, mashqlar (faqat o'qish) |
| [Progress sync](progress.md) | `/api/v1/sync/` | sessiya/javob/mukofot/baholash push (faqat yozish) |
| [Clinical](clinical.md) | `/api/v1/` | topshiriqlar (assignments), seans eslatmalari (session notes) |

## Muhim qoidalar (barcha endpointlarga taalluqli)

- **Sync push endpointlari** (`/sync/...`) har doim `200` qaytaradi:
  `{"accepted": [...], "rejected": [{"id", "errors"}]}`. Bitta buzuq qator
  butun batch'ni yiqitmaydi — bu xato holati emas, keyingi tsikl qayta
  urinadi. Faqat tananing o'zi noto'g'ri shaklda bo'lsa (JSON emas, massiv
  emas) haqiqiy xato kodi qaytadi.
- **Idempotentlik**: barcha push qatorlarining `id`si qurilmada
  (UUIDv4) generatsiya qilinadi. Bir xil `id` bilan qayta yuborish —
  yangilanish, dublikat emas. `answers` uchun idempotentlik kaliti
  `id` emas, `(session, round_index)` juftligi.
- **Ruxsat**: bola bilan bog'liq har qanday amal
  `can_read_child` / `can_write_child` orqali tekshiriladi — bola egasi,
  yoki `child_access` orqali (`can_edit` bilan yoki bo'lmasdan) ruxsat
  berilgan foydalanuvchi. Bolani o'chirish faqat ega uchun.
- **Begona `id`**: agar yuborilgan `id` allaqachon *boshqa* bolaning (yoki
  `answers` uchun boshqa `(session, round_index)` juftligining) qatoriga
  tegishli bo'lsa, qator `rejected`ga tushadi
  (`{"id": ["Bu id boshqa yozuvga tegishli."]}`) — mavjud yozuv hech qachon
  ustidan yozilmaydi.
- **Bir batch ichida takror**: bir xil kalitli qatorlar birlashtiriladi
  (oxirgisi yutadi); xato emas.
- **Til**: barcha `detail` xabarlari o'zbekcha; DRF/JWT standart inglizcha
  matnlari almashtirilgan.
