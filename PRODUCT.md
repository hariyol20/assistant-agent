# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Satu pengguna: pemilik bot. Anak kos yang mengatur uang per siklus gaji, punya daftar tugas dan jadwal, dan sedang
mencari kerja di bidang data (Data Analyst, Data Scientist, Research Analyst, BI/Analytics).

Dashboard dibuka dalam tiga situasi:

- di HP, cek sekilas di sela aktivitas;
- di HP, saat santai untuk evaluasi (grafik, mencari transaksi atau tugas);
- di laptop, sambil bekerja atau mencari lowongan.

## Product Purpose

Asisten pribadi lewat chat Telegram dengan tiga modul: To-Do & Jadwal, Keuangan anak kos, dan Pencari Kerja.
Dashboard web memperlihatkan data yang sama dalam bentuk ringkasan, grafik, dan daftar yang bisa dicari.

Berhasil berarti: begitu dibuka, posisi ketiga modul (sisa uang, tugas, lowongan) langsung terbaca, tanpa salah satu
dianaktirikan.

## Positioning

Data dicatat lewat chat (teks, voice note, foto struk) dan langsung tampil di dashboard dari database yang sama.
Angka dan tanggal selalu dihitung serta divalidasi oleh kode; AI hanya memilih alat dan mengisi parameter.

## Operating Context

- Semua pencatatan dan perubahan dilakukan lewat bot Telegram; dashboard hanya untuk melihat.
- Masuk ke dashboard lewat tautan sekali pakai dari bot, atau sandi bila dipasang.
- Siklus keuangan dimulai saat gaji dicatat, bukan tanggal 1.
- Lowongan berasal dari email alert (Gmail) dan Remotive; melamar tetap dilakukan pengguna sendiri.
- Zona waktu Asia/Jakarta.

## Capabilities and Constraints

- Halaman: Beranda, Keuangan, To-Do, Lowongan, Akun, Analitik, serta halaman cari/saring untuk tiga modul.
- Hanya baca. Ubah data dari web sudah dipertimbangkan dan tidak dipilih.
- HTML dibuat server (FastAPI/Python). Tanpa JavaScript dan tanpa CDN (CSP `default-src 'none'`); font Fredoka dan Noto Sans disajikan server sendiri.
- Hosting Vercel Hobby (serverless) dan Neon Postgres, paket gratis; target biaya Rp0.
- Bahasa antarmuka: Indonesia santai.

## Brand Commitments

- Nama di antarmuka: "Asisten".
- Gaya saat ini "bento hangat" (dipilih pengguna 31 Des 2026; HANDOFF §11jj): kartu putih di latar krem, kobalt
  sebagai warna utama. Menggantikan rancangan panel pastel dari folder `../UI dashboard Moderen/`.
- Dua tampilan, terang dan gelap, keduanya harus lembut di mata. Pilihan "ikuti perangkat" tetap ada.

## Evidence on Hand

- Data asli ada di database produksi dan bersifat pribadi; jangan disalin ke contoh, tes, atau tangkapan layar.
- Untuk pratinjau tampilan pakai data contoh buatan.
- Belum ada testimoni, metrik pemakaian, atau materi promosi; jangan dikarang.

## Product Principles

- Tiga modul setara: ringkasan tidak mendahulukan satu modul.
- Terbaca sekilas dulu; rincian cukup satu ketukan. (kesimpulan dari pola pemakaian, belum dikonfirmasi)
- Angka yang ditampilkan harus bisa dipercaya: berasal dari database, bukan perkiraan AI.
- Nyaman di HP maupun laptop.

## Accessibility & Inclusion

- Teks jangan kecil: angka dan tulisan harus enak dibaca di HP tanpa diperbesar.
- Belum ada standar formal (misalnya level WCAG) yang ditetapkan.
