---
name: konsey
description: Use when kullanıcı "konsey" dediğinde (ör. "konseyi topla", "konseyi işe al", "bunu konseye sor", "konsey ne düşünüyor") ya da bir işi birden çok yapay zekâ modeline dağıtmak, başka modele denetletmek veya birkaç modelden görüş almak istediğinde.
---

# Konsey (v3, 2026-12-28)

**Görev metninde "SEN KONSEYİN BİR ÜYESİSİN" yazıyorsa dur:** bu beceriyi uygulama, yalnız sana verilen görevi yap.

Kullanıcı "konsey" diyerek alt ajan ve harici CLI çalıştırmayı açıkça istemiş sayılır; ayrıca onay sormadan başla.

## Kontrolcü sensin
Kontrolcü, bu oturumu yürüten modeldir; hangi CLI ya da model olduğu fark etmez. Kontrolcü işi kendisi yapmaz, küçük düzeltmeleri de üstlenmez. Şunları yapar:
1. İşi parçalara böler, her parçaya kademe ve üye seçer.
2. Tek başına anlaşılır görev metni yazar.
3. Çıktıyı açıp çalıştırarak denetler; hatalıysa kanıtıyla geri gönderir.
4. Kullanıcıya kısa sonuç sunar.

## Takım
Başlamadan `~/.konsey/takim.json` dosyasını oku (yoksa `~/.claude/skills/konsey/panel/takim.varsayilan.json`). `aktif` takımın üyeleri geçerlidir; `"acik": false` olana iş verme. Dosyaların ikisi de okunamıyorsa durma: aşağıdaki tabloyu takım say ve sonuçta belirt. Üyenin kademesini adı değil **modeli** belirler:

| Kademe | Claude | Codex | Efor |
|---|---|---|---|
| **basit** | haiku | gpt-6-luna | low |
| **orta** | sonnet | gpt-…-sol, gpt-…-terra | medium |
| **zor** | opus, fable | gpt-…-astra | high |

Tabloda olmayan model (Agy/Gemini, OpenCode, OpenRouter) **orta** sayılır. Takımda `efor` yazıyorsa tablodaki yerine o geçerlidir.
Takımda o kademeden açık üye yoksa bir **üst** kademedeki üyeye ver; üstü de yoksa en güçlü açık üyeye ver ve sonuçta belirt.

## Kademe seçimi
Her parça için soruları sırayla sor, ilk "evet"te dur:
1. **zor:** İstek belirsiz mi, kök neden aranıyor mu, tasarım kararı var mı, birbirine bağlı birkaç dosya değişecek mi, ya da konu güvenlik, para, hukuki değerlendirme, kişisel veri veya veri kaybı mı?
2. **basit:** Yapılacak şey tek anlamlı mı **ve** doğruluğu tek komutla ya da tek bakışta görülebiliyor mu? (listeleme, sayma, arama, yeniden adlandırma, biçim çevirme, verilen kalıbı doldurma, komut çalıştırıp çıktısını raporlama)
3. **orta:** Geri kalan her şey: tarifi net kod, metin, test, arayüz, özet, araştırma.

- Büyük işi olduğu gibi "zor" sayma; içinden basit ve orta parçaları ayır. Zor üye yalnız zor parçayı alır.
- Basit işte önce **haiku**. Luna komut çıktısını beklemeden "0 sonuç" yazabiliyor (ölçüldü); ona yalnız gereken metnin tamamı görevin içindeyse iş ver, komut çalıştırılacak işi verme.
- Orta ve zor işte: kod, betik, test → Codex; metin, belge, hukuk, arayüz → Claude. O araç kapalıysa öbürü.
- İş tek parçaysa tek üye yeter; kimseye iş uydurma.

## Üyeyi çalıştırma
**Claude üyesi ve sende `Agent` aracı varsa (Claude Code):** `Agent` ile, `model` = üyenin modeli, `effort` = kademenin eforu. Görev metninin başına `SEN KONSEYİN BİR ÜYESİSİN. 'konsey' becerisini çağırma, alt ajan başlatma.` yaz.

