# Konsey

Birden çok yapay zekâ asistanını (Claude, Codex, Agy, OpenCode) **tek panelden** yöneten, yerelde çalışan bir iş panelidir. Hukuk bürosu iş akışları (dilekçe, dosya analizi, e-posta/takvim) düşünülerek yazıldı; her alanda kullanılabilir.

## İndir ve kur (Windows)

1. [**Releases**](../../releases/latest) sayfasından `Konsey-Kurulum.zip` dosyasını indirin.
2. Zip'i bir klasöre çıkarın, `Kur.bat`'a çift tıklayın.
3. Masaüstündeki **Konsey** kısayolunu açın. İlk açılışta kurulum sayfası neyin ne işe yaradığını gösterir.

Gereken tek şey **Python 3.11+** ([python.org](https://www.python.org/downloads/), kurarken "Add python.exe to PATH" işaretli olsun). Masaüstü uygulaması veya exe gerekmez; panel Edge/Chrome'un adres çubuksuz penceresinde açılır.

## Tek asistan mı, ekip mi?

| Kullanım | Ne gerekir |
|---|---|
| **Tek asistan** | Claude, Codex, Agy veya OpenCode'dan **yalnızca biri**. Panelde *Tek Asistan* sekmesinden doğrudan görev verirsiniz. |
| **Ekip (konsey)** | Birden çok asistan birlikte çalışır. Üyeleri, araçlarını, modellerini ve rollerini (ana işçi, danışman, denetçi…) siz belirlersiniz. Ekibi yöneten kontrolcü şu an Claude Code'dur. |

## Neye ne gerekli, neden?

| Parça | Zorunlu mu | Ne işe yarar |
|---|---|---|
| Python 3.11+ | Evet | Panelin sunucusu Python ile çalışır. |
| En az bir asistan CLI | Evet | İşi yapan asistan. Hangisini kullanacağınızı seçersiniz. |
| Çalışma klasörü | Evet | Asistanların dosya okuyup yazabildiği tek yer. |
| Claude Code | Ekip modu için | Ekibi yöneten kontrolcü; tek asistan olarak da kullanılır. |
| Codex / Agy / OpenCode | Hayır | Yardımcı asistanlar (teknik parça / araştırma / ek modeller). |
| Node.js | Hayır | Codex ve OpenCode'un npm ile kurulumu için. |
| Hook | Hayır | Panelden bıraktığınız notların çalışan Claude oturumuna kendiliğinden ulaşması. `~/.claude/settings.json`'a bir satır ekler, önce yedek alır. |

## Hazır hukuk becerileri (isteğe bağlı)

Türk hukuku için beş Claude Code becerisi (dilekçe yazımı, HMK dava analizi, emsal/atıf doğrulama, dilekçe şablonu sızıntı taraması, UYAP toplu dosya işlemleri) [`paket/hukuk-becerileri`](paket/hukuk-becerileri) altındadır. `Kur.bat` Claude seçtiyseniz sorar; ya da `python kur.py --hukuk`. Var olan aynı adlı becerilere dokunulmaz. Yapay zekâ çıktısı hukuki danışmanlık değildir; ayrıntı ve uyarılar için [hukuk-becerileri/README.md](paket/hukuk-becerileri/README.md).

## Gizlilik

Ayarlar ve kayıtlar yalnız bilgisayarınızda (`~/.konsey`) tutulur. Verdiğiniz görev ve eklediğiniz belgeler, işi yapan asistanın sağlayıcısına (Anthropic, OpenAI, Google) gönderilir. Kişisel veri içeren belgelerde KVKK yükümlülüklerinizi gözetin.

## Kaynaktan çalıştırma

```powershell
cd panel
python server.py        # http://127.0.0.1:7777
python server.py --test # kendi kendine test
```

Kurulum paketini yeniden üretmek için: `python paket/paketle.py`.

## Lisans

MIT (bkz. [LICENSE](LICENSE)). `panel/terminal-web` altındaki xterm.js ve `panel/pty-deps` altındaki pywinpty kendi lisanslarıyla gelir (ilgili klasörlerdeki LICENSE dosyaları).
