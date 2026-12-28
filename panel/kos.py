"""Konsey çalıştırıcısı: Claude/Codex/Agy/OpenCode üyesini çalıştırır, çıktıyı hem ekrana hem ~/.konsey/runs/ altına yazar.

Kullanım:  py -3 kos.py <uye-adi> <gorev.txt> [--cwd KLASOR] [--salt-oku] [--model M] [--efor E] [--rol R] [--konusma KIMLIK]
Model, efor ve rol ~/.konsey/takim.json içindeki aktif takımdan gelir; --model/--efor/--rol yalnız bu koşu için değiştirir.
--cwd verilmezse paneldeki çalışma klasörü kullanılır. --konusma, bitişte yazılan kimlikle aynı sohbeti sürdürür.
"""
import uuid, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, time, tomllib, urllib.error, urllib.request
from pathlib import Path
from contextlib import closing
import belge_md

ANSI = re.compile(rb"\x1b\[[0-9;?]*[A-Za-z]")  # CLI renk/imleç kodları panelde çöp görünür
KOK = Path.home() / ".konsey"
RUNS = KOK / "runs"

MCP_OKUMA = set("ara oku bul listele getir goster search get list read find show view lookup".split())
MCP_YAZMA = set("""gonder sil yaz ekle duzenle tasi guncelle olustur yukle calistir kaydet kapat ac tikla doldur paylas yanitla isaretle degistir
send delete remove create update write edit post put patch add insert set move copy upload download export import run exec execute eval call invoke click type press submit
pay buy purchase transfer publish share invite reply forward mark archive trash clear reset start stop cancel close open approve deny install deploy merge push commit replace
rename save drop purge""".split())


