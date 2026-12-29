# Konsey — Kurulum ve Kullanım Rehberi

Konsey, birden çok yapay zekâ ajanını (Claude, Codex, Agy, OpenCode, OpenRouter modelleri) bir takım gibi çalıştırır.
Sen işi verirsin, ajanlar yapar; bir **izleme paneli**nden kimin ne dediğini ve ne yaptığını canlı görür, takımı değiştirir, durdurur ya da araya girersin.

> Yalnız **Windows 10/11** içindir. Kurulum hiçbir hesap, API anahtarı ya da internet bağlantısı istemez; sunucu yalnız senin bilgisayarında (`127.0.0.1`) çalışır.

---

## 1. Gereksinimler

| Gereken | Zorunlu mu? | Not |
|---|---|---|
| **Python 3.11 veya üstü** | Evet | python.org → kurarken **"Add python.exe to PATH"** kutusunu işaretle |
| **Claude Code** (`claude` komutu) | Evet | Konsey'in kontrolcüsü odur. `Kur.bat` kurabilir (aşağıya bak); kurduktan sonra terminalde `claude` yazıp giriş yap |
| Edge veya Chrome | Önerilir | Paneli tam ekran uygulama penceresinde açmak için. Windows'ta Edge hazır gelir |
| **Codex** (`codex`) | İsteğe bağlı | `npm install -g @openai/codex`, sonra `codex login` |
| **Agy** (`agy`) | İsteğe bağlı | `Kur.bat` kurabilir. Kuruluysa ama bulunamıyorsa yeni terminal aç (PATH yenilenir) |
| OpenCode (`opencode`) | İsteğe bağlı | `Kur.bat` kurabilir (winget ya da npm). OpenCode üyeleri yalnız bu komutla çalışır; kurulu değilse o üye hata verir (OpenRouter API ile çalışır, CLI gerekmez) |
| OpenRouter / OpenCode API anahtarı | İsteğe bağlı | Yalnız bu sağlayıcıların modellerini kullanacaksan; panelde **Araçlar › Modeller** sayfasından kaydedilir |

İsteğe bağlı araçlar kurulu değilse yalnız onları kullanan takım üyeleri çalışmaz; gerisi etkilenmez.

### Uygulama eksik CLI'ları ve bağımlılıkları kendisi kurar

Kurulum (`Kur.bat`) sonrasında Konsey uygulamasını açtığında arka planda bağımlılık taraması otomatik başlar:

- Seçili eksik araçlar (**Node.js/npm**, **Claude**, **Codex**, **Agy**, **OpenCode**, **hook**) arka planda indirilir ve kurulur.
- Kurulan ve hesap girişi gereken CLI'lar için Windows terminal penceresi otomatik açılır (`claude auth login`, `codex login`, `agy login`, `opencode auth login`). Giriş tamamlandığında panel durumu kendiliğinden günceller.
- İstersen `Kur.bat --cli-kur` ile kurulum sırasında doğrudan kurabilir, `/kurulum` sayfasından hangi araçların otomatik kurulacağını seçebilir veya giriş terminalini tek tıkla yeniden açabilirsin.

