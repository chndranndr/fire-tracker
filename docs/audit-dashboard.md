# MERATUS · Audit teknis dan kritik UX · 16 Desember 2026

**Lolos uji tampilan generik.** Tipografi Saira Condensed, angka monospasi, peta dan anotasi sumber membentuk identitas konsol pemantauan yang khas. Empat kartu berpola sama, label kapital kecil dan terlalu banyak lencana membuat status data sulit diprioritaskan. Tidak terlihat judul gradien, kilau dekoratif atau panel kaca yang mendominasi.

**Teknis 11/20 dan UX 20/40** — keduanya cukup, perlu perbaikan signifikan. Dari 10 masalah, 0 P0, 5 P1, 5 P2 dan 0 P3. Dahulukan keterbacaan angka, arti nol, dan akses ke sumber. Tidak ditemukan bukti seluruh alur utama terblokir.

[Bukti desktop 1366 × 800](assets/audit-1366.jpg) · [Bukti ponsel 390 × 800](assets/audit-390.jpg)

## Skor teknis

| Dimensi | /4 | Dasar |
|---|---:|---|
| Aksesibilitas |2| Label dan fokus tersedia pada sebagian kontrol. Kontras, panel sumber dan jaringan bermasalah. |
| Performa |3| Data wilayah dimuat sesuai kebutuhan dan marker diproses bertahap. Riwayat nasional tetap dimuat di awal. |
| Responsif |1| Kontrol menutup data dan filter penting tersembunyi pada layar kecil. Desktop juga kehilangan ruang. |
| Tema |2| Token dasar tersedia. SVG menyimpan warna sendiri dan teks sekunder terlalu redup. |
| Antipola |3| Identitas kuat, kartu dan lencana berulang bersaing dengan data. |

## Skor heuristik Nielsen

| Heuristik | /4 | Bukti |
|---|---:|---|
| Status sistem |2| Waktu sinkronisasi terlihat di desktop, angka nol ambigu. |
| Kesesuaian dengan dunia pengguna |2| Wilayah administratif familiar, LKG dan shard tidak dijelaskan di tempat. |
| Kendali pengguna |3| Reset dan kembali tersedia, panel sumber sulit ditutup lewat keyboard. |
| Konsistensi |2| Cakupan header dan kartu berbeda, bahasa berganti. |
| Pencegahan kesalahan |2| Peringatan atribusi membantu, angka yang belum dimuat berisiko disalin. |
| Pengenalan tanpa mengingat |2| Filter bertahan tetapi tanggal dan cakupan keluar dari layar. |
| Efisiensi |2| Pencarian, urutan dan paginasi berguna, ruang analisis sempit. |
| Minimalisme |1| Kontrol peta dan Inspector bersaing dengan ringkasan. |
| Pemulihan |2| Data terakhir tersedia, petunjuk saat data usang terlalu teknis. |
| Bantuan |2| Katalog metodologi lengkap, jalan menuju sumber tertutup sebagian. |

## Temuan P1 · sebelum rilis

Lokasi mengacu pada index.html di repositori kecuali disebut lain. Periksa juga patch pembentuk saat menerapkan perubahan.