def mcp_okuma_mi(arac):
    """Araç yalnız okuyor/arıyor mu? shortcut: yalnız ada bakar, emin değilse False (panel her seferinde sorar); MCP araç bildirimleri (readOnlyHint) gelirse ona geçilir."""
    sozler = {x.lower() for x in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", arac)}
    return bool(sozler & MCP_OKUMA) and not sozler & MCP_YAZMA


def gecici_klasor(yol, klasor_mu=False):
    """Yol sistemin geçici klasöründeki bir iş klasörünün içindeyse o iş klasörü, değilse "". Bağlantılar ve '..' çözülür; öteki Claude oturumlarının klasörü (claude) verilmez."""
    try:
        if not os.path.isabs(yol):
            return ""
        kok = Path(tempfile.gettempdir()).resolve()
        parca = Path(yol).resolve().relative_to(kok).parts
    except (OSError, ValueError):
        return ""
    return str(kok / parca[0]) if len(parca) > (0 if klasor_mu else 1) and parca[0].lower() != "claude" else ""


# Salt okur Codex üyesi (denetçi vb.) onay soramaz ve reddedilince koşu yarıda kalır: bu okuma araçları baştan izinlidir.
CODEX_OKUMA_MCP = {"mevzuat": ("search_mevzuat", "get_mevzuat_article_content", "get_mevzuat_article_tree"),
                   "yargi-local": ("emsal_ara", "emsal_karar_oku", "uyap_emsal_ara", "uyap_emsal_karar_oku", "yonetmelik_ara", "yonetmelik_oku")}


def codex_okuma_izinleri(yol=None):
    """Yalnız config.toml'da tanımlı sunucular: tanımsız sunucuya izin satırı vermek Codex ayarını bozar."""
    yol = yol or Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"
    try:
        kurulu = tomllib.loads(Path(yol).read_text(encoding="utf-8")).get("mcp_servers") or {}
    except (OSError, ValueError):
        return []
    return [f"mcp:{s}/{a}" for s, araclar in CODEX_OKUMA_MCP.items() if s in kurulu for a in araclar]


def son_yanit_ayikla(arac, ham, durum="bitti"):
    """CLI çıktısından saklanabilir son yanıtı ayıklar."""
    if durum == "hata" or not ham or arac not in ("claude", "agy", "openrouter", "codex", "opencode"):
        return ""
    metin = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", ham).replace("\r\n", "\n").replace("\r", "\n").strip()
    hata_onekleri = ("jetski: no output produced", "ERROR:", "HTTP 4", "HTTP 5", "Traceback ")
    if metin.startswith(hata_onekleri):
        return ""
    if arac == "codex":
        tokenlar = list(re.finditer(r"(?m)^tokens used\s*\n\s*[\d.,]+(?:\s*\n|\Z)", metin))
        if tokenlar:
            metin = metin[tokenlar[-1].end():].strip()
        else:
            yanitlar = list(re.finditer(r"(?m)^codex\s*\n", metin))
            if yanitlar:
                metin = re.split(r"(?m)^(?:exec|tokens used|thinking|user)\s*$", metin[yanitlar[-1].end():], maxsplit=1)[0].strip()
        if metin.startswith(("WARNING:", "OpenAI Codex v", "workdir:")):
            return ""
    elif arac == "opencode":
        metin = re.sub(r"^\s*>\s+[^\n]+\n", "", metin, count=1).strip()
    if metin.startswith(hata_onekleri):
        return ""
    metin = re.sub(r"(?im)^.*data:image/[^;\s]+;base64,.*$|^\s*[A-Za-z0-9+/]{100,}={0,2}[ \t]*$", "", metin)
    return metin.strip()[:24000]


class DogrulamaHatasi(AssertionError):
    pass


def dogrula(kosul, mesaj):
    if not kosul:
        raise DogrulamaHatasi(mesaj)


def yaz_atomik(yol, metin):
    """Önce geçici dosyaya yazar, sonra tek adımda yerine koyar: okuyan ya eski ya yeni dosyayı görür, yarım dosyayı görmez."""
    yol = Path(yol)
    gecici = yol.with_name(f"{yol.name}.{os.getpid()}-{time.time_ns()}.tmp")
    gecici.write_text(metin, encoding="utf-8")
    for _ in range(20):
        try:
            return os.replace(gecici, yol)
        except PermissionError:  # Windows: okuyan o an dosyayı açık tutuyor; kısa bekle
            time.sleep(0.05)
    try:  # yer değiştirilemedi: yazma işlemi düşmesin (kos.py son durumu yazamadan ölmesin); atomik olmayan yazmaya dön
        yol.write_text(metin, encoding="utf-8")
    finally:
        gecici.unlink(missing_ok=True)


def oku_atomik(yol, kodlama="utf-8"):
    """yaz_atomik ile değişen dosyayı okur. Windows, dosya tam yer değiştirirken PermissionError verir: kısa süre yeniden denenir, sürerse hata çağırana gider."""
    for _ in range(25):
        try:
            return Path(yol).read_text(encoding=kodlama)
        except PermissionError:
            time.sleep(0.02)
    return Path(yol).read_text(encoding=kodlama)


def takim_oku():
    p = KOK / "takim.json"
    if not p.exists():
        KOK.mkdir(parents=True, exist_ok=True)
        shutil.copy(Path(__file__).with_name("takim.varsayilan.json"), p)
    d = json.loads(oku_atomik(p))
    return d["takimlar"][d["aktif"]]["uyeler"], d.get("klasor") or os.getcwd()


# takımdaki üye rolleri (tek kaynak; server.py de buradan alır, arayüzdeki ROLLER ile aynı kodlar)
ROLLER = ("ana", "yan", "yonetici", "danisman", "denetci", "gozlemci", "arastirmaci")
ROL_ONEK = {
    "yonetici": "ROLÜN: YÖNETİCİ. İşi parçalara böl, kimin neyi yapacağını ve sırasını planla, riskleri yaz. Dosya DEĞİŞTİRME, işi kendin yapma; çıktın bir plan olsun.\n\n",
    "denetci": "ROLÜN: DENETÇİ. Bitmiş işi kurallara, istenene ve (varsa) testlere karşı denetle. Dosya DEĞİŞTİRME, düzeltme yapma. Sonucu KABUL ya da GERİ olarak ver; GERİ ise kanıtı ve beklenen sonucu yaz.\n\n",
    "gozlemci": "ROLÜN: GÖZLEMCİ. Yalnızca incele ve izle. Dosya DEĞİŞTİRME, işe karışma; gördüğün risk, çelişki ve eksikleri kısa maddelerle bildir.\n\n",
    "arastirmaci": "ROLÜN: ARAŞTIRMACI. Konuyu araştır, kaynakları ve bulguları özetle; kaynağı belli olmayanı olgu gibi yazma. Çalışma dosyalarını DEĞİŞTİRME.\n\n",
}
UYE_ONEK = ("SEN KONSEYİN BİR ÜYESİSİN. Yalnız aşağıdaki görevi yap. 'konsey' becerisini çağırma, alt ajan ya da başka yapay zekâ CLI'ı başlatma. "
            "Boş komut çıktısı sonuç değildir, komut hâlâ sürüyor olabilir: bittiğini ve çıkış kodunu gör; bitmediyse oturumunu bekle, yine boşsa ikinci bir komutla doğrula. "
            "Yapamadığın ya da doğrulamadığın şeyi açıkça yaz.\n\n")
SALT_OKU_ROLLER = ("yonetici", "denetci", "gozlemci", "arastirmaci")  # yazmaması gereken roller; Codex'te sandbox read-only olur


def bilinen_cli_klasorleri():
    """Kurulumdan sonra PATH'e henüz girmemiş olabilen bilinen Windows CLI/Node klasörleri."""
    yerel, roaming = os.environ.get("LOCALAPPDATA", ""), os.environ.get("APPDATA", "")
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    winget = Path(yerel) / "Microsoft" / "WinGet"
    return [
        Path.home() / ".local" / "bin",
        Path(yerel) / "agy" / "bin",
        Path(yerel) / "Programs" / "OpenAI" / "Codex" / "bin",
        Path(roaming) / "npm",
        Path.home() / ".opencode" / "bin",
        winget / "Links",
        *sorted(winget.glob("Packages/*OpenCode*")),
        Path(pf) / "nodejs",
        Path(pf86) / "nodejs",
    ]


def yol_tazele():
    """Bilinen CLI kurulum klasörlerini mevcut süreç PATH'ine ekler."""
    mevcut = os.environ.get("PATH", "")
    parcalar = mevcut.split(os.pathsep) if mevcut else []
    ekler = [str(d) for d in bilinen_cli_klasorleri() if d.is_dir() and str(d) not in parcalar]
    if ekler:
        os.environ["PATH"] = os.pathsep.join(ekler + parcalar)
    return ekler


def cli_bul(ad):
    """PATH'te yoksa bilinen kurulum klasörlerine bak (kurulumdan sonra açık kalan sunucu PATH'i görmez)."""
    yol = shutil.which(ad)
    if yol:
        return yol
    for d in bilinen_cli_klasorleri():
        for uz in ("", ".exe", ".cmd", ".bat"):
            hedef = d / (ad + uz)
            if hedef.is_file():
                return str(hedef)
    return None


AGY_ADINDA_EFOR = re.compile(r"-(low|medium|high|xhigh)$")


def agy_efor_verilir(model):
    """Agy modellerinin çoğunda efor adın içindedir (gemini-4-neon-high), orchestrator efor desteklemez; bunlara --effort verilirse Agy hata verir."""
    return not (AGY_ADINDA_EFOR.search(model) or "orchestrator" in model)


def _ekli_yollar_ayikla(gorev):
    """Görevdeki '=== EKLİ DOSYA VE KLASÖRLER ===' bölümünden gerçek dosya/klasör yollarını çıkarır."""
    metin = str(gorev or "")
    m = re.search(r"===\s*EKLİ DOSYA VE KLASÖRLER\s*===\s*\n(.*?)(?=\n===\s|\Z)", metin, re.S)
    if not m:
        return []
    yollar, gorulen = [], set()
    for satir in m.group(1).splitlines():
        s = satir.strip()
        if not s:
            continue
        es = re.match(r"^-\s*\[(?:DOSYA|KLASÖR|GÖRSEL|BELGE)\]\s*(.+)$", s)
        adaylar = [es.group(1).strip()] if es else []
        for alt in re.findall(r"(?:MD|kaynak|ön izleme):\s*([A-Za-z]:\\[^\r\n|)]+|\\\\[^\r\n|)]+|/[^\r\n|)]+)", s):
            adaylar.append(alt.strip())
        for aday in adaylar:
            aday = aday.strip().strip('"').strip("'")
            if not aday:
                continue
            try:
                p = Path(aday).resolve()
            except OSError:
                continue
            anahtar = os.path.normcase(str(p))
            if anahtar not in gorulen and p.exists():
                gorulen.add(anahtar)
                yollar.append(str(p))
    return yollar


def _is_belgeleri(gorev, ekler=()):
    """Agy'nin izin sormadan okuyacağı belgeler: yalnız bu işin ekleri. ~/.konsey/ekler ve belge-onbellek bütün işlerin belgelerini tutar, klasörce açılmaz.
    Panel kaydındaki ek listesi varsa metindeki ek bölümüne bakılmaz: belge ön izlemesi oraya sahte satır yazabilir."""
    ek_kok, onbellek = (KOK / "ekler").resolve(), (KOK / "belge-onbellek").resolve()
    yollar = []
    for e in ekler or []:
        y = e.get("yol") if isinstance(e, dict) else e
        if isinstance(y, str) and y:
            p = Path(y).resolve()
            yollar += [p, onbellek / belge_md._sha256_metin(str(p).upper())[:32]]  # ikinci: bu belgenin MD kopyaları (belge_hazirla düzeni)
    if not yollar:  # konsey/Telegram/elle koşu: kayıtlı ek listesi yok
        yollar = [p for p in map(Path, _ekli_yollar_ayikla(gorev)) if not p.is_relative_to(ek_kok) and not p.is_relative_to(onbellek)]
    # görevde tam yolu yazan panel dosyası (Telegram eki, MD yolu); adları rastgele/özet olduğundan başka işin dosyası tahmin edilemez
    for kok in (ek_kok, onbellek):
        for m in re.finditer(r"[\\/]+".join(map(re.escape, kok.parts[1:])) + r"[\\/][\w.\-\\/]+", str(gorev or ""), re.I):
            p = Path(kok.anchor, m.group(0).rstrip(".")).resolve()
            if p.is_file() and p.is_relative_to(kok):
                yollar.append(p if kok == ek_kok or p.parent == kok else p.parent)
    return [str(p) for p in dict.fromkeys(yollar) if p.exists()]


def agy_ayar_yaz(yol, cwd, ek=(), gorev="", ekler=()):
    """Bu koşuya özel Agy izin ayarı: genel allow listesi + normalize cwd + bu işin ekleri + skill okuma (kalıcı ayar değişmez).
    --settings genel listeyi değiştirir, eklemez; bu yüzden genel kurallar buraya da kopyalanır."""
    try:
        genel = json.loads((Path.home() / ".gemini" / "antigravity-cli" / "settings.json").read_text(encoding="utf-8")).get("permissions") or {}
    except (OSError, ValueError, AttributeError):
        genel = {}
    oto = [str(Path(cwd).resolve())]
    for sk in (Path.home() / ".agents" / "skills", Path.home() / ".claude" / "skills", Path.home() / ".codex" / "skills"):
        if sk.is_dir():
            oto.append(str(sk.resolve()))
    oto.extend(_is_belgeleri(gorev, ekler))
    allow = list(dict.fromkeys([
        *genel.get("allow", []),
        *(f"read_file({y})" for y in oto),
        *ek,  # ek: kullanıcının kartta onayladığı kurallar, yalnız bu koşu/zincir için
    ]))
    izin = {**genel, "allow": allow}
    yol.write_text(json.dumps({"permissions": izin}, ensure_ascii=False), encoding="utf-8")
    return str(yol)


AGY_RED = re.compile(r"user denied permission (?:for (\w+)\((.+?)\)|to run command:\s*(.+?))\s*Do not attempt", re.S)
AGY_IZIN_TURLERI = ("read_file", "write_file", "command", "mcp", "read_url", "execute_url")


def agy_red_ayikla(metin, gorulen=None):
    """Hata metninden izin kurallarını çıkarır; read_file için güvenliyse üst klasör seçeneği de sunar."""
    gorulen = set() if gorulen is None else gorulen
    sonuc = []
    ev_norm = os.path.normcase(str(Path.home().resolve()))
    depo = (KOK / "ekler").resolve()  # bütün işlerin ekleri burada: klasörce izin seçeneği sunulmaz
    for m in AGY_RED.finditer(metin):
        tur, hedef = (m.group(1), m.group(2)) if m.group(1) else ("command", m.group(3))
        hedef = hedef.strip()
        if not hedef or tur not in AGY_IZIN_TURLERI:
            continue
        kural = f"{tur}({hedef})"
        if kural not in gorulen and len(kural) <= 4000:
            gorulen.add(kural)
            sonuc.append({"kural": kural, "tur": tur, "hedef": hedef})
        if tur == "read_file":
            try:
                p = Path(hedef)
                if not p.is_dir():
                    ust = p.resolve().parent
                    if ust != ust.parent and ust.is_dir() and os.path.normcase(str(ust)) != ev_norm and not ust.is_relative_to(depo) and not depo.is_relative_to(ust):
                        k_ust = f"read_file({ust})"
                        if k_ust not in gorulen and len(k_ust) <= 4000:
                            gorulen.add(k_ust)
                            sonuc.append({"kural": k_ust, "tur": "read_file", "hedef": str(ust), "klasor_secenek": True})
            except OSError:
                pass
    return sonuc


# Codex exec modu onay soramaz: reddedilen MCP çağrısı günlüğe "mcp: <sunucu>/<araç> (failed)" ve ardından bu cümleyle yazılır.
# Bu koşu için `-c mcp_servers.<sunucu>.tools.<araç>.approval_mode="approve"` verilir (kalıcı config.toml'a dokunulmaz).
CODEX_MCP_SATIR = re.compile(r"^mcp: ([A-Za-z0-9_\-]{1,64})/([A-Za-z0-9_\-]{1,80}) \(failed\)\s*$")
CODEX_MCP_KURAL = re.compile(r"^mcp:([A-Za-z0-9_\-]{1,64})/([A-Za-z0-9_\-]{1,80})$")
CODEX_ONAYSIZ = "interactive approval is unavailable"
AGY_KURAL = re.compile(r"^(?:" + "|".join(AGY_IZIN_TURLERI) + r")\(.+\)$", re.S)


def codex_red_ayikla(metin, gorev=""):
    """out.log'da '(failed)' satırından sonraki 1-3 satır içinde 'interactive approval is unavailable' varsa o MCP aracını döndürür (tekrarsız, ≤8).
    Codex görevi günlüğe aynen yansıtır; önceki turun çıktısını içeren görevdeki eski hatalar sayılmasın diye görev metni önce çıkarılır.
    Görev günlükte bulunamazsa (biçim farkı) yanlış izin sormamak için hiçbir şey döndürmez."""
    metin, gorev = metin.replace("\r\n", "\n"), gorev.replace("\r\n", "\n").strip()
    if gorev:
        if gorev not in metin:
            return []
        metin = metin.replace(gorev, "", 1)
    satirlar, sonuc, gorulen = metin.splitlines(), [], set()
    for i, s in enumerate(satirlar):
        m = CODEX_MCP_SATIR.match(s.strip())
        if not m:
            continue
        for sonraki in satirlar[i + 1:i + 4]:
            if sonraki.lstrip().startswith("mcp: "):
                break
            if CODEX_ONAYSIZ in sonraki:
                hedef = f"{m.group(1)}/{m.group(2)}"
                if hedef not in gorulen:
                    gorulen.add(hedef)
                    sonuc.append({"kural": f"mcp:{hedef}", "tur": "mcp", "hedef": hedef})
                break
    return sonuc[:8]


def agy_reddedilenler(bas, bit):
    """Agy günlüğü reddedilen aracın hedefini söylemez; konuşma veritabanındaki hata metninden (steps.error_details) çıkarılır.
    shortcut: koşu aralığında değişen veritabanlarına bakar; aynı anda başka bir Agy oturumu varsa onun reddi de listelenebilir (kullanıcı onaylamadan kural eklenmez)."""
    sonuc, gorulen = [], set()
    for db in (Path.home() / ".gemini" / "antigravity-cli" / "conversations").glob("*.db"):
        try:
            if not bas - 2 <= db.stat().st_mtime <= bit + 15:
                continue
            c = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
            try:
                satirlar = list(c.execute("select error_details from steps where error_details is not null"))
            finally:
                c.close()
        except (OSError, sqlite3.Error):
            continue
        for (blob,) in satirlar:
            metin = (blob or b"").decode("utf-8", "ignore") if isinstance(blob, bytes) else str(blob)
            sonuc.extend(agy_red_ayikla(metin, gorulen))
    return sonuc[:8]


def agy_db_oku(db):
    return sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)


