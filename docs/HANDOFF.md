# HANDOFF: Asisten Pribadi AI (Telegram) — status per 4 Des 2026 (Sprint 5)

Aturan prioritas: dokumen ini > perubahan v0.4 (di sini) > PRD v0.3 (docs/PRD-v0.3.md).
Bagian PRD v0.3 yang tidak disebut di sini tetap berlaku (fungsional F/T/K/J, tool agent,
system prompt, contoh interaksi, non-fungsional, metrik).
Pengguna: tunggal (pemilik). Bahasa bot: Indonesia santai. Zona waktu: Asia/Jakarta, simpan UTC.

## 1. Ringkasan proyek
Asisten pribadi AI lewat chat dengan tiga modul: (1) To-Do & Jadwal, (2) Keuangan anak kos
(siklus anggaran, jatah harian), (3) Pencari Kerja bidang data (rekomendasi saja, tidak melamar
otomatis). LLM hanya memilih tool dan mengisi parameter; semua angka dan data dari database.
Target biaya Rp0.

## 2. Keputusan final (urut kronologis)
1. To-do pakai database sendiri; chat adalah antarmuka utama.
2. Dibangun dengan Claude Code; layanan Python (FastAPI). n8n tidak dipakai.
3. ~~WhatsApp Cloud API~~ -> **Telegram Bot API** (lihat bagian 7).
4. Fokus lowongan: Data Analyst, Data Scientist, Research Analyst, BI/Analytics, dst. Sumber hanya yang resmi.
5. Ringkasan pagi 05.00 WIB (dalam praktik 05.00-05.15, lihat bagian 5).
6. Keuangan untuk anak kos: anggaran per siklus, jatah harian, tagihan rutin.
7. Biaya target Rp0 (free tier).
8. ~~VM GCP e2-micro~~ -> **Vercel Hobby + Neon Postgres** (lihat bagian 7).
9. Gmail boleh dibaca agent: label "Lowongan", read-only (Sprint 5-6).
10. Pengingat boleh kapan saja; jam tenang aktif 22.00-03.00 (hanya pesan proaktif).
11. Kos jatuh tempo tanggal 20, sudah termasuk air. Listrik token prabayar (~Rp150.000/bln, estimasi), dicatat manual, bukan tagihan rutin.
12. Pemasukan dasar tetap Rp5.729.000. Pemasukan tambahan tidak pasti: dicatat `income_kind='extra'`, tidak mengubah anggaran dasar; agent bertanya sekali "masuk ke mana: tabungan, cadangan, atau jatah biasa?".
13. Logika siklus minimal masuk **Sprint 1** (bukan Sprint 3).
14. Database: **Postgres (Neon)**, bukan SQLite (serverless tidak punya disk persisten).
15. Skill CV: SQL (MySQL), Python, R Studio, Google Data Studio (kini Looker Studio), Power BI, **Statistika dan Machine Learning** (dijawab 4 Des 2026). Power BI dan Looker Studio dihitung sebagai skill visualisasi yang cocok saat skor lowongan.
16. Gmail dibaca lewat **IMAP + App Password** (bukan OAuth), read-only dijaga kode (4 Des 2026).
17. Sumber API lowongan: **Remotive** (tanpa key, remote saja) dan **Jooble** (key per domain negara, opsional) (4 Des 2026).
18. Sprint 5 dikerjakan sekaligus sampai skor + digest 08.00 (Sprint 6 tidak dipisah) (4 Des 2026).

## 3. Profil keuangan (anak kos)
Pemasukan Rp5.729.000 per siklus; uang masuk sekitar tgl 16-18, jadi siklus BUKAN tgl 1.
`expected_cycle_day = 17`. Siklus dimulai saat pemasukan kiriman dicatat dan agent bertanya
"Mulai siklus baru hari ini?". Jika sampai tgl 18 belum ada pemasukan: ingatkan "Uang kiriman sudah masuk?".
Laporan siklus sebelumnya dikirim saat siklus baru dimulai (atau 05.00 tgl 16 jika belum ada pemasukan baru).

Alokasi: Kos 1.550.000 | Makan & Minum 1.500.000 | Tabungan min 1.800.000 (ideal 2.000.000) | Sisa lain 879.000.
Rincian 879.000 (TEBAKAN, dikalibrasi setelah satu siklus penuh; jangan hanya dari siklus Natal/Tahun Baru):
Listrik 150.000 | Kebutuhan Harian 220.000 | Transport 130.000 | Pulsa & Internet 100.000 |
Hiburan & Sosial 80.000 | Kesehatan 40.000 | Karier & Belajar 40.000 | Cadangan 119.000. (Total 879.000)

Jatah harian = anggaran tersisa / sisa hari sampai siklus berikutnya (panjang siklus asli 28-32 hari, BUKAN 30).
Contoh siklus 17 Des-16 Jan = 31 hari: makan 1.500.000/31 = ~Rp48.400/hari; fleksibel
(Makan+Kebutuhan Harian+Transport+Pulsa+Hiburan+Kesehatan+Karier = 2.110.000)/31 = ~Rp68.100/hari.
Listrik dan Cadangan TIDAK masuk jatah harian. Kos dan Tabungan juga tidak (tetap).
Tabungan disarankan ditransfer di awal siklus lalu dicatat ("nabung 1,8jt"); catat target min dan ideal, laporkan yang tercapai.
Tagihan Kos Rp1.550.000 tiap tgl 20; pengingat H-3 jatuh di tgl 17 = awal siklus, jadi digabung ke pesan awal siklus.
Laporan/insight/persentase "habis buat apa?" hanya untuk kategori `kind='variable'` (kos dan tabungan ditampilkan terpisah).
Peringatan: kategori 80% dan 100%, atau laju lebih cepat dari porsi hari berjalan.
Kategori awal: Kos & Tempat Tinggal (fixed), Makan & Minum, Tabungan (saving), Kebutuhan Harian,
Transport, Pulsa & Internet, Hiburan & Sosial, Kesehatan, Karier & Belajar, Cadangan, Listrik.