1. **Kontrol peta menutupi bukti** · Responsif · baris 543, 715, 1523–1550, 1623–1659 dan scripts/patch_v2_concessions_map_dashboard.py 221–235. Pada kedua tangkapan, zoom menutupi awal angka FIRMS. Pada 390 px panel lapisan menutupi kartu izin dan titik tengah tombol Provenance kedua menerima elemen lain. Kontrol Leaflet juga terdeteksi di Data. Gunakan /layout untuk membatasi kontrol ke Map dan kanvas peta aktif di Concessions. Uji seluruh digit dan klik setiap sumber di Overview serta Data.
2. **Belum dimuat terbaca sebagai nol** · Antipola informasi · 3674–3680, 1523–1549. Header Indonesia menulis 0 concession records, 0 dossiers dan 0/0 boundaries mapped. Kartu menampilkan 7.265 izin dan 12 dossier kurasi Kalimantan. Header memakai manifest aktif atau nol dan panjang daftar lokal. Pembaca dapat mengutip nol sebagai hasil observasi. Gunakan /clarify untuk memisahkan total nasional, dossier Kalimantan dan rekaman yang sudah dimuat. Tampilkan “Belum dimuat” saat manifest kosong. Beri label tanggal pada 19.716 deteksi harian dan rentang pada total empat hari. Uji sebelum dan sesudah memilih wilayah.
3. **Kontras teks kecil** · Aksesibilitas · 28, 388–400, 1324–1345. Axe mengukur #7a756c pada #0d0d0d sebesar 4,24 banding 1 di navigasi nonaktif, di bawah 4,5 untuk teks biasa (WCAG 1.4.3 AA). Pengguna sulit menemukan tampilan lain. Gunakan /colorize untuk menaikkan kontras token sekunder pada setiap latar dan uji ulang semua status aktif maupun nonaktif.
4. **Fokus panel sumber keluar layar** · Aksesibilitas · 746–761, 1687–1692, 2891–2916. Saat dibuka fokus tetap di pemicu, Escape tidak menutup panel. Saat tertutup tombol tutup masih memiliki tabIndex 0 pada x=720 di layar 390. Risiko fokus tak terlihat (WCAG 2.4.3 dan 2.4.7). Gunakan /harden untuk membuat panel tertutup inert, fokuskan judul saat dibuka, dukung Escape dan kembalikan fokus ke pemicu asal. Uji Tab dan Shift+Tab dari kartu maupun header.
5. **Simpul jaringan hanya merespons klik** · Aksesibilitas · 5891–5924. Grup SVG perusahaan dan partai tidak memiliki mekanisme aktivasi keyboard setara pada simpul. Pengguna keyboard kehilangan jalur langsung ke detail dan filter partai (WCAG 2.1.1 A). Gunakan /harden untuk menyediakan tombol bernama dalam daftar relasi tersinkron atau peran, fokus dan Enter/Spasi pada simpul interaktif. Uji hasilnya terhadap klik.

## Temuan P2 · iterasi berikutnya

6. **Inspector kosong memakai 337 px** · Responsif · 81, 698–710, 1681. Pada 1366 × 800, panel mulai di y=417 dan berakhir di y=754. Grafik dan tabel regional harus digulir meski belum ada pilihan. Gunakan /layout untuk melipat Inspector hingga ada objek terpilih. Pastikan menutup detail mengembalikan ruang dan posisi tabel.
7. **Tanggal dan Reset sulit ditemukan** · Responsif · 1344–1378 dan scripts/patch_v2_foundation_dashboard.py 502–515. Lebar isi filter 1.276 px pada layar 320, 390 dan 768 px dengan scrollbar tersembunyi. Hanya dua dari lima filter terlihat utuh pada 390 px. Gunakan /adapt untuk mempertahankan wilayah, tanggal dan tombol Filter dengan jumlah aktif. Tempatkan Reset di awal panel yang dapat dibuka.
8. **Kontrol sentuh rapat** · Responsif · 818–823, 922, 1390–1503, 1696–1697. Pada 390 px tinggi tombol navigasi dan paginasi 23 px, pilihan wilayah 26 px, slider 16 px. Salah sentuh dapat mengubah halaman atau waktu. Gunakan /adapt untuk memperbesar area interaksi hingga 44 px bila memungkinkan. Ini sasaran ergonomi. Pelanggaran WCAG 2.5.8 tidak disimpulkan dari tinggi saja karena ada pengecualian jarak.
9. **Status dan grafik sulit dipindai** · Tema dan antipola · 1364, 2210, 2644, 2769, 3510, 5887. “STALE (LKG)”, “shard” dan “GAP” meminta pembaca menerjemahkan istilah teknis. Label SVG 8–9 px dan warna literal tidak mengikuti perubahan token. Gunakan /clarify dan /typeset untuk menampilkan “Data terakhir tersedia · 28 Agu 2026”, menjelaskan periode tanpa observasi, dan memakai token kontras bersama untuk sumbu dan relasi. Pertahankan perbedaan nol, data parsial dan tidak tersedia.
10. **Riwayat penuh masuk saat awal** · Performa · 1702–1705, 1778. Resource Timing mencatat history.json 1.395.859 byte setelah dekode dan admin-index.json 152.322 byte. Pada koneksi terbatas pengguna ikut memuat riwayat meski hanya ingin memeriksa sumber. Gunakan /optimize untuk mengukur waktu siap tiap tampilan, lalu uji ringkasan awal dan pemuatan riwayat sesuai periode. Pertahankan hasil delta identik. Ukuran ini tidak mengukur transfer terkompresi atau membuktikan kelambatan produksi.

