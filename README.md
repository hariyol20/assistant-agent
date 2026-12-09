# assistant-agent

Bot Telegram asisten pribadi (FastAPI di Vercel Hobby + Neon Postgres).
Status: **Sprint 5** (lowongan kerja: profil CV, Gmail label Lowongan, Remotive/Jooble, skor, digest 08.00). Sprint 0-4 selesai 3-4 Des 2026. Konteks lengkap: [docs/HANDOFF.md](docs/HANDOFF.md).

## Struktur

```
app/main.py              entrypoint Vercel (variabel `app`): /health, /webhook/telegram, /internal/tick
app/config.py            env / .env (rahasia = SecretStr)
app/db.py                engine NullPool lewat pooler Neon, insert_ignore (ON CONFLICT DO NOTHING)
app/models.py            message_log, tick_log, error_log + keuangan (categories, budget_cycles,
                         cycle_budgets, transactions, settings, action_log) + tasks (Sprint 2)
app/errors.py            log_error -> tabel error_log (rahasia disensor)
app/messaging/           adapter kanal: base (abstrak), telegram (lengkap), whatsapp (kerangka TODO)
app/core/handler.py      logika inti pesan: idempotensi, whitelist, lalu agent
app/core/agent.py        agent to-do + keuangan: pertanyaan tertunda -> undo -> LLM pilih tool -> cadangan pola
                         kode; output LLM divalidasi (nominal/tanggal harus ada di pesan)
app/finance/parsing.py   parser nominal/tanggal/item + tebak kategori (KODE, ada unit test)
app/finance/cycle.py     panjang siklus asli dan jatah harian (fungsi murni)
app/finance/service.py   tool: catat, edit/hapus (soft delete), undo via action_log, rekap, status, anggaran
app/finance/seed.py      kategori, settings (sama dengan migrasi 0002) dan tagihan Kos (migrasi 0004)
app/finance/alerts.py    peringatan anggaran 80%/100%/laju, sekali per siklus per kategori (budget_alerts)
app/finance/bills.py     tagihan rutin: bayar kos -> lunas (bill_payments), status & pengingat awal siklus
app/when.py              parser tanggal/jam bersama ("besok sore", "Senin depan", "jam 3 sore"; ada unit test)
app/tasks/parsing.py     pemecah pesan to-do, pola query/ubah tugas (KODE)
app/tasks/service.py     tool: tambah (termasuk berulang), daftar, selesai/ubah jadwal/hapus, T-07, undo
app/llm/                 antarmuka provider LLM: Groq (OpenAI-compatible) dan Gemini, dipilih lewat env
app/core/jobs.py         tick: producer berbasis "jatuh tempo" -> outbound_queue (dedup_key) -> dispatch
                         (jam tenang, ringkasan pagi, pengingat T-05, 21.00, rekap Minggu, laporan siklus)
app/jobs/                lowongan (Sprint 5): profile (profil/CV, buang kontak), urls (dedup), filter (KODE),
                         sources (Gmail IMAP read-only, Remotive, Jooble), extract (email -> LLM tanpa tool tulis),
                         score (rubrik 30/30/20/15/5), collect (langkah tick), service (simpan, digest, status),
                         commands (perintah chat: simpan/lamar/abaikan, daftar, profil)
alembic/                 migrasi skema
scripts/set_webhook.py   setWebhook / deleteWebhook + getWebhookInfo
vercel.json              Vercel Schedules: */15 5-21 * * * Asia/Jakarta -> POST /internal/tick
```

## Perbedaan dari prompt Sprint 0

- `TICK_SECRET` diganti **`CRON_SECRET`**. Dokumentasi Vercel Schedules (halaman *handle-runs*)
  menyebut Vercel mengirim `Authorization: Bearer <CRON_SECRET>` ke target path, dan nama
  variabelnya harus `CRON_SECRET`. Endpoint `/internal/tick` memeriksa header itu.
  Pemicu eksternal cadangan cukup mengirim header yang sama.
- Ada env tambahan `TEST_DATABASE_URL` (branch Neon `dev`) untuk pytest dan migrasi dev.
  Tes tidak pernah menyentuh `DATABASE_URL` (produksi).

## Langkah deploy (sekali)