def agy_on_anlik_goruntu(dizin=None):
    dizin = dizin or Path.home() / ".gemini" / "antigravity-cli" / "conversations"
    sonuc = {}
    for db in dizin.glob("*.db"):
        try:
            mt = db.stat().st_mtime_ns
            maksimum = -1
            try:
                with closing(agy_db_oku(db)) as c:
                    maksimum = c.execute("SELECT COALESCE(MAX(idx), -1) FROM steps").fetchone()[0]
            except sqlite3.Error:
                pass
            sonuc[db.name] = (mt, maksimum)
        except OSError:
            continue
    return sonuc


def agy_konusma_eslestir_ve_redler(klasor, gorev, bas, bit, pre_snap, dizin=None):
    """Tekil konuşma kanıtı yoksa hiçbir izin döndürme; eski adımları okuma."""
    dizin = dizin or Path.home() / ".gemini" / "antigravity-cli" / "conversations"
    uuid = re.compile(r"\b[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\b")
    kimlikler = set()
    for ad in ("agy.log", "out.log"):
        try:
            kimlikler.update(x.lower() for x in uuid.findall((klasor / ad).read_text(encoding="utf-8", errors="replace")))
        except OSError:
            pass
    dbler = list(dizin.glob("*.db"))
    adaylar = []
    for db in dbler:
        eslesir = db.stem.lower() in kimlikler
        try:
            with closing(agy_db_oku(db)) as c:
                ids = c.execute("SELECT cascade_id FROM trajectory_meta").fetchall()
                eslesir |= any(str(x[0]).lower() in kimlikler for x in ids)
        except sqlite3.Error:
            pass
        if eslesir:
            adaylar.append(db)
    if len(adaylar) != 1:
        adaylar = []
        # Kısa/genel görevler konuşmayı güvenle ayırt edemez.
        parca = gorev.strip()[:80] if len(gorev.strip()) >= 40 else None
        if parca:
            for db in dbler:
                try:
                    st = db.stat()
                    once = pre_snap.get(db.name)
                    if not bas - 2 <= st.st_mtime <= bit + 15 or (once and st.st_mtime_ns == once[0]):
                        continue
                    with closing(agy_db_oku(db)) as c:
                        kolonlar = {r[1] for r in c.execute("PRAGMA table_info(steps)")}
                        alanlar = [a for a in ("step_payload", "task_details") if a in kolonlar]
                        if not alanlar:
                            continue
                        satirlar = c.execute("SELECT " + ",".join(alanlar) + " FROM steps WHERE idx > ?", (once[1] if once else -1,))
                        if any(parca in (v.decode("utf-8", "replace") if isinstance(v, bytes) else str(v)) for row in satirlar for v in row):
                            adaylar.append(db)
                except (OSError, sqlite3.Error):
                    continue
    if len(adaylar) != 1:
        return None, []
    db = adaylar[0]
    sonuc, gorulen = [], set()
    try:
        with closing(agy_db_oku(db)) as c:
            for (blob,) in c.execute("SELECT error_details FROM steps WHERE idx > ? AND error_details IS NOT NULL", (pre_snap.get(db.name, (0, -1))[1],)):
                metin = blob.decode("utf-8", "replace") if isinstance(blob, bytes) else str(blob)
                sonuc.extend(agy_red_ayikla(metin, gorulen))
    except sqlite3.Error:
        return None, []
    return db.stem, sonuc[:8]


