---
name: emsal-karar-atif-dogrulama
description: "Üzerinde çalışılan dava dosyasının hukuki konusuna uygun emsal kararları (Yargıtay, Danıştay, Anayasa Mahkemesi, Bölge Adliye/İdare Mahkemeleri, AİHM) bulur. Dilekçe, mütalaa veya karar taslağındaki karar ve mevzuat atıflarının gerçekten var olup olmadığını, künyelerinin doğru olup olmadığını, iddia edilen içeriği destekleyip desteklemediğini ve hâlâ güncel olup olmadığını denetler. Kullanıcı emsal karar, içtihat, Yargıtay kararı, benzer karar veya emsal araması istediğinde; dilekçedeki atıfların, künyelerin, karar alıntılarının ya da madde numaralarının kontrolünü veya doğrulamasını istediğin"
---

# Emsal Karar Arama ve Atıf Doğrulama

## Amaç
Dava dosyasının uyuşmazlık konusuna ve hukuki sorusuna uyan emsal kararları bulmak, metindeki her karar ve mevzuat atfını birincil kaynaktan doğrulamak. Hiçbir künye, karar alıntısı veya karar sonucu uydurulmaz. Doğrulanamayan her atıf açıkça işaretlenir.

## Girdiler
- Dava dosyası veya ilgili belgeler (dilekçe, cevap, bilirkişi raporu, karar taslağı)
- Veya kullanıcının özetlediği hukuki konu ve soru
- İsteğe bağlı olarak: yargı yeri (hukuk, ceza, idari, anayasa), tarih aralığı ve tercih edilen daire

## Adımlar
1. **Gizlilik kontrolü:** Belgede kişisel veri varsa ve kullanıcı bir maskeleme aracı (ör. KVKK Kalkanı MCP) kullanılmasını istediyse, belge yalnız o araçla okunur ve yalnız maskeli metin işlenir. Araç belgeyi okuyamazsa durulur ve kullanıcıya bildirilir.
2. **Hukuki sorunun çıkarılması:** Uyuşmazlık konusu, talep sonucu, uygulanacak kanun ve maddeleri, tartışmalı hukuki sorular (ör. zamanaşımı başlangıcı, ispat yükü, görev) ve davanın aşaması (ilk derece, istinaf, temyiz) belirlenir. Her hukuki soru tek cümleyle yazılır.
3. **Arama stratejisinin kurulması:** Her soru için anahtar kavramlar, eş anlamlı terimler, ilgili kanun maddeleri ve görevli daireler listelenir. Arama sorgularında taraf adı, T.C. kimlik numarası, adres ve dosya numarası gibi kişisel veriler kullanılmaz; yalnız hukuki kavramlar yer alır.
4. **Kaynak önceliğine göre arama:**
   - Bağlayıcı kaynaklar: İçtihadı Birleştirme Kararları, Hukuk ve Ceza Genel Kurulu kararları, AYM norm denetimi kararları
   - Yol gösterici kaynaklar: ilgili dairenin istikrar kazanmış kararları, AYM bireysel başvuru kararları, AİHM kararları
   - Destekleyici kaynaklar: BAM ve BİM kararları
   - Araç olarak önce oturumda erişilebilen yargı ve içtihat MCP sunucusu kullanılır. Yoksa resmî kaynaklara bakılır: karararama.yargitay.gov.tr, karararama.danistay.gov.tr, kararlarbilgibankasi.anayasa.gov.tr, UYAP Emsal, mevzuat.gov.tr, hudoc.echr.coe.int. Kullanıcının erişimi varsa ticari veri tabanları da kullanılabilir.
