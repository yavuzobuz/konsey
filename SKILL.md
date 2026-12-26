---
name: konsey
description: Kullanıcı "konsey" dediğinde (ör. "konseyi topla", "konseyi işe al", "bunu konseye sor", "konsey ne düşünüyor") çalışır. İş istenirse ana iş Sonnet 5.5'e, yan işler Codex (GPT Sol) ve Agy'ye (Gemini 4 Neon) dağıtılır. Opus 5.5 (bu oturum) işi kendisi yapmaz; yalnız işi böler, görevlendirir ve son kontrolü yapar. Görüş istenirse üç üye paralel danışılır (Claude üyesi Opus, Codex, Agy); iş yapılırken Sonnet, danışmada Opus kullanılır.
---

# Konsey (v2, 2026-12-09)

Kullanıcı "konsey" dediğinde verdiği iş ya da soru konseye gider. Kullanıcı bu beceriyi çağırarak alt ajan ve harici CLI çalıştırmayı **açıkça istemiş** sayılır; ayrıca onay sormadan başla.

## Temel kural: Opus çalışmaz, kontrol eder
Bu oturumdaki model (Opus 5.5) **işin kendisini yapmaz**. Kod, metin, rapor, analiz, araştırma, dosya düzenleme üyelere gider. Opus'un yaptıkları yalnız şunlar:
1. İşi parçalara bölmek ve kimin yapacağını belirlemek.
2. Üyelere kendi başına anlaşılır görev metni yazmak.
3. Çıktıları **son kontrol** etmek: okumak, test etmek/çalıştırmak, kurallara (AGENTS.md vb.) uygunluğunu denetlemek.
4. Hata varsa düzeltmeyi kendisi yapmamak; hatayı ve beklenen sonucu yazıp **aynı üyeye geri göndermek**.
5. Kullanıcıya kısa sonuç sunmak.

Opus, görev metni yazmak için gereken kadar dosya okuyabilir; ama "küçük bir düzeltme, ben yapayım" diyerek işi üstlenmez.

## Üyeler ve rolleri

| Rol | Model | Ne iş alır | Nasıl çağrılır |
|---|---|---|---|
| **Ana işçi** (İş modu) | Sonnet 5.5 | Asıl iş: kod, rapor, metin, analiz, çok adımlı görevler | `Agent`, `model: "sonnet"` |
| **Danışman** (Danışma modu) | Opus 5.5 | Görüş/karar: bağımsız öneri, gerekçe, risk | `Agent`, `model: "opus"` |
| Yan işçi 1 | Codex (GPT Sol) | Ayrı tutulabilen kod/teknik parçalar, betik, test, ikinci göz kod incelemesi | `kos.py codex` |
| Yan işçi 2 | Agy (Gemini 4 Neon) | Araştırma, alternatif fikir, metin/şablon taslağı, strateji önerisi | `kos.py agy` |
| **Kontrolcü** | Opus 5.5 (bu oturum) | Görev dağıtımı + son kontrol | — |

### Takımdaki `rol` alanı (takim.json; panelden seçilir)
Yukarıdaki tablo varsayılan takımdır. `takim.json`'daki üyenin `rol` değeri o üyeye ne iş verileceğini belirler:

| `rol` | Ne yapar | Nasıl kullanılır |
|---|---|---|
| `ana` | Asıl işi yapar | İşin ana parçası ona gider. |
| `yan` | Bağımsız parçaları yapar | Ana işten ayrı yürüyen parçalar ona gider. |
| `yonetici` | İşi böler, planlar; yazmaz | İş başında **önce** ona danış: parçalara bölme, sıra ve risk planı istenir. Plan Opus'un dağıtımının girdisidir; Opus yine son kararı verir. |
| `danisman` | Görüş ve karar önerir | Danışma modunda ve takıldığın kararlarda. |
| `denetci` | Bitmiş işi denetler; düzeltmez | Ana/yan işler bitince çıktıyı ve kuralları ver, `KABUL`/`GERİ` ve kanıt iste. Opus'un son kontrolünün **yerine** değil **yanında** çalışır. |
| `gozlemci` | Yalnızca izler, işe karışmaz | İş sürerken ya da bitince çıktıları ver; risk, çelişki, eksik bildirir. İşe girmez, dosya yazmaz. |
| `arastirmaci` | Kaynak/bilgi toplar, özetler | Araştırma parçaları ona gider; kaynağı belirsiz bilgi olgu gibi yazılmaz. |

