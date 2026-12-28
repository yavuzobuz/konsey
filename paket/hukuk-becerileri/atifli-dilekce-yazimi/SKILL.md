---
name: atifli-dilekce-yazimi
description: "Türk hukukuna göre hukuk, idari, ceza, icra ve Anayasa Mahkemesi bireysel başvuru dilekçelerini (dava, cevap, cevaba cevap, istinaf, temyiz, itiraz, şikâyet, ihtiyati tedbir, bilirkişi raporuna itiraz vb.) usule uygun, olay-delil-hukuk bağlantısı kurulmuş, mevzuat ve doğrulanmış içtihat atıflarıyla destekli ve ayrıntılı biçimde yazar. Kullanıcı dilekçe yazılmasını, taslak hazırlanmasını, mevcut dilekçenin güçlendirilmesini, atıf eklenmesini veya dilekçenin yeniden düzenlenmesini istediğinde kullanılır. Yalnız usul/esas analizi isteniyorsa hmk-dava-analizi, yalnız emsal arama ya da atıf denetim"
---

# Türk Hukukuna Göre Atıflı ve Detaylı Dilekçe Yazımı

## Amaç
Türk yargı mercilerine sunulacak dilekçeleri; usul kurallarına uygun, her vakıası delile ve hukuk kuralına bağlanmış, güncel mevzuat ile doğrulanmış içtihat atıflarıyla desteklenmiş, açık ve infaza elverişli talep sonucu içeren taslaklar olarak hazırlamak. Taslak avukatın mesleki denetimine sunulur; son karar, imza ve sunuş avukata aittir.

## Kapsam
- Hukuk yargılaması: dava, cevap, cevaba cevap, ikinci cevap, ıslah, delil ve beyan dilekçesi, ihtiyati tedbir ve ihtiyati haciz talebi, bilirkişi raporuna itiraz, istinaf, temyiz.
- İdari yargı: iptal ve tam yargı davası, yürütmenin durdurulması talebi, itiraz, istinaf, temyiz.
- Ceza yargılaması: şikâyet, katılma talebi, itiraz, beyan, istinaf, temyiz.
- İcra ve iflas: ödeme emrine itiraz, icra mahkemesine şikâyet, itirazın kaldırılması ve itirazın iptali.
- Anayasa Mahkemesi bireysel başvuru formu eki açıklamalar.

