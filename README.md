# Praktikum SDI Minggu 12 — Observability dan Incident Drill

Judika Marpaung (NIM 2314000021), S1 Teknik Informatika, Perbanas Institute Jakarta.
Mata kuliah Software Deployment and Implementation (TI247010), dosen Bapak Agus Barlianto, M.Kom.

Di repo ini saya menjalankan dua layanan HTTP lokal (API dan fee), membaca log, metrics,
dan trace yang dihasilkan, lalu melakukan incident drill empat fase: baseline, layanan
lambat, transaksi gagal, dan pemulihan. Kode starter dari dosen saya pakai apa adanya;
`alert_rules.json` dan kode tidak saya ubah.

## Lingkungan

- Windows 11 + WSL 2 Ubuntu 26.04, Python 3.12.16 (via uv), tanpa Docker.
- Port default: API `127.0.0.1:8084`, fee `127.0.0.1:8085` (keduanya kosong, jadi tidak
  perlu `--api-port/--fee-port`).
- Dashboard dibuka dari browser Windows: http://127.0.0.1:8084/dashboard
- Drill dijalankan 1 Desember 2026, 04:23–04:32 UTC (11:23–11:32 WIB), dari proses API baru.

## Menjalankan

```bash
python -m unittest -v test_observability   # 13 test lulus
python lab.py serve                        # terminal 1, biarkan aktif

# terminal 2
python lab.py load baseline --mode normal && python lab.py snapshot
python lab.py load slow --mode slow       && python lab.py trace --phase slow
python lab.py load errors --mode error    && python lab.py trace --phase errors
python lab.py load recovered --mode normal && python lab.py snapshot
```

Setelah fase recovered saya membiarkan layanan idle lebih dari 60 detik untuk melihat
status NO_DATA, lalu menghentikan `serve` dengan SIGTERM. Kedua child process ikut berhenti
dan port 8084/8085 kosong lagi.

## Hasil

Window = 20 request valid `/biaya` terakhir yang selesai; P95 nearest rank dari durasi server.

| Fase | Valid total | Error total | Success window | P95 server | Alert | /health |
|---|---:|---:|---:|---:|---|---|
| Baseline | 30 | 0 | 100% | 1.119 ms | OK | 200 |
| Slow | 60 | 0 | 100% | 352.662 ms | FIRING (p95) | 200 |
| Errors | 90 | 30 | 0% | 1.2 ms | FIRING (error rate) | 200 |
| Recovered | 120 | 30 | 100% | 1.09 ms | OK | 200 |
| Idle > 60 s | 120 | 30 | 100% (riwayat) | 1.09 ms | NO_DATA | 200 |

Semua keputusan alert sama dengan `Contoh_Hasil_Uji_Minggu_12.json`; hanya angka millisecond
yang berbeda. Keberhasilan kumulatif akhir 90/120 = 75%, sedangkan window terakhir 100%.

Trace yang saya telusuri (empat span, rantai parent `api.request → api.call_fee →
fee.request → fee.lookup_simulated`):

- slow: `d7a20986e01b55578bcb2ee2ff31f7f2` — delay ±350 ms ada di `fee.lookup_simulated`.
- errors: `b3ad8e73bb11326c9f77855811dfcbf1` — keempat span `ERROR`, API mengembalikan 503 dalam 1.45 ms.

## Yang saya pelajari

- Respons cepat dan `/health` 200 tidak berarti transaksi berhasil: pada fase errors P95
  hanya 1.2 ms tetapi 100% transaksi gagal.
- Pemulihan baru sah setelah ada traffic baru yang diverifikasi (fase recovered), bukan
  karena mode sudah dikembalikan atau health check hijau.
- NO_DATA berarti tidak ada bukti baru, bukan "sehat". Refresh dashboard dan `/health`
  tidak memperpanjang freshness.

## Bukti

Folder `evidence/`, `.runtime/`, dan `.secrets/` tidak di-commit (sesuai `.gitignore`).
Bukti terpilih (empat file fase, dua file trace, `alert_rules.json`, cuplikan log yang
dicocokkan lewat trace ID, output test, dan screenshot dashboard) saya kumpulkan sebagai
lampiran laporan. Nilai API key tidak pernah dicetak atau disertakan.

## Isi repo

| Berkas | Peran |
|---|---|
| `business.py` | Fungsi biaya dan pembacaan key runtime dari minggu 11 |
| `services.py` | Dua role service HTTP: API dan fee |
| `telemetry.py` | Log JSON, span manual, metrics, dan evaluasi alert |
| `alert_rules.json` | Window, minimum sampel, freshness, dan ambang alert |
| `dashboard.html` | Dashboard lokal dan tabel trace |
| `lab.py` | Menjalankan service, mengirim traffic, menyimpan bukti, mencari trace |
| `test_observability.py` | 13 test otomatis |
| `Template_Laporan_Drill.md` | Format laporan drill |
| `Materi_…md`, `Panduan_…md`, `Contoh_Hasil_Uji_Minggu_12.json` | Materi, panduan, dan hasil acuan dari dosen |
