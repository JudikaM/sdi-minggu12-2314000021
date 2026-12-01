# Panduan Praktikum SDI Minggu 12

**Observability: logging, metrics, tracing, alerting, dan incident drill**  
TI247010 — Agus Barlianto, M.Kom.

## 1. Hasil akhir dan persiapan

Anda menjalankan dua layanan HTTP, melihat dashboard yang berubah mengikuti traffic, menghubungkan log dan span menggunakan trace ID, lalu menunjukkan bukti gangguan serta pemulihan.

Siapkan Python 3.12 dan browser. Tidak perlu Docker, pip, akun cloud atau server kampus. Semua service bind ke `127.0.0.1` pada laptop. Jangan membuka port ke internet atau memakai data/credential production. Kode menggunakan HTTP server pustaka standar untuk belajar.

1. Ekstrak `Starter_Code_SDI_Minggu_12.zip` dan buka folder `sdi-minggu12` pada editor.
2. Buka **dua terminal** pada folder yang sama.
3. Jalankan `python --version`. Jika perangkat memakai `python3` atau `py -3.12`, gunakan penggantian itu secara konsisten.
4. Pastikan port 8084 dan 8085 tersedia. Service minggu 10–11 memakai port berbeda.
5. Jalankan test:

```bash
python -m unittest -v test_observability
```

Expected: **13 metode test lulus**. Pengujian meliputi window dan batas alert, NO_DATA, context trace, empat span lintas HTTP, mode error/slow, penolakan kontrol tanpa key, serta pencegahan query/key masuk log.

## 2. Isi paket

| Berkas | Peran |
|---|---|
| `business.py` | Fungsi bisnis dan pembacaan key dari starter minggu 11 |
| `services.py` | Dua role service HTTP: API dan fee |
| `telemetry.py` | Log JSON, span manual, metrics dan evaluasi alert |
| `alert_rules.json` | Window, minimum sampel, freshness dan ambang alert |
| `dashboard.html` | Dashboard browser lokal dan tabel trace |
| `lab.py` | Menjalankan service, mengirim traffic, menyimpan bukti dan mencari trace |
| `test_observability.py` | Pengujian otomatis |
| `Contoh_Hasil_Uji_Minggu_12.json` | Contoh hasil uji aktual lingkungan penyusunan |
| `Template_Laporan_Drill.md` | Format pencatatan insiden |
| `.gitignore` | Mengecualikan runtime, secret dan bukti lokal |

Materi dan panduan ini juga disertakan dalam ZIP. Folder minggu 11 tidak perlu diubah. `business.py` mempertahankan fungsi biaya: input < Rp50.000 bebas biaya, selanjutnya 1% floor dengan cap Rp5.000. Input 50.000 menghasilkan biaya 500.

## 3. Menjalankan service dan dashboard

Pada **terminal 1**:

```bash
python lab.py serve
```

Expected:

```text
READY. Dashboard: http://127.0.0.1:8084/dashboard
```

Biarkan terminal 1 aktif. Parent process menjalankan dua child process: API di 8084 dan fee di 8085. Jika port sedang digunakan, script berhenti dan tidak mematikan proses asing. Untuk memilih port lain:

```bash
python lab.py serve --api-port 8094 --fee-port 8095
```

Buka alamat dashboard yang dicetak. Semua perintah terminal 2 membaca alamat terpilih dari `.runtime/endpoints.json`, sehingga Anda tidak perlu menyunting URL pada script.

Sebelum traffic cukup, dashboard berstatus **NO_DATA**, bukan 100% sukses. Endpoint `/health` dapat tetap 200 pada keadaan ini. Refresh dashboard sendiri tidak menambah jumlah transaksi yang dinilai.

Starter membuat `.secrets/api_key.txt` untuk kontrol mode dan panggilan internal. Nilai key tidak dicetak. Jangan masukkan key ke URL, screenshot, laporan atau Git. Header key dan query request tidak ditulis ke log. API key dibaca saat proses mulai, melanjutkan prinsip runtime secret minggu 11.

## 4. Eksperimen A — Baseline

Pada **terminal 2**:

```bash
python lab.py load baseline --mode normal
python lab.py snapshot
```

Default load adalah 30 request valid berurutan, semuanya memakai input 50.000. Ini traffic demonstrasi, bukan load test kapasitas production.