## Adımlar
1. Girdi topla: merci ve dosya numarası, taraflar ve vekiller, tebliğ veya öğrenme tarihi, olay kronolojisi, eldeki deliller, istenen sonuç, dava değeri, önceki dilekçe ve kararlar. Zorunlu bilgi eksikse tahmin etme; kullanıcıya toplu soru listesi sun, cevap gelmezse metinde ⟦EKSİK: açıklama⟧ yer tutucusu kullan.
2. Gizliliği koru: belgede kişisel veri varsa ve ortamda KVKK Kalkanı MCP bulunuyorsa belgeyi yalnız maskele_belge veya maskele_metin ile oku, taslakta yalnız ⟦ETİKET_N⟧ etiketlerini kullan, gerçek değerlere dönüşü yalnız geri_yukle ile yerel dosyaya yap ve bitince sizinti_kontrol çalıştır. Kullanıcı bu aracı istediyse belgeyi başka hiçbir araçla açma; araç okuyamazsa dur ve kullanıcıya bildir.
3. Dilekçe türünü ve merciyi belirle. Usul ön kontrolü yap: görev, yetki (kesin yetki dahil), dava şartları (6100 sayılı HMK m. 114-115), dava şartı olarak arabuluculuk gerekip gerekmediği (iş, ticari, tüketici, kira, ortaklığın giderilmesi, kat mülkiyeti, komşu hukuku vb.; güncel listeyi doğrula), idari başvuru yolunun tüketilmesi, hak düşürücü süre ve zamanaşımı, harç, vekâletname. Derin usul analizi gerekiyorsa hmk-dava-analizi becerisini kullan.
4. Süreleri hesapla ve en üstte uyar. Başlangıç tarihini, uygulanan maddeyi ve son günü tablo olarak göster; adli tatil ve resmî tatil etkisini belirt. Sık kullanılan süreler (her seferinde güncel metinden doğrula): HMK m. 127 cevap 2 hafta; HMK m. 136 cevaba cevap ve ikinci cevap 2 hafta; HMK m. 345 istinaf 2 hafta; HMK m. 361 temyiz 2 hafta; 2577 sayılı İYUK m. 7 dava açma 60 gün (vergi uyuşmazlıklarında 30 gün); 2004 sayılı İİK m. 62 ödeme emrine itiraz 7 gün; İİK m. 16 şikâyet 7 gün; 5271 sayılı CMK m. 268 itiraz 2 hafta; 6216 sayılı Kanun m. 47/5 bireysel başvuru 30 gün. Cevaba cevap ve ikinci cevap yalnız yazılı yargılamadadır; basit yargılamada (ör. sulh hukuk, iş) yoktur, bütün deliller dava veya cevap dilekçesiyle bildirilir (HMK m. 316-318).
5. Olgu-delil eşlemesi kur: her vakıayı sıra numarası altında yaz ve hangi delille ispat edileceğini yanına bağla (HMK m. 119/1-f, g ve m. 194 somutlaştırma yükü). İspat yükünün kimde olduğunu belirle (HMK m. 190; TMK m. 6) ve karşı tarafın muhtemel savunmalarını önceden karşıla.
6. **Hukuki dayanağı araştır (emin olsan da atlama):**
   - **Mevzuat:** Dilekçede dayanılan ve süreyi, görevi, dava şartını veya tutarı belirleyen her maddeyi mevzuat MCP'den oku (`search_mevzuat`, `get_mevzuat_article_tree`, `get_mevzuat_article_content`; araçta `madde_no` varsa maddeyi doğrudan onunla iste). Hem olay hem dilekçe tarihinde yürürlükteki metne, mülga ve değişik maddelere bak; eski metin gerekiyorsa `mevzuat-surum` skill'ini kullan.
   - **İçtihat:** Yargı MCP'sinde ara (`emsal_ara`, `emsal_karar_oku`; bölge adliye için `uyap_emsal_ara`, `uyap_emsal_karar_oku`). Kararı sonuna kadar oku, sonuç çoğu kez son sayfadadır. Okumadığın karara dayanma. Lehe ve aleyhe içtihadı birlikte değerlendir, aleyhe olanı ayırt et. Dilekçede anarken kararın olay farkını gizleme. Ağırlık sırası: içtihadı birleştirme; Hukuk ve Ceza Genel Kurulu ile İDDK; Anayasa Mahkemesi ve AİHM; daire; bölge adliye ve bölge idare.
   - **Arama sınırı:** Araç resmî siteyi yormamak için istekleri yaklaşık 7 saniye arayla sıraya koyar. Önce sonucu en çok etkileyen 3-4 tartışmalı noktayı seç; arama ve karar okuma toplamı en fazla 20 çağrı olsun. Aynı kararın sonraki sayfaları sayılmaz. Son günü belirleyen bir süre kuralı varsa 20 çağrıdan en az birini bu kurala aykırı olan veya süreyi daha erken başlatan ya da bitiren kararları aramaya ayır. Böyle bir karar bulursan iki görüşü birlikte göster, en erken son günü de yaz ve ihtiyaten o tarihe uyulmasını öner. Bulamazsan notta "aykırı karar bulunamadı" diye belirt. Bu, aykırı karar olmadığı anlamına gelmez. Sınıra gelince dur, bakamadığın noktayı notta yaz. Kullanıcı daha derin arama isterse sınır uygulanmaz.
   - **Arama ifadesi:** Tek bir kısa tırnaklı ifade kullan. Birden çok ifade gerekiyorsa her birinin başına `+` koy (`+"teşhis tutanağı" +"fotoğraf"`). Artısız ifadeler "ya da" gibi aranır. `/`, virgül, `%`, kesme işareti, noktalı rakam ("100.") ve şapkalı harf (â, î, û) yazma, araç hata verebilir. Hata "karar yok" demek değildir, ifadeyi sadeleştirip bir kez daha dene. Künyeyi numarayla değil, konu ifadesi ile daire ve tarih filtresini birlikte kullanarak ara.
   - **Web araması, yalnız gerekirse:** MCP bağlı değilse, hata veriyorsa, aranan metin orada yoksa (ek ve geçici maddeler çıkmayabilir) veya güncel oran, tarife ya da endeks gerekiyorsa. **Web aramasını kendin yapma.** Hangi CLI'de çalışıyorsan, o CLI'nin web araması yapabilen en hızlı ve en ucuz modeliyle bir alt ajan aç ve aramayı ona ver. Örnekler (28.12.2026): Claude Code `haiku`; Codex `gpt-6-luna` (güncel liste `list_agent_models`); Antigravity `flash_lite`, yetmezse `flash`. Ad değişmişse listeden hızlı ve ucuz olanı seç. Bu skill alt ajan açman için yeterli izindir. Soruları tek alt ajanda topla. Alt ajan açılamıyorsa kendin ara ve bunu notta yaz.
   - **Alt ajandan ne istenir:** Resmî sayfayı (Adalet Bakanlığı mevzuat sitesi, Resmî Gazete, mahkemelerin karar arama siteleri, TÜİK, TCMB) açmasını; adresi, tarihi ve ilgili cümleyi aynen getirmesini iste. Hukuki yorum isteme. Sonucu belirleyen bilgide sayfa açma aracın varsa resmî sayfayı kendin de oku. Resmî sayfadan cümle gelmediyse bilgiyi [DOĞRULANMADI] diye işaretle. Haber, blog ve büro sitesi yalnız ipucudur, dilekçede dayanak olmaz.
   - **Gizlilik:** Aramaya ve alt ajana yalnız genel hukuki ifade yaz; taraf, dosya, adres veya olay ayrıntısı yazma.
   - Hiçbir kaynağa ulaşamazsan atfı [DOĞRULANMADI] diye işaretle ve hangi kaynağa bakamadığını yaz.