## 3b. REVISI 8 Des 2026 (permintaan pengguna) — menggantikan alokasi dan kategori di bagian 3
Pemasukan adalah **gaji** Rp5.729.000 (gaji pertama 17 Des 2026). Siklus pertama mulai 17 Des;
sebelum itu tidak ada siklus berjalan. Siklus tetap dimulai saat gaji dicatat ("gaji masuk
5.729.000" lalu "ya"), bukan otomatis.
Empat pos saja: Kos 1.550.000 (fixed, jatuh tempo tgl 20) | Makan & Minum 1.500.000 |
Tabungan 2.000.000 (target; min = ideal) | Lain-lain 679.000.
- Makan & Minum = makan utama. Jajan/kopi/boba/cemilan, transport, listrik, sabun, skincare, dan
  semua selain Kos/Makan/Tabungan = Lain-lain (kode menang atas pilihan LLM untuk kata-kata ini).
- Jatah harian = (Makan + Lain-lain) / sisa hari. Contoh 17 Des (31 hari): ~Rp70.300, makan ~Rp48.400.
- Lain-lain yang lewat anggaran diambil dari tabungan: ditampilkan di balasan, status, laporan siklus,
  dan dashboard, dan tidak mengurangi jatah makan.
- Data coba-coba sebelum 8 Des (siklus tes 3 Des beserta transaksinya) dihapus (soft delete).
Migrasi `0008_four_categories`. Angka bagian 3 dan 11-11j yang menyebut 11 kategori, "kiriman",
tabungan 1.800.000, atau Listrik/Cadangan adalah riwayat.

## 4. Skema database (Postgres). Dasar: skema di PRD v0.3 bagian 11. Perubahan:
```sql
-- v0.4
create table outbound_queue (
  id bigserial primary key,
  kind text not null,            -- morning | reminder | digest | weekly | cycle_report
  body text not null,
  created_at timestamptz default now(),
  expires_at timestamptz,        -- lewat ini = dibuang
  status text default 'pending', -- pending | sent | expired | merged
  sent_at timestamptz
);
create table action_log (        -- undo untuk create/update/delete semua entitas
  id bigserial primary key,
  entity text not null,          -- task | transaction | budget
  entity_id bigint,
  action text not null,          -- create | update | delete
  before_json jsonb,
  after_json jsonb,
  source_msg_id text,
  created_at timestamptz default now(),
  undone_at timestamptz
);
create table cycle_budgets (     -- snapshot anggaran per siklus (agar perbandingan siklus lalu valid)
  cycle_id int references budget_cycles(id),
  category_id int references categories(id),
  amount numeric not null,
  primary key (cycle_id, category_id)
);
alter table transactions add column income_kind text;   -- base | extra
alter table transactions add column extra_alloc text;   -- saving | reserve | spend
alter table job_listings add column url_normalized text;
alter table job_listings add column dedup_key text;     -- lower(company|title|location)
alter table job_listings add column email_date date;    -- pengganti posted_at bila kosong
alter table tasks add column series_id bigint;          -- 1 instance per kejadian (tugas berulang)

update categories set monthly_budget=220000 where name='Kebutuhan Harian';
update categories set monthly_budget=130000 where name='Transport';
update categories set monthly_budget= 80000 where name='Hiburan & Sosial';
update categories set monthly_budget= 40000 where name='Kesehatan';
update categories set monthly_budget= 40000 where name='Karier & Belajar';
update categories set monthly_budget=119000 where name='Cadangan';
insert into categories (name, monthly_budget, kind) values ('Listrik', 150000, 'variable');
insert into recurring_bills (name, amount, category_id, day_of_month, remind_days_before)
  select 'Kos', 1550000, id, 20, 3 from categories where name='Kos & Tempat Tinggal';
update settings set value='22:00-03:00' where key='quiet_hours';

-- v0.5 (Telegram + serverless)
-- message_log: PK jadi (channel, msg_id) menggantikan wa_msg_id; msg_id Telegram = update_id
-- tabel baru:
create table tick_log (id bigserial primary key, started_at timestamptz default now(), duration_ms int);
create table error_log (id bigserial primary key, created_at timestamptz default now(),
  where_ text, message text, detail_json jsonb);
-- wa_usage TIDAK dipakai lagi.
```
Catatan: kolom `settings.key` aman di Postgres. `url unique` di job_listings sebaiknya dedup via
url_normalized/ID lowongan karena URL email alert penuh parameter tracking.
Aturan: undo lewat action_log; soft delete transaksi; idempoten per pesan; nominal > Rp5 juta minta konfirmasi tambahan;
parsing nominal/tanggal divalidasi KODE (bukan LLM) dan selalu ditampilkan ulang untuk konfirmasi.

## 5. Arsitektur final
- Antarmuka: **Telegram Bot** (bot sudah dibuat via BotFather, username `asisten_pribadi`). Webhook HTTPS ke Vercel.
- Hosting: **Vercel Hobby** (FastAPI sebagai Python Function; entrypoint `app/main.py` dengan variabel `app`; `requirements.txt`).
- Database: **Neon Postgres** (Free: 100 CU-jam compute/project/bulan, 1 GB storage/project, scale-to-zero setelah 5 menit, tidak bisa dimatikan). Pakai connection string **pooled** (host ada `-pooler`), SQLAlchemy `NullPool`, driver `psycopg` v3, awalan URL `postgresql+psycopg://`. Region project: AWS US East 2 (Ohio); biarkan region fungsi Vercel bawaan (US East) agar dekat DB.
- Jadwal: **Vercel Schedules (beta)**. Di Hobby minimum tiap 15 menit dengan jitter tetap 15 menit; mendukung zona waktu IANA. Cron: `*/15 5-21 * * *` timezone `Asia/Jakarta` -> POST `/internal/tick`. Cron lama Hobby (sekali sehari, presisi sejam) JANGAN dipakai.
- `/internal/tick` idempoten dan berbasis "jatuh tempo": tiap panggilan mengerjakan semua yang sudah jatuh tempo dan belum terkirim (ringkasan pagi, pengingat, antrean jam tenang, proses Gmail, laporan). Jitter atau tick terlewat tidak boleh merusak apa pun. Ringkasan 05.00 tiba sekitar 05.00-05.15; pengingat bisa bergeser sampai ~15 menit.
- Jam tenang 22.00-03.00: pesan proaktif di jam itu digabung ke ringkasan 05.00; pengingat berflag "penting" boleh menembus.
- Batasan serverless: tanpa APScheduler, tanpa SQLite, tanpa background task setelah respons (proses sebelum return 200), filesystem hanya /tmp. Log runtime Hobby hanya 1 jam, jadi tabel `error_log` wajib.
- Keamanan webhook Telegram: header `X-Telegram-Bot-Api-Secret-Token` (1-256 karakter A-Za-z0-9_-) dibandingkan constant-time; whitelist `OWNER_TELEGRAM_ID`; port webhook yang didukung 443/80/88/8443.
- Telegram: bot tidak bisa memulai percakapan (pengguna harus Start sekali), batas ~1 pesan/detik/chat, ~4096 karakter/pesan, gratis dalam batas wajar. Tidak ada jendela 24 jam. Chat bot BUKAN end-to-end encrypted: jangan kirim nomor rekening, PIN, OTP, atau data sangat sensitif lewat agent atau ke LLM gratis.
- Perkiraan kuota Neon (ESTIMASI, verifikasi di dashboard): ~68 tick/hari x ~6 menit aktif x 0,25 CU = ~55 CU-jam/bulan + chat; jika mepet 100, ubah ke tiap 30 menit.
- Vercel Hobby untuk pemakaian pribadi non-komersial. Cek Deployment Protection jika `getWebhookInfo` menampilkan 401.
- LLM: **Groq free** (diputuskan 3 Des 2026, awal Sprint 1; model awal `openai/gpt-oss-20b`, bisa diganti via env). Alasan: Groq tidak memakai input/output untuk training; Gemini free memakai data untuk produk + reviewer manusia. Antarmuka provider di app/llm/. Kirim hanya teks yang perlu; cek ToS soal pemakaian data free tier; buang kontak pribadi dari CV (Sprint 5).
- Prompt injection: email lowongan diproses lewat panggilan LLM ekstraksi TANPA tool tulis.

## 6. Fungsional: perubahan dibanding PRD v0.3
- F-01: webhook Telegram dengan secret token, whitelist ID Telegram, dedup via update_id.
- Bagian 6 PRD v0.3 (jendela 24 jam WhatsApp, template, token System User) dihapus. outbound_queue tetap untuk jam tenang dan retry.
- Pengingat 21.00 tetap sebagai dorongan mencatat (bukan penjaga jendela).
- Tugas berulang: satu instance per kejadian (series_id). Implementasi Sprint 2: lihat bagian 11b.
- Lowongan: dedup URL ternormalisasi + cadangan company|title|location; tanggal email jika posted_at kosong; filter dengan KODE dulu, LLM menilai yang lolos.
- Metrik "tugas terlewat turun 50%" butuh baseline: catat 1-2 minggu pertama.

## 7. Riwayat jalur yang SUDAH dicoba (jangan diulang)
**WhatsApp Cloud API (DITUNDA).** App Meta dan nomor uji coba sudah dibuat. Pengiriman gagal error 131031 "Business Account locked".
Health Status: Business `LIMITED` (141010: belum lolos verifikasi bisnis; 131000 profil bisnis sudah dilengkapi dan hilang),
WABA `BLOCKED` (141006: masalah metode pembayaran). WhatsApp Manager menulis "Akun Dibatasi: perlu memverifikasi bisnis".
Dokumen verifikasi untuk Indonesia (menurut dokumentasi penyedia API): utility bill, TDP, SPPKP, SIUP, NIB, IUMK, rekening koran bisnis;
nama/alamat di dokumen harus cocok dengan profil bisnis Meta; website harus aktif HTTPS. Belum jelas apakah individu tanpa usaha terdaftar bisa lolos. Tambahan: sejak 1 Okt 2026 balasan bebas WhatsApp
dalam jendela 24 jam berbayar per pesan setelah jatah 1.000 pesan/bulan/nomor. Adapter WhatsApp hanya kerangka (TODO) bila suatu saat dilanjutkan.
**GCP e2-micro (DITINGGALKAN).** Trial dibuat (kartu Visa Jago diterima setelah beberapa percobaan), tapi billing meminta prepayment sekali bayar
minimal IDR 500.000 (menurut dokumen Google dikembalikan jika tidak terpakai saat akun ditutup); mengaktifkan Compute Engine API ditolak
("No active billing accounts"). Diputuskan tidak membayar. Akun GCP dibiarkan; tidak ada yang berjalan di sana. Jangan membuat billing account baru.
**Oracle Cloud:** tidak dicoba.

## 8. Status infrastruktur saat ini
- [x] Bot Telegram dibuat (BotFather) dan sudah menekan Start. Token tersimpan di password manager pengguna (JANGAN ditempel di chat/repo).
- [x] Neon: project "asisten pribadi" (Free plan), branch `production`, string pooled sudah ada.
- [ ] Neon: RESET PASSWORD role `neondb_owner` (password lama sempat terlihat di chat). Buat branch `dev` dan ambil string pooled-nya.
- [x] 4 Des 2026: branch `dev` lama HILANG (kemungkinan kedaluwarsa otomatis; ada kolom Expires di Neon). Dibuat ulang
  dari production (Current data, tanpa kedaluwarsa); TEST_DATABASE_URL di .env diganti; revisi 0006_sprint5.
- [x] GitHub: repo privat `assistant-agent` (akun hariyol20). Kode belum ada.
- [ ] Vercel: belum punya akun (login Google gagal "account not found"). Daftar dengan "Continue with GitHub", paket Hobby, beri akses hanya ke repo assistant-agent.
- [ ] OWNER_TELEGRAM_ID belum diketahui (didapat lewat mode setup: bot membalas ID pengirim saat variabel kosong).
- [ ] Kode, deploy, setWebhook, jadwal: belum.
Rahasia yang sempat terlihat di chat dan harus dianggap bocor/kedaluwarsa: token sementara Meta (kedaluwarsa sendiri), password Neon (reset), NIK (di screenshot GCP).

## 9. Jadwal sprint (tidak berubah)
Target: Sprint 0 dan 1 selesai sebelum gajian ~17 Des.
| Sprint | Tanggal | Fokus |
|---|---|---|
| 0 | 3-6 Des | Telegram echo + verifikasi secret + dedup + tick + deploy Vercel |
| 1 | 7-13 Des | Pengeluaran + siklus minimal (kiriman masuk membuka siklus, jatah harian), konfirmasi, undo via action_log |
| buffer | 14-16 Des | Dipakai sungguhan, perbaiki bug parsing |
| 2 | 17-23 Des | To-do + query harian/mingguan |
| 3 | 24-30 Des | Peringatan 80%/100%, tagihan kos, snapshot anggaran |
| 4 | 31 Des-6 Jan | Jadwal berbasis tick: ringkasan, pengingat, antrean, jam tenang, rekap mingguan, laporan siklus |
| 5-6 | 7-20 Jan | Profil CV, Gmail (label Lowongan), API lowongan, skor, digest 08.00 |

## 10. PROMPT SPRINT 0 (jalankan di Claude Code)
```
Buat layanan FastAPI "assistant-agent" untuk bot Telegram pribadi, untuk
dideploy ke Vercel (Python runtime, Hobby). Sprint 0: echo + fondasi.

Batasan serverless: tidak ada proses yang hidup terus, filesystem hanya
/tmp dan hilang, tidak boleh APScheduler, tidak boleh SQLite, tidak boleh
mengandalkan background task setelah respons dikirim. Semua state di
Postgres (Neon).

Stack: Python 3.12+, FastAPI, httpx, SQLAlchemy 2.0 + Alembic,
psycopg[binary] (v3), pydantic-settings, pytest. Gunakan NullPool di
engine (koneksi lewat pooler Neon). Entrypoint: app/main.py dengan
variabel `app`. requirements.txt untuk Vercel.

Arsitektur: lapisan pesan terpisah dari logika inti.
- app/messaging/base.py: MessagingAdapter abstrak:
  verify_request(headers, raw_body) -> bool,
  parse_incoming(payload) -> list[IncomingMessage(channel, msg_id,
  sender_id, text)], send_text(recipient_id, text).
- app/messaging/telegram.py: implementasi lengkap.
- app/messaging/whatsapp.py: hanya kerangka TODO (kanal ditunda).
- Logika inti hanya memakai IncomingMessage dan send_text.

Endpoint:
1. POST /webhook/telegram
   - Bandingkan header X-Telegram-Bot-Api-Secret-Token dengan
     TELEGRAM_WEBHOOK_SECRET (hmac.compare_digest). Salah/hilang = 401.
   - Proses hanya update message dari chat private yang berisi teks.
     Tipe lain: balas "belum didukung".
   - msg_id = update_id. Idempoten lewat tabel message_log (PK:
     channel+msg_id), INSERT ... ON CONFLICT DO NOTHING; jika sudah ada,
     langsung 200.
   - Whitelist: OWNER_TELEGRAM_ID. Pengirim lain diabaikan (200).
     Mode setup: jika OWNER_TELEGRAM_ID kosong, hanya balas
     "ID kamu: <sender_id>" dan tidak melakukan hal lain.
   - Balas "echo: <teks>" via sendMessage. Pecah teks >4096 karakter.
     Hormati 429 (retry_after) dengan 1 retry singkat.
   - Proses SEBELUM mengembalikan 200 (jangan background task).
2. POST /internal/tick: dipanggil Vercel Schedules tiap 15 menit.
   - Wajib otentikasi header rahasia (TICK_SECRET); baca dokumentasi
     Vercel Schedules untuk mekanisme otentikasi resmi dan terapkan,
     jangan menebak.
   - Sprint 0: hanya mencatat satu baris ke tabel tick_log
     (waktu mulai, durasi) dan mengembalikan {"ok": true}.
   - Desain agar nanti semua pekerjaan terjadwal bersifat idempoten dan
     berbasis "jatuh tempo": tiap tick mengerjakan semua yang sudah jatuh
     tempo dan belum terkirim, sehingga jitter atau tick terlewat tidak
     masalah.
3. GET /health: {"status":"ok"}.

Jadwal: tulis konfigurasi Vercel Schedules (vercel.json) sesuai dokumentasi
resmi https://vercel.com/docs/schedules/configuration dengan cron
"*/15 5-21 * * *" timezone Asia/Jakarta, target POST /internal/tick. Jangan
mengarang sintaks; jika dokumentasi tidak cocok dengan Python/FastAPI,
beri tahu dan siapkan fallback berupa endpoint yang bisa dipanggil
pemicu eksternal dengan header TICK_SECRET.

Tabel awal (Alembic, Postgres, waktu timestamptz UTC):
message_log(channel, msg_id, direction, body, intent, created_at;
PK channel+msg_id), tick_log(id, started_at, duration_ms),
error_log(id, created_at, where_, message, detail_json). Semua exception
di endpoint dicatat ke error_log lalu tetap mengembalikan 200 untuk
webhook (agar Telegram tidak mengulang tanpa henti) dan 500 untuk tick.

scripts/set_webhook.py: baca .env, setWebhook ke
PUBLIC_BASE_URL/webhook/telegram dengan secret_token,
allowed_updates=["message"], drop_pending_updates=true; lalu getWebhookInfo
dan cetak url, pending_update_count, last_error_message. Opsi --delete.
Token jangan muncul di argumen perintah atau log.

Env: DATABASE_URL, TELEGRAM_BOT_TOKEN, TELEGRAM_WEBHOOK_SECRET,
OWNER_TELEGRAM_ID, TICK_SECRET, PUBLIC_BASE_URL. .env masuk .gitignore.
Jangan log token atau isi pesan penuh.

Tes pytest wajib: secret benar/salah/hilang, non-whitelist diabaikan,
update duplikat diproses sekali, mode setup hanya membalas ID, pesan
>4096 terpecah, tick tanpa secret ditolak. Jalankan tes terhadap branch
Neon "dev", bukan produksi. README: langkah deploy dan setel env di
Vercel.
```
Rahasia webhook: `python -c "import secrets; print(secrets.token_urlsafe(32))"` (hasilnya hanya berisi karakter yang diizinkan Telegram). Buat juga TICK_SECRET dengan cara yang sama.

Urutan deploy: push ke GitHub -> impor repo di Vercel -> isi env di dashboard Vercel -> `alembic upgrade head` ke DB produksi (sekali, dari laptop) -> jalankan `scripts/set_webhook.py` -> kirim pesan ke bot (mode setup membalas ID) -> isi OWNER_TELEGRAM_ID di Vercel -> deploy ulang.
Selesai (Definition of Done Sprint 0): (1) "halo" dibalas "echo: halo" <5 detik; (2) secret salah/hilang = 401; (3) akun lain diabaikan; (4) update duplikat diproses sekali; (5) /internal/tick tercatat tiap ~15 menit di riwayat Schedules dan tick_log terisi; (6) data bertahan antar pemanggilan; (7) error_log terisi saat error disengaja.

## 11. Lingkup Sprint 1 (ringkasan; detailnya ditulis setelah Sprint 0 jalan)
Tool: add_transactions, edit_transaction, undo_last, get_spending_summary, get_budget_status, set_budget. Alur: konfirmasi tiap tindakan + "undo"; satu pertanyaan klarifikasi jika ambigu; satu pesan boleh banyak transaksi; kategorisasi otomatis.
Siklus minimal: "kiriman masuk 5.729.000" -> tanya "Mulai siklus baru hari ini?" -> buat budget_cycles + snapshot cycle_budgets -> hitung jatah harian dengan panjang siklus asli.
Tes parsing wajib (fungsi kode): 25rb=25000; 20k=20000; 2,5jt=2500000; 1,8jt=1800000; 5.729.000=5729000; 18.500=18500; 2000=2000; "Rp 15.000"=15000. Tanggal: hari ini, kemarin, tadi (=hari ini), besok, lusa. Pesan contoh: "makan siang 25rb, kopi 18k, parkir 2000"; "yang kopi tadi salah, harusnya 15rb"; "undo"; "sisa jatah harian berapa?"; "bulan ini paling banyak habis buat apa?".

## 11b. Sprint 2: To-Do & Jadwal (dikerjakan 3 Des 2026)
- Migrasi `0003_sprint2`: tabel `tasks` (PRD bagian 11) + `series_id` (v0.4) + `source_msg_id`. Satu baris
  per kejadian; hapus = `status='cancelled'` (soft, bisa di-undo). `due_date` (tanggal WIB) selalu diisi
  bila ada tanggal; `due_at` (UTC) hanya bila ada jam.
- Tool: `add_task` (items: title, date_text, time_text, priority, notes, recurrence_text), `list_tasks`
  (range: today | tomorrow | this_week | next_week | date | open), `update_task` (action: done | reschedule |
  delete | reopen). Kode: `app/tasks/` (parsing + service), parser tanggal/jam bersama `app/when.py`.
- Parser KODE (prefer_past=False untuk to-do): "besok sore"=15.00, "lusa jam 9", nama hari = kejadian
  berikutnya (hari yang sama = pekan depan), "<hari> depan" = hari itu di pekan depan, "minggu depan" =
  Senin pekan depan, "tgl 5" yang sudah lewat = bulan depan, "jam 3 sore"=15.00, "jam N" tanpa keterangan:
  1-5 = siang/sore. Jam tanpa tanggal yang sudah lewat = besok. Tanggal/jam selalu ditampilkan ulang.
- Validasi LLM: date_text/time_text harus menghasilkan tanggal/jam yang ada di pesan; kalau tidak, atau LLM
  melewatkan item, dipakai pemecah kode (`parse_tasks`). Kegiatan tanpa nominal tidak pernah jadi transaksi;
  pesan bernominal dengan sinyal to-do kuat ("ingetin bayar kos 1,55jt tgl 20") jadi tugas.
- Query: "hari ini ngapain aja?" (tugas hari ini + jumlah tugas tanpa tanggal + pengeluaran hari ini bila
  ada), "minggu ini ada apa?" (per hari, Senin-Minggu, + pengeluaran pekan ini).
- T-07 (hanya saat ditanya "hari ini"): tugas belum selesai 1-7 hari ke belakang ditawarkan pindah ke hari ini
  (pending `task_carry`, jawab ya/nggak). Dua tugas cocok saat ubah -> satu pertanyaan bernomor (`task_pick`).
- Tugas berulang ("tiap Senin", "tiap hari", "tiap tgl 1", "tiap minggu"): dibuat di depan 14 (harian) /
  8 (mingguan) / 6 (bulanan) kejadian. Sprint 4: tick memperpanjang seri (bagian 11d). "hapus semua olahraga" = hapus seri ke depan.
- Belum: pengingat proaktif (T-05), ringkasan pagi (T-06) -> Sprint 4. Kolom `remind_before_min` sudah ada.
- Groq free `openai/gpt-oss-20b` (header 3 Des 2026): 8.000 token/menit, 1.000 permintaan/hari. Satu pesan
  ~1.750 token (prompt + 9 tool), jadi ~4 pesan/menit; lebih dari itu 429 -> otomatis pakai pola kode
  (dicatat di error_log). Bila terasa sering, ringkas prompt/deskripsi tool.
- gpt-oss-20b kadang menulis JSON argumen rusak (400 `tool_use_failed`, terlihat 1 dari 3 percobaan pada
  contoh dua tugas): provider mencoba ulang SEKALI; gagal lagi -> pola kode. Model juga kadang menaruh
  "tiap Senin" di date_text dan menulis time_text "2" (tanpa "jam"); keduanya ditangani kode + ada tesnya.

## 11c. Sprint 3: peringatan anggaran, tagihan kos, snapshot (dikerjakan 3 Des 2026)
- Migrasi `0004_sprint3`: `recurring_bills` (PRD bagian 11; seed Kos Rp1.550.000 tgl 20, H-3),
  `bill_payments` (transaksi -> kejadian tagihan `due_date`; unik per transaksi), `budget_alerts`
  (PK cycle_id+category_id+level; level `pace` | `80` | `100`). Kode: `app/finance/alerts.py`, `app/finance/bills.py`.
- Peringatan (setelah catat/koreksi pengeluaran, hanya siklus berjalan, hanya `kind='variable'` dengan anggaran > 0,
  angka dari snapshot `cycle_budgets`): 100% (🚨, atau ℹ️ bila pas 100% di kategori non-jatah-harian seperti
  Listrik/Cadangan), 80% (⚠️ + sisa per hari), laju (📈) bila terpakai >= 50% DAN >= porsi hari berjalan + 20 poin;
  laju hanya untuk kategori jatah harian. Tiap level sekali per siklus per kategori; satu pesan menampilkan level
  tertinggi saja (level di bawahnya ikut disimpan). Status dicatat di action_log: undo transaksi pemicu menghapus
  statusnya, jadi peringatan boleh muncul lagi.
- Tagihan: pengeluaran di kategori tagihan (Kos & Tempat Tinggal) ditautkan ke kejadian paling awal yang belum lunas
  dan jatuh temponya >= tanggal transaksi - 15 hari (bayar telat tetap untuk bulan itu). Lunas = jumlah transaksi
  hidup tertaut >= nominal (bisa dicicil). Hapus/undo transaksi otomatis membatalkan lunas.
  Pesan awal siklus memuat status kos (pengingat H-3 digabung karena tgl 17 = awal siklus). `get_budget_status`
  menampilkan status tagihan; "kos udah dibayar belum?" -> get_budget_status kategori Kos (pola kode + prompt).
  Transaksi kos yang dicatat SEBELUM migrasi 0004 tidak tertaut (dianggap belum dibayar).
- Snapshot: status siklus berjalan sudah memakai `cycle_budgets` sejak Sprint 1. Rekap `last_cycle` kini
  membandingkan tiap kategori dengan anggaran snapshot siklus itu + capaian tabungan vs target siklus itu
  (`_last_cycle_report`, `cycle_snapshot`). Bisa dipakai ulang untuk laporan siklus otomatis (Sprint 4).
- Sprint 4 harus: pengingat tagihan terjadwal lewat tick (H-3 bila tidak bertepatan awal siklus, dan "tagihan 3 hari
  ke depan" di ringkasan 05.00) memakai `app/finance/bills.py` (`bill_state`, `bill_lines`).

## 11d. Sprint 4: jadwal berbasis tick (dikerjakan 3 Des 2026)
- Migrasi `0005_sprint4`: `outbound_queue` (bagian 4) + `dedup_key` unik, `due_at`, `important`, `ref_id`,
  `merged_into`; status `pending | sending | sent | expired | merged`. Kode: `app/core/jobs.py`.
- Pola tick: (1) PRODUCER memasukkan yang sudah jatuh tempo dengan `INSERT ... ON CONFLICT (dedup_key) DO NOTHING`
  (satu kejadian = satu baris: `morning:<tgl>`, `reminder:<task>:<due_at UTC>`, `evening:<tgl>`, `weekly:<tgl>`,
  `cycle_report:<cycle_id>`, `income_check:<YYYY-MM>`, `bill:<bill>:<jatuh tempo>`); (2) DISPATCH mengklaim
  baris `pending` (UPDATE bersyarat -> `sending`, commit), kirim, tandai `sent`. Kirim gagal -> kembali `pending`
  (dicoba tick berikutnya); `sending` macet > 10 menit -> `pending`. Tick ganda/jitter/terlewat aman.
  Error satu job tidak menghentikan job lain; tiap error dicatat `error_log` (`where_ = tick:<job>`), tick_log
  tetap ditulis, tick membalas 500. LLM tidak dipakai. Pesan terkirim dicatat di message_log (`intent=proactive:<kind>`).
- Ringkasan pagi (T-06, `settings.summary_time` 05:00): tugas open hari ini, jumlah tugas lewat (<= 7 hari),
  jatah fleksibel + makan, tagihan belum lunas yang jatuh tempo <= 3 hari (termasuk yang telat). Isi disusun SAAT
  dikirim. Bila tick pagi terlewat, dikirim di tick berikutnya sampai 22.00 (lalu kedaluwarsa).
- Jam tenang: jendela tahan = `quiet_hours` mulai (22.00) s.d. jam ringkasan (05.00). Pesan proaktif di jendela itu
  ditahan lalu digabung ke ringkasan pagi (bagian "🔔 Juga:"; status `merged`). Tugas prioritas tinggi (❗) =
  "penting", boleh menembus (pertanyaan terbuka 5, sementara). **Cron Vercel `*/15 5-21` tidak memanggil tick
  antara 21.45 dan 05.00**, jadi dalam praktik semua yang jatuh tempo malam (pengingat 21.45-05.00, termasuk tugas
  ❗) ikut ringkasan 05.00; menembus jam tenang baru berlaku bila ada pemicu eksternal di malam hari.
- Pengingat tugas (T-05): tugas open dengan `due_at` dan `remind_before_min` (bawaan 60) dikirim saat
  `due_at - remind_before_min` tinggal <= 15 menit (`REMINDER_EARLY`, 8 Des 2026: tick Hobby datang di
  :13/:28/:43/:58, menunggu waktunya lewat membuat pengingat selalu telat ~13 menit; sekarang 0-15 menit lebih
  awal). Teks dihitung saat kirim ("⏰ 55 menit lagi: 14.00 Meeting"). Tugas dipindah
  -> pengingat baru (kunci memuat due_at); tugas selesai/dihapus sebelum terkirim -> `expired`. Tick terlewat di
  siang hari: masih dikirim s.d. 1 jam lewat jam tugas; pengingat malam hari ikut ringkasan pagi. Tugas yang dicatat
  setelah jamnya lewat tidak diingatkan. Tugas tanpa jam cukup muncul di ringkasan pagi.
- 21.00: bila hari itu belum ada pengeluaran (tx_date hari ini atau dicatat hari ini) -> satu dorongan mencatat;
  kedaluwarsa 22.00 (tidak dibawa ke pagi).
- Minggu 19.00: rekap pekan (Senin-Minggu): pengeluaran variabel vs porsi anggaran variabel untuk hari pekan itu
  yang masuk siklus berjalan (anggaran snapshot x hari / panjang siklus), per kategori, sisa anggaran fleksibel
  siklus, lalu agenda pekan depan (tugas open per hari, `_list_week`).
- Laporan siklus (K-06), sekali per siklus (`cycle_report:<id>`): (a) siklus lalu yang baru ditutup (<= 7 hari) saat
  siklus baru berjalan -> dikirim di tick pertama setelah "ya" mulai siklus (undo sebelum tick = tidak dikirim);
  (b) bila belum ada kiriman: jam ringkasan pagi H-1 perkiraan siklus berikutnya (tgl 16 untuk siklus 17-an) untuk
  siklus berjalan s.d. kemarin. Bila (b) sudah terkirim, (a) tidak diulang. Isi: `cycle_report()` di
  `app/finance/service.py` (snapshot `cycle_budgets` + capaian tabungan; `_last_cycle_report` kini menerima siklus).
- "Uang kiriman sudah masuk?": mulai tgl `expected_cycle_day + 1` (18), sekali per bulan, bila tidak ada pemasukan
  10 hari terakhir dan siklus berjalan (jika ada) sudah >= 20 hari. Jatuh tempo 05.00 -> ikut ringkasan pagi.
- Tagihan H-3 (`recurring_bills.remind_days_before`): item `bill:<id>:<jatuh tempo>` sejak H-3 bila belum lunas,
  KECUALI siklus berjalan dimulai di rentang H-3..hari ini (pesan awal siklus sudah memuat status kos). Bila ikut
  ringkasan pagi, isinya tidak diulang (bagian tagihan ringkasan sudah memuatnya); dikirim sendiri hanya bila
  ringkasan hari itu sudah terkirim.
- Seri tugas berulang (11b): tiap tick, seri dengan kejadian open (hari ini ke depan) < 7 (harian) / 4 (mingguan) /
  3 (bulanan) ditambah dari tanggal terakhir seri sampai open = 14 / 8 / 6 lagi; jam, judul, prioritas, catatan dari
  kejadian hidup terakhir; tanggal lampau dilewati. Seri yang semua kejadian ke depannya dihapus berhenti. Baris
  buatan tick (`source_msg_id='tick'`) TIDAK masuk action_log: "undo" pengguna tidak membatalkannya.
- Tes: `tests/test_sprint4.py` (31 tes). pytest penuh 326 lulus di postgres-dev; llm_smoke 20/20. Cek produksi
  read-only: `scripts/prod_status.py` (dijalankan pengguna; tick_log, outbound_queue, error_log, seri tugas).

## 11e. Sprint 5: lowongan kerja (dikerjakan 4 Des 2026; mencakup rencana Sprint 5-6)
- Migrasi `0006_sprint5`: `job_profile` (satu baris id=1), `job_listings` (PRD 11 + url_normalized, dedup_key,
  email_date; tambahan work_mode, job_type, snippet, stage, filter_reason, score_by, score_attempts, digest_date,
  digest_no, status_at; `url` TIDAK unik), `job_emails` (email label yang sudah diambil; isi dikosongkan setelah
  diekstrak), `job_runs` (kunci pengambilan sumber per jam/hari). Kode: `app/jobs/`.
- Dedup: indeks unik parsial `url_normalized` (URL tanpa parameter tracking; LinkedIn -> /jobs/view/<id>, Indeed ->
  viewjob?jk=; tautan redirect email `click.*` dibiarkan utuh) DAN `dedup_key` lower(company|title|location)
  (tanpa PT/Tbk/tanda baca; NULL bila perusahaan kosong). Insert `ON CONFLICT DO NOTHING` tanpa target = kena
  salah satu indeks -> dobel. Redirect tidak pernah diikuti (tanpa scraping).
- Profil (J-01/J-02): bawaan = skill keputusan 15 + posisi & preferensi PRD bagian 9 (Jakarta/Bekasi/Remote,
  onsite/hybrid/remote, full-time/kontrak, junior 0-2 tahun, usia <= 14 hari). CV PDF lewat dokumen Telegram
  (<= 5 MB, pypdf, 5 halaman) atau "cv: <teks>". Kontak (nama di baris pertama, email, HP, alamat, NIK, tanggal
  lahir, tautan) dibuang KODE sebelum ke LLM; isi CV tidak disimpan. LLM `save_profile` (tanpa tool tulis): skill
  hanya diterima bila tertulis di CV, posisi hanya yang cocok pola peran data; skill DIGABUNG dengan profil (tidak
  mengganti). Tautan portofolio (GitHub/Kaggle/dll.) dideteksi kode, tidak dikirim ke LLM. Koreksi lewat perintah
  ("tambah/hapus skill|posisi|lokasi", "gaji minimal 6jt", "hindari sales", "portofolio ...", "ringkasan profil: ...").
  Semua perubahan profil di action_log (`job_profile`, undo).
- Sumber: (1) Gmail IMAP `imap.gmail.com:993`, label `GMAIL_LABEL` dibuka EXAMINE (readonly) + BODY.PEEK, email
  3 hari terakhir yang belum ada di job_emails, maks. 10 per jalan, sekali per jam (`gmail:<YYYYMMDDHH WIB>`).
  (2) Remotive `GET /api/remote-jobs?category=data&limit=100` sekali sehari (dokumen: maks 4x/hari; wajib sebut
  sumber + tautan Remotive: digest menulis "(via Remotive)" + URL Remotive; data tidak diteruskan ke pihak ketiga).
  (3) Jooble `POST https://<JOOBLE_HOST>/api/<key>` 3 kueri/hari (data analyst Jakarta, data scientist Jakarta, data
  analyst Bekasi); BELUM terverifikasi id.jooble.org dan cakupan Indonesia (dokumen hanya menyebut key per domain
  negara, 100 request/hari). Sumber gagal = error job `tick:jobs_gmail` / `tick:jobs_api` (tick 500), dicoba
  jam/hari berikutnya (bukan tiap tick).
- Ekstraksi email (HANDOFF 5, prompt injection): HTML -> teks, tautan diganti penanda [L1].. (tautan
  unsubscribe/medsos dibuang). Satu email per tick ke LLM `report_jobs` (force tool, satu-satunya tool, hanya
  melaporkan). Validasi kode: penanda harus ada (URL diambil dari daftar kode), judul harus muncul di email,
  perusahaan/lokasi/gaji/"x hari lalu" yang tidak muncul dibuang, penanda yang tersalin ke teks dibuang. LLM gagal
  -> coba tick berikutnya; 3 kali -> heuristik (teks tautan yang mirip judul peran data). Uji email LinkedIn asli
  (4 Des): LLM sempat memilih tautan navigasi (mynetwork) -> tautan navigasi LinkedIn/app store dibuang dari daftar,
  dan penanda yang menempel di baris judul (teks sebelum penanda = judul) MENANG atas pilihan LLM. Karakter tak
  terlihat pengisi pratinjau (U+034F dll.) dibuang (email LinkedIn ~1.000 -> ~680 karakter). Tanggal: "2 hari lalu"
  relatif tanggal email; kosong -> email_date.
- Filter KODE (`app/jobs/filter.py`, sebelum LLM): judul peran data (atau posisi profil); tolak senior/sr/lead/
  manager/head/principal/director/vp/chief/supervisor/kepala/architect, magang, part-time/freelance, pengalaman
  minimum > 2 tahun (angka + konteks "pengalaman/experience"; rentang pakai angka terkecil), lokasi di luar
  preferensi (kosong atau "Indonesia" saja = lolos), remote yang wilayahnya tidak menerima Indonesia
  (Worldwide/Asia/APAC/Indonesia/UTC+5..9 = lolos), usia > 14 hari, kata yang dihindari (kata utuh), gaji Rupiah
  yang maksimumnya < gaji minimum. Yang ditolak tetap disimpan (stage `filtered`, `filter_reason`) agar dedup jalan.
- Skor (J-04): batch 6 per tick ke LLM `score_jobs` (force tool) berisi profil (tanpa kontak) + judul/perusahaan/
  lokasi/mode/gaji/potongan 450 karakter. LLM memberi nilai per komponen; KODE memotong ke batas rubrik (30/30/20/
  15/5) dan menjumlahkan. Alasan maks 120 karakter tanpa tautan. Lowongan yang gagal/terlewat 2 kali -> skor
  kode (`score_by='code'`). Tanpa LLM: skor kode langsung.
- Digest (J-05/J-07): producer `queue_job_digest` di JOBS: Senin-Sabtu sejak 08.00 (selama siang), sekali sehari
  (`job_digest:<tgl>`), hanya bila ada skor >= 70 yang belum pernah dikirim; top 5 (skor, lalu terbaru). Lowongan
  ditandai digest_date/digest_no saat antre (tanpa kedaluwarsa). Isi: judul, perusahaan (via sumber API),
  lokasi · mode · gaji, tanggal posting (atau tanggal email), skor, alasan, tautan bersih + jumlah skor 50-69.
- Chat (pola KODE sebelum LLM, tidak menambah token): "simpan/lamar/abaikan/wawancara/ditolak <n>" (nomor digest
  terakhir, angka <= 20; "#id" untuk lowongan mana pun; action_log `job_listing`, undo), "lowongan" (digest
  terakhir), "lowongan lain" (50-69, pakai #id), "lamaran" (tersimpan/dilamar/wawancara), "cek lowongan" (sumber
  aktif, jumlah 7 hari, antrean). Perintah daftar hanya untuk pesan <= 6 kata tanpa nominal (kalimat to-do berisi
  "lamaran" tetap jadi tugas). J-09 (cover letter + saran CV): lihat di bawah.
- J-10 (dikerjakan 4 Des, setelah deploy Sprint 5): perintah status boleh diakhiri ungkapan waktu, mis.
  "simpan 2 tenggat 15 Des", "lamar 1, 3 deadline Jumat", "wawancara 1 Jumat jam 10". Tanggal/jam diparse
  KODE (app/when.py, arah depan; "1 Des" yang sudah lewat = tahun depan). Ekor hanya boleh berisi ungkapan
  waktu + kata pengisi (tenggat/deadline/batas akhir/paling lambat/sebelum/pada/jam/...); selain itu bukan
  perintah lowongan. Satu to-do per lowongan: "Tenggat lamaran: <judul> — <perusahaan>" (atau "Wawancara: ..."),
  catatan = tautan lowongan; berjam -> pengingat T-05 ikut jalan; tanpa jam -> muncul di ringkasan pagi.
  Tanggal lewat -> status tetap diubah, to-do tidak dibuat. abaikan/ditolak + tanggal -> tanggal diabaikan.
  Status + to-do satu grup undo. Tanpa migrasi.
- J-09 (dikerjakan 4 Des, `app/jobs/letter.py`; keputusan pengguna: dua perintah terpisah, bahasa ikut lowongan,
  kirim sebagai pesan saja tanpa migrasi, deskripsi tempelan opsional): "cover letter 2" / "surat lamaran #12" dan
  "saran cv 2" / "tips cv #12" (nomor digest terakhir <= 20 atau #id), opsional "inggris"/"indonesia" dan
  ": <tempel deskripsi>" (kontak dibuang, maks 3.000 karakter; tanpa itu dipakai potongan ~600 karakter). HANYA
  draf di chat: tidak disimpan, tidak mengubah data (tanpa action_log), tidak pernah dikirim ke mana pun. Satu
  panggilan LLM per perintah (force tool `report_cover_letter` / `report_cv_tips`, hanya melaporkan teks), isi =
  profil (posisi/skill/level/ringkasan/tahun pengalaman CV; tanpa nama, kontak, portofolio) + judul/perusahaan/
  lokasi/deskripsi. Perkiraan <= ~3 rb token. KODE menulis salam ("Dear Hiring Team at X," / "Yth. Tim Rekrutmen
  X,"), penutup "[Nama]", dan baris portofolio; LLM hanya paragraf isi. Validasi KODE per kalimat: dibuang bila
  memuat tautan/email/HP, skill/tools yang tidak ada di skill/ringkasan profil (katalog SKILL_PATTERNS +
  TECH_TERMS; judul/perusahaan lowongan tidak dihitung), "N tahun pengalaman" > `cv_experience_years` (kosong = 0),
  atau pujian perusahaan ("dikenal sebagai", "known for", "terkemuka", ...) yang tidak tertulis di lowongan.
  Sisa < 2 paragraf / < 250 karakter = "nggak lolos pengecekan". Saran CV: skill yang cocok dan "diminta tapi
  belum ada di profilmu" dihitung KODE; tips (selalu Bahasa Indonesia) + kalimat ringkasan CV (bahasa lowongan)
  dari LLM, divalidasi sama. Bahasa: hitungan kata umum Inggris vs Indonesia di judul+deskripsi (seri = Indonesia).
  Tanpa LLM: saran CV = pencocokan skill saja; cover letter tidak bisa. LLM error -> error_log `llm:letter`,
  429 -> "kuota lagi penuh". Tanpa nomor / placeholder ("saran cv #<id>", nomor > 20) -> petunjuk KODE; deskripsi tempelan < 40 karakter (mis. "<deskripsi>") ditolak dengan petunjuk, tanpa LLM. Batasan: CV tidak disimpan, jadi draf hanya berbasis profil (ringkasan <= 400
  karakter); LLM masih bisa sedikit melebih-lebihkan pengalaman yang tidak memuat nama skill (tidak bisa dicek
  kode) -> pengguna wajib membaca ulang. Tes: `tests/test_j09.py`; LLM sungguhan: `scripts/jobs_smoke.py --letter`.
- Provider LLM: `complete(..., max_tokens, force_tool)`; Groq `tool_choice="required"`, Gemini mode ANY.
- Kuota (perkiraan): ekstraksi ~3-4 rb token/email, skor ~2 rb token/batch; maks. 2 panggilan LLM per tick.
  Bila 429 sering bertabrakan dengan chat, kurangi BATCH atau lewati skor saat ada ekstraksi.
- Tes: `tests/test_jobs_units.py` (fungsi murni, IMAP/API tiruan) + `tests/test_sprint5.py` (DB dev). Uji LLM
  sungguhan (contoh sintetis, termasuk injeksi di email): `scripts/jobs_smoke.py`. `scripts/prod_status.py` kini
  menampilkan ringkasan lowongan, job_emails, job_runs; `scripts/gmail_check.py` cek login/label dari laptop.
- Status 4 Des 2026: commit `e9dd28c` di main, dev + produksi di `0006_sprint5`. pytest penuh 369 lulus (sebelum
  perbaikan tautan LinkedIn; sesudahnya tes lowongan/webhook/tick 68 lulus), llm_smoke 20/20, jobs_smoke OK.
  Gmail (App Password, label Lowongan) tersambung; env Vercel diisi pengguna. prod_status 12.43 WIB: error_log
  kosong, tick 62/24 jam, Gmail 2 email (alert LinkedIn pengguna masih untuk "Co-Founder" -> lowongan senior,
  ditolak), Remotive 15 (semua ditolak). Digest pertama paling cepat Senin 7 Des 08.00 (perlu alert data analyst).
- Email alert JobStreet/Glints/Kalibrr/Indeed (7 Des 2026, `app/jobs/`; BELUM commit saat catatan ini ditulis, lihat
  status di bawah). Kode TIDAK membatasi pengirim: semua email di label `GMAIL_LABEL` diambil; pembatasnya filter Gmail
  milik pengguna, jadi pengguna harus membuat filter "terapkan label Lowongan" untuk pengirim tiap situs. Format email asli
  keempat situs BELUM terverifikasi (contoh tes SINTETIS, tebakan dari pola URL): cek email asli pertama lewat
  `scripts/prod_status.py` lalu sesuaikan `_JUNK_LINK_RE` / `_JUNK_TEXT_RE` (text.py). Perubahan: (1) urls.py: id lowongan
  jadi kunci dedup (JobStreet `/job/<id>`, Glints `/opportunities/jobs/<uuid>`, Kalibrr `/c/<perusahaan>/jobs/<id>`, Indeed
  `viewjob?jk=`; lokale/slug/host regional tidak dihitung); tautan redirect (`click.*`, `cts.indeed.com`, sendgrid, Indeed
  `pagead/clk` tanpa jk) dibiarkan utuh, tidak diikuti; halaman non-lowongan di situs itu hanya dibuang parameter
  tracking-nya. (2) text.py: tautan navigasi/akun/artikel/pencarian tiap situs dibuang lewat pola URL, dan tautan redirect
  lewat TEKS tautan ("Berhenti berlangganan", "Lihat semua lowongan", "Kelola ... alert", "Unduh aplikasi", dst.; cocok
  penuh, judul lowongan tidak terpengaruh). (3) extract.py: prompt memuat "Platform: <nama>", baris > 200 karakter
  dipotong untuk LLM (muat lebih banyak lowongan di 7.000 karakter), validasi judul/perusahaan terhadap seluruh email;
  "2h lalu" = 2 hari (konteks "lalu"), "3h ago" = 3 jam, "Just posted" = hari ini. (4) sources.py `platform_of`: domain
  pengirim dulu (alias seek.com -> jobstreet), lalu nama tampilan, lalu domain tautan. (5) collect.py: LLM yang
  mengembalikan KOSONG (teramati sekali pada Kalibrr) sekarang jatuh ke heuristik, tidak lagi menandai email done dengan 0.
  Kuota Groq tidak berubah (1 email/tick, maks. 10 per jalan, <= 2 panggilan LLM per tick). Tes: `tests/test_jobs_sites.py`
  + `test_collect_other_job_sites_source_url_and_dedup` (test_sprint5); LLM sungguhan: `scripts/jobs_smoke.py --sites`.
- TEMUAN Remotive (4 Des): API publik MENGABAIKAN category/search/limit dan selalu mengembalikan 15 lowongan
  acak yang sama (kebanyakan non-data, AS/Eropa). Dibiarkan aktif (1 request/hari, filter menolak semua);
  matikan dengan REMOTIVE_ENABLED=false bila mengganggu. Sumber nyata = email alert (+ Jooble bila ada key).

## 11f. K-09 fase A: ekspor CSV lewat chat (dikerjakan 7 Des 2026; tanpa migrasi)
- Rencana lengkap K-09 (dashboard web 3 modul, login tautan bot + sandi, sesi 30 hari, migrasi 0007 `web_sessions` +
  `web_login_attempts`, fase B1 Keuangan, B2 To-Do, B3 Lowongan, hanya baca, refresh manual) ada di catatan sesi
  `rencana-k09-dashboard-v2.md`; keputusan pengguna di bagian "0b" berkas itu. Fase A = langkah pertamanya.
- Perintah (pola KODE, tanpa LLM, `app/finance/export.py::parse_export_command`; hanya pesan <= 9 kata yang SEMUA katanya dikenal, jadi
  "ekspor laporan ke bos besok" tetap tugas): "ekspor csv" (transaksi siklus ini), "ekspor csv siklus lalu", "ekspor csv semua",
  "ekspor csv termasuk dihapus" (transaksi yang sudah dihapus ikut, kolom `dihapus_wib` terisi, tidak masuk total caption),
  "ekspor csv tugas", "ekspor csv lowongan". Di `handler.py` dicek SEBELUM `respond()` (respond tidak berubah); hanya pemilik.
- Format: UTF-8 BOM, pemisah TITIK KOMA (`;`), CRLF, nominal bilangan bulat rupiah, tanggal ISO WIB, jam WIB `YYYY-MM-DD HH:MM:SS`.
  Sel teks yang diawali `= + - @ tab CR` diberi awalan `'` (CSV injection). Maks. 20.000 baris (dipotong + catatan di caption).
  Keuangan: `id;tanggal;jenis;kategori;deskripsi;nominal;jenis_pemasukan;alokasi_tambahan;siklus_mulai;dicatat_wib;dihapus_wib`.
  Tugas: `id;judul;status;prioritas;tanggal;jam_wib;berulang;seri_id;dibuat_wib;selesai_wib` (tanpa yang dibatalkan, kecuali opsi dihapus).
  Lowongan: `id;sumber;judul;perusahaan;lokasi;mode;gaji;skor;status;tahap;alasan_filter;tanggal_posting;ditemukan_wib;url` (tautan
  bersih, tanpa isi email). Tanpa siklus berjalan, "ekspor csv" mengirim semua transaksi dan caption menyebutnya.
- Hanya MEMBACA: tidak ada action_log, tidak ada undo. Intent log `export_csv`.
- `MessagingAdapter.send_document(recipient_id, filename, data, caption)` baru (Telegram `sendDocument` multipart, bot maks. 50 MB, caption
  dipotong 1024). `TelegramAdapter.call(..., files=...)` memakai coba ulang 429 yang sama; error tanpa token.
- Tes: `tests/test_export.py` (pengenal, isi CSV, batas siklus inklusif, dihapus, injeksi, tugas, lowongan, potongan baris, lewat
  webhook, pemilik saja, error kirim) + 3 tes `send_document` di `tests/test_telegram_adapter.py`; `FakeTelegram` kini membaca multipart
  (`docs()`).

## 11g. K-09 fase B1: dashboard web, Beranda + Keuangan (dikerjakan 7 Des 2026)
- Keputusan pengguna: dashboard permanen untuk 3 modul; membaca database yang sama dengan bot (tanpa sinkronisasi); HANYA BACA
  (ubah data tetap lewat bot); login tautan dari bot DAN sandi; sesi 30 hari; muat ulang manual (tanpa auto-refresh, agar Neon
  Free 100 CU-jam tidak habis); urutan Keuangan (B1), To-Do (B2), Lowongan (B3).
- Migrasi `0007_web`: `web_sessions` (hash SHA-256 tautan/sesi, kedaluwarsa, user agent dipotong 120, revoked_at) dan
  `web_login_attempts` (percobaan sandi gagal). Aditif. Dev sudah dimigrasi; PRODUKSI dijalankan pengguna sebelum push.
- Rute `app/web/routes.py` (prefix `/dashboard`): beranda, `/keuangan?c=<id>`, `/akun` (unduh CSV 3 modul + daftar perangkat),
  `/export.csv`, `/login` (sandi), `/masuk/<token>` (tautan), `/logout`, `/akun/cabut`, `/akun/keluar-semua`.
- Tautan: bot "dashboard" -> token 256 bit, sekali pakai, 10 menit; GET hanya menampilkan tombol (pratinjau Telegram tidak
  menghabiskannya), POST menukarnya jadi cookie `dash_sid` (HttpOnly, Secure, SameSite=Lax, Path=/dashboard, 30 hari sliding,
  maks. 5 perangkat). "keluar semua dashboard" mencabut semua. `message_log` menyimpan "[tautan dashboard dikirim]", bukan tautannya.
- Sandi: `DASHBOARD_PASSWORD_HASH` (scrypt, dibuat `scripts/make_dashboard_hash.py`, minimal 12 karakter; kosong = login sandi
  404). > 5 gagal dalam 15 menit = login sandi dikunci untuk semua (tautan bot tetap bisa).
- Keamanan: CSP `default-src 'none'` (tanpa JavaScript/CDN), no-store, noindex, semua teks di-escape, POST memeriksa Origin,
  format token/cookie dicek sebelum menyentuh DB, `DASHBOARD_ENABLED=false` mematikan semua rute.
- Tampilan: `layout.py` (CSS terang/gelap, mobile-first), `charts.py` (SVG/HTML murni: meter anggaran, kolom harian, kumulatif vs
  jalur anggaran, banding siklus, alokasi uang), satu berkas per halaman di `app/web/modules/`. Angka keuangan di
  `app/finance/report_data.py` (grafik hanya kategori variabel; jatah harian dari `compute_status`). Tiap grafik punya angka
  teks/tabel. Navigasi To-Do dan Lowongan masih abu-abu (B2/B3).
- Tampilan diperiksa dengan data contoh di Edge headless (terang dan gelap, lebar 390 px). BELUM dicoba di HP sungguhan atau
  peramban dalam Telegram (cookie dan unduhan CSV di sana belum diverifikasi).
- Tes: `tests/test_web_auth.py`, `tests/test_web.py`, `tests/test_charts.py`, `tests/test_report_data.py`.

## 11h. K-09 fase B2: halaman To-Do di dashboard (dikerjakan 7 Des 2026; tanpa migrasi)
- Rute `/dashboard/tugas` (`app/web/modules/tasks.py`, data `app/tasks/report_data.py`); hanya baca. Beranda menautkannya.
- Isi: kartu ringkas (hari ini, 7 hari ke depan, terlewat, % tepat waktu), daftar terlewat <= 7 hari (+ jumlah yang lebih lama,
  sesuai T-07), agenda hari ini + 7 hari, tanpa tanggal (maks. 20), beban per hari (Senin pekan ini s.d. Minggu depan), per minggu
  (maks. 8): tepat waktu / telat / lewat belum selesai / belum jatuh tempo, tugas berulang, komposisi prioritas, unduh CSV tugas.
- Beda dari rencana: grafik "selesai vs dibuat" diganti hitungan per TANGGAL JATUH TEMPO, karena tugas berulang dibuat di muka
  (14/8/6 kejadian) sehingga "dibuat per minggu" menyesatkan. Tepat waktu = tanggal selesai (WIB) <= tanggal jatuh tempo; ini
  dasar baseline metrik PRD "tugas terlewat turun 50%". Tugas 'cancelled' tidak dihitung.
- Tes: `tests/test_web_tasks.py`. Tampilan dicek dengan data contoh (lebar 390 px); belum di HP.

## 11i. K-09 fase B3: halaman Lowongan di dashboard (dikerjakan 7 Des 2026; tanpa migrasi). K-09 selesai.
- Rute `/dashboard/lowongan?hari=7|30|0` (`app/web/modules/jobs.py`, data `app/jobs/report_data.py`); hanya baca.
- Isi: kartu ringkas, lowongan skor 70+ yang belum ditindaklanjuti (14 hari, maks. 10, dengan #id untuk dibalas di bot), papan
  lamaran (wawancara/dilamar/disimpan/ditolak, maks. 50, dengan tenggat/jadwal dari to-do J-10 lewat `tasks.notes` = tautan
  bersih), corong (periode dipilih), temuan 14 hari per sumber (3 terbanyak + lainnya), sebaran skor, alasan filter teratas,
  kondisi sumber (`job_runs`, `job_emails`, antrean skor, error `tick:jobs*` 24 jam), unduh CSV.
- Corong memakai status TERAKHIR (riwayat status tidak disimpan), jadi lamaran yang ditolak tetap dihitung "dilamar".
- Keamanan: teks lowongan (berasal dari pihak ketiga) di-escape; tautan hanya http/https lewat `clean_url`,
  `rel="noopener noreferrer"`; isi email dan CV tidak ditampilkan.
- Tes: `tests/test_web_jobs.py`. Tampilan dicek dengan data contoh (lebar 390 px); belum di HP.
- Sisa K-09 (opsional, belum diminta): aksi tulis dari web (lewat service + action_log + CSRF).

## 11j. Tampilan dashboard dirancang ulang (7 Des 2026; permintaan pengguna "lebih modern dan enak dilihat")
- Tetap tanpa JavaScript/CDN/font luar. Sistem desain ada di `app/web/layout.py` (token warna terang/gelap, komponen `hero`,
  `card`, `tile`, `item`, `pill`, `columns`, ikon SVG inline). Menu di bawah berikon (HP) atau sidebar (>= 900 px), tombol
  "Segarkan", dua kolom di layar lebar, kartu "Ritme siklus" (waktu berjalan vs anggaran terpakai) dan sapaan di Beranda.
- Halaman baru cukup memakai komponen itu; jangan menulis CSS per halaman.
- Tema: bawaan mengikuti perangkat; tombol matahari/bulan di bar atas dan pilihan Terang/Gelap/Ikuti HP di halaman Akun
  (`GET /dashboard/tema/<terang|gelap|otomatis>` menyimpan cookie `dash_theme` 1 tahun; tanpa login, hanya preferensi tampilan;
  kembali ke halaman asal hanya bila Referer-nya halaman dashboard sendiri).

## 11k. Cadangan mingguan, laporan error, tes lokal (9 Des 2026; tanpa migrasi)
- Cadangan: Minggu sejak 19.00 (setelah rekap) bot mengirim CSV transaksi (semua, tanpa yang dihapus) dan tugas
  lewat `send_document`. Satu baris `outbound_queue` per berkas (`backup:<modul>:<tgl>`, dicoba s.d. 2 hari),
  dikirim paling akhir agar kegagalannya tidak menahan pesan lain. Modul tanpa data dilewati. Lowongan tidak ikut.
  Isi berkas keuangan berada di chat Telegram (bukan E2E), sama seperti perintah "ekspor csv".
- Ringkasan pagi menambah satu baris bila ada `error_log` 24 jam terakhir: nama bagian + jumlah saja (isi error
  tidak dikirim). Error LLM sesekali diabaikan (< 5, karena bot jatuh ke pola kode). Keterbatasan: bila tick mati
  total, tidak ada pesan sama sekali (ringkasan pagi yang tidak datang = tanda bahaya).
- Tes: `scripts/test_local.ps1` memakai PostgreSQL lokal (binari di `%USERPROFILE%\pgsql-test`).

## 11l. Voice note (F-06, 9 Des 2026; tanpa migrasi)
- Prioritas 3 (keputusan pengguna 9 Des): urutan voice note -> scan struk (TOTAL saja per struk, konfirmasi dulu)
  -> dashboard interaktif (filter/pencarian + grafik bisa disentuh; TIDAK termasuk ubah data dari web).
- Voice note pemilik (<= 2 menit, <= 5 MB) ditranskripsi Groq `whisper-large-v3-turbo` (`language=id`), dirapikan
  KODE (`app/spoken.py`: kata bilangan uang/jam/tanggal -> angka), lalu diproses seperti pesan ketikan. Balasan
  diawali "Kedengarannya: ..." agar salah dengar ketahuan; transaksi langsung dicatat dan bisa di-"undo".
- Audio tidak disimpan; teks hasil transkripsi disimpan di `message_log`. Tanpa `GROQ_API_KEY` fitur mati.
- Kuota (docs Groq, tabel batas tidak berlabel jelas free/developer): ~20 permintaan/menit, 2.000/hari.
- Akurasi dengan suara asli BELUM diuji (hanya tes dengan transkripsi tiruan).

## 11m. Scan struk (K-10, 9 Des 2026; tanpa migrasi)
- Foto (atau gambar sebagai file, <= 3 MB) dibaca Groq `qwen/qwen3.8-27b` (PREVIEW; ganti lewat `VISION_MODEL`).
  Satu struk = satu pengeluaran (total). Bot menampilkan hasil dulu; disimpan hanya setelah "ya". Balasan
  nominal ("45rb") atau kategori ("makan") mengoreksi; pesan lain membatalkan; kedaluwarsa 30 menit (pending).
- Kode memvalidasi total (`parse_amount`) dan tanggal (maks. 31 hari ke belakang, selain itu hari ini).
  Keterangan foto (caption) menang untuk deskripsi dan kategori. Foto tidak disimpan.
- Nominal struk dibaca `parsing.parse_money` (bukan daftar format): pemisah dibaca dari POLA angkanya (titik/koma +
  tepat 3 digit = ribuan, + 1-2 digit = sen; "18.000", "18,000.00", "Rp 18.000,-", "18 000", "1.234.567,50", "18rb"),
  sen dibulatkan, yang meragukan ("1.234,567", "18.000 50.000", kata di dalamnya) ditolak. Model juga melaporkan
  mata uang; selain IDR/Rp bot menolak mencatat (tidak ada konversi). Koreksi total dari pengguna memakai pembaca yang sama.
  Kasus nyata: bukti QRIS BCA menulis "IDR 18,000.00" dan sempat ditolak (9 Des).
- Uji nyata 9 Des dengan struk SINTETIS: total, tanggal, kategori benar (~2 detik). Struk asli: lihat status.

## 11n. Dashboard interaktif (9 Des 2026; tanpa migrasi, tetap tanpa JavaScript dan hanya baca)
- Halaman cari & saring (form GET): `/dashboard/keuangan/cari` (kata kunci, tanggal, kategori, jenis, urutan,
  variabel saja; total keluar/masuk), `/dashboard/tugas/cari` (kata kunci, status, tanggal),
  `/dashboard/lowongan/cari` (kata kunci, status, skor, tanggal ditemukan; yang ditolak filter disembunyikan
  kecuali diminta). 50 baris per halaman. Nilai URL dibersihkan di `app/web/search_data.py`.
- Grafik bisa diketuk = tautan biasa ke halaman cari yang sudah tersaring (anggaran per kategori, harian,
  beban dan ketepatan tugas, sebaran skor, alasan ditolak; perbandingan siklus -> halaman siklus itu). CSP tidak
  berubah. Tampilan dicek lebar 390 px dengan data contoh; belum di HP sungguhan.

## 11o. Perbaikan to-do dari kejadian nyata (9 Des 2026; tanpa migrasi, tanpa ubah prompt/tool LLM)
- Tugas berjudul angka ("2") kini bisa dicari/dihapus/diselesaikan (kata 1 karakter yang angka tidak lagi dibuang);
  judul yang persis sama menang atas yang hanya mengandung; penanda daftar bot "(tanpa tanggal)" dipahami.
- Jawaban atas "Ada N tugas yang cocok" boleh banyak nomor: "2 dan 3", "1,3", "semua" (`tasks.service.parse_picks`);
  nomor di luar daftar membatalkan pertanyaan. Satu "undo" membatalkan semuanya.
- Judul tanpa satu huruf pun (mis. "2") tidak dicatat sebagai tugas (`agent._add_task`).
- Aksi baru `note`: "untuk tugas X tambahkan link/catatan: ..." atau "tambahkan catatan ... ke tugas X" menempel ke tugas
  yang ADA (dikenali kode sebelum LLM: `tasks.parsing.match_task_note`, `tasks.service.note_route`), ditambahkan di bawah
  catatan lama (maks. 1.000 karakter), bisa di-undo. Dulu permintaan ini membuat tugas baru yang kembar.
- Tes: `tests/test_task_fixes.py`.

## 11p. Lampiran tugas: link, foto, berkas (9 Des 2026; migrasi `0009_task_attachments`, aditif)
- Penyimpanan: HANYA penanda `file_id` Telegram + nama/jenis/ukuran di `task_attachments` (FK ke tasks, cascade). Isi berkas
  tidak disimpan (Vercel tanpa disk tetap, Neon Free 1 GB). Bot mengirim ulang dengan `sendPhoto/sendDocument(file_id)`;
  dashboard mengambil lewat `getFile`. Asumsi: file_id tetap berlaku selama berkas ada di Telegram (belum diuji berbulan-bulan).
  Link/catatan tetap di `tasks.notes`.
- Melampirkan: kirim foto/berkas dengan keterangan "untuk tugas <judul>" / "lampirkan ke tugas ..." / "tugas: ..."
  (`tasks.parsing.match_attach_caption`). Beberapa tugas cocok -> ditanya nomor (boleh banyak). Tanpa keterangan: foto =
  struk (bila model bilang bukan struk, ditawarkan sebagai lampiran), PDF = CV, berkas lain (Word/Excel/...) = bot tanya
  "mau dilampirkan ke tugas yang mana?" (pending `task_attach`, pesan lain yang bukan judul tugas membatalkannya).
  Berkas yang sama tidak dilampirkan dua kali; semua bisa di-undo (`action_log` entity `task_attachment`).
- Jawaban bot: tiap tugas di daftar (hari ini, besok, tanggal, minggu, belum selesai) memuat `🔗 link`, `📝 catatan`, `📎 nama
  (ukuran)`; berkasnya dikirim ulang setelah teks (maks. 5, sisanya diberi tahu). Perintah "lampiran <judul>" mengirim semua
  (maks. 10). Pengingat dan ringkasan pagi memuat link/catatan/nama berkas (berkas tidak dikirim ulang). Antrean berkas
  lewat ContextVar `tasks.attachments` (di-reset tiap pesan).
- Dashboard: halaman To-Do dan pencarian tugas menampilkan link (hanya http/https, rel noopener), catatan, kartu berkas, foto kecil
  (maks. 6 per halaman). `/dashboard/lampiran/<id>` (butuh sesi) mengambil dari Telegram, batas 4 MB (batas respons Vercel
  ~4,5 MB; belum diverifikasi ke dokumentasi): foto tampil di tempat, selain itu dipaksa unduh (octet-stream, CSP sandbox).
  CSP `img-src` kini `'self' data:`.
- Perbaikan sampingan: "tugas hari ini/besok/minggu ini/yang belum selesai" tanpa LLM (Groq penuh) kini dikenali kode
  (`bare_task_query`); sebelumnya dibalas "Tugasnya apa?" atau dianggap "selesai".
- Tes: `tests/test_attachments.py`, `tests/test_task_fixes.py`.

## 11q. Dashboard mengikuti rancangan "UI dashboard Moderen" (9 Des 2026; tanpa migrasi, tetap tanpa JavaScript)
Referensi: folder `UI dashboard Moderen/` di luar repo (5 halaman HTML hasil Stitch: beranda, analytics, riwayat
transaksi, to-do, lowongan). Yang diambil: latar krem hangat, panel pastel (butter/mint/peach/lavender/rose) dengan
kobalt sebagai warna utama, kotak putih di dalam panel, sudut sangat bulat, navigasi pil di atas (HP: bar bawah),
angka KPI besar, stiker miring, kotak cari + pil segmen, ikon SVG inline. Mode gelap = pastel yang diredam
(charcoal hangat `#17171c`, bukan hitam) dengan token yang sama; terang/gelap/ikuti HP tetap lewat `data-theme`.
- `app/web/layout.py` ditulis ulang: token `_LIGHT`/`_DARK` harus berisi nama variabel yang sama (ada tes);
  komponen baru `panel`, `card_head`, `sticker`, `lead_icon`, `searchbar`; `card(..., panel_tone=, sticker_html=,
  aside=)`, `tile(..., tone=)`, `hero(..., flat=)`, `heading(..., badge_html)`, `columns(..., "r57"/"r75"/"tall")`,
  `more(..., solid=)`. Panel pastel = kelas `p-<warna>`; nilai tak dikenal jatuh ke putih.
- Halaman baru `/dashboard/analitik?hari=` (`app/web/modules/analytics.py`): KPI (tepat waktu, tugas aktif, lowongan
  skor 70+, tagihan) + grafik mingguan to-do + corong lowongan; memakai kembali `task_data`, `job_data`, `bill_lines`.
  Tidak masuk menu (tetap 5 tab); dibuka dari tombol di Beranda.
- Font (11 Des, disetujui pengguna): Fredoka (judul, angka) dan Noto Sans (isi), subset latin dari Google Fonts,
  disimpan di `app/web/static/fonts/` (OFL) dan disajikan `/dashboard/font/<nama>` tanpa login dengan cache 1 tahun;
  CSP ditambah `font-src 'self'`. Nama berkas berversi (-v1): ganti nama bila isinya berubah.
- Skala huruf (11 Des): isi 16px, sekunder 14px, terkecil 13px (rem); huruf sumbu grafik diperbesar di HP.
- Daftar transaksi: ikon jenis (pemasukan/pengeluaran) dan nominal pengeluaran berawalan "-".
- Interaktivitas referensi (filter/tab via JS) diganti tautan/form GET yang sudah ada (halaman cari).

## 11r. Skor lowongan diperketat (9 Des 2026; tanpa migrasi, prompt skor berubah)
Keluhan: 23 dari 24 lowongan dapat skor 70+. Penyebab: prompt tanpa patokan, model kecil murah hati, dan hanya 450
karakter deskripsi yang dilihat. Perbaikan di `app/jobs/score.py`:
- `cap_components`: nilai tiap komponen dari LLM dipotong kode menurut bukti di teks yang sama dengan yang dilihat LLM
  (judul + potongan deskripsi). Skill: 0/1/2/3+ skill kandidat tertulis -> maks 8/14/22/30 (Power BI/Looker/Tableau
  setara). Peran: judul memuat posisi target 30, pola peran data 24, lain 12. Level: butuh 3+ tahun 6, junior/0-2 tahun
  tertulis 20, tidak disebut 14. Lokasi: cocok preferensi 15, tanpa info/"Indonesia" saja 8, tidak cocok 6.
  Aktif hanya bila `parse_scores` diberi `known` + `profile` (jalur `score_with_llm`).
- Prompt `SCORE_SYSTEM` diberi skala ketat + perintah menyebut kekurangan di alasan.
- `matched_skills` dipakai bersama oleh skor kode (cadangan) dan batas bukti. Ambang SEND_MIN/KEEP_MIN tidak berubah.
- Akibatnya skor lowongan lama tidak dihitung ulang; hanya yang dinilai sesudah deploy. Lowongan dari email yang
  hanya memuat judul/perusahaan/lokasi kini paling tinggi sekitar 67-72.
- Diuji dengan LLM sungguhan (contoh sintetis): 94 / 70 / 0 / 0 untuk analis junior, ilmuwan data, insinyur data,
  staf administrasi.

## 11q. Tinjauan malam 22.00 dan daftar tugas lewat di ringkasan pagi (9 Des 2026; tanpa migrasi)
- Latar: pengguna ingin pengingat harian muncul sebagai notifikasi pop-up di HP dan laptop. Popup dibuat oleh aplikasi Telegram
  (bot hanya mengirim pesan biasa, tanpa `disable_notification`), jadi bagian server hanya memastikan pesannya ADA dan tepat waktu.
- `queue_night_review` (kind `night`, `important=True`): masuk antrean sejak 21.45, jatuh tempo 22.00, dikirim lebih awal
  seperti pengingat (`REMINDER_EARLY`), jadi tiba di tick ~21.58 (tick terakhir cron `*/15 5-21`; cron TIDAK diubah). Tick telat dari
  pemicu lain masih boleh mengirim s.d. 23.30 (menembus jam tenang karena penting). Isi disusun saat kirim (`night_text`):
  tugas hari ini yang belum selesai (+ link/berkas) dan tugas 1-7 hari lalu yang belum selesai; semua beres = tidak ada pesan
  (baris `expired`). Pengingat catat pengeluaran 21.00 tidak berubah.
- Ringkasan pagi kini menyebut JUDUL tugas yang lewat (maks. 5, + "…dan N lagi"), bukan hanya jumlahnya (`overdue_lines`).
- Pratinjau besok: tinjauan malam menutup dengan "📅 Besok (...)": tugas open besok (maks. 5 + "…dan N lagi"). Pesan tetap dikirim
  bila hari ini beres tetapi besok ada tugas; kosong semua = tidak dikirim.
- Pengingat kedua (`reminder2:<task>:<due_at>`, kind `reminder`, teks "🔔 Tinggal N menit: ..."): ~10 menit sebelum jam tugas, tiba di
  tick terdekat (dalam praktik 10-17 menit sebelumnya). Syarat: pengingat pertama minimal 25 menit sebelum jam tugas
  (`remind_before_min` >= 25), tugas sudah dicatat sebelum `jam - 25 menit` (tugas dadakan cukup satu pengingat), jamnya bukan di
  jam tanpa tick (malam), tugas belum lewat jamnya. Tugas dipindah/selesai/dihapus = kedaluwarsa (kunci memuat due_at).
- Tes: `tests/test_night_review.py`; `test_pengingat_tugas_sekali` di `test_sprint4.py` diubah (kini ada pengingat kedua).
- 10 Des: ringkasan pagi selalu tiba 05.13 (tick pertama). Cron diubah `*/15 5-21` -> `*/15 4-21` (+4 tick/hari, perkiraan
  +3 CU-jam Neon/bulan), jendela tahan berakhir 04.45, dan `EARLY_KINDS` (termasuk `morning`, tagihan, cek gaji, laporan siklus)
  boleh dikirim 15 menit lebih awal, jadi ringkasan tiba ~04.58. Menggantikan angka `5-21` dan "05.00-05.15" di bagian 5.

## 11r. Digest lowongan: batas 60 dan pesan "belum ada" (15 Des 2026; tanpa migrasi)
- Temuan: digest berhenti sejak 11 Des karena skor diperketat (5c724ed, 10 Des): lowongan baru tertinggi 68, tidak ada yang 70+.
  Pengambilan dan penilaian tetap jalan (bukan bug).
- `score.DIGEST_MIN = 60` dipakai `build_digest` dan hitungan "menunggu" di `digest_view`. `SEND_MIN = 70` tetap dasar angka dashboard
  ("Skor 70+", corong, "Cocok menunggu") dan batas atas "lowongan lain" (50-69 yang BELUM dikirim; yang sudah masuk digest hilang dari daftar itu).
  Jadi dashboard "70+" bisa lebih sedikit dari isi digest; sengaja, label dashboard tidak diubah.
- Hari tanpa lowongan cocok (Senin-Sabtu, sejak 08.00): satu pesan "Belum ada lowongan baru yang cocok. 24 jam terakhir: N dinilai,
  skor tertinggi X (batas kirim 60); M disaring" (`service.no_match_text`, kind `job_digest_none`, kunci `job_digest_none:<tgl>`,
  terpisah dari `job_digest:<tgl>` sehingga digest siang tetap bisa menyusul). Hanya bila `job_runs` tidak kosong (pengambilan pernah jalan).
- Tes: `tests/test_sprint5.py` (batas 60, pesan sekali sehari, tidak menghalangi digest siang, tidak di hari Minggu).

## 11s. Koreksi pos pengeluaran dan sarapan (17 Des 2026; tanpa migrasi, tanpa ubah prompt/tool LLM)
- Kejadian nyata: "untuk yang beli bubur ayam 10k itu dimasukkan ke uang makan&minum" menjadi pengeluaran BARU (dobel).
- `finance.parsing.match_category_fix` + `agent.category_fix_route` (sebelum LLM): kalimat pemindahan pos yang menunjuk catatan
  lama ("yang"/"itu"/"tadi"/nomor) mengubah kategori catatan itu (bisa di-undo). Tanpa penunjuk ("beli nasi 10k masukin ke makan")
  tetap catatan baru. Kata pos dibatasi: makan(&minum), lain-lain/lainnya, jajan, kos, tabungan. Nomor -> petunjuk menyebut nama.
- `is_main_meal`: sarapan/sahur/makan masuk Makan & Minum walau LLM memilih lain; kata Lain-lain (jajan, kopi, es, sabun, ...)
  di deskripsi tetap Lain-lain.
- Tes: `tests/test_category_fix.py`.

## 11t. Kode unik pencatatan (permintaan pengguna 17 Des 2026; tanpa migrasi, tanpa ubah prompt/tool LLM)
- `@TODO` (tugas), `@KOSAN`, `@MKNMM` (Makan & Minum), `@TBG` (Tabungan), `@LAIN`. Opsional; tanpa kode perilaku lama.
  Perintah "kode unik" menampilkan daftar; kode salah ketik (mis. @MAKAN) tidak mencatat apa pun dan menampilkan daftar.
- `app/codes.py` + `agent.code_route` (sebelum LLM, LLM tidak dipanggil): kode berlaku untuk teks di depannya, jadi satu pesan
  boleh campuran; `@TODO` menang walau ada nominal; "yang X @MKNMM" = pindah pos (bukan catatan baru); tanpa nominal = ditanya;
  pemasukan (gaji/kiriman) tetap lewat jalur biasa. Keterangan foto struk berkode menentukan kategorinya.
- Sampingan (bug lama di `app/when.py`): "besok pagi jam 05.00" terbaca 08.00; jam yang disebut kini menang atas jam bawaan bagian
  hari, dan "pagi/sore/malam jam N" memakai bagian harinya.
- Tes: `tests/test_codes.py`.

## 11u. Kartu uang dan kartu per pos di halaman Keuangan (permintaan pengguna 17 Des 2026; tanpa migrasi)
- Paling atas: "Uang saat ini" = semua pemasukan siklus - pengeluaran Kos/Makan/Lain-lain (tabungan tetap uang sendiri, disebut di
  catatan); kotak pemasukan, terpakai, ditabung, "belum masuk pos" (pemasukan - jumlah anggaran pos, bila > 0).
- Satu kartu per pos (urutan Makan, Kos, Tabungan, Lain-lain): sisa/terkumpul, batang pemakaian, 5 pemakaian terbaru, dan
  "Lihat semua (N)" ke halaman cari tersaring. Data `report_data.FinanceData.pos`; kartu lama di bawahnya tidak diubah.
- Tes: `tests/test_web_money.py`.

## 11v. Utang ke tabungan sendiri (permintaan pengguna 17 Des 2026; migrasi `0010_savings_loan`)
- Sumber utang: (1) `@PINJAM` -> transaksi `type='loan'` (tanpa kategori, jadi TIDAK memotong jatah harian/anggaran pos);
  "yang X @PINJAM" mengubah pengeluaran yang sudah tercatat; (2) Lain-lain lewat anggaran per siklus (dihitung dari
  `cycle_budgets`, tidak disimpan). Berkurang lewat `type='repay'`: "bayar utang 100rb" / "lunasi utang" (hanya kalimat persis;
  "bayar utang Budi 50rb" tetap pengeluaran biasa). Bayaran menutup yang paling lama dulu; tidak bisa lebih dari sisa.
- Utang siklus berjalan jatuh tempo di siklus berikutnya; tidak ada pemotongan otomatis (pengguna yang membayar).
- Tampil: balasan bot, perintah "utang", status anggaran, ringkasan pagi, pesan awal siklus, Beranda dan Keuangan dashboard.
  "Uang saat ini" berkurang oleh yang dipinjam (bukan oleh pembayaran utang, itu pindah ke tabungan sendiri).
  Kartu pos Tabungan tetap hanya setoran siklus itu. Laporan siklus dan "bulan ini habis buat apa" belum memuat pinjaman.
- `app/finance/debt.py`, `agent.debt_route`, tes `tests/test_debt.py`.

## 11w. Pemasukan tambahan langsung ke satu pos (17 Des 2026; tanpa migrasi)
- "dapet fee 200rb @MKNMM" (juga @LAIN, @KOSAN): pemasukan `extra` dengan `category_id` pos dan `extra_alloc='pos'`; anggaran
  pos itu naik HANYA di siklus tsb (`service.pos_income`, dipakai status, snapshot, dashboard, dan hitungan utang). Tidak ditanya
  "masuk ke mana". `@TBG`: `extra_alloc='tabung'` + setoran otomatis ke Tabungan, target tidak berubah.
- Dikenali hanya bila kalimat diawali dapet/dapat/terima/fee/honor/bonus/thr/pemasukan/uang masuk/uang tambahan/tambah uang|jatah;
  "gaji/gajian" tetap jalur gaji; "bayar kos bulanan @KOSAN" tetap pengeluaran. Tanpa kode, perilaku lama.
- Tes: `tests/test_pos_income.py`.

## 11x. Target tabungan bisa diubah per siklus (17 Des 2026; tanpa migrasi)
- Keputusan pengguna: tabungan tidak selalu 2 juta. "target tabungan 1,5jt" (opsional "@MKNMM" dst.) mengubah target dan anggaran
  Tabungan HANYA siklus berjalan; selisihnya pindah ke / diambil dari satu pos (bawaan Lain-lain), tidak boleh membuat pos minus.
  Siklus berikutnya kembali ke anggaran bulanan (2.000.000). Bisa di-undo (`action_log` entity `cycle_target`).
- "anggaran tabungan jadi X" (permanen) kini juga menggeser target siklus berjalan (dulu target tetap 2 juta).
- Menabung berapa saja tetap bisa dicatat kapan pun. Tes: `tests/test_saving_target.py`.

## 11y. Saldo tabungan (17 Des 2026; tanpa migrasi)
- Saldo = saldo awal + semua setoran pos Tabungan + pemasukan yang dijawab "tabungan" - (pinjaman + Lain-lain lewat anggaran)
  + utang dibayar (`finance.debt.saving_balance`). Bisa minus bila pinjaman melebihi yang tercatat.
- "saldo tabungan" (rincian), "saldo tabungan awal 5jt" (settings `saving_opening`, bisa di-undo). Balasan setor/pinjam/bayar
  memuat saldo. Kartu Tabungan di Keuangan: angka utama = saldo, catatan "Setoran bulan ini X dari target Y", daftar keluar-masuk.
- Tes: `tests/test_saving_balance.py`.

## 11z. Pindah tabungan ke pos dan batas minimal tabungan (17 Des 2026; tanpa migrasi)
- "300rb @PINDAH @LAIN" (tanpa pos = Lain-lain) atau "ambil 300rb dari tabungan buat makan": transaksi `loan` BERKATEGORI pos.
  Anggaran pos naik siklus itu saja, saldo tabungan turun, masuk utang. "Uang saat ini" tidak berubah (hanya pindah tempat).
  Pindahan ke pos yang sudah lewat anggaran menutup kelebihannya (tidak jadi utang dobel).
- Tabungan sebulan: bebas, batas ambang 1.000.000 (`SAVING_MIN`), ideal = anggaran pos (2.000.000). `cycle_target('min')`
  = min(1 juta, ideal) untuk semua siklus. Balasan setor, kartu Keuangan, rekap, dan ringkasan pagi 7 hari terakhir siklus
  (bila di bawah minimal) menampilkannya. Tes: `tests/test_move_saving.py`.

## 11aa. Jatah harian hanya makan, tetap Rp50.000 (17 Des 2026; tanpa migrasi)
- Keputusan pengguna (menggantikan "(Makan + Lain-lain) / sisa hari" di 3b): jatah harian = angka tetap 50.000 untuk makan saja
  (setting `daily_allowance`, "jatah harian 60rb", bisa di-undo). Lain-lain fleksibel: tanpa jatah harian dan tanpa peringatan
  laju/"per hari". Jatah tidak menyusut bila kemarin boros. `flex_budget` (Makan + Lain-lain) tetap dipakai untuk "sisa anggaran
  fleksibel". 31 x 50.000 = 1.550.000, lebih 50.000 dari pos Makan 1.500.000 (anggaran pos tidak diubah).
- Tes: `tests/test_daily_allowance.py`.

## 11bb. Dashboard bisa dipasang sebagai aplikasi (17 Des 2026; tanpa migrasi)
- Manifest + ikon "Asisten" di `/dashboard/app/<nama>` (tanpa login, daftar putih; `app/web/static/icons`, dirender dari SVG ikon
  `logo` lewat Edge headless). Head halaman menautkan manifest dan apple-touch-icon; CSP menambah `manifest-src 'self'`.
- Pasang: Chrome (laptop) menu -> Cast, save, and share -> Install page as app; Android Chrome "Tambahkan ke layar utama"; iPhone
  Safari Bagikan -> Add to Home Screen. Bukan widget berisi angka, hanya jendela aplikasi. Tes: `tests/test_web_app.py`.

## 11cc. Sematkan tugas penting (21 Des 2026; migrasi `0011_task_pin`, aditif)
- Kolom `tasks.pinned_at`. Perintah (tanpa LLM): "sematkan/pin <judul>", "lepas pin <judul>", "pin" (daftar); kode `@PIN`
  ("tagih deposit kos @PIN" membuat tugas, bertanggal atau tidak, langsung disematkan; "yang X @PIN" menyematkan yang ada).
  Beberapa yang cocok -> ditanya nomor (aksi `pin`/`unpin` lewat `update_task`, bisa di-undo).
- Pengingat ekstra: bagian "📌 Disematkan (N)" paling atas di ringkasan pagi dan paling bawah di tinjauan malam (tinjauan malam
  kini terkirim tiap hari selama ada sematan), plus kartu "Disematkan" di Beranda dan halaman To-Do. Hilang otomatis saat selesai/dihapus.
- Ikon hint "tanpa tanggal" diganti 🗂️ supaya 📌 khusus sematan.
- Temuan: tanpa kode dan tanpa LLM, "Tagih deposit kos ..." terbaca pengeluaran (kata "kos"); pakai @TODO/@PIN.
- Tes lama `test_sprint4.add_task` kini mengisi `created_at` tiruan (jam sistem asli sudah melewati tanggal tes).
- Tes: `tests/test_pin.py`.

## 11dd. Perbaikan salah baca dari log 21 Des 2026 (tanpa migrasi, tanpa ubah prompt/tool LLM)
- Angka di dalam alamat web bukan nominal (`parsing.mask_urls` di `find_amounts`): "ganti link ... conversationId=1006664"
  sempat tercatat pengeluaran Rp1.006.664.
- "ganti/ubah link <tugas> dengan link berikut <url>" (aksi `relink`): menimpa baris link di catatan tugas, catatan lain tetap; bisa di-undo.
- "tugas X selesai" menyelesaikan tugas yang ADA (`agent._DONE_TAIL_RE` di `_add_task`), bukan membuat tugas "X selesai".
- Aksi delete dari LLM diubah jadi ubah jam bila pesan berbunyi "jadi/tambahkan ... jam N" tanpa kata hapus/nggak jadi
  ("batalkan pembayaran grab, tambahkan jamnya jadi jam 09.00" sempat menghapus tugasnya).
- Konfirmasi tugas baru memakai ikon 🔗 untuk link. Tes: `tests/test_link_fixes.py`.

## 11ee. "ayam goreng + nasi 26k" dan "sisa uang bulanan berapa?" (21 Des 2026; tanpa migrasi)
- Satu nominal + "+"/"dan"/"sama" tanpa koma = SATU catatan ("Ayam goreng + nasi"); hasil LLM berupa dua item dengan satu nominal
  digabung juga (`parsing._is_one_item`). Dua nominal atau pemisah koma tetap dipecah.
- `money_route` (sebelum LLM): "sisa uang bulanan/bulan ini berapa", "uang saya berapa" -> `service.money_report`: Uang saat ini
  (sama dengan kartu dashboard), sisa tiap pos, saldo tabungan, utang. Status anggaran umum kini memuat baris "💵 Uang saat ini".
- Tes: `tests/test_money_answers.py`.

## 11ff. Mencatat pengeluaran yang lupa di hari sebelumnya (23 Des 2026; tanpa migrasi)
- Sebab keluhan: parser tanggal keuangan cuma kenal "kemarin"/"tgl N". "22 des"/"22/12" terbaca `when.py` sebagai tahun depan,
  jadi dianggap to-do. Log 23 Des: "tanggal 22 Desember 2026" tercatat dengan nama "Warteg pada Desember 2026".
- `finance/parsing.find_dates` kini juga: "22 des [2026]", "22/12[/2026]", "tanggal 22 Desember", "N hari lalu", "semalam",
  "senin kemarin"/"senin lalu". "1/2", "24/7", "minggu lalu" bukan tanggal.
- Tanpa tahun, tanggal yang menyebut bulan dianggap lampau hanya bila paling lama 62 hari (`BACKDATE_DAYS`); lebih jauh =
  rencana (to-do), mis. "bayar kos 20 jan" di bulan Desember.
- Kata perintah ("catat pengeluaran", "yang lupa dicatat") dan tanggal dibuang dari nama catatan. Satu tanggal lampau berlaku
  untuk semua bagian berkode dalam satu pesan.
- Balasan catatan tanggal mundur menampilkan "📅 Total <tanggal> | Sisa jatah makan hari itu" (bukan "hari ini"), plus
  pemberitahuan bila tanggalnya sebelum siklus berjalan.
- `backdate_route` (sebelum LLM): "catat pengeluaran kemarin" / "lupa catat makan" tanpa nominal -> dijelaskan caranya.
- Tes: `tests/test_backdate.py`.

## 11gg. Nominal susulan untuk perintah berkode, dan pesan "belum ada lowongan" (23 Des 2026; tanpa migrasi)
- "sarapan somay @mknmm" lalu "10K" dulu tercatat "Pengeluaran (Lain-lain)": `code_route` bertanya tanpa menyimpan
  pertanyaan. Sekarang memakai pending `clarify_amount` (yang sudah bernominal tetap langsung tercatat). Kecuali pemasukan
  @TBG tanpa nominal: tetap diminta ketik ulang.
- Jawaban nominal yang memuat kode dan teks lain ("parkir 2rb @LAIN") = perintah baru; "10rb @LAIN" = jawaban, pos ikut kode.
- `no_match_text` hanya menghitung calon yang belum dikirim (syarat sama dengan digest), jadi lowongan kemarin tidak
  muncul lagi sebagai "skor tertinggi" di atas batas kirim.
- Tes: `tests/test_codes.py`, `tests/test_sprint5.py`.

## 11hh. Dari log 24-27 Des (28 Des 2026; tanpa migrasi)
- 27 Des 19.05 balasan hilang (`sendMessage: ConnectError`). `TelegramAdapter._post` mengulang sampai 3x HANYA untuk gagal
  tersambung (ConnectError/ConnectTimeout); gagal sesudah terkirim tidak diulang supaya tidak dobel.
- "Tugas tanggal 24 Desember dihapus" tidak ketemu karena dibaca 2027: pencarian tugas memakai kedua bacaan tanggal
  (ke depan dan ke belakang).
- "@ mknmm" (satu spasi) diterima sebagai kode.
- Tes: `tests/test_log_dec28.py`.

## 11ii. Dari log 28-29 Des (30 Des 2026; tanpa migrasi)
- "Warteg Tj (telur bulet, tahu, bakwan, sayur ) 17k" dipecah per koma. Isi kurung tanpa nominal tidak dipecah
  (`parsing._mask_brackets`); hasil LLM yang memecahnya digabung lagi.
- Jawaban "digabung"/"semua"/"total 17k" saat ditanya nominal menyatukan semua draf pengeluaran jadi satu catatan.
- "daftar KPP Mining" tersimpan "KPP Mining" (kata dibuang LLM): `_keep_verb` mengambilnya lagi dari pesan.
- Tes: `tests/test_log_dec30.py`.

## 11jj. Tampilan "bento hangat" (31 Des 2026; permintaan pengguna, arah A dipilih dari dua contoh; tanpa migrasi)
- Menggantikan gaya panel pastel §11q: kartu putih berbayang di latar krem; warna pastel hanya di kotak ikon. Nama kelas
  `p-butter`, `p-mint`, dst. tetap dipakai.
- Beranda (`web/modules/home.py`): kartu "Uang saat ini" (angka sama dengan Keuangan, `money_now`), lingkaran sisa jatah
  makan (CSS `conic-gradient`), grafik 7 hari (`report_data.recent_spending`, hanya pos variabel), to-do, anggaran per pos,
  lowongan, utang, tagihan. Di HP ketiga modul terlihat di layar pertama. "Disematkan" kini berjudul sendiri di bawah
  tugas hari ini (dulu menimpa daftarnya).
- Tetap tanpa JavaScript/CDN. Batang grafik kontras >= 3:1 terhadap kartu.
- Tes: `tests/test_web_beranda.py`.

## 11kk. Kode yang menempel ke nominal (31 Des 2026; tanpa migrasi)
- "... 15K@mknmm" tidak dikenali (huruf sebelum @ dianggap alamat email), jadi namanya tersimpan dengan "@mknmm" dan
  pesannya jatuh ke LLM (error `tool_use_failed`). Akhiran nominal (k, rb, ribu, jt, juta) sebelum @ kini diterima
  (`codes.CODE_BEFORE`, dipakai juga untuk @PINDAH).
- Tes: `tests/test_log_dec30.py`.

## 12. Yang belum terverifikasi / harus dicek
- Sintaks dan otentikasi Vercel Schedules (beta): https://vercel.com/docs/schedules , /docs/schedules/configuration , /docs/schedules/limits
- Batas fungsi/bandwidth Hobby: https://vercel.com/docs/limits ; Python runtime: https://vercel.com/docs/functions/runtimes/python
- Batas Neon Free dan pemakaian CU-jam: https://neon.com/faqs/free-plan-limits-and-quotas
- Telegram setWebhook dan batas bot: https://core.telegram.org/bots/api#setwebhook , https://core.telegram.org/bots/faq
- Neon: jika error `channel_binding`, hapus `&channel_binding=require` dari string dan pertahankan `sslmode=require`.
- ToS data free tier LLM (Gemini/Groq) sebelum mengirim data keuangan/CV.
- Jooble: apakah id.jooble.org punya API dan cakupan Indonesia (https://jooble.org/api/about). Remotive: https://github.com/remotive-com/remote-jobs-api
- Gmail App Password tetap didukung untuk akun pribadi dengan Verifikasi 2 langkah (Google: https://support.google.com/accounts/answer/185833).
- WhatsApp (jika dilanjutkan): https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing

## 13. Pertanyaan terbuka
1. ~~LLM utama: Gemini free atau Groq free.~~ Groq free (3 Des 2026).
2. ~~Statistika/ML masuk profil CV?~~ Ya, keduanya (4 Des 2026).
3. Kalibrasi anggaran 879.000 setelah satu siklus penuh; angka listrik 150.000 masih estimasi.
4. ~~Gmail: IMAP App Password atau OAuth?~~ IMAP App Password (4 Des 2026).
5. Kriteria pengingat "penting" yang boleh menembus jam tenang.

## 14. Preferensi kerja pengguna (untuk CLAUDE.md)
- Balasan bot dan komunikasi dalam Bahasa Indonesia santai.
- Pengguna bekerja langkah demi langkah dan mengirim screenshot saat bingung.
- Satu sprint per sesi; unit test untuk parsing nominal/tanggal; rahasia hanya di env; JANGAN pernah mencetak, mencatat, atau meminta pengguna menempel rahasia (token, password DB, App Secret) di chat.
- Jika tidak yakin soal harga/kuota/aturan layanan, cek dokumentasi resmi dan nyatakan ketidakpastian.