Expected:

- 30 request selesai dengan HTTP 200.
- `valid_total = 30`, `errors_total = 0` jika proses masih baru.
- Window memuat **20** request paling baru, sehingga `window_n = 20`.
- `success_pct = 100`, `error_pct = 0`.
- Alert OK jika latency perangkat berada dalam batas 250 ms.

Hasil tersimpan di `evidence/baseline.json`. Label yang sama tidak boleh menimpa bukti; untuk pengulangan pakai label baru seperti `baseline2`. File metrics window tidak memuat seluruh 30 durasi. Sampel request dalam laporan load mencatat `client_ms`, sedangkan P95 dashboard memakai durasi server pada 20 request terbaru.

### Membaca log

Buka `.runtime/api_logs.jsonl` dan `.runtime/fee_logs.jsonl` di editor. Setiap baris adalah JSON. Pilih satu request dan cari trace ID yang sama pada kedua file.

Periksa `service`, `route`, `status`, `duration_ms`, `trace_id`, dan `span_id`. Jangan mencari persamaan urutan baris antarlayanan sebagai pengganti trace ID. Log operasi dari thread berbeda dapat muncul dalam urutan yang berbeda.

## 5. Eksperimen B — Layanan lambat

```bash
python lab.py load slow --mode slow
python lab.py trace --phase slow
```

Perintah pertama mengubah mode fee service melalui endpoint kontrol yang dilindungi key, lalu mengirim 30 request. Setiap request diberi delay sekitar 350 ms pada operasi simulasi. Eksekusi load memerlukan sekitar 11 detik, tergantung perangkat.

Expected:

- Semua request valid tetap HTTP 200 dan biaya benar.
- Keberhasilan window tetap 100%, tetapi P95 melampaui 250 ms.
- Alert menjadi **FIRING** dengan alasan P95.
- `/health` masih 200.

Bukti disimpan sebagai `evidence/slow.json` dan `evidence/trace-slow.json`. Perintah trace mengambil request pertama dari laporan fase tersebut. Trace ID bersifat acak dan akan berbeda pada setiap percobaan.

### Membaca empat span

| Nama span | Jenis | Hubungan |
|---|---|---|
| `api.request` | server | Parent operasi API |
| `api.call_fee` | client | Child `api.request` |
| `fee.request` | server | Child `api.call_fee` di service lain |
| `fee.lookup_simulated` | internal | Child `fee.request`, lokasi delay latihan |

Cocokkan `trace_id` seluruh span dan pasangan `parent_span_id`–`span_id`. Root API dan child yang memanggil fee ikut panjang karena menunggu pekerjaan di bawahnya. Jangan menjumlahkan semua durasi parent dan child.

Pada dashboard, tombol **Muat trace terbaru** menampilkan tabel span untuk request terbaru. Untuk menelusuri request tertentu dari terminal:

```bash
python lab.py trace --id TRACE_ID_DARI_BUKTI
```

Ganti placeholder dengan ID 32 karakter hex yang benar. Trace kosong/tidak ditemukan tidak dianggap sebagai bukti yang berhasil.

Instrumentasi manual ini memperlihatkan propagasi context melalui HTTP. Ia belum memakai SDK OpenTelemetry, Collector, OTLP atau backend tracing production. Anda tidak perlu memasang tool tersebut untuk tugas inti.

## 6. Eksperimen C — Transaksi gagal dengan respons cepat

```bash
python lab.py load errors --mode error
python lab.py trace --phase errors
```

Expected sesudah 30 request:

- Semua request valid mendapat HTTP 503.
- Window success 0%, error 100%.
- Alert **FIRING** karena error rate.
- P95 dapat kembali rendah karena error dikembalikan cepat.
- API dan fee tetap merespons `/health` dengan 200.

Jelaskan mengapa latency yang rendah pada fase ini tidak menunjukkan pelayanan yang baik. Buka trace error dan log kedua service. Span terkait berstatus ERROR. Cari juga event `mode_changed` pada log fee sebagai bukti perubahan mode dalam simulasi terkendali.

`evidence/errors.json` berisi hasil fase dan `evidence/trace-errors.json` berisi trace pilihan. Anda tidak perlu menyebut akar masalah database: tidak ada database dalam starter ini. Bedakan bukti kegagalan dependensi dari dugaan penyebab yang belum diuji pada sistem nyata.

