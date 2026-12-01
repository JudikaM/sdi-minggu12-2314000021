# SDI Minggu 12 — Observability dan Incident Drill

**Software Deployment and Implementation — TI247010, 3 SKS**  
Pengampu: Agus Barlianto, M.Kom.  
Durasi kelas: 150 menit. Mengikuti RPS minggu 12, Sub-CPMK 4.

## 1. Capaian dan kaitan dengan pertemuan sebelumnya

Minggu 10 memverifikasi deployment dan rollback. Minggu 11 menambahkan kontrol secret, pembatasan hak dan pemeriksaan keamanan kandidat. Minggu 12 menambahkan bukti operasi: apa yang terjadi setelah aplikasi menerima request, bagaimana mendeteksi gangguan, dan bagaimana memeriksa hasil mitigasi.

Setelah pertemuan ini, mahasiswa dapat:

1. Membedakan fungsi logs, metrics, dan traces dalam diagnosis gangguan.
2. Menghitung SLI dengan populasi request dan window yang dinyatakan jelas.
3. Menelusuri request melalui dua layanan dengan trace ID dan hubungan parent–child.
4. Menggunakan dashboard dan aturan alert, termasuk menangani kekurangan data.
5. Menjalankan latihan insiden, mencatat bukti, serta memverifikasi pemulihan menggunakan traffic baru.

RPS meminta dashboard/alert yang berfungsi dan laporan drill. Praktikum memakai dua proses HTTP lokal dan pustaka standar Python. Docker, Grafana, Prometheus, cloud, dan instalasi paket pip tidak diperlukan untuk jalur utama.

## 2. Kasus pembuka

Aplikasi koperasi tetap mengembalikan HTTP 200 pada `/health`, tetapi pengguna mengeluhkan perhitungan biaya yang lambat. Pada percobaan berikutnya, respons justru cepat, tetapi seluruh transaksi gagal.

Pertanyaan diagnosis:

- Apakah keluhan berasal dari kegagalan transaksi atau waktu respons?
- Apakah gangguan terjadi pada API yang menerima request atau pada layanan yang dipanggilnya?
- Apakah tindakan pemulihan memperbaiki pengalaman request baru?

Health check pada starter hanya memeriksa kemampuan proses merespons. Karena itu, pengukuran transaksi dan dependensi memberikan bukti tambahan.

## 3. Logs, metrics, dan traces

| Sinyal | Bentuk bukti | Pertanyaan yang dibantu |
|---|---|---|
| Logs | Catatan kejadian individual | Kejadian apa yang dicatat, di layanan mana, dan kapan? |
| Metrics | Angka agregat yang diukur | Berapa request gagal, seberapa lambat, dan bagaimana perubahannya? |
| Traces | Operasi/span yang saling terkait dalam satu request | Tahap mana yang memakan waktu atau mengembalikan error? |

Ketiganya saling melengkapi. Metrics membantu menemukan gejala, kemudian trace dan log yang berkaitan membantu mempersempit diagnosis. Bukti tersebut tetap perlu ditafsirkan dalam konteks sistem; nama operasi yang lambat tidak otomatis membuktikan akar penyebab database atau jaringan tertentu.

## 4. Logging terstruktur

Starter menulis satu objek JSON per baris. Field utamanya:

| Field | Makna |
|---|---|
| `timestamp` | Waktu UTC dengan timezone |
| `service` | `api` atau `fee` |
| `level` | INFO atau ERROR pada contoh ini |
| `route` | Nama route tanpa query string |
| `status` | HTTP status hasil operasi |
| `duration_ms` | Durasi pemrosesan yang diukur di server |
| `trace_id`, `span_id` | Penghubung kejadian dengan trace |

API key, header mentah, query string, nominal transaksi dan payload request tidak ditulis ke log. Pendekatan allowlist ini melanjutkan pembahasan secret minggu 11. Jangan menambahkan logging seluruh request ketika debugging karena dapat memperluas paparan credential atau data pribadi.

Trace ID menggunakan ID acak, bukan NIM, nama, atau nomor rekening. Pada sistem monitoring, label metrics sebaiknya memakai dimensi yang jumlah nilainya terkendali. ID setiap request lebih sesuai untuk penelusuran pada log/trace daripada dijadikan label metrics per request.

## 5. Metrics dan definisi SLI latihan

Populasi pengukuran starter adalah **request valid `/biaya` yang sudah selesai**. Input tidak valid dicatat terpisah. Request `/health`, dashboard, `/metrics.json`, dan perintah kontrol tidak ikut masuk denominator transaksi.

- Transaksi valid berhasil: HTTP 200.
- Transaksi valid gagal pada skenario ini: HTTP 503 dari dependensi atau dependensi tidak dapat dihubungi.
- SLI keberhasilan = request valid berhasil / seluruh request valid selesai × 100%.
- Error rate = request valid gagal / seluruh request valid selesai × 100%.