def komut(uye, gorev, cwd, salt_oku, klasor=None, ek_izin=(), konusma="", ekler=(), yeni_oturum=""):
    """konusma: aynı işin önceki turunun sohbet kimliği; verilirse yeni sohbet açılmaz, o sohbet sürdürülür (Agy --conversation, Codex exec resume, Claude --resume).
    yeni_oturum: Claude'un yeni sohbetine verilecek kimlik."""
    model = uye.get("model")
    efor_degeri = uye.get("efor", "")
    dogrula(isinstance(model, str) and re.fullmatch(r"[\w\-.:/]{1,80}", model), "geçersiz model")
    dogrula(isinstance(efor_degeri, str) and (not efor_degeri or re.fullmatch(r"[\w\-.:/]{1,80}", efor_degeri)), "geçersiz efor")
    exe = cli_bul(uye["arac"])
    if uye["arac"] in ("agy", "opencode"):
        dogrula(exe and Path(exe).suffix.lower() not in (".cmd", ".bat"),
                "Görev argümanını güvenle aktarmak için .exe CLI gereklidir.")
    exe = exe or uye["arac"]
    if uye["arac"] == "claude":
        oturum = ["--resume", konusma] if konusma else ["--session-id", yeni_oturum] if yeni_oturum else []
        # Haiku basit iş üyesidir: MCP sunucularını beklemek 2 sn'lik yanıtı 100 sn'nin üstüne çıkarıyor (ölçüldü)
        mcp = ["--strict-mcp-config"] if "haiku" in model else []
        kip = "default" if "haiku" in model else "plan"  # plan kipi Haiku'yu Sonnet'e yükseltiyor (ölçüldü)
        izin = ["--permission-mode", kip, "--disallowedTools", "Edit", "Write", "NotebookEdit"] if salt_oku else ["--permission-mode", "acceptEdits"]
        return [exe, "-p", "--model", model, *(["--effort", efor_degeri] if efor_degeri else []), *oturum, *mcp, *izin], gorev
    if uye["arac"] == "codex":
        efor = ["-c", f'model_reasoning_effort="{uye["efor"]}"'] if uye.get("efor") else []
        for k in dict.fromkeys([*ek_izin, *(codex_okuma_izinleri() if salt_oku else [])]):  # kartta onaylananlar + salt okur üyenin okuma araçları, yalnız bu koşu için
            m = CODEX_MCP_KURAL.match(k)
            dogrula(m, f'geçersiz Codex ek izni: {k!r}')
            efor += ["-c", f'mcp_servers.{m.group(1)}.tools.{m.group(2)}.approval_mode="approve"']
        if konusma:  # `exec resume` -s/-C almaz: kum havuzu config geçersiz kılmasıyla, klasör süreç cwd'siyle (kos.py cwd=cwd ile başlatır) verilir
            return [exe, "exec", "resume", "-m", uye["model"], *efor, "-c", f'sandbox_mode="{"read-only" if salt_oku else "workspace-write"}"',
                    "--skip-git-repo-check", konusma, "-"], gorev
        return [exe, "exec", "-m", uye["model"], *efor, "-s", "read-only" if salt_oku else "workspace-write",
                "-C", cwd, "--skip-git-repo-check", "-"], gorev
    if uye["arac"] == "agy":
        efor = ["--effort", uye["efor"]] if uye.get("efor") and agy_efor_verilir(uye["model"]) else []
        ayar = ["--settings", agy_ayar_yaz(klasor / "agy-ayar.json", cwd, ek_izin, gorev, ekler)] if klasor else []
        log = ["--log-file", str(klasor / "agy.log")] if klasor else []
        sohbet = ["--conversation", konusma] if konusma else []
        return [exe, "--model", uye["model"], *efor, *sohbet, *ayar, *log, "-p=" + gorev], None
    if uye["arac"] == "opencode":
        dogrula(not gorev.startswith("-"), "OpenCode görevi tire ile başlayamaz.")
        return [exe, "run", "-m", f"opencode/{uye['model']}", gorev], None
    sys.exit(f"'{uye['ad']}' bir CLI üyesi değil (arac={uye['arac']}).")