## 7. Eksperimen D — Pemulihan dan verifikasi

```bash
python lab.py load recovered --mode normal
python lab.py snapshot
```

Mode normal dikembalikan sebelum 30 request baru dikirim. Expected:

- Window terbaru kembali success 100%, error 0%, dan P95 normal.
- Alert kembali **OK** jika kedua ambang terpenuhi.
- Counter kumulatif tetap mencatat riwayat error.

Jika empat fase dijalankan sekali dari proses API baru, total valid = 120 dan total error = 30, tetapi window hanya memuat 20 request pemulihan yang berhasil. Keberhasilan kumulatif menjadi 75%, sedangkan keberhasilan window 100%. Keduanya menjawab cakupan yang berbeda.

Pemulihan ini mengubah mode dependensi. Tidak ada rollback image, migration, atau restore data. Hubungkan pelajaran ini dengan minggu 10: setiap tindakan recovery tetap memerlukan pemeriksaan layanan sesudah tindakan.

## 8. Hasil acuan dan batas perbandingan

Tabel berikut mencakup hasil yang harus dibandingkan **setelah** tiap fase selesai, bukan saat window masih berisi campuran request transisi:

| Fase, 30 request | Window n | Success window | Error window | P95 server | Alert |
|---|---:|---:|---:|---|---|
| Baseline normal | 20 | 100% | 0% | Biasanya < 250 ms | OK jika ambang terpenuhi |
| Slow | 20 | 100% | 0% | Sekitar ≥ 350 ms | FIRING |
| Errors | 20 | 0% | 100% | Dapat rendah | FIRING |
| Recovered normal | 20 | 100% | 0% | Biasanya < 250 ms | OK jika ambang terpenuhi |

Paket menyertakan `Contoh_Hasil_Uji_Minggu_12.json` dengan hasil nyata uji lokal penyusunan. Cocokkan definisi window, jumlah, persentase dan keputusan. Jangan menuntut angka millisecond atau trace ID identik. Bila baseline perangkat Anda sudah > 250 ms, catat hasil itu dan periksa beban/lingkungan sebelum menyimpulkan ada bug bisnis.

### Percobaan NO_DATA

Setelah fase selesai, biarkan layanan hidup tanpa transaksi valid baru selama lebih dari 60 detik. Dashboard harus berubah menjadi NO_DATA. Endpoint monitoring yang di-refresh tidak memperpanjang freshness traffic transaksi.

Saat tidak ada data fresh, angka window lama dapat tetap ditampilkan sebagai riwayat, tetapi status NO_DATA berarti belum ada bukti baru tentang keadaan layanan. Jangan menyamakan penghentian traffic dengan pemulihan.

## 9. Aturan alert dan hitung manual

`alert_rules.json` berisi:

```json
{
  "window": 20,
  "min_samples": 20,
  "stale_seconds": 60,
  "error_threshold": 0.05,
  "latency_threshold_ms": 250
}
```

Gunakan nilai default untuk empat fase utama. File dibaca saat service mulai; perubahan aturan memerlukan restart dan harus dijelaskan dalam laporan, bukan dipakai diam-diam agar hasil menjadi OK.

1. Error **tepat** 1/20 = 5% belum melampaui ambang `> 5%`.
2. Error 2/20 = 10% melampaui ambang.
3. P95 memakai nearest rank: urutkan durasi, pilih posisi ke-19 untuk 20 sampel.
4. Jumlah sampel < 20 atau freshness habis menghasilkan NO_DATA terlebih dahulu.

Window berbasis count ini untuk demonstrasi cepat. Ia bukan implementasi SLO kalender, rolling time window, burn-rate alert, atau notification manager. Alert dievaluasi ketika metrics diminta dan ditampilkan di dashboard. Tidak ada email/pesan yang dikirim.

## 10. Laporan drill individual

Gunakan `Template_Laporan_Drill.md` dari starter. Laporan utama maksimal 3 halaman, lampiran bukti terpisah. Cantumkan:

1. Nama/NIM, tautan repo/commit source, versi Python, dan port yang digunakan.
2. Ringkasan empat fase: denominator/window, success, error, P95, alert dan health.
3. Satu trace slow serta satu trace error, dengan hubungan parent–child dan cuplikan log yang trace ID-nya cocok.
4. Timeline deteksi, diagnosis, mitigasi, dan verifikasi pemulihan.
5. Mengapa latency rendah pada errors serta health 200 tidak cukup menyatakan pulih.
6. Penjelasan NO_DATA dan perbedaan counter kumulatif dengan window.
7. Keterbatasan pengukuran dan pengungkapan bantuan AI jika digunakan.

Lampirkan empat file fase di `evidence`, dua file trace pilihan, konfigurasi alert, potongan log yang relevan dan screenshot dashboard bila diperlukan. Jangan unggah `.secrets`, nilai key, atau seluruh runtime folder tanpa seleksi. Raw JSON memudahkan pemeriksaan angka; screenshot saja tidak menggantikan bukti tersebut.

| Aspek | Poin |
|---|---:|
| Layanan dan dashboard berfungsi | 15 |
| Logging terstruktur dan korelasi trace | 20 |
| Metrics, window, percentile dan alert | 25 |
| Diagnosis drill serta verifikasi pemulihan | 30 |
| Laporan dan penjelasan individual | 10 |
| **Total skala aktivitas** | **100** |

Penerapan skala aktivitas mengikuti kontrak kelas. Nilai didasarkan pada ketepatan bukti dan penjelasan, bukan kewajiban menyamai latency perangkat penyusunan. Siapkan demonstrasi individual sekitar 2 menit dengan satu pertanyaan pilihan dosen.

## 11. Menghentikan dan mengulang praktikum

Tekan **Ctrl+C pada terminal 1**. Parent process akan menghentikan dua child service yang dibuatnya. Jangan menutup proses asing atau mematikan semua proses Python di laptop.

Metrics di memori kembali mulai dari nol jika API direstart. File log/span lokal dan evidence tetap tersimpan. Gunakan label baru untuk pengulangan, misalnya `slow2`; jangan menggabungkan angka dari sesi API yang berbeda seolah satu counter kontinu. Trace ID acak membantu membedakan request antarsesi.

## 12. Troubleshooting dan batas lingkungan

| Gejala | Pemeriksaan |
|---|---|
| Port digunakan | Pilih dua port lain melalui opsi `serve`, jangan mematikan proses lain sembarangan |
| Terminal 2 tidak menemukan endpoints | Jalankan `serve` lebih dahulu, gunakan folder yang sama |
| Service gagal startup | Periksa `.runtime/api-console.log` atau `fee-console.log` |
| Dashboard NO_DATA | Periksa minimum 20 request valid dan traffic terakhir ≤ 60 detik |
| Snapshot tidak dapat diambil | Pastikan terminal 1 aktif dan service API merespons |
| Trace tidak ditemukan | ID valid dari fase yang sama, file telemetry belum dihapus |
| `label bukti sudah ada` | Pilih label baru agar bukti sebelumnya dipertahankan |
| Counter setelah restart berbeda | Metrics di memori mulai dari nol; laporkan sesi baru |
| Slow tidak muncul pada trace terbaru | Pilih trace dari file fase slow, bukan request setelah recovery |

Kunci dan request hanya untuk latihan lokal. Log/span tidak memiliki rotasi atau retensi otomatis, dan pencarian trace membaca file lokal. Sampling, deployment monitoring terdistribusi, sinkronisasi jam antarmesin, serta authorization dashboard production berada di luar starter.

Kode diuji pada Python 3.12.14, termasuk dua proses HTTP nyata, empat fase traffic, korelasi empat span, file runtime key, pengambilan dashboard dan penghentian proses. Hasil uji mengukur lingkungan tersebut, bukan kapasitas aplikasi production.

## Referensi

- Materi pendamping: `Materi_SDI_Minggu_12_Observability.md`.
- OpenTelemetry signals: https://opentelemetry.io/docs/concepts/signals/
- OpenTelemetry traces: https://opentelemetry.io/docs/concepts/signals/traces/
- Context propagation: https://opentelemetry.io/docs/concepts/context-propagation/
- W3C trace context: https://www.w3.org/TR/trace-context/
- Google SRE monitoring: https://sre.google/workbook/monitoring/
- Google SRE alerting: https://sre.google/workbook/alerting-on-slos/

Dokumentasi diperiksa 15 November 2026.
