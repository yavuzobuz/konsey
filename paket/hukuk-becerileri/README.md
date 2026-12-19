# Hukuk becerileri (isteğe bağlı)

Claude Code için Türk hukuku odaklı beş beceri. Konsey'in çalışması için gerekmez; `Kur.bat` sorduğunda ya da `python kur.py --hukuk` ile `~/.claude/skills/` altına kopyalanır (aynı adlı beceri varsa **üzerine yazılmaz**).

| Beceri | Ne yapar |
|---|---|
| `atifli-dilekce-yazimi` | Dava, cevap, istinaf, temyiz, itiraz vb. dilekçeleri olay-delil-hukuk bağlantısıyla ve doğrulanmış atıflarla yazar |
| `hmk-dava-analizi` | Dava dosyasını 6100 sayılı HMK çerçevesinde usul ve esas yönünden inceler |
| `emsal-karar-atif-dogrulama` | Emsal karar bulur; dilekçedeki karar ve mevzuat atıflarının gerçekten var olup olmadığını denetler |
| `dilekce-sablonu` | Eski dilekçeden yeni dilekçe türetirken eski taraf/adres/kimlik/dosya no sızıntısını tarar |
| `uyap-toplu-dosya-islemleri` | UYAP'ta birden çok icra dosyasını **sizin girişli tarayıcı oturumunuzda** sorgular, belge indirir (yalnız okuma/sorgulama/indirme) |

## Bilmeniz gerekenler
- Bunlar yapay zekâ talimatlarıdır; **hukuki danışmanlık değildir**. Üretilen dilekçe ve atıfları göndermeden önce avukat kontrol etmelidir.
- `uyap-toplu-dosya-islemleri` UYAP girişini sizin yerinize yapmaz; oturumu siz açarsınız. Parola/çerez saklamaz. Yine de UYAP kullanım koşullarınızdan ve meslek kurallarınızdan siz sorumlusunuz.
- Müvekkil belgelerini işlerken görev metni ve belgeler, kullandığınız asistanın sağlayıcısına gider (KVKK). Kişisel veri içeren belgeler için maskeleme aracı kullanmanız önerilir.
- Beceriler "olduğu gibi" sunulur (MIT).