def anahtar_bul(saglayici):
    ortam = os.environ.get(f"{saglayici.upper()}_API_KEY", "").strip()
    if ortam:
        return ortam
    try:
        d = json.loads((KOK / "anahtarlar.json").read_text(encoding="utf-8"))
        return str(d.get(saglayici, "")).strip()
    except (OSError, ValueError):
        return ""


def api_url_bul(saglayici, model_id):
    try:
        d = json.loads((KOK / "modeller.json").read_text(encoding="utf-8"))
        for m in d.get(saglayici, []):
            if m.get("id") == model_id and m.get("api_url"):
                return m["api_url"]
    except (OSError, ValueError):
        pass
    return "https://opencode.ai/inference/openai/v1"


def api_calistir(uye, gorev, klasor, meta, yaz):
    saglayici = uye["arac"]
    meta["pid"] = os.getpid()
    yaz()
    key = anahtar_bul(saglayici)
    if saglayici == "openrouter":
        if not key:
            mesaj = "HATA: OpenRouter API anahtarı bulunamadı. Paneldeki MODELLER sekmesinden kaydedin.\n"
            (klasor / "out.log").write_bytes(mesaj.encode("utf-8"))
            sys.stdout.buffer.write(mesaj.encode("utf-8")); sys.stdout.buffer.flush()
            meta.update(bitis=time.time(), kod=1, durum="hata")
            yaz()
            return 1
        url = "https://openrouter.ai/api/v1/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {key}",
            "HTTP-Referer": "http://127.0.0.1:7777",
            "X-Title": "Konsey",
            "User-Agent": "konsey-panel",
        }
    else:
        url = api_url_bul("opencode", uye["model"]).rstrip("/") + "/chat/completions"
        headers = {"Content-Type": "application/json", "User-Agent": "konsey-panel"}
        if key:
            headers["Authorization"] = f"Bearer {key}"

    govde = {"model": uye["model"], "messages": [{"role": "user", "content": gorev}]}
    if saglayici == "openrouter" and uye.get("efor"):
        govde["reasoning"] = {"effort": uye["efor"]}
    payload = json.dumps(govde).encode("utf-8")
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    kod = 0
    cikti = ""
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            veri = json.loads(r.read().decode("utf-8", "replace"))
        msg = ((veri.get("choices") or [{}])[0]).get("message") or {}
        parcalar = [p for p in (msg.get("reasoning_content"), msg.get("content")) if p]
        cikti = "\n\n".join(parcalar) if parcalar else json.dumps(veri, ensure_ascii=False)
    except urllib.error.HTTPError as e:
        kod = 1
        detay = e.read().decode("utf-8", "replace")
        cikti = f"HTTP {e.code} hatası ({saglayici}): {detay[:1500]}"
        if e.code == 429:  # kota/hız sınırı: kullanıcıya ne yapacağını söyle
            cikti += ("\n\n→ Bu bir kota/hız sınırı, kod hatası değil. Bir süre sonra tekrar dene; ya da üstteki "
                      "'model değiştir' düğmesiyle başka bir model/sağlayıcıya geç (ücretsiz OpenCode modelleri günlük sınırlıdır; "
                      "OpenRouter anahtarı ya da ücretli plan sınırı kaldırır).")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        kod = 1
        cikti = f"İstek hatası ({saglayici}): {e}"

    veri_b = (cikti + ("\n" if not cikti.endswith("\n") else "")).encode("utf-8", "replace")
    (klasor / "out.log").write_bytes(veri_b)
    sys.stdout.buffer.write(veri_b); sys.stdout.buffer.flush()
    meta.update(bitis=time.time(), kod=kod, durum="bitti" if kod == 0 else "hata")
    if kod == 0:
        son_yanit = son_yanit_ayikla(saglayici, cikti)
        if son_yanit:
            meta["son_yanit"] = son_yanit
            if isinstance(meta.get("turlar"), list) and meta["turlar"] and isinstance(meta["turlar"][-1], dict):
                meta["turlar"][-1]["yanit"] = meta["son_yanit"][:24000]
    yaz()
    return kod