Kerjakan berurutan. **Jangan pernah menempel token/password ke chat.** Isi langsung ke `.env`
atau ke dashboard Vercel.

### 0. Pasang Git

```powershell
winget install --id Git.Git -e
```
Tutup lalu buka lagi terminal, kemudian cek `git --version`.

### 1. Neon

1. Dashboard Neon -> project "asisten pribadi" -> **Roles** -> `neondb_owner` -> **Reset password**
   (password lama sempat terlihat di chat).
2. **Branches** -> buat branch `dev` dari `production`.
3. Tombol **Connect** -> centang **Connection pooling** -> salin string untuk branch `production`
   dan branch `dev`.

### 2. File `.env`

```powershell
Copy-Item .env.example .env
```
```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```
Jalankan perintah kedua dua kali: hasil pertama untuk `TELEGRAM_WEBHOOK_SECRET`, hasil kedua
untuk `CRON_SECRET`. Buka `.env` di editor, lalu isi `DATABASE_URL` (production, pooled),
`TEST_DATABASE_URL` (dev, pooled), `TELEGRAM_BOT_TOKEN`, dan kedua rahasia tadi.
Biarkan `OWNER_TELEGRAM_ID` dan `PUBLIC_BASE_URL` kosong dulu.

Kalau koneksi gagal dengan pesan soal `channel_binding`, hapus `&channel_binding=require` dari
string. Pertahankan `sslmode=require`.

### 3. Tes lokal

```powershell
python -m venv .venv
```
```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```
```powershell
.\.venv\Scripts\python.exe -m alembic -x target=dev upgrade head
```
```powershell
.\.venv\Scripts\python.exe -m pytest
```
Baris `[tes] database: postgres-dev` berarti tes berjalan di branch dev. Tanpa
`TEST_DATABASE_URL`, tes database di-skip (cadangan SQLite dihapus di Sprint 1). Tes memeriksa
revisi Alembic dev sama dengan head; kalau belum, jalankan migrasi dev dulu. Dari laptop tes
makan waktu ~10 menit karena tiap query bolak-balik ke Neon di Ohio (~300 ms).

#### Tes cepat dengan PostgreSQL lokal (disarankan)

Sekali saja: unduh binari resmi `postgresql-18.*-windows-x64-binaries.zip` dari
get.enterprisedb.com (versi mayor sama dengan Neon) dan ekstrak sehingga ada
`%USERPROFILE%\pgsql-test\pgsql\bin\pg_ctl.exe`. Tanpa instalasi dan tanpa service. Lalu:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\test_local.ps1
```

Skrip membuat database tes, menyalakan server di 127.0.0.1:54329, menjalankan migrasi dan pytest,
lalu mematikan server. Argumen diteruskan ke pytest. Baris `[tes] database: postgres-lokal`
menandakan tes tidak memakai Neon. Hapus folder `pgsql-test` kapan saja kalau tidak dipakai.

### 4. Migrasi produksi (sekali)

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
```

### 5. Push ke GitHub (repo privat `assistant-agent`)

```powershell
git init -b main
```
```powershell
git add .
```
```powershell
git status
```
Pastikan `.env` **tidak** ada di daftar file yang akan di-commit, lalu:
```powershell
git commit -m "Sprint 0: echo bot, webhook, tick, fondasi"
```
```powershell
git remote add origin https://github.com/hariyol20/assistant-agent.git
```
```powershell
git push -u origin main
```
Saat push pertama, Git akan membuka browser untuk login GitHub.

### 6. Vercel

1. Daftar di vercel.com -> **Continue with GitHub** -> paket **Hobby**. Beri akses hanya ke repo
   `assistant-agent`.
2. **Add New -> Project** -> impor `assistant-agent`. Framework akan terdeteksi otomatis (FastAPI).
3. Sebelum deploy, buka **Environment Variables** dan isi: `DATABASE_URL`, `TELEGRAM_BOT_TOKEN`,
   `TELEGRAM_WEBHOOK_SECRET`, `CRON_SECRET`. Jangan isi `TEST_DATABASE_URL`.
   `OWNER_TELEGRAM_ID` dibiarkan kosong.