Pengukuran ini berbasis hasil HTTP. Ia tidak memeriksa penyimpanan data, ketepatan seluruh aturan bisnis, atau dampak transaksi nyata. Pada aplikasi production, definisi good event harus disesuaikan dengan kebutuhan bisnis.

### Counter total dan window

| Ukuran | Cakupan |
|---|---|
| `valid_total`, `errors_total` | Kumulatif sejak proses API mulai |
| `window_n`, `success_pct`, `error_pct`, `p95_ms` | Maksimal 20 transaksi valid selesai yang paling baru |
| `invalid_total` | Jumlah input tidak valid, terpisah dari transaksi valid |

Window latihan berbasis **jumlah request**, bukan satu menit atau lima menit. Sesudah pemulihan, error rate window dapat kembali 0% meskipun `errors_total` tetap lebih dari nol. Jangan mengubah counter historis menjadi nol agar dashboard terlihat pulih.

### P95 latency

Starter mengurutkan durasi server dan memakai metode nearest rank: posisi `ceil(0,95 × n)`. Untuk 20 sampel, P95 adalah durasi pada posisi ke-19 setelah pengurutan. P95 bukan nilai maksimum dan bukan rata-rata.

Contoh hitung yang ditetapkan untuk pembelajaran:

- 19 request berdurasi 10 ms dan satu request 400 ms: P95 = 10 ms.
- 18 request berdurasi 10 ms dan dua request 400 ms: P95 = 400 ms.

Durasi server mencakup pekerjaan API dan panggilan ke dependensi hingga hasil siap dikirim. Durasi `client_ms` pada laporan load juga mencakup komunikasi dan pembacaan respons oleh client. Dua ukuran tersebut tidak harus identik. Nilai latency aktual dipengaruhi perangkat dan penjadwalan proses.

## 6. Target dan aturan alert kelas

Target operasional latihan adalah keberhasilan minimal **95%** dan P95 server maksimal **250 ms**, pada 20 request valid terbaru yang cukup dan masih fresh. Angka ini dipilih untuk demonstrasi, bukan standar wajib aplikasi production atau perubahan target pada soal UTS.

Aturan pada `alert_rules.json`:

| Kondisi | Status |
|---|---|
| Belum ada 20 sampel valid | NO_DATA |
| Tidak ada transaksi valid baru selama lebih dari 60 detik | NO_DATA |
| Data cukup/fresh, error rate > 5% atau P95 > 250 ms | FIRING |
| Data cukup/fresh dan kedua batas terpenuhi | OK |

Tepat 5% error dan tepat 250 ms masih memenuhi batas. Ketika tidak ada sampel, persentase dan percentile tidak didefinisikan sebagai 100% atau 0 ms; dashboard menampilkan ketiadaan data.

Alert pada starter dihitung ketika metrics diminta. Dashboard memperbarui tampilan setiap dua detik. Ini alert visual untuk lab, tanpa pengiriman email/pesan, persistence rule, paging, atau evaluator production. Kegagalan mengambil metrics tampil sebagai ERROR pada browser.

Pada sistem produksi, rancangan alert perlu mempertimbangkan window waktu, traffic, durasi kondisi, reset time, serta tindakan operator yang diharapkan. Alert sebaiknya membantu operator menangani dampak yang bermakna, bukan menghasilkan notifikasi untuk setiap variasi kecil.

## 7. Trace ID, span, dan propagasi

Satu request valid normal pada starter menghasilkan empat span:

| Span | Service | Parent |
|---|---|---|
| `api.request` | api | Root, atau parent dari context masuk yang valid |
| `api.call_fee` | api | `api.request` |
| `fee.request` | fee | `api.call_fee` |
| `fee.lookup_simulated` | fee | `fee.request` |

API mengirim trace context melalui header `traceparent` kepada layanan fee. Trace ID tetap sama, sedangkan span ID berubah untuk operasi berbeda. Hubungan parent–child menunjukkan struktur panggilan lintas dua proses.

Instrumentasi dibuat manual untuk memahami mekanismenya. Header memakai format versi `00` dengan trace ID 32 karakter hex dan parent span ID 16 karakter hex. Starter selalu merekam semua request valid dan mengirim flag sampel `01`; dukungan lengkap `tracestate`, keputusan sampling, OTLP, Collector, dan SDK OpenTelemetry tidak diimplementasikan.

Durasi parent mencakup child. Jangan menjumlahkan keempat durasi seolah semuanya pekerjaan berurutan yang terpisah. Pada mode slow, waktu tunggu yang disuntikkan ada pada `fee.lookup_simulated`, sehingga parent di atasnya ikut panjang. Operasi ini memang simulasi; jangan menyebutnya query database nyata.

ID dan hubungan parent memberikan korelasi. Timestamp lintas host pada sistem nyata juga memerlukan perhatian terhadap sinkronisasi waktu. Durasi lokal dihitung dengan clock monotonic, sedangkan timestamp JSON memakai waktu UTC.

