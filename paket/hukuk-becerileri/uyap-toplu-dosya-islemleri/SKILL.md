---
name: uyap-toplu-dosya-islemleri
description: "UYAP Avukat Portalında mesajda yazılan veya Excel/CSV ile verilen BİRDEN ÇOK icra dosyasını kullanıcının girişli, görünür tarayıcı oturumunda sıralı sorgulamak/açmak, istenen belgeleri yerel klasöre indirmek ve sonuçları kayıt defterine yazmak için kullanılır. Yalnız okuma/sorgulama/indirme yapar; UYAP'a yükleme, gönderme, imza yapmaz. Tek dosya incelemesi, dilekçe yazımı (atifli-dilekce-yazimi), HMK analizi (hmk-dava-analizi) veya emsal/atıf kontrolü (emsal-karar-atif-dogrulama) için kullanılmaz."
---

# UYAP Toplu Dosya İşlemleri

## Ön koşullar (başlamadan kontrol et)

- Python: `py -3` (3.14). Yardımcılar yalnız standart kütüphane kullanır.
- Tarayıcı: kullanıcının girişli UYAP oturumunu görebilen bir Claude Code
  tarayıcı aracı gerekir (Claude in Chrome ya da yerleşik tarayıcı bölmesi;
  ilgili becerisini önce oku). Böyle bir araç yoksa DUR ve kullanıcıya bildir;
  tarayıcıyı terminal/CDP ile başlatma.
- Excel/CSV girdisi için `xlsx` becerisiyle salt okunur aç; makro çalıştırma.
  Beceri veya okuyucu yoksa CSV'ye dışa aktarmasını iste.
- Çalışma kökü: yazma izni olan, kullanıcının belirttiği bir klasör (varsayılan
  uydurma). İndirmeler `<çalışma-kökü>/UYAP/<dosya-anahtarı>/` altına gider.
- `uyap_open_case`, `computer_use`, Hermes oturumu, Jev gibi araçlar bu ortamda
  YOKTUR; kullanma, varmış gibi davranma.

## Gizlilik (KVKK Kalkanı)

Excel ve ekran içerikleri borçlu/muhatap adı gibi kişisel veri taşır. Kullanıcı
"KVKK Kalkanı MCP'yi kullan" derse girdi dosyasını Python, Read, Bash,
PowerShell, cat vb. ile ASLA açma; yalnız `maskele_belge`/`maskele_metin`
çıktısını işle, gerçek değere dönüşü yalnız `geri_yukle` ile yap. Bu modda
`scripts/uyap_batch.py` doğrudan dosyaya verilmez; maskeli satır listesiyle
çalış. MCP okuyamazsa dur ve bildir. Kayıt defterine (`details`) ekran metni,
muhatap adı gibi ham kişisel veri yazma; yalnız durum ve teknik alanları yaz.

## Yetki sınırı

Yalnız okuma, sorgulama ve kullanıcının aynı istekte açıkça "indir" dediği belge
türlerini yerel klasöre indirme işlemi yap. Yükleme, gönderme, imzalama, ödeme,
düzenleme, not ekleme ve silme yapma. "İndir" izni yalnız belirtilen dosya
listesi ve belge türü için yerel indirmedir.

MFA, e-imza, mobil imza veya CAPTCHA adımını kullanıcı yapar. Bunları atlatma,
şifre/çerez/oturum anahtarı okuma ya da dışa aktarma.

## İş akışı

1. Dosyalar mesajda yazılmışsa birim + yıl + numara listesini doğrudan kullan.
   Excel/CSV varsa [Excel sözleşmesine](references/excel-contract.md) göre sütun
   eşlemesini ve geçerli/hatalı/tekrar sayılarını ön izleme olarak göster.
   CSV için `read_csv(path)` (UTF-8, BOM'lu/BOM'suz, virgül veya noktalı
   virgül; kaynak satır numaralarını korur). Excel için `xlsx` becerisiyle
   okunan satır sözlüklerine `normalize_rows(rows, *, source_rows=None)`
   uygula; boş satırlar önceden silindiyse gerçek satır numaralarını
   `source_rows` ile ver. Çakışan/tekrarlı başlık, yıl-numara çelişkisi ve
   boş birim satır hatasıdır; `İcra Dairesi Tanımı` gibi `İ` başlıkları ve
   `2026.0` biçimli tam sayılar desteklenir. Yine de ön izlemeyi gözle doğrula.
2. Görünür girişli UYAP oturumunu kullan; yoksa resmi adresi
   `https://avukat.uyap.gov.tr/` bir kez aç ve girişi kullanıcıya bırak.
   [Tarayıcı protokolünü](references/uyap-browser-protocol.md) uygula.
3. Dosyaları tek tek, sıralı sorgula (tek sekme, paralel yok). Birim + yıl +
   numara tam eşleşmeden belgeye girme. Her satır en fazla iki deneme alır;
   parti 20 satırdır, sonra durakla ve durumu kaydet.
