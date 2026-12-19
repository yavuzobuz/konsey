# UYAP görünür tarayıcı protokolü (Claude Code)

- Yalnız `https://avukat.uyap.gov.tr/` resmi alanını ve kullanıcının gördüğü,
  giriş yapılmış oturumu kullan. Oturumu Claude Code'daki tarayıcı aracı
  (Claude in Chrome veya yerleşik tarayıcı bölmesi) üzerinden izle; önce o
  aracın becerisini oku. Uygun araç yoksa dur ve kullanıcıya bildir.
- Görünür UYAP sekmesi varsa aynı sekmeyi kullan; ikinci oturum/sekme açma.
  Oturum yoksa resmi sayfayı bir kez aç ve kullanıcı girişini bekle.
- Tarayıcı aracı zaman aşımına düşerse aynı çağrıyı tekrarlama. Girişli
  oturumda adres çubuğuna URL yazarak ekranı sıfırlama. Aynı oturumda bir kez
  güncel gözlem al; bağlantı doğrulanamazsa dur ve bildir. Çerez, parola veya
  oturum anahtarını okuma; farklı bir tarayıcı oturumuna sessizce geçme.
- Arka planda gizli istek, portalın özel uç noktası, paralel sekme, terminal
  veya CDP ile tarayıcı başlatma kullanma.
- Bir kontrolü seçmeden önce taze sayfa gözlemi al. Sayfa veya kontrol
  değiştiyse eski koordinat/ref kullanma; yeni gözlemdeki hedefi kullan ve
  sonucu tekrar doğrula.
- Birim, yıl ve dosya numarasını gir; sonuçtaki üç alan tam eşleşirse aç.
- Sonraki dosyaya geçmeden önce önceki sorgunun tamamlandığını doğrula.
  Portal yükleme/hız sınırı varsa buna uy.
- En çok 20 satırlık partiden sonra durakla ve durumu kaydet.
- Bir satırı en fazla iki kez dene.
- CAPTCHA, MFA, e-imza, mobil imza, oturum sonu, portal uyarısı, hız sınırı,
  beklenmeyen sayfa veya belirsiz eşleşmede dur. Koruma önlemini aşma.
- Zaman aşımını oturum sonu sayma; mevcut tarayıcıyı kapatma veya yeniden açma.
  Oturum gerçekten sona ermişse kullanıcı aynı pencerede giriş yapar. Sonuçları
  başarısız sayıp nihai Excel üretme; doğrulanan son satırdan devam et.
- Yükleme, gönderme, imzalama, ödeme, düzenleme, not ekleme ve silme kontrollerine
  basma. Kullanıcının açık "indir" talebi yoksa indirme de yapma.
- Ekran okuma zaman aşımında (sayfa gözlemi alınamıyorsa) tek bir ekran
  görüntüsü dene; hedef sayfa görünmüyorsa dur ve ekran erişim engelini bildir.