4. Deploy. Setelah selesai, buka `https://<domain>.vercel.app/health`. Hasilnya harus `{"status":"ok"}`.
5. Isi `PUBLIC_BASE_URL=https://<domain>.vercel.app` di `.env` lokal. Di Vercel juga boleh diisi.

### 7. Pasang webhook

```powershell
.\.venv\Scripts\python.exe scripts\set_webhook.py
```
Hasil yang benar: `url` terisi, `last_error_message` berisi `-`. Kalau muncul 401, cek
**Settings -> Deployment Protection** di Vercel.

### 8. Ambil OWNER_TELEGRAM_ID

1. Kirim pesan apa saja ke bot. Bot akan membalas `ID kamu: 123...`.
2. Vercel -> Environment Variables -> isi `OWNER_TELEGRAM_ID` dengan angka itu.
3. **Deployments -> Redeploy**. Env baru hanya berlaku setelah redeploy.
4. Kirim `halo`. (Sprint 0: `echo: halo`. Sejak Sprint 1 bot membalas bantuan atau obrolan.)

### 9. Jadwal

Dashboard Vercel -> project -> tab Schedules (beta). Jadwal `tick` harus muncul. Di Hobby,
jitter selalu 15 menit, jadi tick bisa datang hingga ~15 menit setelah jadwalnya.
`CRON_SECRET` dibaca saat deployment menjadi current, jadi setiap kali mengganti nilainya
harus redeploy.

Cadangan kalau Schedules bermasalah: pakai pemicu eksternal yang mengirim
`POST https://<domain>/internal/tick` dengan header `Authorization: Bearer <CRON_SECRET>`.

## Sprint 1: keuangan

LLM: **Groq** (gratis). Alasan (cek dokumen resmi 3 Des 2026): Groq Services Agreement 4.2
melarang memakai input/output untuk training; default tidak disimpan, kecuali log
reliabilitas/abuse sampai 30 hari. Gemini tier gratis memakai data untuk mengembangkan produk,
bisa dibaca reviewer manusia, dan meminta tidak mengirim info pribadi. Yang dikirim ke LLM hanya
teks pesan + daftar kategori. Kuota gratis Groq yang berlaku: console.groq.com -> Settings -> Limits.

Pasang (sekali):
1. console.groq.com -> API Keys -> Create. Isi `GROQ_API_KEY` di `.env` dan di Vercel
   (Environment Variables), lalu **Redeploy**. Tanpa key, bot tetap jalan dengan pengenal pola kode.
2. Migrasi produksi: `.\.venv\Scripts\python.exe -m alembic upgrade head` (revisi `0002_sprint1`).

Yang dikerjakan kode (bukan LLM): nominal dan tanggal diparse kode, dan nominal dari LLM harus ada
di pesan; nominal > Rp5 juta minta konfirmasi; "kiriman" bertanya "Mulai siklus baru hari ini?";
jatah harian = sisa anggaran fleksibel / sisa hari siklus asli (Kos, Tabungan, Listrik, Cadangan
tidak masuk); transaksi tidak pernah dihapus permanen; "undo" membatalkan satu pesan utuh.

Contoh untuk dicoba di Telegram: `makan siang 25rb, kopi 18k, parkir 2000` ·
`yang kopi tadi salah, harusnya 15rb` · `undo` · `kiriman masuk 5.729.000` lalu `ya` ·
`sisa jatah harian berapa?` · `bulan ini paling banyak habis buat apa?`

## Sprint 2: to-do & jadwal

Migrasi produksi: `.\.venv\Scripts\python.exe -m alembic upgrade head` (revisi `0003_sprint2`) SEBELUM push.
Detail keputusan: docs/HANDOFF.md bagian 11b.

Contoh untuk dicoba di Telegram: `besok jam 10 meeting sama klien, jam 3 sore bayar listrik` ·
`hari ini ngapain aja?` · `minggu ini ada apa?` · `pindahin meeting ke Jumat jam 2` ·
`yang meeting udah selesai` · `hapus tugas meeting` · `undo` · `tiap Senin jam 6 olahraga` ·
`tugas yang belum selesai apa aja?`

## Sprint 3: peringatan anggaran & tagihan kos

Migrasi produksi: `.\.venv\Scripts\python.exe -m alembic upgrade head` (revisi `0004_sprint3`) SEBELUM push.
Detail keputusan: docs/HANDOFF.md bagian 11c.