| Araç | Eksikse nasıl kurulur | Güncelleme |
|---|---|---|
| `claude` | `irm https://claude.ai/install.ps1 \| iex` (Anthropic'in resmî kurucusu) | `claude update` |
| `codex` | Node.js varsa `npm install -g @openai/codex`; yoksa `irm https://chatgpt.com/codex/install.ps1 \| iex` | `codex update` |
| `agy` | `irm https://antigravity.google/cli/install.ps1 \| iex` (Google'ın resmî kurucusu) | `agy update` |
| `opencode` | `winget install -e --id Anomaly.OpenCode` (Node.js gerekmez); winget yoksa `npm install -g @opencode/cli` | `winget upgrade -e --id Anomaly.OpenCode` (npm ile kurulduysa `npm install -g @opencode/cli@latest`) |

- `--evet` sessiz kurulum içindir; `--cli-kur` eksik CLI'ları terminalde hemen kurar, `--cli-guncelle` kurulu olanları günceller, `--sadece-goster` komutları yazdırır.
- Kurucular internetten kendi resmî adreslerinden kurulum indirir. İstemediğin aracın onay kutusunu `/kurulum` sayfasından kaldırabilirsin.

---

## 2. Kurulum (2 dakika)

1. Zip'i bir klasöre **tamamen çıkar** (içinden çalıştırma).
2. **`Kur.bat`** dosyasına çift tıkla. Pencere soruları sorar:
   - *Mevcut kurulum bulundu, üzerine yazılsın mı?* → yalnız daha önce kurduysan çıkar; eskisinin yedeği alınır.
   - *Hook kurulsun mu?* → bkz. aşağıdaki kutu. Emin değilsen **H** (sonra tekrar çalıştırıp kurabilirsin).
   - *Şimdi açılsın mı?* → **E**.
3. Masaüstünde yeşil düğüm ağı ikonlu **Konsey** kısayolu belirir.

Kur.bat'ın yaptıkları (başka bir şeye dokunmaz):

| Ne | Nereye |
|---|---|
| Konsey skill'i (`/konsey` komutu) ve panel | `%USERPROFILE%\.claude\skills\konsey\` |
| Aynı skill metni, diğer CLI'lar için | `%USERPROFILE%\.codex\skills\konsey\` ve `%USERPROFILE%\.agents\skills\konsey\` |
| Veri klasörü (takım ayarı, anahtarlar, çalışma kayıtları) | `%USERPROFILE%\.konsey\` |
| Masaüstü kısayolu | Masaüstü → `Konsey.lnk` |
| Eski kurulumun yedeği (varsa) | `%USERPROFILE%\.konsey\yedek\` |

> **Hook nedir?** Panelden "Müdahale" kutusuna yazdığın notun, çalışan konsey oturumuna kendiliğinden ulaşmasını sağlar. Claude Code ayar dosyana (`~/.claude/settings.json`) tek bir satır ekler; öncesinde yedeği `~/.konsey/yedek/` altına alınır. Hook olmadan da her şey çalışır, yalnız not otomatik iletilmez (Opus not dosyasına kendisi bakar).

---

## 3. İlk açılış

**Konsey** kısayoluna çift tıkla. İlk açılışta **İlk Kurulum & Otomatik Bağımlılık** sayfası gelir:

- Eksik seçili CLI'lar arka planda otomatik indirilir ve kurulur; giriş bekleyen CLI için **Terminalde Giriş Yap** penceresi otomatik açılır.
- ✓ yeşil = hazır, ⟳ mürdüm = indiriliyor/kuruluyor, 🔑 sarı = terminalde giriş bekleniyor, ✗ kırmızı = eksik.
- **Klasör seç…** ile ajanların çalışacağı klasörü seç (aşağıya bak).
- Hazırsan **PANELE GEÇ**. Bu sayfaya sonra üst çubuktaki **⚙** simgesinden veya `http://127.0.0.1:7777/kurulum` adresinden dönebilirsin.

Pencere tam ekrandır, adres çubuğu yoktur. Tam ekrandan çıkmak için **F11**, kapatmak için **Alt+F4**. Pencereyi kapatınca sunucu da durur (panelden başlattığın ajanlar çalışmaya devam eder).

---

## 4. Kullanım

### Görev verme
Sağ üstteki **Yeni iş** düğmesine bas, işi yaz (dosya, klasör, pano görüntüsü de ekleyebilirsin).
- **Ekip çalışması** modu: konsey toplanır. Kontrolcü (Opus) işi bölüp üyelere dağıtır, sonucu denetler.
- **Tek asistan** modu: seçtiğin tek araç ve modelle doğrudan çalışır.
- **Çalışma klasörü** = ajanların dosya okuyup yazabildiği yer. Önemli bir klasörse önceden yedeğini ya da git kaydını al.

### Takım, model ve efor
**Yeni iş › Gelişmiş** bölümünde her üyenin aracını, modelini ve **düşünme düzeyini** (düşük → maksimum) seçersin. Takımları kopyalayıp farklı düzenler tutabilirsin. **Araçlar › Modeller** sayfasından OpenRouter/OpenCode kataloğundan model ekler, API anahtarını kaydedersin.

### İzleme
- **İşlerim:** her iş bir satır; tıklayınca sohbeti açılır. İzin bekleyen iş en üstte ayrı kutuda görünür. **Yeni iş** düğmesi görev penceresini açar.
- **Araçlar › İş haritası:** ajanlar düğüm olarak görünür; kontrolcü ortada, üyeler ona bağlı. Düğümü sürükle, tekerlekle yakınlaş, **sığdır** ile toparla.
- Bir düğüme tıklayınca ya da işin ••• menüsünden *Model değiştir ve devam et* seçilince sağda **ayrıntı çekmecesi** açılır.

### Müdahale
- **DURDUR:** Codex/Agy/OpenCode çalışmasını ve panelden başlattığın konsey oturumunu anında keser.
- **Sohbet kutusu** (çekmecenin altı): ajana mesaj yaz.
  - Panelden başlatılan Claude oturumunda aynı oturum bağlamıyla sürer (çalışıyorsa önce DURDUR).
  - Diğer araçlarda önceki görev + çıktı bağlam yapılıp aynı modelde yeni tur açılır.
- **MODEL DEĞİŞTİR & DEVAM ET:** takılan ya da limiti dolan ajanın işini başka model/araçla sürdürür.
- **MÜDAHALE kutusu:** takıma genel not bırakır (hook kuruluysa kendiliğinden iletilir).

---

### Hazır hukuk becerileri (isteğe bağlı)

Paketle birlikte Türk hukuku için beş Claude Code becerisi gelir (dilekçe yazımı, HMK dava analizi, emsal/atıf doğrulama, dilekçe şablonu sızıntı taraması, UYAP toplu dosya işlemleri). `Kur.bat` Claude seçtiyseniz sorar; ya da `python kur.py --hukuk`. Var olan aynı adlı becerilere dokunulmaz. Ayrıntı ve uyarılar: `dosyalar/hukuk-becerileri/README.md`. Yapay zekâ çıktısı hukuki danışmanlık değildir; göndermeden önce kontrol edin.

## 5. Güvenlik ve gizlilik

- Sunucu **yalnız `127.0.0.1`**'e bağlanır; ağdaki başka bilgisayarlar erişemez. Değiştirici istekler özel başlık ister.
- API anahtarların `%USERPROFILE%\.konsey\anahtarlar.json` dosyasında **düz metin** durur (Codex/OpenCode çalıştırmalarını tarayıcı değil sunucu yapar). Tarayıcı veritabanında ayrıca şifreli bir yedeği tutulur. Bilgisayarını paylaşıyorsan klasörü koru.
- Panelden başlatılan Claude oturumları **`auto` izin modunda** çalışır, yani araç kullanım izinlerini otomatik denetim verir. Codex "çalışma alanına yazar" modunda çalışır. İkisi de **seçtiğin klasörde dosya değiştirebilir/silebilir**.
- Hiçbir veri bu paket tarafından bir yere gönderilmez; ajanların kendi servisleriyle (Anthropic, OpenAI, Google, OpenRouter…) konuşması kendi hesap/koşullarına tabidir.

---

## 6. Sorun giderme

| Belirti | Çözüm |
|---|---|
| Kısayol açılmıyor / pencere gelmiyor | `%USERPROFILE%\.konsey\sunucu.log` dosyasına bak. Port 7777'yi başka program kullanıyor olabilir |
| "Failed to fetch" hatası | Sunucu o an kapalı ya da yeniden başlıyor. Sayfayı yenile; kısayoldan açtıysan pencereyi kapatıp yeniden aç |
| Sistem kontrolünde `claude` ✗ | Claude Code kurulu değil ya da PATH'te değil. Yeni bir terminal açıp `claude --version` dene |
| `/konsey` komutu Claude Code'da yok | Kurulumdan sonra Claude Code'u yeniden başlat |
| Müdahale notu ulaşmıyor | Sistem kontrolünde hook ⚠ ise `Kur.bat`'ı tekrar çalıştırıp hook sorusuna **E** de; sonra Claude Code'u yeniden başlat |
| Agy çalışırken kartı boş | Normal: Agy sonucu iş bitince bir seferde yazar |
| Codex/Agy/OpenCode kartı "hata" | Karta tıkla, akışın son satırı nedenini söyler (giriş yapılmamış, kullanım limiti, geçersiz model…) |
| Edge ilk açılışta eşitleme bildirimi gösteriyor | Konsey penceresi kendi ayrı profilini kullanır; **Anladım** de, bir daha çıkmaz |
| Python bulunamadı | python.org'dan 3.11+ kur, **Add to PATH** işaretli; `Kur.bat`'ı tekrar çalıştır |

---

## 7. Güncelleme ve kaldırma

- **Güncelleme:** yeni paketin zip'ini çıkar, `Kur.bat`'ı çalıştır. Eski kurulum yedeklenir; **API anahtarların, takımların ve ayarların (`.konsey`) korunur**.
- **CLI güncelleme:** yalnız araçları güncellemek için `Kur.bat --cli-guncelle`. Elle: `claude update`, `codex update`, `agy update`. Claude Code kendiliğinden de arka planda güncellenir. Araç winget ya da npm ile kurulduysa onun kendi komutu gerekebilir (`winget upgrade Anthropic.ClaudeCode`, `npm install -g @openai/codex@latest`).
- **Kaldırma:** `Kur.bat --kaldir` (komut satırında) skill'i, paneli, hook'u ve kısayolu siler. `.konsey` veri klasörü (anahtarlar içerir) silinmez; istersen elle sil.

### Dosya konumları
| | |
|---|---|
| Panel ve skill | `%USERPROFILE%\.claude\skills\konsey\` |
| Veri, anahtarlar, çalışma kayıtları | `%USERPROFILE%\.konsey\` |
| Sunucu günlüğü | `%USERPROFILE%\.konsey\sunucu.log` |
| Yedekler | `%USERPROFILE%\.konsey\yedek\` |
| Uygulama penceresinin ayrı profili | `%USERPROFILE%\.konsey\tarayici\` |