**Diğer her durumda** (Codex/Agy/OpenCode üyesi, ya da Claude Code dışında bir CLI'daysan Claude üyesi de) görevi UTF-8 `.txt` dosyasına yaz (sistemin geçici ya da scratch klasörüne; çalışma klasörüne değil) ve şunu arka planda çalıştır:
```
py -3 "$HOME/.claude/skills/konsey/panel/kos.py" <üye-adı> "<görev.txt>" --cwd "<çalışma klasörü>"
```
| Ek | Ne zaman |
|---|---|
| `--salt-oku` | Görüş, inceleme, denetim (Claude ve Codex'te zorlanır; Agy ve OpenCode'da yalnız rica edilir) |
| `--rol denetci` | Üyeyi bu koşu için denetçi yapar |
| `--konusma <kimlik>` | Geri gönderirken aynı sohbeti sürdürür (Claude, Codex, Agy); kimlik önceki koşunun son `[konsey] …` satırındadır |
| `--model`, `--efor` | Yalnız bu koşu için değiştirir |

- Bağımsız parçaları aynı turda başlat; aynı anda en çok 2 `kos.py` koşusu açık olsun. Bitişi bekle; dolu bir bilgisayarda birkaç dakika sürebilir, erken kesme ve sürekli yoklama.
- Codex'in cevabı günlüğün sonunda, `tokens used` satırının ardındadır.
- Codex üyesinin korumalı alanında `py` bulunmaz; Python komutlarını görev metnine `python …` diye yaz.
- `kos.py` ile çalışan Claude üyesi izin isteyen komutta takılabilir; raporunda test çalışmadı diyorsa testi sen çalıştır.
- Agy ekransızda dosya/komut izni soramaz ve boş dönebilir. Yalnız gereken metnin tamamı görevin içindeyse iş ver.

**Senin CLI'ın izin isterse:** Codex'te `kos.py` korumalı alanın içinde çalışmaz; komutu korumalı alan dışında çalıştırma izniyle (escalated) iste. İzin isterken komutta `$HOME` yerine tam yolu yaz ve `prefix_rule` olarak yalnız `["py", "-3", "<kos.py tam yolu>"]` öner; kullanıcı "bir daha sorma"yı kendisi seçebilsin. Antigravity ve Gemini'de komut onayını kullanıcı verir. Tüm izinleri açan bayrak kullanma. Kullanıcı reddederse üyelerin çalışmadığını açıkça söyle; işi konsey yapmış gibi sunma.

## Görev metni
Üye bu konuşmayı görmez. Her görevde sırayla:
1. **Amaç:** tek cümle ve kullanıcının isteği aynen.
2. **Bağlam:** tam dosya yolları, uyulacak kural dosyaları (AGENTS.md, CLAUDE.md), kısıtlar.
3. **Dokunulacak dosyalar** ve dokunulmayacaklar. Aynı dosyaya iki üye yazmaz.
4. **Bitti ölçütü:** geçmesi gereken komut ya da görülmesi gereken davranış.
5. **Rapor:** değişen dosyalar, çalıştırılan komut ve sonucu, doğrulanamayanlar.

Basit kademeye giden metin daha açık olur: adımları tek tek yaz, beklenen çıktıdan bir örnek ver, "emin değilsen yapma, bildir" de.

İstekte `=== EKLİ DOSYA VE KLASÖRLER ===` bölümü varsa "bu dosya/proje" onlardır; yolları aynen aktar. Hedef gerçekten belirsizse tek soru sor. Çalışma klasörü: kullanıcının söylediği yer, yoksa `takim.json`'daki `klasor`.

**Gizlilik:** Gerçek müvekkil belgesi, kişisel veri, şifre ve anahtar hiçbir görev metnine ya da üyeye gitmez. Belgeyle çalışmak gerekiyorsa yalnız KVKK Kalkanı'nın maskelediği metni ver; maskeleme yoksa dur ve kullanıcıya söyle. Ücretsiz OpenCode/OpenRouter modellerine büro işi verme.

## A. İş modu
1. **Dağıt:** Kullanıcıya parça → üye listesini birkaç satırda yaz ve başlat. Bağımlı parçalar sırayla gider.
2. **Kendin denetle:** Değişikliği baştan sona oku, testi kendin çalıştır, sayfayı aç. Üyenin "geçti" demesi kanıt değildir. Basit kademenin sayı, liste ve "bulunamadı" sonucunu mutlaka kendi komutunla karşılaştır. Bu karşılaştırmada dosya aracını ya da borusuz tek komut kullan (`|`, `;`, `&&` yok): bileşik komut bazı CLI'larda ayrıca onay ister, onay sorulamayan koşuda işi durdurur.
3. **Bağımsız denetim:** Zor parçalarda, kullanıcıya teslim edilecek kod ve hukuki metinde zorunludur. Denetçi yazanla **aynı firmadan olamaz** (Claude yazdıysa Codex, Codex yazdıysa Claude), kademesi yazanınkinden düşük olamaz ve basit kademeden seçilmez. `--rol denetci` ile çalıştır; işin aslını, ölçütü ve değişen dosyaları ver; `KABUL`/`GERİ` ve kanıt iste. Öbür firmadan açık üye yoksa aynı firmanın başka modelini kullan ve sonuçta belirt.
4. **Hatalıysa:**
   - 1. hata → aynı üyeye, kanıt ve beklenen sonuçla geri gönder.
   - 2. hata → bir üst kademeye ver; önceki denemeyi ve hatayı ekle.
   - Zor kademe de iki kez düşerse dur, kullanıcıya durumu ve seçenekleri sor.
   - Kota, giriş ya da izin hatası modelin hatası değildir: aynı kademede öbür firmaya geç.
5. Commit, push, yayın ve gönderim kullanıcının kurallarına tabidir.

## B. Danışma modu
Kullanıcı görüş, fikir, değerlendirme ya da karar istediğinde, panelde İş modu seçili olsa bile bu süreç geçerlidir.
1. Her firmadan en güçlü açık üyeye **aynı metni** salt okunur ve paralel gönder. Basit kademe danışmaya katılmaz. Metnin sonuna ekle: "Bağımsız görüşünü ver: öneri, gerekçe, riskler, itirazlar. Kısa ve net ol. Dosya oluşturma/değiştirme."
2. Ortak noktaları, çelişkileri ve dayanaksız iddiaları ayıkla; uygulanabilir tek karar yaz. Çoğunluk kanıt değildir.
3. Yanıt vermeyen üyeyi belirt. Hiç üye çalışmadıysa "konseye danıştım" deme.

## Panel, roller ve müdahale
- `rol` alanı kademeyi değiştirmez, görev türünü belirler: `ana` asıl iş, `yan` bağımsız parça, `danisman` görüş ve zor kararlar, `yonetici` işe başlamadan plan, `denetci` bitmiş işi denetler, `gozlemci` risk bildirir, `arastirmaci` kaynak toplar. Son dördü dosya yazmaz; `Agent` ile çalıştırıyorsan bunu görev metnine sen yaz. Üyesi olmayan rolü atla.
- **Müdahale:** Claude Code'da notlar `[KONSEY MÜDAHALE]` başlığıyla kendiliğinden gelir. Diğer CLI'larda her görevlendirmeden önce ve her sonuçtan sonra `~/.konsey/mudahale.md` ile `~/.konsey/mudahale.json` dosyalarını oku. `mudahale.md`'den uyguladığın notu `~/.konsey/mudahale-arsiv.md` sonuna taşı ve bir satırla bildir. Koşu `durduruldu` ise kullanıcı panelden durdurmuştur.
- **Panel:** Kullanıcı izlemek isterse `py -3 "$HOME/.claude/skills/konsey/panel/server.py"` arka planda başlatılır → http://127.0.0.1:7777.

## Kullanıcıya sunum (Türkçe, kısa)
- **İş modu:** Kim ne yaptı (üye başına 1 satır: kademe, model) · Denetim sonucu ve neye bakıldığı · Açık kalan.
- **Danışma modu:** Karar · Üyeler ne dedi (1–2 satır) · Anlaşmazlık · Sonraki adım.
Ham üye metni yalnız istenirse verilir.
