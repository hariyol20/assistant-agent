# CLAUDE.md

Bot Telegram asisten pribadi (FastAPI di Vercel Hobby + Neon Postgres). Konteks dan keputusan:
docs/HANDOFF.md. Kalau ada yang bertentangan, HANDOFF menang atas PRD v0.3.

## Preferensi pengguna
- Komunikasi dan balasan bot dalam Bahasa Indonesia santai.
- Pengguna bekerja langkah demi langkah dan mengirim screenshot saat bingung. Satu sprint per sesi.
- Rahasia hanya di env/.env. JANGAN pernah mencetak, mencatat, atau meminta pengguna menempel
  token, password DB, atau secret di chat.
- Kalau tidak yakin soal harga, kuota, atau aturan layanan, cek dokumentasi resmi dan sebutkan
  ketidakpastiannya.

## Aturan kode
- Serverless: tanpa APScheduler, tanpa SQLite di produksi, tanpa background task setelah
  respons. Filesystem hanya /tmp.
- Semua job terjadwal idempoten dan berbasis "jatuh tempo" (app/core/jobs.py).
- Logika inti hanya memakai IncomingMessage dan send_text (app/messaging/base.py).
- Webhook selalu membalas 200 (error dicatat ke error_log). Tick yang error membalas 500.
- Parsing nominal/tanggal dikerjakan KODE dengan unit test, bukan LLM. Output LLM divalidasi
  (app/core/agent.py): nominal harus ada di pesan, tanggal dari ungkapan di pesan, kategori dari DB.
- LLM: Groq (OpenAI-compatible) lewat app/llm/; provider bisa diganti via LLM_PROVIDER.
  Kirim ke LLM hanya teks pesan (plus rekaman voice note untuk transkripsi, app/llm/transcribe.py,
  dan foto struk untuk dibaca, app/llm/vision.py; hasil foto selalu dikonfirmasi sebelum disimpan);
  jangan kirim riwayat atau data dari database. Pengecualian modul
  lowongan (app/jobs/): isi email alert, teks lowongan, CV yang sudah dibuang kontaknya, dan profil kerja
  (skill/posisi/preferensi) boleh dikirim, selalu lewat tool yang hanya MELAPORKAN data (tanpa tool tulis)
  dan hasilnya divalidasi kode.
- Setiap perubahan data dicatat di action_log (undo per pesan); transaksi hanya soft delete.
- Tes: `powershell -ExecutionPolicy Bypass -File scripts\test_local.ps1` (PostgreSQL lokal, cepat;
  migrasi database tes otomatis). Cadangan: `.\.venv\Scripts\python.exe -m pytest` ke branch Neon dev
  (TEST_DATABASE_URL di .env; migrasi dev dulu; lambat). Tanpa SQLite. Jangan pernah terhadap produksi.
- Migrasi: `alembic -x target=dev upgrade head` (dev) atau `alembic upgrade head` (produksi).