Contoh untuk dicoba di Telegram: `kos udah dibayar belum?` · `bayar kos 1.550.000` (balasan: lunas ✅) ·
`kos udah dibayar belum?` · `undo` · `ojol 110rb` (bila siklus berjalan: peringatan Transport 85%) · `undo` ·
`siklus lalu habis buat apa?` (setelah ada siklus yang selesai).

## Sprint 4: pesan proaktif lewat tick

Migrasi produksi: `.\.venv\Scripts\python.exe -m alembic upgrade head` (revisi `0005_sprint4`) SEBELUM push.
Detail keputusan: docs/HANDOFF.md bagian 11d.

Jadwal (WIB, tiba sampai ~15 menit setelahnya karena jitter): 05.00 ringkasan pagi (to-do hari ini,
jatah harian, tagihan 3 hari ke depan, + pesan yang tertahan semalam) · pengingat tugas berjam
(`remind_before_min`, bawaan 60 menit) · 21.00 dorongan mencatat bila hari itu belum ada pengeluaran ·
Minggu 19.00 rekap mingguan + agenda pekan depan · laporan siklus saat siklus baru dimulai (atau 05.00
tgl 16) · tgl 18 "Uang kiriman sudah masuk?" · tagihan H-3. Cara coba: `jam 3 sore tes pengingat`
(dicatat lebih dari 60 menit sebelumnya) lalu tunggu pengingatnya; besok pagi cek ringkasan 05.00.

```sql
select id, kind, dedup_key, status, due_at at time zone 'Asia/Jakarta' as due_wib,
       sent_at at time zone 'Asia/Jakarta' as sent_wib from outbound_queue order by id desc limit 20;
```

## Sprint 5: lowongan kerja (profil CV, Gmail, Remotive, Jooble, skor, digest 08.00)

Migrasi produksi: `.\.venv\Scripts\python.exe -m alembic upgrade head` (revisi `0006_sprint5`) SEBELUM push.
Detail keputusan: docs/HANDOFF.md bagian 11e. Dependensi baru: `pypdf` (teks CV dari PDF).

Persiapan (sekali, oleh pengguna; rahasia hanya di `.env` dan env Vercel, JANGAN di chat):
1. Gmail: aktifkan Verifikasi 2 langkah, buat **Sandi aplikasi** (Akun Google > Keamanan), isi
   `GMAIL_ADDRESS` dan `GMAIL_APP_PASSWORD` di Vercel (Settings > Environment Variables) lalu Redeploy.
   Kode hanya membaca (EXAMINE + BODY.PEEK), tapi App Password secara teknis memberi akses penuh ke mailbox:
   cabut di halaman Sandi aplikasi bila tidak dipakai lagi.
2. Gmail: buat label `Lowongan` dan filter yang memberi label itu pada email dari pengirim alert
   (mis. `jobalerts-noreply@linkedin.com`, JobStreet, Glints, Kalibrr, Indeed).
3. Aktifkan job alert di tiap platform (kata kunci data analyst/scientist/BI, lokasi Jakarta/Bekasi/remote).
4. Opsional: key Jooble (formulir di halaman API domain negara, mis. id.jooble.org; key berlaku per domain,
   gratis 100 request/hari) -> `JOOBLE_API_KEY` (+ `JOOBLE_HOST` bila domainnya lain). Kosong = dilewati.
   Remotive tidak perlu key (matikan: `REMOTIVE_ENABLED=false`).

Alur tick: Gmail dicek sekali per jam (05.00-21.45), Remotive/Jooble sekali sehari; satu email diekstrak LLM
per tick, satu batch 6 lowongan dinilai LLM per tick (hemat kuota Groq). Digest Senin-Sabtu mulai 08.00 hanya
bila ada skor >= 70. Uji LLM sungguhan (contoh sintetis): `.\.venv\Scripts\python.exe scripts\jobs_smoke.py`.
Cek Gmail dari laptop (login, label, jumlah email; tanpa isi/password): `.\.venv\Scripts\python.exe scripts\gmail_check.py`.