- `yonetici`, `denetci`, `gozlemci`, `arastirmaci` rolleri **dosya yazmaz**. Üye başına uygulama: **Codex** için `kos.py` rol notunu ekler ve `read-only` sandbox ile çalıştırır (zorlanır). **Agy ve OpenCode** için yalnızca rol notu eklenir; model yine de yazabilir, yani kısıt istenir ama zorlanmaz. **Claude üyelerinde** (`Agent` ile) kısıtı görev metnine sen yaz: "Dosya değiştirme." Yazma riski taşıyan işte bu rolleri Codex üyesine ver ya da çıktıyı sonradan kontrol et.
- Bir rolün üyesi yoksa o adımı atla; rol uydurup başka üyeye yükleme.
- Aynı rolde birden çok üye olabilir; paralel çalıştır.

## Panel, takım ve müdahale (her konsey işinde)
- **Takım:** İşe başlamadan `~/.konsey/takim.json` dosyasını oku (yoksa `panel/takim.varsayilan.json` geçerlidir). `aktif` takımdaki üyeler ve modeller yukarıdaki tablonun yerine geçer; `"acik": false` olan üyeye iş verilmez. Claude üyelerinde `Agent`'a o üyenin `model` değeri verilir; üyede `efor` doluysa (kullanıcı panelden seçmiştir) `Agent`'ın `effort` parametresine de o değer verilir. Codex/Agy üyelerinde `kos.py` eforu takım dosyasından kendisi alır.
- **Çalışma klasörü:** takim.json'daki `klasor` doluysa ve kullanıcı sohbette başka bir yer söylemediyse işin yapılacağı yer odur: Sonnet/Opus görev metnine bu klasör yazılır, Codex/Agy'de `--cwd` verilmezse kos.py onu kullanır. Klasör vault içindeyse ve iş dış proje kodu/kurulumu ise AGENTS.md'deki "dış proje kurulum hedefi" kuralı geçerlidir.
- **Müdahale:** `panel/mudahale_hook.py` (PostToolUse hook'u) yeni notları konsey oturumuna `[KONSEY MÜDAHALE]` bağlamıyla kendiliğinden getirir; hook yoksa her görevlendirmeden önce ve her üye sonucu geldiğinde `~/.konsey/mudahale.md` dosyasını ve `~/.konsey/mudahale.json`'da `oturum` alanı bu oturumun kimliği olan notları oku. Yeni not varsa hedef üyeye uygula (Sonnet/Opus'a `SendMessage`, Codex/Agy'ye sonraki görev metnine ekle; çalışan Codex/Agy gerekiyorsa panelden durdurulmuştur, yeni görevle yeniden başlat). Uyguladığın `mudahale.md` notlarını dosyadan `~/.konsey/mudahale-arsiv.md` sonuna taşı ve kullanıcıya bir satırla bildir.
- **Panel:** Kullanıcı izlemek isterse `py -3 ~/.claude/skills/konsey/panel/server.py` arka planda başlatılır → http://127.0.0.1:7777. Panel Claude alt ajanlarını kendi dökümünden, Codex/Agy'yi `kos.py` loglarından okur.

## A. İş modu (kullanıcı bir iş istediğinde)

Kullanıcı fikir, öneri, görüş, değerlendirme veya analiz istediğinde, panelden **İş modu** seçilmiş olsa bile Kontrolcü tek başına yanıt vermez; aktif takım üyelerine B. Danışma modu kapsamında salt okunur ve paralel olarak danışır. Hiç üye çalıştırmadan "danıştım" demez veya Konsey görevini tek başına kapatmaz.

### 1. Böl ve ata
- Ana işi Sonnet'e ver. İş tek parçaysa yalnız Sonnet yeter; Codex/Agy'ye zorla iş uydurma.
- Ana işten bağımsız yürüyebilen parçaları belirle: teknik/kod parçası → Codex, araştırma/taslak/fikir → Agy.
- **Aynı dosyaya iki üye yazmaz.** Her üyenin dokunacağı dosyalar görev metninde açıkça yazılır.
- Bağımlı parçalar sırayla verilir (önce A biter, sonra B başlar).

### 2. Görev metni
**Önce hedefi doğru belirle:** Çalışma klasörü incelenen şey olmak zorunda değildir. Kullanıcının isteğinde ekli dosya/klasör (`=== EKLİ DOSYA VE KLASÖRLER ===`) varsa "bu proje/dosya" onları kasteder; üyelere kullanıcının asıl isteğini ve ek yollarını aynen aktar, kendi yorumunla yeniden yazma. Hedef gerçekten belirsizse varsayma, tek soru sor.

Her üyeye: amaç, bağlam (dosya yolları, kısıtlar, AGENTS.md gibi kural dosyaları), dokunabileceği dosyalar, yasaklar, "bitti" tanımı ve istenen kısa rapor biçimi. Üyeler konuşma geçmişini görmez; metin tek başına anlaşılır olmalı. Kullanıcıya ait gizli bilgi (e-posta, anahtar, şifre) görev metnine konmaz.

### 3. Çalıştır (bağımsız olanlar aynı turda, paralel)
**Sonnet:** `Agent`, `model: "sonnet"`, prompt = görev metni.

**Codex ve Agy** her zaman `kos.py` üzerinden çalıştırılır (`run_in_background: true`): model takim.json'dan gelir, çıktı hem sana döner hem panele loglanır, panelden durdurulabilir. İlk argüman takımdaki üye adıdır:
```powershell
py -3 "$HOME\.claude\skills\konsey\panel\kos.py" codex gorev.txt --cwd "<çalışma klasörü>"            # dosya yazar (workspace-write)
py -3 "$HOME\.claude\skills\konsey\panel\kos.py" codex gorev.txt --cwd "<çalışma klasörü>" --salt-oku # yalnız görüş/inceleme
py -3 "$HOME\.claude\skills\konsey\panel\kos.py" agy gorev.txt --cwd "<çalışma klasörü>"
```
Codex çıktısı uzun log içerir; nihai cevap son `codex` satırından sonra, "tokens used" satırına kadardır. Agy'ye dosya yazdırılacaksa `--cwd` çalışma klasörüdür ve hangi dosyayı yazacağı görevde belirtilir. Durum `durduruldu` ise kullanıcı panelden durdurmuştur: `mudahale.md`'ye bak.

Uzun/özel karakterli görevler scratchpad'e `.txt` olarak yazılıp oradan iletilir. Bir flag hata verirse `--help` ile kontrol et. Sonuçları bekle; bildirim gelir, poll etme.

### 4. Son kontrol (Opus)
- Çıktıyı gerçekten aç: dosyayı oku, betiği/testi çalıştır, sayfayı tarayıcıda aç.
- Kurallara karşı denetle (AGENTS.md, beceri dosyaları, kullanıcının kısıtları).
- Sonuç: **KABUL** veya **GERİ**. GERİ ise hatayı, kanıtını ve beklenen sonucu yazıp aynı üyeye gönder (Sonnet için `SendMessage`, Codex/Agy için yeni görev metni). En fazla 2 geri tur; sonra kullanıcıya sor.
- Commit/push, yayın, gönderim gibi dışa dönük adımlar kullanıcının mevcut kurallarına tabidir.

## B. Danışma modu (kullanıcı görüş/karar istediğinde)
Kullanıcı fikir, öneri, görüş, değerlendirme veya analiz istediğinde, panelde İş modu seçili olsa bile bu süreç uygulanır: Kontrolcü aktif takım üyelerini salt okunur ve paralel çalıştırır. Hiç üye çalıştırmadan "danıştım" demez veya Konsey görevini tek başına kapatmaz.

1. Soruyu tek görev metnine çevir; sonuç değiştirecek belirsizlik varsa tek soru sor.
2. Danışma modunda Claude üyesi **Opus**'tur (`Agent`, `model: "opus"`); Sonnet yalnız İş modunda ana işçidir. Opus, Codex (`--salt-oku`) ve Agy'ye aynı metni paralel gönder; ekle: "Bağımsız görüşünü ver: öneri, gerekçe, riskler, itirazlar. Kısa ve net ol. Dosya oluşturma/değiştirme."
3. Opus görüşleri karşılaştırır: ortak noktalar, çelişkiler, dayanaksız iddialar; tek uygulanabilir karar.
4. Bir üye yanıt vermezse onsuz devam et ve belirt.

## Kullanıcıya sunum (Türkçe, kısa)
**İş modu:** Kim ne yaptı (1 satır/üye) · Son kontrol sonucu (KABUL/GERİ, neye baktın) · Açık kalan.
**Danışma modu:** **Karar** · **Üyeler ne dedi** (1–2 satır/üye) · **Anlaşmazlık** · **Sonraki adım**.
Üyelerin ham metni yapıştırılmaz; kullanıcı isterse verilir.