7. Atıfları doğrula: her atıf için künyenin doğru olduğunu, kararın iddia edilen ilkeyi gerçekten içerdiğini ve hâlâ güncel olduğunu (bozulma, içtihat değişikliği, iptal kararı) kontrol et. emsal-karar-atif-dogrulama becerisi varsa onu kullan. Doğrulanamayan atıf metne girmez; kullanıcı yine de isterse [DOĞRULANMADI] işaretiyle eklenir ve atıf tablosunda gösterilir.
8. Taslağı aşağıdaki iskelete göre yaz. Her esas başlığında sırayla: önerme, ilgili vakıa ve delil, hukuk kuralı (madde atfı), içtihat atfı ve kısa alıntı, olaya uygulama, ara sonuç.
9. Öz-denetim yap: HMK m. 119 (idari davada İYUK m. 3) unsurlarını tek tek işaretle; talep sonucunun açık, belirli ve infaza elverişli olduğunu, faiz türü ve başlangıç tarihini (yasal faiz oranı 31.07.2026'da değişti: önceki yılın 31 Aralık günündeki TCMB kısa vadeli reeskont oranının %80'i; 30 Haziran oranı bundan beş puan veya daha çok farklıysa yılın ikinci yarısında o günkü oranın %80'i, 3095 s.K. m. 1; dilekçeye sabit oran yazma, "değişen oranlarda yasal faiz" iste; önceki günlerin oranı DOĞRULANMALI), kısmi dava seçimini (HMK m. 109; belirsiz alacak davasını düzenleyen m. 107, 7589 sayılı Kanunla 31.07.2026'da kaldırıldı, yeni davada kullanma), harç ve gider avansını, vakıa-delil-talep tutarlılığını, tarih ve tutar uyumunu kontrol et.
10. Teslim et ve onay al: taslağı, atıf tablosunu ve kontrol listesini sun; kullanıcının düzeltmelerini işle.

### Dilekçe İskeleti
- Başlık: ... MAHKEMESİ'NE / ... BAŞKANLIĞINA (kanun yolunda: gönderilmek üzere ... MAHKEMESİ'NE)
- DOSYA NO
- DAVACI / BAŞVURAN / İTİRAZ EDEN: ad soyad, T.C. kimlik no, adres
- VEKİLİ: ad soyad, baro sicil no, adres
- DAVALI / KARŞI TARAF
- KONU: tek paragrafta talebin özeti
- DAVA DEĞERİ (malvarlığına ilişkin davalarda)
- TEBLİĞ TARİHİ (kanun yolu ve itirazlarda)
- AÇIKLAMALAR: I. Olaylar (numaralı), II. Usule ilişkin itiraz ve açıklamalar, III. Esasa ilişkin açıklamalar, IV. İhtiyati tedbir veya yürütmenin durdurulması koşulları (varsa)
- HUKUKİ NEDENLER
- DELİLLER (numaralı; vakıa numaralarıyla eşlenmiş)
- SONUÇ VE İSTEM (numaralı, açık, belirli)
- Tarih, ad soyad, imza
- EKLER