Contoh di Telegram: `profil kerja` · kirim CV (PDF) · `tambah skill Tableau` · `gaji minimal 6jt` ·
`hindari sales` · `undo` · `cek lowongan` · `lowongan` · (setelah digest) `simpan 2` · `lamar 1` ·
`abaikan 3` · `lowongan lain` · `lamaran` · `wawancara #12`.
Tenggat jadi to-do (J-10): `simpan 2 tenggat 15 Des` · `lamar 1 deadline Jumat` · `wawancara 1 Jumat jam 10`.

## K-09 fase A: ekspor CSV lewat chat

Tanpa migrasi. Detail: docs/HANDOFF.md bagian 11f. Ketik di Telegram: `ekspor csv` (transaksi siklus ini) ·
`ekspor csv siklus lalu` · `ekspor csv semua` · `ekspor csv termasuk dihapus` · `ekspor csv tugas` ·
`ekspor csv lowongan`. Bot mengirim berkas `.csv` (pemisah titik koma `;`, UTF-8 BOM; buka di Excel,
Google Sheets, atau Power BI). Hanya membaca data (tidak ada yang berubah, tidak bisa di-undo).
Tes terkait: `.\.venv\Scripts\python.exe -m pytest tests\test_export.py tests\test_telegram_adapter.py -q`.

## K-09 fase B1: dashboard web (Beranda + Keuangan)

Detail: docs/HANDOFF.md bagian 11g. Urutan deploy (migrasi SEBELUM push):

1. Migrasi produksi (menambah dua tabel, tidak mengubah yang lama):
   `.\.venv\Scripts\python.exe -m alembic upgrade head` (revisi `0007_web`).
2. Push ke main (Vercel deploy otomatis).
3. Pastikan `PUBLIC_BASE_URL=https://assistant-agent-ftzi.vercel.app` ada di env Vercel (Production).
4. (Opsional) Login dengan sandi: `.\.venv\Scripts\python.exe scripts\make_dashboard_hash.py`, salin baris
   `DASHBOARD_PASSWORD_HASH=...` ke env Vercel, lalu Redeploy. Sandi dan hash tidak ditempel ke chat.

Pakai: ketik `dashboard` di bot, buka tautannya, tekan "Buka dashboard". Setelah itu cukup buka
`https://assistant-agent-ftzi.vercel.app/dashboard` (perangkat diingat 30 hari). Cabut semua akses:
`keluar semua dashboard`. Matikan total: `DASHBOARD_ENABLED=false` lalu Redeploy.

## K-09 fase B2: halaman To-Do

Tanpa migrasi dan tanpa env baru: cukup push. Buka `/dashboard/tugas` (tab "To-Do"). Cek: agenda hari ini sama
dengan jawaban bot "hari ini ngapain aja?"; selesaikan satu tugas lewat bot, muat ulang, tugasnya hilang dari agenda.
Detail: docs/HANDOFF.md bagian 11h.

## K-09 fase B3: halaman Lowongan

Tanpa migrasi dan tanpa env baru: cukup push. Buka tab "Lowongan" (`/dashboard/lowongan`). Cek: papan lamaran
sama dengan jawaban bot "lamaran"; balas `simpan #<nomor>` di bot, muat ulang, lowongan pindah ke "Disimpan".
Detail: docs/HANDOFF.md bagian 11i.

## Cek Definition of Done Sprint 0

Jalankan di SQL Editor Neon (branch production):

```sql
select started_at at time zone 'Asia/Jakarta' as wib, duration_ms from tick_log order by id desc limit 10;
select channel, msg_id, direction, intent, created_at from message_log order by created_at desc limit 10;
select created_at, where_, message from error_log order by id desc limit 10;
```

- [ ] `halo` dibalas `echo: halo` dalam <5 detik
- [ ] Secret salah atau hilang -> 401 (diuji pytest)
- [ ] Akun lain diabaikan (minta teman mengirim pesan, atau lihat hasil pytest)
- [ ] Update duplikat diproses sekali (pytest; di produksi lihat PK message_log)
- [ ] `tick_log` bertambah tiap ~15 menit antara 05.00-21.45 WIB, dan riwayat Schedules terisi
- [ ] Data bertahan antar pemanggilan (baris lama tetap ada)
- [ ] `error_log` terisi saat error disengaja (pytest; atau kirim POST tick dengan job yang sengaja gagal di dev)