4. Açıkça istenen belgeyi tarayıcının indirme konumundan al ve
   `scripts/finalize_download.py` ile `<çalışma-kökü>/UYAP/<dosya>-<özet>`
   altına yerleştir. Çağrı: `finalize_download(temp_file, work_root, case_key,
   {"filename": ...}, temp_root=<indirme-klasörü>)`; kaynak çalışma kökünün
   dışındaysa `temp_root` zorunludur. Yardımcı geçici adla kopyalar, özeti
   doğrular, üzerine yazmadan atomik yayımlar; sembolik bağ/junction reddedilir,
   Windows ayrılmış adları düzeltilir. Yalnız Windows'ta çalışır. Dönen
   `relative_path` ve `sha256` değerlerini kayda geçir.
5. Durumları (başarılı, bulunamadı, belirsiz, giriş gerekli, erişim engelli,
   hata) `BatchLedger` ile yerel kayıt defterine yaz; kaldığı yerden devam et.
   `BatchLedger.open(work_dir, input_sha256)` 64 karakterlik SHA-256 ister ve
   `with` ile (ya da `close()` ile) kapatılır; aynı listeye ikinci eşzamanlı
   çalıştırma kilitle reddedilir (`ledger_locked`). `case_key` dosya sorgusunu,
   `row_key` belge/işlem takibini tanımlar; aynı dosyada iki belge türü iki
   ayrı satırdır. Deneme sayısını `record(row_key, status, details, attempt=n)`
   ile yaz. İndirme başarısını `status="success"` ve `details={"relative_path":
   ..., "sha256": ...}` ile kaydet; kayıt dosyanın özetini doğrular. Başka
   `details` verisi saklanmaz. Bozuk defter `corrupt_ledger` hatası verir;
   geçerli yedeği geri yüklemeden devam etme.
6. Kullanıcı talep cinsi istiyorsa yalnız görünür safahat, evrak ve dosya
   durumuna dayanarak **önerilen** talep cinsini ve gerekçesini ayrı sütunlara
   yaz. Kaynak ekran/tarih yoksa `İnceleme gerekli` yaz. Menüde görmediğin
   seçeneği varmış gibi söyleme. Hiçbir talebi gönderme.
7. Sonuç çalışma kitabı istenmişse kaynak Excel'e dokunmadan yeni tarihli
   XLSX üret (`xlsx` becerisi). Parti bitmeden "tamamlandı" sonucu teslim etme;
   ara sonuçta tamamlanan/bekleyen sayısını belirt.

## Durma ve devam kuralları

| Durum | Kapsam |
|---|---|
| Birim/dosya/muhatap uyuşmazlığı, tek dosyanın açılamaması | Yalnız o satır durur; sebebi sonuca yaz, sonraki satırlara geç |
| CAPTCHA, oturum sonu, portal uyarısı, hız kısıtı, beklenmeyen sayfa, erişim yetkisi sorunu | Bütün parti durur; kullanıcıya bildir |

- Başarılı satırları yeniden sorgulama. Aynı görünümde iki başarısız denemeden
  sonra o satırı kaydedip dur.
- Zaman aşımı oturum sonu demek değildir: aynı oturumda tek gözlem al, yoksa
  kullanıcıya bildir; tarayıcıyı kapatma/sıfırlama/yeni oturum açma.
- Sorgu formu hatasında ana sayfayı yeniden açıp ekranı sıfırlama.
- Dosya No alanında yazılı numara yetmez; alanın gerçek değeri hedef numara
  olmalı. Değer kalmıyorsa Tab ile alandan çık, tek gözlemle doğrula.
- Oturum yokken bütün satırları "Sorgulanamadı" yazıp nihai dosya üretme.
- Safahat okunmadıysa tarih/açıklama için başarı kaydetme; sayfalama
  tamamlanmadıysa bütün geçmişin okunduğunu iddia etme; aynı günün sırası
  belirsizse aynı tarihli işlemleri birlikte belirt.
- Portalda doğrulamadığın bir toplu sorgu/UDF aktarım hizmetini varmış gibi önerme.

## Yaygın hatalar

| Hata | Doğrusu |
|---|---|
| Paralel sekmelerle hızlanmak | Tek sekme, sıralı sorgu |
| Benzer dosya numarasını kabul etmek | Üç alanı tam eşleştir |
| İndirme isteğini ödeme izni saymak | Yalnız yerel dosya indirme |
| Uyarıyı kapatıp devam etmek | Derhal dur |

## Yardımcı betikler ve testler

`scripts/compact_controls.py` yalnız yerel bir gözlem JSON'unu (`elements`
listesi) süzer; komut satırı (`--contains <terim...>`) aynıdır. Çıktıdaki
etiketler maskelidir ve `window_id`/`observation_id` taşır; koordinatı yalnız
aynı gözlem için kullan. Claude Code tarayıcı araçlarının çıktısı bu biçimde
olmayabilir; isteğe bağlıdır ve tarayıcıyı yönetmez. Testler: beceri klasöründe
`py -3 -B -m unittest discover -s tests -q`.