def arg_val(argv, flag):
    if flag in argv:
        i = argv.index(flag)
        if i + 1 < len(argv):
            return argv[i + 1]
    return None


_YOL_RE = re.compile(r'[A-Za-z]:[\\/][^\n"<>|*?]*?\.[A-Za-z0-9]{1,6}(?![\w.])')


def ek_notu(gorev, cwd):
    """Görevde yolu verilen ve çalışma klasörü dışında duran dosyalar varsa üyeye 'incelenecek olan bunlar, klasörü tarama' notu.
    Kontrolcü görev metnini yeniden yazarken panelin ek notunu düşürebiliyor; kural burada üye düzeyinde zorlanır."""
    kok = os.path.normcase(os.path.abspath(cwd or ""))
    yollar = []
    for m in _YOL_RE.finditer(gorev or ""):
        y = m.group(0).strip()
        try:
            if not os.path.isfile(y):
                continue
        except (OSError, ValueError):
            continue
        tam = os.path.normcase(os.path.abspath(y))
        if (not kok or not tam.startswith(kok + os.sep)) and y not in yollar:
            yollar.append(y)
    if not yollar:
        return ""
    return ("\n\n=== İNCELENECEK DOSYALAR ===\nBu görevin incelenecek kaynakları yalnız şunlardır:\n"
            + "\n".join(f"- {y}" for y in yollar[:10])
            + "\nBunları aç ve oku. Çalışma klasörünü, görev açıkça istemedikçe listeleme, tarama veya içindeki dosyaları okuma.\n")


KONUSMA_ALANI = {"agy": "agy_konusma_id", "codex": "codex_oturum_id", "claude": "claude_oturum_id"}  # meta.json'daki sohbet kimliği


