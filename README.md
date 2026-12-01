# Starter SDI Minggu 12

Observability dan incident drill dengan Python 3.12. Jalur utama tidak memerlukan
Docker, paket pip atau akun cloud. Pertahankan folder minggu 11 secara terpisah.

1. Baca `Materi_SDI_Minggu_12_Observability.md`.
2. Ikuti `Panduan_Praktikum_SDI_Minggu_12.md` untuk langkah, hasil acuan dan rubrik.
3. Gunakan `Template_Laporan_Drill.md` untuk laporan individual.

Pemeriksaan awal:
```bash
python -m unittest -v test_observability
```

Terminal 1, biarkan aktif:
```bash
python lab.py serve
```

Terminal 2 pada folder yang sama:
```bash
python lab.py load baseline --mode normal
python lab.py load slow --mode slow
python lab.py trace --phase slow
python lab.py load errors --mode error
python lab.py trace --phase errors
python lab.py load recovered --mode normal
python lab.py snapshot
```

Dashboard default: http://127.0.0.1:8084/dashboard
Hentikan melalui Ctrl+C di terminal 1.

`business.py` adalah modul warisan yang diimpor service, bukan entry point lab.
Jangan menyertakan key `.secrets` dalam pengumpulan. Log/span dan evidence dibuat
saat eksekusi dan tidak disertakan sebagai hasil mahasiswa dalam paket ini.
`Contoh_Hasil_Uji_Minggu_12.json` adalah contoh uji aktual penyusunan, bukan
angka latency wajib. Instrumentasi manual bukan SDK OpenTelemetry/OTLP.

Tiga belas metode test, dua proses HTTP nyata, empat fase drill, dan relasi span
telah diuji pada Python 3.12.14. Respons dashboard dan logika JavaScript diuji
dengan HTTP nyata serta DOM stub. Tampilan browser belum diperiksa visual.