5. **Emsal elemesi:** Her aday karar şu ölçütlerle değerlendirilir: olay benzerliği, hukuki sorunun aynılığı, kararın tarihi ve güncelliği, verildiği yer, sonradan bozulup bozulmadığı, içtihat değişikliği, ilgili mevzuat değişikliği ve dosyanın lehine mi aleyhine mi olduğu. Aleyhe emsaller de raporlanır.
6. **Atıf doğrulama:** Metindeki her atıf için şu kontroller yapılır:
   - **Varlık:** Karar birincil kaynakta bulunuyor mu?
   - **Künye:** Mahkeme veya daire, Esas No, Karar No ve tarih doğru mu?
   - **İçerik:** Atfedilen görüş veya alıntı kararda birebir ya da anlamca yer alıyor mu? Karşı oy veya bozulan ilk derece görüşü, kararın kendisi gibi mi gösterilmiş?
   - **Güncellik:** Karar sonradan HGK, İBK veya AYM kararıyla etkisizleşmiş mi? Atıf yapılan madde değişmiş, yürürlükten kalkmış veya iptal edilmiş mi?
   - **Mevzuat:** Kanun adı, numarası, madde, fıkra ve bent doğru mu? Olay tarihinde yürürlükte olan metin mi esas alınmış?
7. **Sınıflandırma:** Her atfa şu etiketlerden biri verilir: DOĞRULANDI, KISMEN DOĞRU (hatası belirtilir), HATALI (doğrusu kaynağıyla yazılır), DOĞRULANAMADI (kaynağa erişilemedi) veya GÜNCEL DEĞİL.
8. **Raporlama ve öneri:** Hatalı ya da zayıf atıflar için düzeltme veya yerine konabilecek emsal önerilir. Belgede değişiklik yapılmadan önce kullanıcıdan onay alınır.

## Kurallar ve Onay
- Emsal karar ararken yargi-local MCP kullanılacak 
- Karar künyesi, karar metni, alıntı veya karar sonucu asla uydurulmaz ve tahminle tamamlanmaz. Kaynakta görülmeyen hiçbir bilgi doğrulanmış gibi sunulmaz.
- Alıntı yalnız birincil kaynaktan, birebir ve tırnak içinde yapılır. Özet ile alıntı birbirinden açıkça ayrılır.
- Model belleğinden gelen bir karar, kaynakta doğrulanana kadar DOĞRULANAMADI olarak işaretlenir.
- Her emsalin yanında kaynak bağlantısı veya erişim yolu ile erişim tarihi yer alır.
- Dış arama servislerine kişisel veri, müvekkil bilgisi veya dosya numarası gönderilmez.
- Dosyadaki belgelerde değişiklik yapmak, yeni dilekçe metni yazmak veya dosyayı başka biriyle paylaşmak için önce kullanıcı onayı alınır.
- Aleyhe içtihat gizlenmez. Kararlar arasında görüş ayrılığı varsa ayrıca belirtilir.
- Sonuç hukuki görüş değil araştırma çıktısıdır. Nihai değerlendirme avukata aittir.
- Araç veya kaynak erişimi yoksa bu durum açıkça söylenir ve yapılabilen kısım raporlanır.

## Çıktı Biçimi
- **1. Hukuki sorular:** Numaralı ve her biri tek cümle.
- **2. Emsal kararlar tablosu:** Mahkeme/Daire | E. No | K. No | Tarih | İlgili soru | Özet (2-3 cümle) | Lehe/Aleyhe | Bağlayıcılık | Kaynak.
- **3. Atıf doğrulama tablosu:** Metindeki atıf | Belgedeki yeri (sayfa/paragraf) | Etiket | Tespit | Düzeltme veya öneri | Kaynak.
- **4. Riskler:** Aleyhe içtihat, içtihat değişikliği ve mevzuat değişikliği uyarıları.
- **5. Doğrulanamayanlar:** Erişilemeyen kaynakların listesi ve nedeni.
- Künye biçimi: Yargıtay X. HD, E. 2023/1234, K. 2024/567, T. 12.03.2024
- Yanıtın dili Türkçe ve kısadır. Tablo dışında kalan açıklamalar en fazla 5 madde tutulur.