## 8. Arsitektur praktikum dan skenario

Dua proses terpisah berkomunikasi lewat HTTP pada loopback laptop:

- API: `127.0.0.1:8084`, menerima `/biaya`, menyediakan metrics, dashboard dan pencarian trace.
- Fee service: `127.0.0.1:8085`, melayani `/quote` serta kontrol mode yang memerlukan API key latihan.

Fungsi biaya dan pembacaan key berasal dari aplikasi minggu 11. Modul `business.py` dipertahankan sebagai sumber fungsi bisnis, sementara instrumentation dan komunikasi antarlayanan ditambahkan pada `services.py` serta `telemetry.py`. Repository/folder minggu 11 tetap terpisah.

| Fase | Mode dependensi | Gejala yang diharapkan |
|---|---|---|
| Baseline | normal | Semua request berhasil, latency rendah |
| Lambat | slow | Semua request berhasil, tambahan delay 350 ms |
| Gagal | error | Request valid mendapat HTTP 503 |
| Pulih | normal | Traffic baru berhasil dan window kembali normal |

Paket menyertakan contoh hasil uji lokal yang benar-benar dijalankan. Persentase dan hubungan antarspan dapat dibandingkan, tetapi latency dan trace ID tidak perlu sama persis dengan contoh.

## 9. Incident drill berbasis bukti

1. **Deteksi:** catat alert, window, dan dampak transaksi.
2. **Diagnosis:** pilih trace request bermasalah dan cari log dengan trace ID sama.
3. **Hipotesis:** jelaskan bagian yang lambat/gagal serta batas kesimpulan.
4. **Mitigasi:** pada simulasi, kembalikan mode dependency ke normal melalui kontrol yang diizinkan.
5. **Verifikasi:** kirim traffic baru dan periksa keberhasilan serta P95, bukan hanya `/health`.
6. **Pencatatan:** susun timeline, keputusan dan bukti dengan template laporan drill.

Latihan tidak melakukan rollback image atau restore database. Pemulihan mode adalah tindakan terkendali untuk memahami diagnosis dan verifikasi. Minggu 13 akan membahas recovery, backup/restore dan post-mortem lebih lanjut.

## 10. Pemetaan ke alat operasional

| Fungsi pada lab | Contoh jalur pengembangan production |
|---|---|
| Log JSON per service | Pengumpulan log terpusat dan pencarian terkontrol |
| Metrics JSON dan rule lokal | Instrumentasi metrics, penyimpanan time series dan evaluator alert |
| Span manual dan trace ID | SDK OpenTelemetry, propagasi context dan backend trace |
| Dashboard HTML lokal | Dashboard observability sesuai SLI layanan |

Prometheus/Grafana atau backend tracing dapat menjadi pengayaan setelah konsep dipahami. Endpoint metrics starter adalah JSON, bukan endpoint exposition Prometheus, dan berkas span JSONL bukan export OTLP. Jangan menyatakan tool tersebut telah terpasang hanya karena konsep yang dipakai sejenis.

## 11. Alokasi 150 menit

| Kegiatan | Menit |
|---|---:|
| Review deployment dan kasus pembuka | 10 |
| Logs, metrics, traces, serta definisi SLI | 20 |
| Demo dashboard dan dua layanan | 15 |
| Praktikum A: baseline dan log/metrics | 25 |
| Praktikum B: layanan lambat dan tracing | 30 |
| Praktikum C: error dan pemulihan | 25 |
| Review bukti dan laporan drill | 15 |
| Exit ticket | 10 |
| **Total** | **150** |

Panduan langkah, hasil acuan, rubrik dan template laporan ada pada paket praktikum.

## 12. Pertanyaan diskusi

1. Mengapa latency yang rendah belum cukup membuktikan layanan baik?
2. Mengapa counter error total tetap bertambah/tersimpan meskipun window sudah pulih?
3. Apa kesimpulan yang aman ketika status NO_DATA?
4. Mengapa durasi parent dan child tidak boleh langsung dijumlahkan?
5. Bukti apa yang menghubungkan satu log dengan request lintas dua layanan?
6. Bagaimana aturan lab ini perlu diubah untuk traffic production yang tidak tetap?

## Referensi

Dokumentasi diperiksa 15 November 2026.

- RPS SDI TI247010, tabel minggu 11–13.
- Materi/praktikum SDI minggu 11 dan starter code kelas.
- OpenTelemetry signals: https://opentelemetry.io/docs/concepts/signals/
- OpenTelemetry traces: https://opentelemetry.io/docs/concepts/signals/traces/
- OpenTelemetry context propagation: https://opentelemetry.io/docs/concepts/context-propagation/
- W3C Trace Context: https://www.w3.org/TR/trace-context/
- Google SRE monitoring: https://sre.google/workbook/monitoring/
- Google SRE alerting on SLOs: https://sre.google/workbook/alerting-on-slos/
- Python http.server: https://docs.python.org/3.12/library/http.server.html