## Alur dan beban kognitif

**6 dari 8 gagal, kritis.** Fokus tunggal, ukuran kelompok, hierarki, satu keputusan per langkah, jumlah pilihan dan pengungkapan bertahap gagal. Pengelompokan visual dan persistensi konteks lintas tampilan membantu. Navigasi empat tujuan dan tiga pilihan grafik masih masuk akal. Lima filter bersama dan enam filter lokal konsesi (sektor, provinsi, partai, batas, keyakinan, platform) perlu dipisahkan menurut tugas. Tampilkan filter lanjutan saat diminta.

- **Jordan, pembaca baru** membuka Overview untuk mengutip angka. Nol di header dan ribuan izin di kartu merusak kepercayaan tepat sebelum ia memeriksa sumber.
- **Casey, pengguna ponsel** ingin mengganti hari lalu kembali ke cakupan awal. Tanggal dan Reset berada di ujung baris yang tidak memberi isyarat geser. Slider bawah tidak menjelaskan seluruh filter yang masih aktif.
- **Sam, pengguna keyboard** membuka Sumber & Status, tetap berada di header, lalu mencoba Escape. Di jaringan, simpul perusahaan juga tidak dapat diaktifkan dengan keyboard.

Tampilan awal terasa serius dan cocok untuk investigasi. Ketegangan tertinggi muncul saat memeriksa angka yang berbeda. Akhir alur seharusnya memberi kepastian melalui sumber, tanggal dan cakupan yang konsisten, lalu mengembalikan pengguna ke objek semula.

**Pertahankan** pemisahan deteksi dan atribusi, peringatan luas terbakar, label UTC/WIB, status data parsial, tabel wilayah yang dapat difokuskan, serta pemuatan per wilayah. Jadikan tabel wilayah contoh untuk akses keyboard di jaringan.

## Bukti dan batas pengujian

Build lokal hasil build_patched_html di Edge. Overview diperiksa visual pada 1366 dan 390 px, geometri tambahan pada 768 dan 320 px, tinggi 800 px. Axe dan pemeriksaan target klik pada Overview, Map, Concessions dan Data di 390 px. Jumlah elemen yang ditandai kontras berturut-turut 7, 6, 20 dan 19, termasuk elemen bersama. Jangan menjumlahkannya sebagai cacat unik. Detail dossier, jaringan, kepemilikan lahan, marker, grafik dan status gagal juga ditinjau dari kode. Belum menguji semua kombinasi wilayah, pembaca layar, pembesaran teks, perangkat fisik atau kegagalan layanan langsung. Data lokal menunjukkan sinkronisasi terakhir 28 Agustus 2026. Kesegaran situs produksi tidak diuji.

Impeccable CLI melaporkan 62 sinyal identik per berkas pada templat dan build. Ada 32 label UI terlalu kecil, 16 teks kecil, 11 kelompok kontras, satu masalah jarak huruf (1513), satu aksen samping (1659) dan satu pola tanda pisah. Hasil ukuran dan kontras selaras dengan pengamatan. Jarak huruf merupakan sinyal tambahan berprioritas rendah. Aksen peringatan dan tanda pisah pengisi KPI punya fungsi yang jelas sehingga dikeluarkan dari hitungan masalah. Server overlay meminta PRODUCT.md dan DESIGN.md yang belum tersedia. Tidak ada overlay aktif.

Gate python scripts/validate_build.py lulus, termasuk 75 tes Python, pengujian JavaScript, kontrak data dan sintaks build. Gate ini tidak memeriksa tumpang tindih visual.

## Urutan tindak lanjut yang disarankan

1. P1 /layout untuk memisahkan kontrol peta, lalu /clarify untuk menyelaraskan cakupan angka.
2. P1 /harden untuk fokus dan jaringan, lalu /colorize untuk kontras.
3. P2 /layout untuk Inspector, /adapt untuk filter dan target sentuh, /typeset untuk grafik dan /clarify untuk status.
4. P2 /optimize untuk riwayat, lalu /polish untuk memeriksa ulang empat tampilan dan ukuran layar yang sama.
