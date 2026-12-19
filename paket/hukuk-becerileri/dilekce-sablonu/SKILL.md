---
name: dilekce-sablonu
description: "Kullanıcının kendi DOCX dilekçe şablonundan (önceki bir dosyadan kalma) yeni bir dilekçe üretilirken eski taraf adı, adres, kimlik, dosya numarası ve tarihin yeni işe sızmasını tarar ve engeller. Yalnız 'şablondan/eski dilekçeden yeni dilekçe türet' işlerinde kullanılır. Sıfırdan veya atıflı dilekçe yazımı, usule uygun detaylı taslak için atifli-dilekce-yazimi; HMK usul/esas analizi için hmk-dava-analizi; emsal bulma ve atıf doğrulama için emsal-karar-atif-dogrulama kullanılır, bu beceri onların yerine geçmez."
---

# Dilekçe Şablonu (eski veri sızıntı kontrolü)

## Amaç

Kullanıcının şablonunu biçim kaynağı olarak kullan; eski dosyanın kişisel
verilerini yeni işe taşımadan güvenli bir dilekçe taslağı oluştur. Dilekçenin
içeriğini yazma, atıf ve emsal işini `atifli-dilekce-yazimi` ve
`emsal-karar-atif-dogrulama` becerileri yürütür; bu beceri yalnız şablon
kaynaklı sızıntı kapısıdır.

## Gizlilik (KVKK Kalkanı)

Şablon ve yeni dosya verisi kişisel veri içerir. Kullanıcı "KVKK Kalkanı MCP'yi
kullan" derse belgeyi Python, Read, Bash, PowerShell, cat vb. ile açma; yalnız
`maskele_belge`/`maskele_metin` çıktısını işle, gerçek değere dönüşü yalnız
`geri_yukle` ile yap. Bu durumda `scripts/scan_template_leaks.py` yalnız
MCP'den dönen maskeli metne uygulanır; belge dosyasına doğrudan verilmez. MCP
okuyamazsa dur ve kullanıcıya bildir. Tarama bulgularını sohbette ham kişisel
veri yerine bulgu türü ve konumuyla özetle.

## İş akışı

1. Şablonu kullanıcının belirttiği konumdan al (varsayılan klasör
   varsaymadan sor). Şablonun üzerine yazma.
2. Mahkeme, taraflar, konu, olaylar, hukuki sebepler, deliller ve sonuç/talep
   alanlarını ayrı ayrı eşleştir. Eksik esaslı alanı kullanıcıdan sor.
3. Şablondan gelen tüm isim, adres, kimlik, dosya numarası ve tarihleri yeni
   veri listesiyle karşılaştır. Yeni dosyaya ait izinli değerleri küme olarak,
   biliniyorsa eski dosyanın değerlerini `old_values=` ile vererek çağır:
   `scan_text(metin, izinli_degerler, old_values=eski_degerler)`
   (`py -3`; `<beceri-klasörü>/scripts` yolu `sys.path`'e eklenir).
   Bulgular `possible_old_<tür>:satır:sütun:maskeli_değer` biçimindedir (tür:
   identity, date, case_number, national_id, value); ham değer yazdırılmaz,
   konumdan şablonda bul ve düzelt. Bulgu varsa kullanıcı düzeltmeden çıktı üretme.
4. Tarayıcının kapsamı: Ad Soyad (baş harfi büyük ve TAMAMEN BÜYÜK HARFLİ),
   gg.aa.yyyy ve yyyy-aa-gg tarihler, `yıl/numara` dosya numaraları ve 11
   haneli kimlik numaraları yakalanır; izinli değer karşılaştırması biçimden
   bağımsızdır (ör. `01.02.2026` = `1/2/2026`). Kapsam dışı: serbest adres
   metni ve listelenmeyen kişisel veri biçimleri. DOCX üstbilgi, altbilgi,
   dipnot ve metin kutusu metnini ÇAĞIRAN çıkarmalıdır; tarayıcı yalnız
   verilen metni görür. Bu metinleri çıkarıp ayrıca tara ya da elle denetle.
   Sıfır bulguyu "temiz" sayma; kullanıcıya hangi bölümlerin tarandığını söyle.
5. Sonuç ve talep bölümünü ayrıca ön izleme olarak göster. Kullanıcı onayı al.
6. Yeni dosyayı tarih ve konu içeren yeni adla kaydet.

Yargı kararı, mevzuat, daire, esas/karar numarası veya alıntı uydurma.
Doğrulanmamış emsali dilekçeye ekleme; emsal doğrulamasını
`emsal-karar-atif-dogrulama` ile yap, doğrulanmış emsal için de kullanıcıdan
ekleme onayı al.

Ayrıntılı bölüm sırası için [dilekçe yapısı](references/petition-structure.md)
dosyasını oku.

## Kontrol özeti

| Kontrol | Çıktı şartı |
|---|---|
| Taraf ve dosya verileri | Kullanıcı verisiyle birebir eşleşme |
| Eski veri taraması | Sıfır çözülmemiş bulgu + kapsam dışı alanların elle kontrolü |
| Emsal | Doğrulanmış ve eklenmesi onaylanmış |
| Sonuç/talep | Ayrı ön izleme onayı |
| Dosya | Kaynak şablondan farklı yeni ad |

Testler: beceri klasöründe `py -3 -B -m unittest discover -s tests -q`.