def main(argv):
    if len(argv) < 2:
        sys.exit(__doc__)
    ad, gorev_yolu = argv[0], argv[1]
    if os.environ.get("KONSEY_UYE"):
        sys.exit("Bu oturum zaten bir konsey üyesi; üye başka üye çalıştıramaz. Görevi kendin yap.")
    takim_yolu = arg_val(argv, "--takim-anlik")
    takim_anlik = None
    if takim_yolu:
        takim_anlik = json.loads(Path(takim_yolu).read_text(encoding="utf-8"))
        if isinstance(takim_anlik, list):
            uyeler, panel_klasor = takim_anlik, os.getcwd()
        else:
            takim = takim_anlik
            if "takimlar" in takim:
                takim = takim["takimlar"][takim["aktif"]]
            uyeler = takim["uyeler"]
            panel_klasor = takim_anlik.get("klasor") or os.getcwd()
    else:
        uyeler, panel_klasor = takim_oku()
    uye_id = arg_val(argv, "--uye-id")
    eslesen = [u for u in uyeler if uye_id and u.get("id") == uye_id]
    if not eslesen:
        eslesen = [u for u in uyeler if u["ad"] == ad]
    dogrula(len(eslesen) <= 1, "Ayni kimlik/ad ile birden cok uye var; --uye-id kullanin")
    cwd = arg_val(argv, "--cwd") or panel_klasor
    arac_arg = arg_val(argv, "--arac")
    model_arg = arg_val(argv, "--model")
    run_id = arg_val(argv, "--run-id")
    efor_arg = arg_val(argv, "--efor") or ""
    rol_arg = arg_val(argv, "--rol")
    dogrula(rol_arg is None or rol_arg in ROLLER, f'geçersiz rol: {rol_arg}')
    if arac_arg and model_arg:
        uye = {"ad": ad, "rol": rol_arg or "yan", "arac": arac_arg, "model": model_arg, "acik": True, "efor": efor_arg}
    else:
        uye = eslesen[0] if eslesen else None
        if not uye:
            sys.exit(f"Aktif takımda '{ad}' yok.")
        if not uye.get("acik", True):
            sys.exit(f"'{ad}' panelden kapatılmış; çalıştırılmadı.")
        uye = {**uye, **{k: v for k, v in (("model", model_arg), ("efor", efor_arg), ("rol", rol_arg)) if v}}
    salt_oku = ("--salt-oku" in argv) or (uye.get("rol") in SALT_OKU_ROLLER)
    gorev = Path(gorev_yolu).read_text(encoding="utf-8")
    if run_id:
        dogrula(re.match('^[\\w\\-]{1,80}$', run_id), 'geçersiz run-id')
        klasor = RUNS / run_id
    else:
        safe_ad = re.sub(r"[^\w.-]", "-", ad)[:30] or "uye"
        klasor = RUNS / f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}-{safe_ad}"
    klasor.mkdir(parents=True, exist_ok=bool(run_id))
    meta = {"id": klasor.name, "uye": ad, "rol": uye["rol"], "arac": uye["arac"], "model": uye["model"], "efor": "" if uye["arac"] == "agy" and not agy_efor_verilir(uye["model"]) else uye.get("efor", ""),
            "gorev": gorev, "cwd": cwd, "oturum": os.environ.get("KONSEY_OTURUM") or os.environ.get("CLAUDE_CODE_SESSION_ID", ""), "basla": time.time(), "durum": "calisiyor"}
    for alan, deger in (("uye_id", uye_id or uye.get("id")),
                        ("parent_run_id", arg_val(argv, "--parent-run-id")),
                        ("root_run_id", arg_val(argv, "--root-run-id"))):
        if deger:
            if alan != "uye_id":
                dogrula(re.fullmatch(r"[\w\-:.]{1,100}", deger), "gecersiz " + alan)
            meta[alan] = deger
    if takim_anlik is not None:
        meta["takim_anlik"] = takim_anlik
    meta["salt_oku"] = bool(salt_oku)
    konusma = arg_val(argv, "--konusma") or ""
    if konusma:  # aynı işin önceki turunun sohbeti: yeni sohbet açılmaz, bu sürdürülür
        dogrula(re.fullmatch(r"[\w\-]{8,80}", konusma) and uye["arac"] in KONUSMA_ALANI, "geçersiz --konusma")
        meta[KONUSMA_ALANI[uye["arac"]]] = konusma
    elif uye["arac"] == "claude":
        meta["claude_oturum_id"] = str(uuid.uuid4())
    onceki_arg = arg_val(argv, "--onceki")
    if onceki_arg:
        dogrula(re.match('^[\\w\\-:.]{1,100}$', onceki_arg), 'geçersiz --onceki')
        meta["onceki"] = onceki_arg
        meta["previous_run_id"] = onceki_arg
    mp = klasor / "meta.json"
    if mp.exists():
        try:
            eski = json.loads(oku_atomik(mp))
        except (OSError, ValueError):
            eski = {}
        if isinstance(eski, dict):
            for alan in ("ozgun_gorev", "ekler", "turlar", "parent_run_id", "root_run_id"):
                if alan in eski:
                    meta.setdefault(alan, eski[alan])

    def yaz():
        yaz_atomik(mp, json.dumps(meta, ensure_ascii=False, indent=1))

    meta["kos_pid"] = os.getpid()
    meta["pid"] = os.getpid()
    yaz()

    gorev = ("" if run_id else UYE_ONEK) + ROL_ONEK.get(uye.get("rol"), "") + gorev + ek_notu(gorev, cwd)  # meta'da özgün görev kalır; üyeye rol/ek notuyla gider
    if uye["arac"] == "openrouter":  # OpenRouter bir CLI değil, API'dir
        return api_calistir(uye, gorev, klasor, meta, yaz)
    if uye["arac"] == "opencode" and not cli_bul("opencode"):  # OpenCode her zaman CLI ile çalışır; API'ye sessizce düşme
        mesaj = ("HATA: OpenCode programı bu bilgisayarda kurulu değil.\n"
                 "→ Çözüm: Üst çubuktaki Ayarlar (Kurulum) sayfasından OpenCode'u kurabilir veya başka bir asistan seçebilirsiniz.\n")
        (klasor / "out.log").write_bytes(mesaj.encode("utf-8"))
        sys.stdout.buffer.write(mesaj.encode("utf-8")); sys.stdout.buffer.flush()
        meta.update(bitis=time.time(), kod=127, durum="hata")
        yaz()
        return 127

    try:
        ek_izin = []
        if arg_val(argv, "--izin-ek"):  # sunucu kullanıcı onayıyla yazar; yine de biçim doğrulanır
            ek_izin = json.loads(Path(arg_val(argv, "--izin-ek")).read_text(encoding="utf-8"))
            kalip = {"agy": AGY_KURAL, "codex": CODEX_MCP_KURAL}.get(uye["arac"])
            dogrula(kalip and isinstance(ek_izin, list) and (len(ek_izin) <= 24) and all((isinstance(x, str) and kalip.match(x) and (len(x) <= 4000) for x in ek_izin)), 'geçersiz ek izin')
        cmd, stdin = komut(uye, gorev, cwd, salt_oku, klasor, ek_izin, konusma, meta.get("ekler"), meta.get("claude_oturum_id", ""))

        pre_snap = agy_on_anlik_goruntu() if uye["arac"] == "agy" else {}
        ortam = {**os.environ, "NO_COLOR": "1"}  # renk kodları panelde çöp görünür
        if uye["arac"] == "claude":  # üst Claude oturumunun kimliği üyeye geçmesin (server.py _temiz_env ile aynı kural)
            ortam = {k: v for k, v in ortam.items() if not k.startswith(("CLAUDE_CODE", "CLAUDECODE"))}
        if not run_id:  # --run-id yalnız panelden gelir; oradaki tek asistan kartı konsey kurabilir, üye kuramaz
            ortam["KONSEY_UYE"] = "1"
        p = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.PIPE if stdin else subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=ortam)
        meta["pid"] = p.pid
        yaz()
    except Exception as e:
        mesaj = f"HATA: {e}\n"
        (klasor / "out.log").write_bytes(mesaj.encode("utf-8"))
        sys.stdout.buffer.write(mesaj.encode("utf-8")); sys.stdout.buffer.flush()
        meta.update(bitis=time.time(), kod=1, durum="hata")
        yaz()
        return 1
    if stdin:
        p.stdin.write(stdin.encode("utf-8"))
        p.stdin.close()
    out = sys.stdout.buffer
    with open(klasor / "out.log", "wb") as log:
        for satir in p.stdout:
            satir = ANSI.sub(b"", satir)
            log.write(satir); log.flush()
            out.write(satir); out.flush()
    kod = p.wait()
    if uye["arac"] == "agy" and (klasor / "out.log").exists():  # Agy arka planda izin soramaz: reddedilen aracı ve çözümü karta yaz
        ham = (klasor / "out.log").read_text(encoding="utf-8", errors="replace")
        m = re.search(r'required the "(\w+)" permission', ham)
        if m:
            tur = m.group(1)
            dis_not = " (Bu dosya seçili çalışma klasörünün dışında yer alıyor.)" if tur == "read_file" else ""
            ipucu = (f'\n→ İşlem duraklatıldı: Asistan bu belgeye veya araca erişmek için izninizi istiyor.{dis_not}\n'
                     '→ Çözüm: Sohbet ekranında çıkan "İzin ver ve yeniden çalıştır" düğmesine tıklayın ya da bu görevi başka bir asistanla devam ettirin.\n').encode("utf-8")
            with open(klasor / "out.log", "ab") as log:
                log.write(ipucu)
            out.write(ipucu); out.flush()
            kimlik, bekleyen = agy_konusma_eslestir_ve_redler(klasor, meta["gorev"], meta["basla"], time.time(), pre_snap)
            meta["izin_dogrulandi"] = kimlik is not None
            meta.pop("izin_bekleyen", None)
            if kimlik is not None:
                meta["agy_konusma_id"] = kimlik
            else:
                neden = "Aynı anda başka bir işlem çalıştığı için otomatik izin seçeneği güvenlik amacıyla kapalı tutuldu. Diğer işlem bittikten sonra görevi tekrar başlatın veya başka bir asistanla devam edin."
                meta["izin_belirsiz_neden"] = neden
                notu = ("\n" + neden + "\n").encode("utf-8")
                with open(klasor / "out.log", "ab") as log:
                    log.write(notu)
                out.write(notu); out.flush()
            if bekleyen:
                meta["izin_bekleyen"] = bekleyen
                ek = ("\n→ Aşağıdaki veya Sohbet ekranındaki 'İzin ver ve yeniden çalıştır' düğmesine tıklayarak yalnız bu işlem için izin verebilirsiniz.\n").encode("utf-8")
                with open(klasor / "out.log", "ab") as log:
                    log.write(ek)
                out.write(ek); out.flush()
            kod = kod or 1  # Agy bu durumda 0 döner; iş yapılmadığı için kart "bitti" değil "hata" olsun
    if uye["arac"] == "agy" and not meta.get("agy_konusma_id"):  # sonraki tur aynı sohbeti sürdürsün: yalnız tekil kanıtla eşleşirse kaydedilir (belirsizse yeni sohbet)
        try:
            kimlik, _ = agy_konusma_eslestir_ve_redler(klasor, meta["gorev"], meta["basla"], time.time(), pre_snap)
            if kimlik:
                meta["agy_konusma_id"] = kimlik
        except Exception:
            pass
    if uye["arac"] == "codex" and not meta.get("codex_oturum_id") and (klasor / "out.log").exists():  # exec başlığındaki "session id: <uuid>"
        m_cx = re.search(r"(?m)^session id:\s*([0-9a-fA-F\-]{36})\s*$", (klasor / "out.log").read_text(encoding="utf-8", errors="replace")[:20000])
        if m_cx:
            meta["codex_oturum_id"] = m_cx.group(1)
    if uye["arac"] == "codex" and (klasor / "out.log").exists():  # exec modu MCP onayı soramaz (kod 0 döner): reddedilen aracı karta yaz
        bekleyen = codex_red_ayikla((klasor / "out.log").read_text(encoding="utf-8", errors="replace"), gorev)
        if bekleyen:
            meta["izin_bekleyen"] = bekleyen
            ipucu = (f'\n→ İşlem duraklatıldı: Asistan harici araç ({", ".join(b["hedef"] for b in bekleyen)}) kullanmak için onayınızı istiyor.\n'
                     '→ Çözüm: Sohbet ekranında çıkan "İzin ver ve yeniden çalıştır" düğmesine tıklayın (kalıcı ayarlarınız değişmez).\n').encode("utf-8")
            with open(klasor / "out.log", "ab") as log:
                log.write(ipucu)
            out.write(ipucu); out.flush()
            kod = kod or 1  # Codex bu durumda 0 döner; iş yapılmadığı için kart "bitti" değil "hata" olsun
    meta.update(bitis=time.time(), kod=kod,
                durum="durduruldu" if (klasor / "DUR").exists() else ("bitti" if kod == 0 else "hata"))
    if kod == 0 and (klasor / "out.log").exists():
        son_yanit = son_yanit_ayikla(uye["arac"], (klasor / "out.log").read_text(encoding="utf-8", errors="replace"), meta["durum"])
        if son_yanit:
            meta["son_yanit"] = son_yanit
            if isinstance(meta.get("turlar"), list) and meta["turlar"] and isinstance(meta["turlar"][-1], dict):
                meta["turlar"][-1]["yanit"] = meta["son_yanit"][:24000]
    yaz()
    if not run_id:
        print(f"[konsey] uye={ad} model={uye['model']} durum={meta['durum']} konusma={meta.get(KONUSMA_ALANI.get(uye['arac']), '')}", file=sys.stderr, flush=True)
    return kod


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