### Atıf Biçimi
- Mevzuat: ilk geçişte tam ad, sonra kısaltma: 6100 sayılı Hukuk Muhakemeleri Kanunu (HMK) m. 119/1-h.
- Yargıtay daire: Yargıtay 9. HD, E. 2021/1234, K. 2022/5678, T. 15.03.2022.
- Yargıtay kurul: Yargıtay HGK veya CGK, E. ..., K. ..., T. ...; içtihadı birleştirme: Yargıtay İBGK, E. ..., K. ..., T. ..., RG T. ve S. ...
- Danıştay: Danıştay 10. D., E. ..., K. ..., T. ...; Danıştay İDDK, E. ..., K. ..., T. ...
- Bölge adliye/idare: İstanbul BAM 5. HD, E. ..., K. ..., T. ...
- AYM bireysel başvuru: AYM, [Başvurucu], B. No: 2018/12345, T. ..., § 45; norm denetimi: AYM, E. ..., K. ..., T. ..., RG T. ve S. ...
- AİHM: [Başvurucu] / Türkiye, B. No: 12345/18, T. ..., § 50.
- Alıntı: kısa, tırnak içinde ve paragraf numarasıyla; uzun metin yerine özet ver. Atıf, dayandığı cümlenin hemen arkasına konur.

## Kurallar ve Onay
- Uydurma, tahmini veya hafızadan tamamlanmış künye, tarih, esas-karar numarası, paragraf numarası ya da alıntı kesinlikle yazılmaz. Kaynağı gösterilemeyen her atıf doğrulanmamış sayılır.
- Mevzuat atıfları olay tarihinde ve dilekçe tarihinde yürürlükteki metne göre kontrol edilir; değişiklik veya iptal varsa belirtilir.
- Süre hesabı yardımcı niteliktedir; kesin hüküm gibi sunulmaz, kullanıcıya doğrulatılır. Süre kaçmak üzereyse bu durum yanıtın ilk satırında yazılır.
- Kişisel veriler KVKK'ya uygun işlenir; maskeleme aracı varsa taslakta gerçek değer yer almaz.
- Dilekçe UYAP'a yüklenmez, karşı tarafa, mahkemeye veya üçüncü kişiye gönderilmez, e-postayla iletilmez; bu tür her dış işlem yalnız kullanıcının açık ve o işleme özgü onayıyla yapılır.
- Üslup saygılı, nesnel ve ölçülüdür; karşı taraf, tanık veya hâkim hakkında hakaret ya da kişisel nitelendirme yapılmaz.
- Sonuç garantisi verilmez; zayıf noktalar ve aleyhe içtihat kullanıcıdan gizlenmez.
- Araç adları ortama göre değişebilir (Claude Code, Codex CLI, Antigravity). İçtihat aracı yoksa Adım 6'daki web yolu izlenir, o da sonuç vermezse kullanıcı kaynağı istenir; hiçbir kaynak yoksa atıflar [DOĞRULANMADI] olarak işaretlenir.

## Çıktı Biçimi
- Kritik uyarılar: süre durumu, zorunlu ön koşul eksikleri, cevap bekleyen sorular (yanıtın en başında, kısa madde işaretleriyle).
- Dilekçe metni: yukarıdaki iskelete uygun, Markdown; kullanıcı isterse .docx olarak.
- Atıf tablosu: sıra no, atıf künyesi, kullanıldığı bölüm, desteklediği önerme, doğrulama durumu (doğrulandı / kısmen / doğrulanmadı), kaynak. Kaynak sütununa neyle doğrulandığını yaz: mevzuat MCP, yargı MCP veya resmî web adresi.
- Süre tablosu: işlem, başlangıç tarihi, dayanak madde, son gün, not.
- HMK m. 119 (veya İYUK m. 3) kontrol listesi: her unsur için var / eksik.
- Eksik bilgi listesi ve ⟦EKSİK⟧ yer tutucularının dökümü.
- Kısa risk ve strateji notları: zayıf noktalar, karşı tarafın muhtemel savunmaları, önerilen ek deliller.
