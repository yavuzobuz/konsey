"""Konsey izleme paneli. Çalıştır:  py -3 server.py   →  http://127.0.0.1:7777
Yalnız bu bilgisayardan erişilir (127.0.0.1). Self-check: py -3 server.py --test
"""
import base64, glob, hashlib, hmac, imaplib, json, os, re, secrets, shutil, smtplib, ssl, subprocess, sys, tempfile, threading, time, tomllib, urllib.error, urllib.parse, urllib.request, uuid
from datetime import datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
# Panel kendini yeniden başlatınca konsolsuz (DETACHED) çalışır; bayraksız her alt süreç ayrı komut penceresi açar.
PENCERESIZ = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
import terminal_oturum
import belge_md
import composio_hesap
from composio_hesap import codex_hesaplari, uygulama_adlari
import codex_canli
import claude_canli
import telegram_koprusu
from kos import AGY_KURAL, CODEX_MCP_KURAL, ROL_ONEK, ROLLER, SALT_OKU_ROLLER, agy_efor_verilir, bilinen_cli_klasorleri, cli_bul, oku_atomik, yaz_atomik, yol_tazele  # PATH'te olmayan ama bilinen yerlere kurulmuş CLI'ları da bulur (winget/npm)

PORT = int(os.environ.get("KONSEY_PORT", 7777))  # KONSEY_PORT: deneme için ikinci örnek
KOK = Path.home() / ".konsey"
RUNS = KOK / "runs"
TAKIM = KOK / "takim.json"
EK_MODELLER = KOK / "modeller.json"
ANAHTARLAR = KOK / "anahtarlar.json"
_anahtar_kilit = threading.Lock()
_ek_model_kilit = threading.Lock()
IMAP_DOSYA = KOK / "imap.json"
_imap_kilit = threading.Lock()
_izin_kilit = threading.Lock()  # izin_ver: kontrol→bayrak→başlatma tek adım (çift tıklama/iki pencere yarışı)
EKLER = KOK / "ekler"
BELGE_ONBELLEK = KOK / "belge-onbellek"
GORSEL_ONBELLEK = KOK / "gorsel-onbellek"
PROJ = Path.home() / ".claude" / "projects"
GORSEL_UZANTI = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
GORSEL_AD_RE = re.compile(r"^[a-f0-9]{16,64}\.(?:png|jpg|gif|webp)$")
GORSEL_MIME = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}
_GORSEL_DATA_RE = re.compile(r"data:image/(?:png|jpeg|jpg|gif|webp);base64,([A-Za-z0-9+/=\s]{80,})")
_GORSEL_SATIR_RE = re.compile(r"^(?:IMG\s+)?((?:/9j/4AAQ|iVBORw0KGgo|R0lGOD[lh]|UklGR)[A-Za-z0-9+/=]{100,})$")
_log_olay_cache = {}
HTML = Path(__file__).with_name("index.html")
TERMINAL_WEB = Path(__file__).with_name("terminal-web")
TERMINAL_DOSYALARI = {
    "/terminal/xterm.css": ("xterm.css", "text/css; charset=utf-8"),
    "/terminal/xterm.js": ("xterm.js", "text/javascript; charset=utf-8"),
    "/terminal/fit.js": ("fit.js", "text/javascript; charset=utf-8"),
    "/terminal/panel.js": ("panel.js", "text/javascript; charset=utf-8"),
}
AD = re.compile(r"^[\w.\-:]{1,60}$")
MODEL_ID = re.compile(r"^[\w.\-:/]{1,120}$")
MCP_AD = re.compile(r"^[\w.\-]{1,60}$")
ARACLAR = ("claude", "codex", "agy", "openrouter", "opencode")
AKTIF = codex_canli.AKTIF  # çalışan sayılan durumlar: calisiyor + bekliyor (canlı Codex onay bekliyor)
EK_SAGLAYICILAR = ("openrouter", "opencode")
ANAHTAR_SAGLAYICILAR = ("openrouter", "opencode", "composio")
MCP_ARACLAR = ("claude", "codex", "agy")
COMPOSIO_CONNECT = "https://connect.composio.dev/mcp"
SKILL_HEDEFLER = {
    "claude": Path.home() / ".claude" / "skills",
    "codex": Path.home() / ".codex" / "skills",
    "agy": Path.home() / ".agents" / "skills",
}
# SKILL-07: skill kaynakları tek tabloda. claude/codex/agy yazılabilir ve eşitlenebilir; gemini_config yalnız okunur (agy'nin ikinci konumu).
SKILL_KAYNAKLAR = {
    "claude": {"yol": SKILL_HEDEFLER["claude"], "etiket": "claude", "yazilabilir": True, "esitlenebilir": True, "salt_oku": False},
    "codex": {"yol": SKILL_HEDEFLER["codex"], "etiket": "codex", "yazilabilir": True, "esitlenebilir": True, "salt_oku": False},
    "agy": {"yol": SKILL_HEDEFLER["agy"], "etiket": "agy / .agents", "yazilabilir": True, "esitlenebilir": True, "salt_oku": False},
    "gemini_config": {"yol": Path.home() / ".gemini" / "config" / "skills", "etiket": "agy / config", "yazilabilir": False, "esitlenebilir": False, "salt_oku": True},
}
MESAJ_SINIR = 20000  # sohbette tek mesaj (ek not) karakter sınırı; eklerle toplam 22000'i geçemez
TOPLAM_ISTEM_SINIR = 28000  # SKILL-06: konsey_baslat ve tek_baslat için ortak toplam istem bütçesi (karakter)
SKILL_INLINE_SINIR = 12000  # SKILL-05: göreve satır içi eklenen skill metni üst sınırı
KORUMALI_SKILL_KOK = Path(__file__).resolve().parent.parent  # panelin kendi kaynağı (kopya dizini de korunur)
KORUMALI_CANLI_SKILL_KOK = (Path.home() / ".claude" / "skills" / "konsey").resolve()


class DogrulamaHatasi(AssertionError):
    """İZİN-05: `python -O` ile düşmeyen doğrulama; AssertionError alt sınıfı olduğundan eski except'ler çalışır."""


def dogrula(kosul, mesaj="doğrulama hatası"):
    if not kosul:
        raise DogrulamaHatasi(mesaj)


def _korumali_skill_yolu_mu(yol):
    """Korumalı kökle eşit, altında ya da doğrudan üstünde (silinirse kökü yutacak) ise True."""
    p = os.path.normcase(str(Path(yol).resolve()))
    for kok in (KORUMALI_SKILL_KOK, KORUMALI_CANLI_SKILL_KOK):
        k = os.path.normcase(str(kok))
        if p == k or p.startswith(k + os.sep) or os.path.normcase(str(Path(k).parent)) == p:
            return True
    return False


SKILL_AD = re.compile(r"^[a-z0-9](?:[a-z0-9\-]{0,58}[a-z0-9])?$")
SKILL_EK_KLASORLER = ("scripts", "references", "assets")


def kisalt(s, n=400):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[:n] + " …"


def kuyruk(p, bayt=1_200_000):
    with open(p, "rb") as f:
        f.seek(0, 2); boy = f.tell(); f.seek(max(0, boy - bayt))
        veri = f.read().decode("utf-8", "replace")
    return veri.split("\n")[1:] if boy > bayt else veri.split("\n")


def _gorsel_kaydet(ham):
    if not ham or not (64 <= len(ham) <= 10_000_000):
        return None
    if ham.startswith(b"\xff\xd8\xff"):
        if b"\xff\xd9" not in ham[-64:]:
            return None
        ext = "jpg"
    elif ham.startswith(b"\x89PNG\r\n\x1a\n"):
        if b"IEND" not in ham[-32:]:
            return None
        ext = "png"
    elif ham.startswith((b"GIF87a", b"GIF89a")):
        if not ham.rstrip(b"\x00").endswith(b";"):
            return None
        ext = "gif"
    elif ham.startswith(b"RIFF") and ham[8:12] == b"WEBP":
        if len(ham) < 16 or int.from_bytes(ham[4:8], "little") + 8 > len(ham):
            return None
        ext = "webp"
    else:
        return None
    sha = hashlib.sha256(ham).hexdigest()[:24]
    ad = f"{sha}.{ext}"
    hedef = GORSEL_ONBELLEK / ad
    if not hedef.is_file():
        GORSEL_ONBELLEK.mkdir(parents=True, exist_ok=True)
        tmp = GORSEL_ONBELLEK / f".{ad}.{uuid.uuid4().hex[:6]}.tmp"
        tmp.write_bytes(ham)
        os.replace(tmp, hedef)
    return f"/api/gorsel?ad={ad}", ext, len(ham)


def _gorsel_b64_olay(b64_str, ts=""):
    s = re.sub(r"\s+", "", str(b64_str or ""))
    if len(s) < 80:
        return None
    s += "=" * ((-len(s)) % 4)
    try:
        ham = base64.b64decode(s, validate=True)
    except ValueError:
        return None
    kayit = _gorsel_kaydet(ham)
    if not kayit:
        return None
    url, ext, boyut = kayit
    return {"ts": ts, "tur": "gorsel", "url": url, "metin": f"🖼 Görsel ({ext.upper()} · {max(1, round(boyut / 1024))} KB)"}


def _gorsel_dosya_kaydet(yol):
    try:
        if not yol.is_file() or yol.suffix.lower() not in GORSEL_UZANTI or yol.stat().st_size > 10_000_000:
            return None
        kayit = _gorsel_kaydet(yol.read_bytes())
        if not kayit:
            return None
        url, _ext, boyut = kayit
        return {"url": url, "ad": yol.name, "boyut": boyut}
    except OSError:
        return None


def _satir_olay_yap(satir):
    m_data = _GORSEL_DATA_RE.search(satir)
    if m_data:
        ov = _gorsel_b64_olay(m_data.group(1))
        return ov if ov else {"ts": "", "tur": "log", "metin": "[Görsel verisi eksik/yükleniyor…]"}
    m_raw = _GORSEL_SATIR_RE.match(satir.strip())
    if m_raw:
        ov = _gorsel_b64_olay(m_raw.group(1))
        return ov if ov else {"ts": "", "tur": "log", "metin": "[Görsel verisi eksik/yükleniyor…]"}
    return {"ts": "", "tur": "log", "metin": satir[:500]}


_CIKTI_UZ = {".html", ".htm", ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif"}
_CIKTI_RE = re.compile(r"(?:[A-Za-z]:[\\/][^`'\"<>|*?\r\n]*?|(?<![\w/\\.:-])[\w\-./\\çğıöşüÇĞİÖŞÜ]*?)\.(?:html?|pdf|png|jpe?g|webp|gif)(?![\w])", re.I)
_cikti_onbellek = {}


def _cikti_izinli_mi(p, cwd):
    """Yalnız kartın kendi çalışma klasörü, Codex'in üretilmiş görsel klasörü ve ~/.konsey altındaki dosyalar."""
    try:
        kokler = [Path(cwd).resolve(), (Path.home() / ".codex" / "generated_images").resolve(), KOK.resolve()]
        p = Path(p).resolve()
        return p.suffix.lower() in _CIKTI_UZ and p.is_file() and any(p.is_relative_to(k) for k in kokler) and p.stat().st_size <= 10_000_000
    except (OSError, ValueError):
        return False


def cikti_dosyalari(metin, cwd, sinir=8):
    """Yanıt metninde adı geçen, kartın çalışma klasöründe gerçekten var olan görsel/HTML/PDF dosyaları (modelin ürettiği çıktı).
    Görseller panelde gösterilir; HTML/PDF 'Aç' düğmesiyle varsayılan programda açılır."""
    metin = str(metin or "")
    if not metin or not cwd:
        return []
    sonuc, gorulen = [], set()
    for m in _CIKTI_RE.finditer(metin):
        ham = m.group(0).strip().strip("`'\"")
        try:
            p = Path(ham)
            p = (p if p.is_absolute() else Path(cwd) / p).resolve()
        except (OSError, ValueError):
            continue
        if p in gorulen or not _cikti_izinli_mi(p, cwd):
            continue
        gorulen.add(p)
        st = p.stat()
        kayit = {"ad": p.name, "yol": str(p), "boyut": st.st_size, "tur": "gorsel" if p.suffix.lower() in GORSEL_UZANTI else "belge"}
        if kayit["tur"] == "gorsel":
            anahtar = (str(p), st.st_mtime_ns, st.st_size)
            if anahtar not in _cikti_onbellek:
                _cikti_onbellek[anahtar] = _gorsel_dosya_kaydet(p) or {}
            if not _cikti_onbellek[anahtar].get("url"):
                continue
            kayit["url"] = _cikti_onbellek[anahtar]["url"]
        sonuc.append(kayit)
        if len(sonuc) >= sinir:
            break
    return sonuc


def cikti_ac(item_id, yol):
    """Kartın çıktı dosyasını varsayılan programda açar (yalnız kartın kendi klasörü/üretilmiş görsel klasörü, güvenli uzantı)."""
    k = kayit_bul(item_id)
    dogrula(os.name == "nt", "dosya açma yalnız Windows'ta desteklenir")
    dogrula(k.get("cwd") and _cikti_izinli_mi(yol, k["cwd"]), "bu dosya kartın çalışma klasöründe değil ya da açılamaz")
    os.startfile(str(Path(yol).resolve()))
    return {"tamam": True}


def _gorev_gorselleri(gorev):
    sonuc, gorulen = [], set()
    for m in re.finditer(r"(?m)^-\s*\[GÖRSEL\]\s*(.+)$", str(gorev or "")):
        y = m.group(1).strip()
        if not y:
            continue
        g = _gorsel_dosya_kaydet(Path(y))
        if g and g["url"] not in gorulen:
            gorulen.add(g["url"])
            sonuc.append(g)
            if len(sonuc) >= 12:
                break
    return sonuc


def _log_olaylar(log, limit=120):
    try:
        st = log.stat()
    except OSError:
        return []
    anahtar = (str(log), st.st_mtime_ns, st.st_size, limit)
    onbel = _log_olay_cache.get(anahtar)
    if onbel is not None:
        return onbel
    satirlar = [s for s in kuyruk(log, 4_000_000) if s.strip()][-limit:]
    sonuc = [_satir_olay_yap(s) for s in satirlar]
    if len(_log_olay_cache) >= 200:
        _log_olay_cache.clear()
    _log_olay_cache[anahtar] = sonuc
    return sonuc


def _kullanici_olay(d, ts):
    """Transkriptteki GERÇEK kullanıcı mesajını 'kullanıcı: …' olayı yapar (sohbet sayfası turları buna göre böler).
    Arka plan bildirimi 'sistem' ayırıcısı olur (cevap = son araç/bildirimden sonraki metin); meta/sistem ekleri atlanır."""
    if d.get("isMeta"):
        return None
    c = (d.get("message") or {}).get("content")
    if isinstance(c, str):
        parcalar = [c]
    elif isinstance(c, list):
        parcalar = [b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text"]
    else:
        return None
    metin = "\n".join(p for p in parcalar if isinstance(p, str)).strip()
    if not metin or metin.startswith("[Request interrupted"):
        return None
    if re.search(r"<task-notification|\[SYSTEM NOTIFICATION", metin[:600]):
        return {"ts": ts, "tur": "sistem", "metin": "arka plan bildirimi"}
    m = re.match(r"The user sent a new message while you were working:\s*(.*?)(?:\n\s*\n(?:IMPORTANT|This is how)|\Z)", metin, re.S)
    if m:
        metin = m.group(1).strip()
    elif "<command-name>" in metin:
        ad = re.search(r"<command-name>(.*?)</command-name>", metin, re.S)
        arg = re.search(r"<command-args>(.*?)</command-args>", metin, re.S)
        metin = f"{ad.group(1).strip()} {arg.group(1).strip() if arg else ''}".strip()
    elif metin.startswith("<"):
        return None
    sarmal = "Görev (kullanıcı konsey panelinden verdi):"  # panelin kendi eklediği başlık (bkz. konsey_baslat): kullanıcının yazdığı kısmı al
    if sarmal in metin:
        metin = metin.split(sarmal, 1)[1].strip()
    if metin.startswith("Bu, süren bir sohbet"):  # _devam_istemi sarmalayıcısı
        metin = _tur_mesaji(metin)
    if len(metin) > 4000:
        metin = metin[:4000] + " …"  # kisalt() boşlukları tek aralığa indirir; çok satırlı mesaj satır başlarını korusun
    return {"ts": ts, "tur": "kullanici", "metin": "kullanıcı: " + metin} if metin else None


def olaylar(satirlar, son=80):
    """Claude transcript satırlarından 'kullanıcı / dedi / yaptı / sonuç / görsel' olayları çıkarır."""
    cikti = []
    for l in satirlar:
        try:
            d = json.loads(l)
        except ValueError:
            continue
        c = (d.get("message") or {}).get("content")
        ts = d.get("timestamp", "")[11:19]
        ko = _kullanici_olay(d, ts) if d.get("type") == "user" else None  # araç sonuçları önceki turun parçası: mesaj satırın sonunda eklenir
        if not isinstance(c, list) or d.get("type") not in ("user", "assistant"):
            if ko:
                cikti.append(ko)
            continue
        for b in c:
            if not isinstance(b, dict):
                continue
            t = b.get("type")
            if t == "text" and d["type"] == "assistant" and b.get("text", "").strip():
                txt = b["text"].strip()
                cikti.append({"ts": ts, "tur": "dedi", "metin": txt if len(txt) <= 24000 else txt[:24000] + "\n…"})
            elif t == "image":
                src = b.get("source") or {}
                if src.get("type") == "base64" and src.get("data"):
                    ov = _gorsel_b64_olay(src["data"], ts)
                    if ov:
                        cikti.append(ov)
            elif t == "tool_use":
                girdi = b.get("input") or {}
                ozet = girdi.get("command") or girdi.get("file_path") or girdi.get("url") or girdi.get("pattern") \
                    or girdi.get("description") or json.dumps(girdi, ensure_ascii=False)
                cikti.append({"ts": ts, "tur": "yapti", "metin": f"{b.get('name')}: {kisalt(ozet, 200)}"})
            elif t == "tool_result":
                r = b.get("content")
                if isinstance(r, list):
                    for x in r:
                        if isinstance(x, dict) and x.get("type") == "image":
                            src = x.get("source") or {}
                            if src.get("type") == "base64" and src.get("data"):
                                ov = _gorsel_b64_olay(src["data"], ts)
                                if ov:
                                    cikti.append(ov)
                    r = " ".join(x.get("text", "") for x in r if isinstance(x, dict))
                if r is not None and str(r).strip():
                    cikti.append({"ts": ts, "tur": "hata" if b.get("is_error") else "sonuc", "metin": kisalt(r, 200)})
        if ko:
            cikti.append(ko)
    return cikti[-son:]


def iso_zaman(s):
    if not s or not isinstance(s, str):
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def pencere_satirlari(satirlar, alt, ust=None):
    """Claude döküm satırlarından zaman damgası [alt, ust) aralığında olanlar (ust None: sınırsız). Damgasız/bozuk satırlar düşer."""
    cikti = []
    for l in satirlar:
        try:
            t = iso_zaman(json.loads(l).get("timestamp"))
        except (ValueError, AttributeError):
            continue
        if t is not None and alt <= t and (ust is None or t < ust):
            cikti.append(l)
    return cikti


def son_zaman(satirlar):
    for l in reversed(satirlar):
        try:
            d = json.loads(l)
        except ValueError:
            continue
        t = iso_zaman(d.get("timestamp"))
        if t is not None:
            return t
    return None


def ilk_gorev_ve_zaman(p):
    with open(p, encoding="utf-8", errors="replace") as f:
        for l in f:
            try:
                d = json.loads(l)
            except ValueError:
                continue
            c = (d.get("message") or {}).get("content")
            if d.get("type") == "user" and isinstance(c, str):
                return c[:4000], iso_zaman(d.get("timestamp"))
    return "", None


def ilk_gorev(p):
    return ilk_gorev_ve_zaman(p)[0]


def claude_uyeler(saat, *, kabul=None):
    sinir = time.time() - saat * 3600
    sonuc = []
    gruplar = {}  # aynı işin turları tek CLI oturumunu paylaşır: alt ajan, başladığı anda sürmekte olan turun kartına bağlanır
    bl_ = baslatilanlar()
    for s_, b_ in bl_.items():
        gruplar.setdefault(cli_oturum(s_, b_), []).append((b_.get("basla") or 0, s_))
    for mp in glob.glob(str(PROJ / "*" / "*" / "subagents" / "*.meta.json")):
        meta_yolu = Path(mp)
        oturum = meta_yolu.parents[1].name
        # Panelde görünmeyen alt ajanların dökümünü ve görsellerini okumaya gerek yok.
        if kabul is not None and oturum not in kabul:
            continue
        jp = mp[:-len(".meta.json")] + ".jsonl"
        try:
            mtime = os.path.getmtime(jp)
            if mtime < sinir:
                continue
            m = json.loads(meta_yolu.read_text(encoding="utf-8"))
            if not isinstance(m, dict):
                continue
            satirlar = kuyruk(jp)
            guncel = son_zaman(satirlar) or mtime
            if guncel < sinir:
                continue
            gorev, ilk_ts = ilk_gorev_ve_zaman(jp)
            basla = ilk_ts or os.path.getctime(jp)
        except (OSError, ValueError):  # döküm silinirse tek kartı atla, tüm durum yanıtını değil
            continue
        if basla > guncel:
            basla = guncel
        bitti = m.get("finished") or time.time() - guncel > 600  # 10 dk sessizse bitmiş say
        kayit = {"id": "c:" + Path(jp).stem, "oturum": oturum,
                 "uye": m.get("description", "alt ajan"), "arac": "claude",
                 "model": m.get("model") or m.get("pickedEffortModel") or "?",
                 "proje": meta_yolu.parents[2].name.split("-")[-1], "basla": basla, "guncel": guncel,
                 "durum": "bitti" if bitti else "calisiyor", "gorev": gorev, "olaylar": olaylar(satirlar)}
        gorseller = _gorev_gorselleri(gorev)
        if gorseller:
            kayit["gorseller"] = gorseller
        if bitti:
            kayit["bitis"] = guncel
        g_ = sorted(gruplar.get(kayit["oturum"], ()))
        if len(g_) > 1:
            kayit["oturum"] = next((s_ for bs_, s_ in reversed(g_) if bs_ <= basla + 2), g_[0][1])
        sonuc.append(kayit)
    return sonuc


ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def cli_metin_ayikla(arac, ham, durum="bitti"):
    if not ham or durum == "hata":
        return ""
    metin = ANSI_RE.sub("", ham).replace("\r\n", "\n").replace("\r", "\n").strip()
    if not metin or metin.startswith(("jetski: no output produced", "ERROR:", "HTTP 4", "HTTP 5", "Traceback ")):
        return ""
    if arac == "codex":
        eslesmeler = list(re.finditer(r"(?m)^tokens used\s*\n\s*[\d.,]+(?:\s*\n|\Z)", metin))
        if eslesmeler:
            metin = metin[eslesmeler[-1].end():].strip()
        else:
            bloklar = list(re.finditer(r"(?m)^codex\s*\n", metin))
            if bloklar:
                parca = metin[bloklar[-1].end():]
                sonraki = re.search(r"(?m)^(?:exec|tokens used|thinking|user)\s*$", parca)
                metin = (parca[:sonraki.start()] if sonraki else parca).strip()
        if metin.startswith(("WARNING:", "OpenAI Codex v", "workdir:")):
            return ""
    elif arac == "opencode":
        metin = re.sub(r"^\s*>\s+[^\n]+\n", "", metin).strip()
    elif arac not in ("agy", "openrouter"):
        return ""
    temiz_satirlar = [s for s in metin.splitlines() if not _GORSEL_SATIR_RE.match(s.strip()) and not _GORSEL_DATA_RE.search(s)]
    return "\n".join(temiz_satirlar).strip()[:24000]


def _canli_sahibi_yasiyor(m):
    """Canlı koşuyu yürüten panel (bu süreç ya da başka bir panel örneği) ve app-server hâlâ yaşıyor mu?"""
    pid = m.get("sunucu_pid")
    if pid == os.getpid():
        return claude_canli.var_mi(m["id"][2:]) if str(m["id"]).startswith("s:") else codex_canli.var_mi(m["id"])
    try:
        b = surec_baslangici(pid) if pid else None
    except OSError:  # süreç var ama okunamadı: ölü saymayız
        return True
    return b is not None and abs(b - m.get("sunucu_basla", 0)) < 5


def cli_uyeler(saat, *, kabul=None):
    sinir = time.time() - saat * 3600
    sonuc = []
    for mp in RUNS.glob("*/meta.json"):
        log = mp.parent / "out.log"
        if max(mp.stat().st_mtime, log.stat().st_mtime if log.exists() else 0) < sinir and not codex_canli.var_mi(mp.parent.name):
            continue
        try:
            m = json.loads(oku_atomik(mp))
            m["basla"]
        except (OSError, ValueError, KeyError, TypeError):  # bozuk/yarım meta tek kartı atlatır, tüm paneli düşürmez
            continue
        if kabul is not None and not panele_ait_mi(m, kabul):
            continue
        m["durdurulabilir"] = True
        m["olaylar"] = list(_log_olaylar(log)) if log.exists() else []  # aşağıdaki ek notlar önbelleği değiştirmesin
        gorseller = _gorev_gorselleri(m.get("gorev", ""))
        if gorseller:
            m["gorseller"] = gorseller
        log_mt = log.stat().st_mtime if log.exists() else m["basla"]
        m["guncel"] = m["bitis"] if (m.get("durum") not in AKTIF and m.get("bitis")) else log_mt
        if m.get("canli") and m.get("durum") in AKTIF and not _canli_sahibi_yasiyor(m):  # panel yeniden başladı/app-server kapandı: thread/resume uygulanmadı
            m.update(durum="durduruldu" if (mp.parent / "DUR").exists() else "hata", bitis=m["guncel"], onay_bekleyen=[])
            m["olaylar"].append({"ts": "", "tur": "log", "metin": "(canlı Codex oturumu yarıda kaldı: panel yeniden başladı ya da app-server kapandı; sohbet kutusundan yazarsan yeni oturum açılır)"})
        if (mp.parent / "canli-not.txt").exists():
            m["olaylar"].insert(0, {"ts": "", "tur": "log", "metin": (mp.parent / "canli-not.txt").read_text(encoding="utf-8", errors="replace")[:500]})
        if m.get("durum") == "calisiyor" and m.get("pid") and time.time() - m["guncel"] > 20:
            try:
                yasiyor = surec_bu_calismanin_mi(m["pid"], m["basla"])
            except OSError:  # süreç var ama okunamadı (yetki): ölü saymayız
                yasiyor = True
            if not yasiyor:  # kos.py son durumu yazamadan öldü (DURDUR ile API çalıştırması, çökme, yeniden başlatma)
                m.update(durum="durduruldu" if (mp.parent / "DUR").exists() else "hata", bitis=m["guncel"])
                m["olaylar"].append({"ts": "", "tur": "log", "metin": "(süreç beklenmedik biçimde kapandı; kayıt panel tarafından kapatıldı)"})
        elif m.get("durum") == "calisiyor" and not m.get("pid") and not m.get("canli") and time.time() - m["guncel"] > 30:
            m.update(durum="durduruldu" if (mp.parent / "DUR").exists() else "hata", bitis=m["guncel"])
            m["olaylar"].append({"ts": "", "tur": "log", "metin": "(süreç başlatılamadı ya da beklenmedik biçimde kapandı; kayıt panel tarafından kapatıldı)"})
        if m.get("durum") not in AKTIF and m["guncel"] < sinir:
            continue
        if m.get("canli") and m.get("durum") == "bitti":
            if m.get("son_yanit"):
                m["cikti"] = m["son_yanit"][:24000]
        elif log.exists() and m.get("durum") == "bitti":
            temiz = cli_metin_ayikla(m.get("arac", ""), "\n".join(kuyruk(log, 160_000)), m.get("durum", ""))
            if temiz:
                m["cikti"] = temiz
        if m.get("durum") == "bitti" and m.get("cikti") and m.get("cwd"):
            ck = cikti_dosyalari(m["cikti"], m["cwd"])
            if ck:
                m["ciktilar"] = ck
        sonuc.append(m)
    return sonuc


TOKEN_DOSYA = KOK / "token"
_token = []


def token():
    """POST istekleri için rastgele anahtar: sayfaya gömülür, sunucu yeniden başlasa da aynı kalır (açık pencere bozulmasın).
    shortcut: aynı kullanıcıyla çalışan bir program sayfayı çekip anahtarı okuyabilir; bu yalnız sabit/bilinen başlıkla kör istekleri keser."""
    if not _token:
        try:
            t = TOKEN_DOSYA.read_text(encoding="utf-8").strip()
        except OSError:
            t = ""
        if len(t) < 32:
            t = secrets.token_urlsafe(32)
            KOK.mkdir(exist_ok=True)
            yaz_atomik(TOKEN_DOSYA, t)
        _token.append(t)
    return _token[0]


def sayfa(yol):
    return Path(yol).read_bytes().replace(b"__KONSEY_TOKEN__", token().encode())


BASLATILAN = KOK / "baslatilan.json"  # panelden başlatılan konsey oturumları
_surecler = {}  # oturum → Popen (bu sunucu açıkken)


def baslatilanlar():
    try:
        return json.loads(oku_atomik(BASLATILAN))
    except (FileNotFoundError, ValueError):  # yok ya da bozuk: geçmiş kaydı kaybolur ama panel açılır. Okunamıyorsa boş SAYILMAZ: çağıran üstüne yazıp bütün kartları silerdi
        return {}


def cli_oturum(sid, b=None):
    """Kartın (s:<sid>) gerçek Claude CLI oturumu. Aynı işin sonraki turları yeni oturum açmaz: kart kimliği (sid) ayrı kalır,
    CLI ilk turun oturumunu --resume ile sürdürür; bu oturumun kimliği kayıttaki `claude_oturum` alanındadır."""
    b = b if b is not None else baslatilanlar().get(sid)
    c = str((b or {}).get("claude_oturum") or "")
    return c if re.match(r"^[\w\-]{1,80}$", c) else sid


def _zincir_kayitlari(item_id):
    """item_id kartından köke doğru (kendisi dahil) (kart kimliği, kayıt) çiftleri; `previous_run_id`/`onceki` bağını izler, döngüde keser."""
    gorulen, cikti, simdi, bl = set(), [], str(item_id or "").strip(), None
    while simdi and simdi not in gorulen and len(cikti) < 60:
        gorulen.add(simdi)
        kayit = {}
        try:
            if simdi.startswith("s:"):
                bl = baslatilanlar() if bl is None else bl
                kayit = bl.get(simdi[2:]) or {}
            elif re.match(r"^[\w\-]{1,80}$", simdi):
                kayit = json.loads(oku_atomik(RUNS / simdi / "meta.json"))
        except (OSError, ValueError):
            kayit = {}
        if not isinstance(kayit, dict) or not kayit:
            break
        cikti.append((simdi, kayit))
        simdi = str(kayit.get("previous_run_id") or kayit.get("onceki") or "").strip()
    return cikti


def sohbet_kimligi(item_id, arac, klasor, canli=False):
    """Aynı işin (item_id zinciri) önceki turlarında bu ARAÇ için açılmış sohbet kimliği; yoksa "" (yeni sohbet açılır).
    claude: CLI oturumu (aynı klasör + dökümü diskte olmalı) · agy: konuşma kimliği · codex: canlıysa thread_id, değilse exec oturum kimliği.
    Kimlik belirsizse tahmin edilmez: "" döner."""
    try:
        norm = lambda y: os.path.normcase(os.path.abspath(str(y or "")))
        for kid, k in _zincir_kayitlari(item_id):
            if arac == "claude":
                if not kid.startswith("s:") or norm(k.get("klasor")) != norm(klasor):
                    continue
                cli = cli_oturum(kid[2:], k)
                if glob.glob(str(PROJ / "*" / f"{cli}.jsonl")):
                    return cli
            elif not kid.startswith("s:") and k.get("arac") == arac:
                if arac == "agy":
                    h = k.get("agy_konusma_id")
                else:
                    h = k.get("thread_id") if canli else k.get("codex_oturum_id")
                if isinstance(h, str) and re.match(r"^[\w\-]{8,80}$", h):
                    return h
    except (OSError, ValueError):
        pass
    return ""


def _claude_oturumu_bosalt(cli, haric_sid=""):
    """Aynı Claude oturumunu (cli) tutan başka kartların süreçlerinden boştakini kapatır (iki süreç bir oturumu bozar).
    Turu süren bir süreç varsa False döner: çağıran yeni oturum açar / kullanıcıyı bekletir."""
    for s2, b2 in baslatilanlar().items():
        if s2 == haric_sid or cli_oturum(s2, b2) != cli:
            continue
        p2 = _surecler.get(s2)
        if p2 is not None and p2.poll() is None:
            return False
        d = claude_canli.durum(s2)
        if d is not None:
            if d["tur_acik"] or d["bekleyen"]:
                return False
            claude_canli.durdur(s2)
    return True


def kayit_yaz(sid, giris, sil=False):
    """baslatilan.json'a girdi ekler/siler (claude_canli.kayit_guncelle ile aynı kilit)."""
    with claude_canli.KAYIT_KILIT:
        try:
            kayit = json.loads(oku_atomik(BASLATILAN))
        except FileNotFoundError:
            kayit = {}
        except ValueError:  # bozuk dosyanın üstüne yazmadan önce kopyası saklanır: kartlar elle kurtarılabilsin
            shutil.copy(BASLATILAN, BASLATILAN.with_name(f"baslatilan.bozuk-{int(time.time())}.json"))
            kayit = {}
        kayit.pop(sid, None) if sil else kayit.__setitem__(sid, giris)
        yaz_atomik(BASLATILAN, json.dumps(kayit, ensure_ascii=False, indent=1))


BOS_CALISMA = KOK / "klasorsuz-calisma"  # shortcut: klasörsüz işlerin hepsi bu ortak alanı paylaşır; işler karışırsa iş başına alt klasör aç


def calisma_klasoru(klasor):
    """Kullanıcı klasör seçmediyse eski/varsayılan bir klasöre düşülmez: boş çalışma alanı kullanılır."""
    klasor = str(klasor or "").strip()
    if klasor:
        return klasor
    BOS_CALISMA.mkdir(parents=True, exist_ok=True)
    return str(BOS_CALISMA)


def _konsey_istem_oneki(mod, klasor):
    klasorsuz = os.path.normcase(os.path.abspath(str(klasor or ""))) == os.path.normcase(os.path.abspath(BOS_CALISMA))
    secmedi = ("(Kullanıcı çalışma klasörü SEÇMEDİ; bu boş bir çalışma alanıdır. Yalnız görevde verilen dosya ve klasörlerle çalış; "
               "takım dosyasındaki ya da başka bir klasörü tarama. Üyeleri de bu alanda çalıştır.)\n") if klasorsuz else ""
    return (f"/konsey {'İş modu' if mod == 'is' else 'Danışma modu'}. Çalışma klasörü: {klasor}\n{secmedi}"
            "(Çalışma klasörü yalnız komutların çalıştığı ve dosyaların yazıldığı yerdir; incelenecek şey olmak zorunda değildir. "
            "Kullanıcı 'bu proje/dosya/belge' derse: görevde ekli dosya veya klasör varsa onlar, yoksa çalışma klasörü kastedilmiştir; "
            "hedef gerçekten belirsizse varsayma, kullanıcıya tek soru sor. Üyelere görev verirken kullanıcının isteğini ve ek yollarını aynen aktar.)\n\n"
            "Danışma modunda veya kullanıcı fikir, öneri, görüş, değerlendirme ya da analiz istediğinde (İş modu seçilmiş olsa bile), tek başına yanıt verme; SKILL.md Danışma süreciyle aktif takım üyelerine danışmak zorundasın.\n\n"
            "Görev (kullanıcı konsey panelinden verdi):\n")


def _istem_butce_kontrol(gorev, onek_uzunluk=0):
    """SKILL-06: konsey_baslat ve tek_baslat aynı toplam bütçeyi (TOPLAM_ISTEM_SINIR) kullanır; sarmalayıcı önek de bütçeden sayılır."""
    toplam = len(gorev) + int(onek_uzunluk or 0)
    dogrula(gorev and toplam <= TOPLAM_ISTEM_SINIR, f"görev boş ya da çok uzun ({toplam}/{TOPLAM_ISTEM_SINIR} karakter)")
    return TOPLAM_ISTEM_SINIR - toplam


def takim_anlik_al(uyeler=None):
    """TAKIM-03: görev anındaki aktif takımın (üye id'leriyle) donmuş kopyası; takım sonradan değişse de kartta ne planlandığı kalır."""
    ad, acik = aktif_takim_uyeleri()
    alan = ("id", "ad", "rol", "arac", "model", "efor", "acik")
    return {"takim": ad, "uyeler": [{k: u[k] for k in alan if k in u} for u in (acik if uyeler is None else uyeler)]}


def _bag_bul(item_id):
    """TAKIM-06: item_id kartının devamı olan yeni koşu için (parent_run_id, root_run_id); kök, kaynak kartınkini korur."""
    item_id = str(item_id or "").strip()
    kayit = {}
    try:
        if item_id.startswith("s:"):
            kayit = baslatilanlar().get(item_id[2:]) or {}
        elif re.match(r"^[\w\-]{1,80}$", item_id):
            kayit = json.loads(oku_atomik(RUNS / item_id / "meta.json"))
    except (OSError, ValueError):
        pass
    return item_id, str(kayit.get("root_run_id") or item_id)


def konsey_baslat(gorev, mod, klasor, model=None, ham_istem=False, efor="", onceki="", canli=True, kaynak="", salt_oku=False, parent_run_id="", root_run_id="", tek=False, resume_oturum="", ozgun_gorev=None, ekler=None, tur_mesaji=None):
    """Claude'u canlı başlatır. Başsız çalışma yalnız canli=False ile seçilir.
    resume_oturum: aynı işin önceki turunun Claude CLI oturumu; verilirse yeni oturum açılmaz, kart yine yeni kimlik alır ama CLI o oturumu --resume ile sürdürür."""
    gorev = str(gorev).strip()
    dogrula(gorev, "görev boş")
    dogrula(mod in ("is", "danisma"), "mod: is/danisma")
    aktif_uyeler = []
    if not ham_istem:  # TAKIM-02: takım görevi çalışabilir üye olmadan başlamaz (tek/devam görevleri takıma bağlı değil)
        _, aktif_uyeler = aktif_takim_uyeleri()
        dogrula(aktif_uyeler, "aktif takımda açık üye yok; panelde en az bir üyeyi aç")
        dogrula(mod != "is" or any(u.get("rol") not in SALT_OKU_ROLLER for u in aktif_uyeler), "iş modunda çalışabilen (yazma yetkili) açık üye yok")
    _istem_butce_kontrol(gorev, 0 if ham_istem else len(_konsey_istem_oneki(mod, klasor)))
    dogrula(klasor and os.path.isdir(klasor), "önce geçerli bir çalışma klasörü seç ve kaydet")
    if model is not None:
        model = str(model).strip()
        dogrula(MODEL_ID.match(model), "geçersiz model kimliği")
    exe = cli_bul("claude")
    dogrula(exe, "claude komutu bulunamadı")
    sid = str(uuid.uuid4())
    resume_oturum = str(resume_oturum or "")
    if resume_oturum and not (re.match(r"^[\w\-]{1,80}$", resume_oturum) and _claude_oturumu_bosalt(resume_oturum)):
        resume_oturum = ""  # geçersiz ya da oturumu hâlâ bir tur kullanıyor: eski davranış, yeni oturum
    istem = gorev if ham_istem else _konsey_istem_oneki(mod, klasor) + gorev
    # İç içe Claude oturumu sanılmasın diye bu sunucuyu başlatan oturumun değişkenleri aktarılmaz.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE_CODE", "CLAUDECODE"))}
    env["KONSEY_OTURUM"] = sid
    KOK.mkdir(exist_ok=True)
    bayrak = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == "nt" else 0
    ad = "konsey: " + " ".join(gorev.split())[:50]
    efor = efor_dogrula("claude", efor)
    giris = {"pid": 0, "gorev": gorev, "mod": mod, "klasor": klasor, "basla": time.time(),
             **({"model": model} if model else {}), **({"efor": efor} if efor else {}), **({"onceki": onceki} if onceki else {}),
             **({"kaynak": kaynak} if kaynak else {}), **({"salt_oku": True} if salt_oku else {}),
             **({"claude_oturum": resume_oturum} if resume_oturum else {})}
    giris.update(_tur_alanlari(gorev, "claude", model, ozgun_gorev, ekler, tur_mesaji, onceki))
    if onceki:
        giris.update(previous_run_id=onceki, parent_run_id=parent_run_id or onceki, root_run_id=root_run_id or onceki)
    else:
        giris.update(root_run_id=root_run_id or "s:" + sid, **({"parent_run_id": parent_run_id} if parent_run_id else {}))
    if tek:
        giris["tek"] = True
    if ham_istem:
        giris["takim_anlik"] = takim_anlik_al([])  # tek/devam oturumu takımla çalışmaz; boş anlık görüntü
    else:
        giris["takim_anlik"] = takim_anlik_al(aktif_uyeler)
        giris["plan"] = {"mod": mod, "planlanan": [{"id": u["id"], "ad": u["ad"], "rol": u["rol"], "arac": u["arac"], "model": u["model"]} for u in aktif_uyeler],
                         "denetci_bekleniyor": any(u["rol"] == "denetci" for u in aktif_uyeler)}
    if canli:
        kayit_yaz(sid, {**giris, "canli": True, "durum": "calisiyor", "onay_bekleyen": [], "sunucu_pid": os.getpid(), "sunucu_basla": _sunucu_basla()})
        try:
            claude_canli.baslat(sid, istem, model, klasor, efor, ad, cli_sid=resume_oturum)
            return sid
        except (claude_canli.CanliHata, AssertionError, OSError, ValueError) as e:
            kayit_yaz(sid, None, sil=True)
            claude_canli.log_yolu(sid).unlink(missing_ok=True)
            raise AssertionError(f"Claude canlı oturumu başlatılamadı: {e}") from e
    cmd = [exe, "-p", istem, "--resume", resume_oturum, "--permission-mode", "auto"] if resume_oturum else [exe, "-p", istem, "--session-id", sid, "--permission-mode", "auto", "--name", ad]
    if model:
        cmd.extend(["--model", model])
    if efor:
        cmd.extend(["--effort", efor])
    with open(KOK / f"baslatilan-{sid}.log", "ab") as log:
        p = subprocess.Popen(cmd, cwd=klasor, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                             creationflags=bayrak)
    _surecler[sid] = p
    giris["pid"] = p.pid
    try:
        kayit_yaz(sid, giris)
    except (OSError, ValueError):  # kartı yazılamayan iş panelde görünmeden çalışmasın
        _surecler.pop(sid, None)
        claude_canli._oldur(p)
        raise
    return sid


def tek_baslat(gorev, arac, model, klasor, salt_oku=False, efor="", canli=True, kaynak="", ozgun_gorev=None, ekler=None):
    """Tek bir CLI/API aracı ve seçili modelle doğrudan görev başlatır."""
    gorev = str(gorev or "").strip()
    _istem_butce_kontrol(gorev)
    dogrula(arac in ARACLAR, "geçersiz araç")
    model = str(model or "").strip()
    dogrula(MODEL_ID.match(model), "geçersiz model kimliği")
    dogrula(klasor and os.path.isdir(klasor), "önce geçerli bir çalışma klasörü seç ve kaydet")
    efor = efor_dogrula(arac, efor)
    if arac == "claude":
        sid = konsey_baslat(gorev, "danisma" if salt_oku else "is", klasor, model=model, ham_istem=True, efor=efor, canli=canli,
                            salt_oku=bool(salt_oku), tek=True, ozgun_gorev=ozgun_gorev, ekler=ekler, **({"kaynak": kaynak} if kaynak else {}))
        return {"id": "s:" + sid, "oturum": sid}
    return _kos_baslat(f"{arac} (tek)", gorev, arac, model, klasor, rol="ana", oturum="", salt_oku=salt_oku, efor=efor, canli=canli, ozgun_gorev=ozgun_gorev, ekler=ekler)


def panele_ait_mi(m, kabul):
    """Masaüstü/terminal Claude oturumlarının alt ajanları ve kos.py koşuları panelde görünmez: yalnız panelden başlatılan
    oturumlara bağlı olanlar ya da hiçbir oturuma bağlı olmayanlar (panelin tek CLI/canlı koşuları) listelenir."""
    o = m.get("oturum") or ""
    return not o or o in kabul


def oturumlar(uyeler):
    """Üyesi olan ya da panelden başlatılan her ana oturum için kök düğüm: kontrolcü (Opus) ve dökümü."""
    sonuc, baslatilan = [], baslatilanlar()
    oturum_gruplari = {}  # CLI oturumu -> o oturumu paylaşan kartlar (aynı işin turları); kartlar ayrı satır kalır, döküm kart aralığına bölünür
    for s_, b_ in baslatilan.items():
        oturum_gruplari.setdefault(cli_oturum(s_, b_), []).append((b_.get("basla") or 0, s_))
    for g_ in oturum_gruplari.values():
        g_.sort()
    for sid in {u["oturum"] for u in uyeler if u.get("oturum")} | set(baslatilan):
        b = baslatilan.get(sid)
        onay_bekliyor = b and b.get("canli") and b.get("durum") == "bekliyor"
        if b and not onay_bekliyor and time.time() - b["basla"] > 7 * 86400 and sid not in {u.get("oturum") for u in uyeler}:
            continue
        cli = cli_oturum(sid, b)
        yollar = glob.glob(str(PROJ / "*" / f"{cli}.jsonl"))
        if not yollar and not b:
            continue
        jp = yollar[0] if yollar else None
        satirlar = kuyruk(jp) if jp else []
        paylasilan = len(oturum_gruplari.get(cli, ())) > 1 and bool(b)
        if paylasilan and satirlar:  # bu kartın turu: kendi başlangıcından sonraki kartın başlangıcına kadar (sonradan bu karta yazılmışsa üst sınır yok)
            grup = oturum_gruplari[cli]
            sonraki = next((bs for bs, s_ in grup if (bs, s_) > (b.get("basla") or 0, sid)), None)
            if sonraki is not None and (b.get("bitis") or 0) > sonraki:
                sonraki = None
            alt_sinir = (b.get("basla") or 0) - 2
            satirlar = pencere_satirlari(satirlar, alt_sinir, sonraki)
        guncel = son_zaman(satirlar) or (((b.get("bitis") or b["basla"]) if paylasilan else os.path.getmtime(jp)) if jp else b["basla"])
        p = _surecler.get(sid)
        canli = bool(b and b.get("canli"))
        yarida = False
        if canli:  # canlı Claude: durum yöneticiden baslatilan.json'a yazılır; sahibi (panel/süreç) yoksa kart yarıda kalmıştır
            durum = b.get("durum") or "bitti"
            if durum in AKTIF and not _canli_sahibi_yasiyor({**b, "id": "s:" + sid}):
                durum, yarida = ("durduruldu" if b.get("durduruldu") else "hata"), True
        elif b and b.get("durduruldu"):
            durum = "durduruldu"
        elif p is not None:  # bu sunucu başlattıysa durumu sürecin kendisinden bil
            durum = "calisiyor" if p.poll() is None else ("bitti" if p.returncode == 0 else "hata")
        else:
            durum = "calisiyor" if time.time() - guncel < 120 else "bitti"
        if b and b.get("bitis") and durum not in AKTIF:
            guncel = b["bitis"]
        gorev_jp, ilk_ts = ilk_gorev_ve_zaman(jp) if jp else ("", None)
        basla = b["basla"] if b else (ilk_ts or os.path.getctime(jp))
        if basla > guncel:
            basla = guncel
        ev_tum = olaylar(satirlar, 100_000) if jp else []
        ev = ev_tum[-100:]
        kesik = len(ev_tum) > len(ev)  # pencere konuşmanın başını kesti: arayüz ilk mesajı ilk cevapla eşleştirmesin
        jsonl_ev = bool(ev)
        if not ev and b:
            lp = KOK / f"baslatilan-{sid}.log"
            log_satirlar = [s for s in kuyruk(lp, 60_000) if s.strip()][-60:] if lp.exists() else []
            ev = [{"ts": "", "tur": "hata" if durum == "hata" else "log", "metin": s[:500]} for s in log_satirlar]
        if canli:  # onay istekleri/kararları ve süreç olayları jsonl'da yok: günlükten eklenir
            lp = KOK / f"baslatilan-{sid}.log"
            # "kullanıcı:" satırları döküm olaylarında zaten var; günlükten de eklenirse sohbet sayfası aynı mesajı iki tur sayar
            ev += [{"ts": "", "tur": "log", "metin": s[:500]} for s in [x for x in kuyruk(lp, 60_000) if x.strip() and not x.startswith("kullanıcı:")][-8:]] if lp.exists() and jsonl_ev else []
            if yarida:
                ev.append({"ts": "", "tur": "log", "metin": "(canlı Claude oturumu yarıda kaldı: panel yeniden başladı ya da süreç kapandı; sohbet kutusundan yazarsan --resume ile sürer)"})
        if b and b.get("uyari"):
            ev.insert(0, {"ts": "", "tur": "log", "metin": b["uyari"][:500]})
        kayit = {"id": "s:" + sid, "oturum": sid, "uye": "Kontrolcü" + (" (panelden)" if b else ""),
                 "arac": "claude", "model": (b.get("model") if b else None) or "ana oturum", "efor": (b.get("efor") if b else "") or "", "durdurulabilir": bool(b),
                 "proje": Path(jp).parent.name.split("-")[-1] if jp else Path(b["klasor"]).name,
                 "basla": basla, "guncel": guncel, "durum": durum,
                 "gorev": b["gorev"] if b else gorev_jp,
                 "olaylar": ev or [{"ts": "", "tur": "log", "metin": "başlatılıyor…"}]}
        if kesik:
            kayit["olaylar_kesik"] = True
        if canli:
            kayit.update(canli=True, onay_bekleyen=(b.get("onay_bekleyen") or []) if durum == "bekliyor" else [])
        if b and b.get("bitis"):
            kayit["bitis"] = b["bitis"]
        if b and b.get("onceki"):
            kayit["onceki"] = b["onceki"]
        if b and b.get("kaynak"):
            kayit["kaynak"] = str(b["kaynak"])[:20]
        if b:
            for alan in ("previous_run_id", "parent_run_id", "root_run_id", "takim_anlik", "plan", "tek"):
                if b.get(alan):
                    kayit[alan] = b[alan]
        gorseller = _gorev_gorselleri(kayit["gorev"])
        if gorseller:
            kayit["gorseller"] = gorseller
        if b and b.get("klasor") and durum == "bitti":
            ck = cikti_dosyalari("\n".join(o["metin"] for o in ev if o.get("tur") == "dedi")[-6000:], b["klasor"])
            if ck:
                kayit["ciktilar"] = ck
        sonuc.append(kayit)
    plan_durumu_isle(sonuc, uyeler)
    return sonuc


def plan_durumu_isle(kokler, uyeler):
    """TAKIM-01: planı olan kök karta, ona bağlı gerçek koşulara bakarak plan_durumu ekler (calisanlar/bitenler/eksik_kalanlar/denetci_calisti)."""
    for k in kokler:
        plan = k.get("plan")
        if not isinstance(plan, dict):
            continue
        cocuklar = [u for u in uyeler if u.get("oturum") == k.get("oturum") and u.get("id") != k["id"]]
        aktif = [u for u in cocuklar if u.get("durum") in AKTIF]
        biten = [u for u in cocuklar if u.get("durum") not in AKTIF]
        gorulen = {str(u.get("uye")) for u in cocuklar} | {str(u.get("uye_id")) for u in cocuklar if u.get("uye_id")}
        planlanan = plan.get("planlanan") or []
        eksik = [p["ad"] for p in planlanan if p.get("ad") not in gorulen and p.get("id") not in gorulen]
        k["plan_durumu"] = {"planlanan": len(planlanan), "calisanlar": len(aktif), "bitenler": len(biten), "eksik_kalanlar": eksik,
                            "denetci_bekleniyor": bool(plan.get("denetci_bekleniyor")),
                            "denetci_calisti": any(u.get("rol") == "denetci" for u in cocuklar)}
        if planlanan and not aktif and not biten and k.get("durum") not in AKTIF:
            k["plan_durumu"].update(uye_calismadi=True, uyari="Konsey modunda başlatıldı ancak hiçbir aktif üye çalıştırılmadı.")


def takim_oku():
    varsayilan = Path(__file__).with_name("takim.varsayilan.json")
    if not TAKIM.exists():
        KOK.mkdir(exist_ok=True)
        shutil.copy(varsayilan, TAKIM)
    try:
        return json.loads(oku_atomik(TAKIM))
    except ValueError:  # bozuk takım dosyası paneli kilitlemesin: bozuğu yanına sakla, varsayılanı geri koy
        shutil.move(TAKIM, TAKIM.with_name(f"takim.bozuk-{int(time.time())}.json"))
        shutil.copy(varsayilan, TAKIM)
        return json.loads(oku_atomik(TAKIM))


# Her aracın kabul ettiği efor (akıl yürütme düzeyi) değerleri; Codex'te modele göre daralır (models_cache.json).
EFORLAR = {"claude": ["low", "medium", "high", "xhigh", "max"], "agy": ["none", "low", "medium", "high", "xhigh", "max"],
           "codex": ["low", "medium", "high", "xhigh", "max", "ultra"], "openrouter": ["low", "medium", "high"], "opencode": []}


def efor_dogrula(arac, efor):
    efor = str(efor or "").strip()
    dogrula(not efor or efor in EFORLAR.get(arac, []), f"{arac} için geçersiz efor: {efor}")
    return efor


def takim_dogrula(d):
    dogrula(isinstance(d, dict) and isinstance(d.get("takimlar"), dict) and d["takimlar"], "takimlar boş")
    dogrula(d.get("aktif") in d["takimlar"], "aktif takım listede yok")
    dogrula(set(d) <= {"aktif", "takimlar", "klasor"}, "bilinmeyen alan")
    if d.get("klasor"):
        dogrula(isinstance(d["klasor"], str) and os.path.isdir(d["klasor"]), "çalışma klasörü bulunamadı")
    for ad, t in d["takimlar"].items():
        dogrula(AD.match(ad), f"geçersiz takım adı: {ad}")
        uyeler = t.get("uyeler")
        dogrula(isinstance(uyeler, list) and uyeler, f"{ad}: üye yok")
        adlar = set()
        for u in uyeler:
            dogrula(isinstance(u, dict) and set(u) <= {"id", "ad", "rol", "arac", "model", "acik", "efor"}, "bilinmeyen alan")
            efor_dogrula(u.get("arac"), u.get("efor"))
            dogrula(AD.match(u.get("ad", "")) and MODEL_ID.match(u.get("model", "")), "geçersiz ad/model")
            dogrula(u.get("rol") in ROLLER, "rol: " + "/".join(ROLLER))
            dogrula(u.get("arac") in ARACLAR, "arac: " + "/".join(ARACLAR))
            dogrula(isinstance(u.get("acik", True), bool))
            dogrula(u["ad"].lower() not in adlar, f"{ad}: aynı üye adı iki kez kullanılamaz: {u['ad']}")
            adlar.add(u["ad"].lower())
    return takim_idleri_ata(d)


def takim_idleri_ata(d):
    """TAKIM-02: her üyeye kalıcı, takım içinde benzersiz id (eski kayıtlarda yoksa u_<ad> ya da çakışmada u_<ad>_2)."""
    for t in d["takimlar"].values():
        kullanilan = {u["id"] for u in t["uyeler"] if re.fullmatch(r"[\w\-]{1,60}", str(u.get("id", "")))}
        goruldu = set()
        for u in t["uyeler"]:
            if u.get("id") in kullanilan and u["id"] not in goruldu:
                goruldu.add(u["id"])
                continue
            taban = "u_" + (re.sub(r"[^\w\-]+", "_", str(u.get("ad", "uye"))).strip("_")[:40] or "uye")
            yeni, n = taban, 1
            while yeni in kullanilan or yeni in goruldu:
                n += 1
                yeni = f"{taban}_{n}"
            u["id"] = yeni
            goruldu.add(yeni)
    return d


def aktif_takim_uyeleri():
    """(takım adı, açık üyeler) — takim.json bozuksa/eksikse boş liste."""
    try:
        d = takim_idleri_ata(takim_oku())
        t = d["takimlar"][d["aktif"]]
        return d["aktif"], [u for u in t["uyeler"] if u.get("acik", True)]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return "", []


CLAUDE_MODELLER = [{"id": "sonnet", "ad": "Sonnet"}, {"id": "opus", "ad": "Opus"},
                   {"id": "haiku", "ad": "Haiku"}, {"id": "fable", "ad": "Fable"}]  # Agent aracının kabul ettiği adlar (takma ad: hep en yeni sürüm)
CLAUDE_KATALOG = Path.home() / ".claude" / "cache" / "model-catalog"
AGY_MODEL_ONBELLEK = KOK / "agy-modeller.json"
_modeller = {"zaman": 0, "veri": None}
_modeller_kilit = threading.Lock()
_modeller_durum = {"calisiyor": False}
_katalog = {}
_agy_mcp = {"zaman": 0, "veri": None, "tamam": False, "onbellekten": False}


def ek_modeller_oku(siki=False):
    sonuc = {s: [] for s in EK_SAGLAYICILAR}
    try:
        veri = json.loads(EK_MODELLER.read_text(encoding="utf-8"))
        if siki:
            dogrula(isinstance(veri, dict), "modeller.json geçersiz")
        for s in EK_SAGLAYICILAR:
            if isinstance(veri.get(s), list):
                sonuc[s] = veri[s]
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        if siki:
            raise
    return sonuc


def ek_modeller_yaz(veri):
    KOK.mkdir(exist_ok=True)
    yaz_atomik(EK_MODELLER, json.dumps(veri, ensure_ascii=False, indent=1))


def ek_model_ekle(saglayici, mid, ad="", aciklama="", api_url=""):
    dogrula(saglayici in EK_SAGLAYICILAR, "geçersiz sağlayıcı")
    mid = str(mid).strip()
    dogrula(MODEL_ID.match(mid), "geçersiz model kimliği")
    with _ek_model_kilit:
        veri = ek_modeller_oku(siki=True)
        liste = [m for m in veri[saglayici] if m.get("id") != mid]
        kayit = {"id": mid, "ad": kisalt(str(ad).strip() or mid, 80), "aciklama": kisalt(str(aciklama).strip(), 220)}
        if api_url and str(api_url).strip().startswith("https://"):
            kayit["api_url"] = str(api_url).strip()
        liste.insert(0, kayit)
        veri[saglayici] = liste
        ek_modeller_yaz(veri)
        return veri


def ek_model_sil(saglayici, mid):
    dogrula(saglayici in EK_SAGLAYICILAR, "geçersiz sağlayıcı")
    with _ek_model_kilit:
        veri = ek_modeller_oku(siki=True)
        veri[saglayici] = [m for m in veri[saglayici] if m.get("id") != mid]
        ek_modeller_yaz(veri)
        return veri


def anahtar_oku(siki=False):
    try:
        d = json.loads(ANAHTARLAR.read_text(encoding="utf-8"))
        if siki:
            dogrula(isinstance(d, dict), "anahtarlar.json geçersiz")
        return d if isinstance(d, dict) else {}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        if siki:
            raise
        return {}


def anahtar_maskele(k):
    if len(k) <= 8:
        return "*" * len(k)
    return k[:4] + "…" + k[-4:]


def anahtar_durum():
    dosya = anahtar_oku()
    sonuc = {}
    for s in ANAHTAR_SAGLAYICILAR:
        ortam = os.environ.get(f"{s.upper()}_API_KEY", "").strip()
        dk = str(dosya.get(s, "")).strip()
        if dk:
            sonuc[s] = {"var": True, "maske": anahtar_maskele(dk), "kaynak": "dosya"}
        elif ortam:
            sonuc[s] = {"var": True, "maske": anahtar_maskele(ortam), "kaynak": "ortam"}
        else:
            sonuc[s] = {"var": False, "maske": "", "kaynak": ""}
    return sonuc


def anahtar_kaydet(saglayici, anahtar):
    dogrula(saglayici in ANAHTAR_SAGLAYICILAR, "geçersiz sağlayıcı")
    with _anahtar_kilit:
        veri = anahtar_oku(siki=True)
        k = str(anahtar).strip()
        if k:
            veri[saglayici] = k
        else:
            veri.pop(saglayici, None)
        KOK.mkdir(exist_ok=True)
        yaz_atomik(ANAHTARLAR, json.dumps(veri, ensure_ascii=False, indent=1))
        return anahtar_durum()


def _or_fiyat(pricing):
    try:
        pin = float(pricing.get("prompt") or 0) * 1_000_000
        pout = float(pricing.get("completion") or 0) * 1_000_000
        return pin, pout
    except (TypeError, ValueError):
        return None, None


def katalog_getir(saglayici, yenile=False):
    dogrula(saglayici in EK_SAGLAYICILAR, "geçersiz sağlayıcı")
    onceki = _katalog.get(saglayici)
    if not yenile and onceki and time.time() - onceki["zaman"] < 600:
        return onceki["veri"]
    url = "https://openrouter.ai/api/v1/models" if saglayici == "openrouter" else "https://opencode.ai/zen/v1/models"
    req = urllib.request.Request(url, headers={"User-Agent": "konsey-panel"})
    with urllib.request.urlopen(req, timeout=15) as r:
        ham = json.loads(r.read().decode("utf-8", "replace"))
    items = ham.get("data", []) if isinstance(ham, dict) else []
    modeller_list = []
    for m in items:
        mid = str(m.get("id") or "").strip()
        if not mid or not MODEL_ID.match(mid):
            continue
        if saglayici == "openrouter":
            pin, pout = _or_fiyat(m.get("pricing") or {})
            ucretsiz = mid.endswith(":free") or (pin == 0 and pout == 0)
            fiyat = "ücretsiz" if ucretsiz else (f"${pin:.2f} / ${pout:.2f} /1M" if pin is not None else "")
            modeller_list.append({
                "id": mid,
                "ad": kisalt(m.get("name") or mid, 80),
                "aciklama": kisalt(m.get("description") or "", 220),
                "baglam": int(m.get("context_length") or 0),
                "ucretsiz": ucretsiz,
                "fiyat": fiyat,
            })
        else:
            tcost = (m.get("cost") or {}).get("text") or {}
            try:
                pin = float((tcost.get("input") or {}).get("price") or 0)
                pout = float((tcost.get("output") or {}).get("price") or 0)
            except (TypeError, ValueError):
                pin, pout = None, None
            ucretsiz = ("free" in mid.lower()) or (pin == 0 and pout == 0)
            fiyat = "ücretsiz" if ucretsiz else (f"${pin:.2f} / ${pout:.2f} /1M" if pin is not None else "")
            api_url = ((m.get("api") or {}).get("chat-completions") or {}).get("base_url") or "https://opencode.ai/zen/v1"
            modeller_list.append({
                "id": mid,
                "ad": kisalt(m.get("name") or mid, 80),
                "aciklama": kisalt(m.get("description") or "", 220),
                "baglam": int((m.get("limit") or {}).get("context") or 0),
                "ucretsiz": ucretsiz,
                "fiyat": fiyat,
                "api_url": api_url,
                "tur": m.get("type") or "",
            })
    _katalog[saglayici] = {"zaman": time.time(), "veri": modeller_list}
    return modeller_list


def _agy_modelleri_ayikla(out):
    """`agy models` çıktısından (tab ya da çoklu boşluk) modelleri temizleyip ayıklar."""
    temiz = ANSI_RE.sub("", str(out or "")).replace("\r\n", "\n").replace("\r", "\n")
    sonuc, gorulen = [], set()
    for satir in temiz.splitlines():
        s = satir.strip()
        if not s:
            continue
        if "\t" in s:
            a, b = s.split("\t", 1)
        else:
            parca = re.split(r"\s{2,}", s, maxsplit=1)
            if len(parca) < 2:
                continue
            a, b = parca[0], parca[1]
        a, b = a.strip(), b.strip()
        if not a or not b or not MODEL_ID.match(a) or a.lower() in ("id", "model", "name"):
            continue
        if a not in gorulen:
            gorulen.add(a)
            sonuc.append({"id": a, "ad": b})
    return sonuc


def _agy_onbellek_oku():
    try:
        ham = json.loads(AGY_MODEL_ONBELLEK.read_text(encoding="utf-8"))
        if isinstance(ham, list):
            return [{"id": str(m["id"]).strip(), "ad": str(m.get("ad") or m["id"]).strip()}
                    for m in ham if isinstance(m, dict) and MODEL_ID.match(str(m.get("id") or "").strip())]
    except (OSError, ValueError):
        pass
    return []


def _agy_onbellek_yaz(liste):
    if not liste:
        return
    try:
        KOK.mkdir(exist_ok=True)
        yaz_atomik(AGY_MODEL_ONBELLEK, json.dumps(liste, ensure_ascii=False, indent=1))
    except OSError:
        pass


def _agy_modelleri_cek(timeout=120):
    """Agy CLI modellerini çeker; hata veya zaman aşımında boş liste ile mevcut önbelleği silmez."""
    mevcut = (_modeller.get("veri") or {}).get("agy") or _agy_onbellek_oku()
    try:
        exe = cli_bul("agy") or "agy"
        bayrak = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        r = subprocess.run(
            [exe, "models"],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=timeout,
            env={**os.environ, "NO_COLOR": "1"},
            creationflags=bayrak,
        )
        out = (r.stdout or b"").decode("utf-8", "replace")
        liste = _agy_modelleri_ayikla(out)
        if liste:
            _agy_onbellek_yaz(liste)
            return liste
    except (OSError, subprocess.TimeoutExpired):
        pass
    return mevcut


def _claude_modelleri(klasor=None):
    """Claude Code'un kendi model kataloğundaki (en son çekilen) BÜTÜN modeller: önce dört takma ad (güncel sürüm adıyla),
    sonra diğer sürümler tam kimlikle ("tam": takım üyesine verilemez, Agent aracı yalnız takma ad alır). Katalog yoksa sürümsüz adlar."""
    en_yeni, adlar, digerleri = 0, {}, []
    for yol in Path(klasor or CLAUDE_KATALOG).glob("*.json"):
        try:
            d = json.loads(yol.read_text(encoding="utf-8"))
            liste = d["catalog"]["config"]["models"]
            bulunan, kalan = {}, []
            for m in liste:
                mid, ad = str(m.get("id") or ""), str(m.get("name") or "")
                aile = re.match(r"claude-([a-z]+)-", mid)
                if not (aile and ad and MODEL_ID.match(mid)):
                    continue
                if m.get("section") == "main" and aile.group(1) not in bulunan:
                    bulunan[aile.group(1)] = ad
                else:
                    kalan.append({"id": mid, "ad": ad + (" (eski)" if m.get("section") == "deprecated" else ""), "tam": True})
            if bulunan and d.get("fetchedAt", 0) > en_yeni:
                en_yeni, adlar, digerleri = d["fetchedAt"], bulunan, kalan
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return [{**m, "ad": adlar.get(m["id"], m["ad"])} for m in CLAUDE_MODELLER] + digerleri


def _codex_yerel_modelleri_oku():
    try:
        c = json.loads((Path.home() / ".codex" / "models_cache.json").read_text(encoding="utf-8"))
        return [{"id": m["slug"], "ad": m.get("display_name", m["slug"]), "aciklama": m.get("description", ""),
                 "eforlar": [x["effort"] for x in m.get("supported_reasoning_levels", []) if x.get("effort") in EFORLAR["codex"]],
                 "varsayilan_efor": m.get("default_reasoning_level", "")}
                for m in c.get("models", []) if m.get("visibility") not in ("hide", "hidden")]
    except (OSError, ValueError, KeyError):
        return []


def _opencode_modelleri_cek(timeout=60):
    mevcut = (_modeller.get("veri") or {}).get("opencode_cli") or []
    try:
        oc = cli_bul("opencode")
        if not oc:
            return []
        bayrak = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        out = subprocess.run(
            [oc, "models"], capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
            env={**os.environ, "NO_COLOR": "1"}, creationflags=bayrak,
        ).stdout.decode("utf-8", "replace")
        liste = [{"id": l.split("/", 1)[1].strip(), "ad": l.split("/", 1)[1].strip(), "ucretsiz": "free" in l,
                  "fiyat": "ücretsiz" if "free" in l else ""}
                 for l in out.splitlines() if l.startswith("opencode/") and MODEL_ID.match(l.split("/", 1)[1].strip())]
        return liste or mevcut
    except (OSError, subprocess.TimeoutExpired):
        return mevcut


def _modeller_tazele_senkron():
    with _modeller_kilit:
        _modeller_durum["calisiyor"] = True
        try:
            veri = {
                "claude": _claude_modelleri(),
                "codex": _codex_yerel_modelleri_oku(),
                "agy": _agy_modelleri_cek(),
                "opencode_cli": _opencode_modelleri_cek(),
            }
            eksik = (bool(cli_bul("agy")) and not veri["agy"]) or (bool(cli_bul("opencode")) and not veri["opencode_cli"])
            _modeller.update(zaman=time.time() - (570 if eksik else 0), veri=veri)
            return veri
        finally:
            _modeller_durum["calisiyor"] = False


def _modeller_arka_tazele():
    if _modeller_durum["calisiyor"]:
        return
    threading.Thread(target=_modeller_tazele_senkron, daemon=True).start()


def modeller(yenile=False):
    """Araç başına mevcut modeller; disk önbelleğiyle anında döner, eski/boş CLI listesini arka planda yeniler."""
    if yenile:
        _modeller_tazele_senkron()
    elif not _modeller["veri"] or time.time() - _modeller["zaman"] >= 600:
        onceki = _modeller.get("veri") or {}
        veri = {
            "claude": _claude_modelleri(),
            "codex": _codex_yerel_modelleri_oku(),
            "agy": onceki.get("agy") or _agy_onbellek_oku(),
            "opencode_cli": onceki.get("opencode_cli") or [],
        }
        eksik = (bool(cli_bul("agy")) and not veri["agy"]) or (bool(cli_bul("opencode")) and not veri["opencode_cli"])
        _modeller.update(zaman=time.time() - (570 if eksik else 0), veri=veri)
        if "--test" not in sys.argv and (cli_bul("agy") or cli_bul("opencode")):
            _modeller_arka_tazele()
    ek = ek_modeller_oku()
    taban = _modeller["veri"] or {"claude": CLAUDE_MODELLER, "codex": [], "agy": [], "opencode_cli": []}
    cli = taban.get("opencode_cli", [])
    var = {m["id"] for m in ek["opencode"]}
    agy_yukleniyor = bool(cli_bul("agy")) and not taban.get("agy") and _modeller_durum["calisiyor"]
    return {
        **{k: v for k, v in taban.items() if k != "opencode_cli"},
        "openrouter": ek["openrouter"],
        "opencode": ek["opencode"] + [m for m in cli if m["id"] not in var],
        **({"agy_yukleniyor": True} if agy_yukleniyor else {}),
    }


def klasor_sec(baslangic):
    """Bu bilgisayarda yerel klasör seçme penceresi açar; seçilen yolu (iptalde '') döner."""
    kod = ("import sys,tkinter as t,tkinter.filedialog as f;r=t.Tk();r.withdraw();r.attributes('-topmost',1);"
           "print(f.askdirectory(initialdir=sys.argv[1] or None,title='Konsey çalışma klasörü'))")
    out = subprocess.run([sys.executable, "-c", kod, baslangic if os.path.isdir(baslangic) else ""], creationflags=PENCERESIZ,
                         capture_output=True, timeout=600, env={**os.environ, "PYTHONIOENCODING": "utf-8"}).stdout.decode("utf-8", "replace").strip()
    return str(Path(out)) if out else ""


def _ek_tur(p):
    if p.is_dir():
        return "klasor"
    return "gorsel" if p.suffix.lower() in GORSEL_UZANTI else "dosya"


def dosya_sec(baslangic):
    """Bu bilgisayarda çoklu dosya seçme penceresi açar; seçilen ek listesini döner."""
    kod = ("import json,sys,tkinter as t,tkinter.filedialog as f;r=t.Tk();r.withdraw();r.attributes('-topmost',1);"
           "sec=f.askopenfilenames(initialdir=sys.argv[1] or None,title='Konseye dosya ekle');"
           "print(json.dumps(list(sec) if sec else [],ensure_ascii=False))")
    out = subprocess.run([sys.executable, "-c", kod, baslangic if os.path.isdir(baslangic) else ""], creationflags=PENCERESIZ,
                         capture_output=True, timeout=600, env={**os.environ, "PYTHONIOENCODING": "utf-8"}).stdout.decode("utf-8", "replace").strip()
    try:
        yollar = json.loads(out or "[]")
    except ValueError:
        return []
    sonuc = []
    for y in yollar:
        p = Path(y)
        if p.exists():
            sonuc.append({"yol": str(p), "ad": p.name or str(p), "tur": _ek_tur(p), "boyut": p.stat().st_size if p.is_file() else 0})
    return sonuc


def ek_yukle(ad, veri_b64):
    """Panodan yapıştırılan veya sürüklenen dosyayı ~/.konsey/ekler/ altına kaydeder."""
    s = str(veri_b64 or "").strip()
    dogrula(s and len(s) <= 22_000_000, "dosya boş ya da çok büyük (en fazla ~15 MB)")
    if s.startswith("data:") and "," in s:
        s = s.split(",", 1)[1]
    ham = base64.b64decode(s, validate=True)
    dogrula(1 <= len(ham) <= 15_000_000, "dosya boyutu sınır dışı (1 B – 15 MB)")
    temiz = re.sub(r"[^\w.\-]", "_", Path(str(ad or "pano.png")).name)[:80] or "pano.png"
    EKLER.mkdir(parents=True, exist_ok=True)
    hedef = EKLER / f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}-{temiz}"
    hedef.write_bytes(ham)
    return {"yol": str(hedef), "ad": temiz, "tur": _ek_tur(hedef), "boyut": len(ham)}


def ek_yol_dogrula(yol):
    y = str(yol or "").strip().strip('"').strip("'").strip()
    if not y:
        return {"var": False}
    p = Path(y)
    if not p.exists():
        return {"var": False}
    return {"var": True, "yol": str(p), "ad": p.name or str(p), "tur": _ek_tur(p)}


def ekleri_birlestir(gorev, ekler, md_cevir=True, dosya_butce=6000, toplam_butce=12000):
    return belge_md.ekleri_md_birlestir(
        gorev, ekler, BELGE_ONBELLEK, md_cevir=bool(md_cevir),
        dosya_butce=dosya_butce, toplam_butce=toplam_butce,
    )


def belge_hazirla_api(yol, zorla=False):
    y = str(yol or "").strip().strip('"').strip("'").strip()
    dogrula(y, "dosya yolu boş")
    p = belge_md.belge_hazirla(y, BELGE_ONBELLEK, zorla=bool(zorla))
    return {k: v for k, v in p.items() if k != "bolumler"}


def belge_md_oku(md_yol):
    ham = str(md_yol or "").strip()
    dogrula(ham, "md yolu boş")
    p = Path(ham).resolve()
    kok = BELGE_ONBELLEK.resolve()
    dogrula(p.is_relative_to(kok) and p.is_file() and p.suffix.lower() == ".md", "geçersiz belge önizleme yolu")
    metin = p.read_text(encoding="utf-8", errors="replace")
    return {"tamam": True, "metin": metin[:400_000], "yol": str(p), "karakter": len(metin), "kisaltildi": len(metin) > 400_000}


def surec_baslangici(pid):
    """Windows'ta sürecin başlama zamanı (epoch saniye). Süreç yoksa None; var ama okunamıyorsa (ör. yetki yok) OSError."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        hata = ctypes.get_last_error()
        if hata == 87:  # ERROR_INVALID_PARAMETER: bu numarada süreç yok
            return None
        raise OSError(hata, f"süreç {pid} okunamadı (Windows hata {hata})")
    try:
        c, e, ker, u = (wintypes.FILETIME() for _ in range(4))
        if not k.GetProcessTimes(h, *map(ctypes.byref, (c, e, ker, u))):
            raise OSError(ctypes.get_last_error(), f"süreç {pid} zamanı okunamadı")
        if e.dwHighDateTime or e.dwLowDateTime:
            return None
        return ((c.dwHighDateTime << 32 | c.dwLowDateTime) - 116444736000000000) / 1e7
    finally:
        k.CloseHandle(h)


def surec_bu_calismanin_mi(pid, basla):
    """Windows süreç numaralarını yeniden kullanır: kayıttaki numara bugün başka bir programa (ör. bu sunucuya) ait olabilir.
    Çalıştırmanın süreci kayıt anında başlar; başlangıcı bundan çok uzaksa numara başkasına geçmiştir."""
    b = surec_baslangici(pid)
    return b is not None and basla - 30 <= b <= basla + 60  # -30: API çalıştırmalarında numara kos.py'nin kendisi; kayıttan önce başlar (yavaş açılışta birkaç sn)


def _cli_meta_durdur(run_id, meta):
    meta.update(durum="durduruldu", bitis=time.time(), onay_bekleyen=[])
    yaz_atomik(RUNS / run_id / "meta.json", json.dumps(meta, ensure_ascii=False, indent=1))


def _taskkill_denetle(pid, p=None):
    try:
        sonuc = subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=10, creationflags=PENCERESIZ)
    except subprocess.TimeoutExpired as e:
        raise AssertionError(f"Süreç {pid} kapatma isteği zaman aşımına uğradı.") from e
    if p is not None:
        try:
            p.wait(timeout=5)
        except subprocess.TimeoutExpired as e:
            raise AssertionError(f"Süreç {pid} hâlâ çalışıyor (taskkill kod {sonuc.returncode}).") from e
    dogrula(p.poll() is not None if p is not None else surec_baslangici(pid) is None, f"Süreç {pid} hâlâ çalışıyor (taskkill kod {sonuc.returncode}).")


def durdur(run_id):
    cli_meta = None
    if run_id.startswith("s:"):  # panelden başlatılan konsey oturumu
        sid = run_id[2:]
        kayit = baslatilanlar()
        b = kayit.get(sid)
        dogrula(b, "oturum bulunamadı")
        if b.get("canli"):  # canlı Claude: süreç sonlandırılır; yönetici yoksa kaydı kapat
            if not claude_canli.durdur(sid) and b.get("durum") in AKTIF:
                dogrula(not _canli_sahibi_yasiyor({**b, "id": run_id}) or b.get("sunucu_pid") == os.getpid(), "Bu canlı oturum başka bir panel örneğinde çalışıyor; orada durdur.")
                claude_canli.kayit_guncelle(sid, durum="durduruldu", durduruldu=True, bitis=time.time(), onay_bekleyen=[])
            return
        pid, kos_pid, basla = b.get("pid"), None, b.get("pid_basla") or b.get("basla", 0)
    else:
        dogrula(re.match(r"^[\w\-]+$", run_id), "geçersiz id")
        mp = RUNS / run_id / "meta.json"
        dogrula(mp.exists(), "kayıt bulunamadı")
        meta = json.loads(oku_atomik(mp))
        if meta.get("canli"):  # canlı Codex: turn/interrupt; yönetici yoksa kaydı kapat
            if not codex_canli.durdur(run_id) and meta.get("durum") in AKTIF:
                dogrula(not _canli_sahibi_yasiyor(meta) or meta.get("sunucu_pid") == os.getpid(), "Bu canlı koşu başka bir panel örneğinde çalışıyor; orada durdur.")
                meta.update(durum="durduruldu", bitis=time.time(), kod=1, onay_bekleyen=[])
                yaz_atomik(mp, json.dumps(meta, ensure_ascii=False, indent=1))
                (RUNS / run_id / "DUR").touch()
            return
        pid, kos_pid, basla = meta.get("pid"), meta.get("kos_pid"), meta.get("basla", 0)
        cli_meta = meta
    if cli_meta is not None:
        (RUNS / run_id / "DUR").touch()
    if pid and os.name == "nt":  # /T: alt süreçleri (codex, agy) de kapat
        try:
            b = surec_baslangici(pid)
        except OSError as e:
            raise AssertionError(f"Süreç var ama okunamadı, kapatılmadı ({e}). Gerekirse terminalden Stop-Process ile kapat.")
        if b is not None:
            dogrula(surec_bu_calismanin_mi(pid, basla), "Süreç numarası artık başka bir programa ait (çalıştırma zaten bitmiş); hiçbir şey kapatılmadı.")
            _taskkill_denetle(pid)
        if kos_pid and kos_pid != pid and surec_bu_calismanin_mi(kos_pid, basla):
            _taskkill_denetle(kos_pid)
    elif pid:
        try:
            os.kill(pid, 15)
        except ProcessLookupError:
            pass
    if cli_meta is not None:
        _cli_meta_durdur(run_id, cli_meta)
    else:
        with claude_canli.KAYIT_KILIT:
            kayit = baslatilanlar()
            if sid in kayit:
                kayit[sid]["durduruldu"] = True
                kayit[sid]["bitis"] = time.time()
                yaz_atomik(BASLATILAN, json.dumps(kayit, ensure_ascii=False, indent=1))


def kayitlari_sil(idler):
    """Tekli veya toplu sohbet/koşu kayıtlarını kalıcı olarak siler; aktif oturumları atlar."""
    dogrula(isinstance(idler, list) and 1 <= len(idler) <= 500, "silinecek kayıt listesi geçersiz")
    silinen, atlanan = [], []
    proj_kok = PROJ.resolve() if PROJ.exists() else None
    runs_kok = RUNS.resolve() if RUNS.exists() else None
    for rid in dict.fromkeys(str(x or "").strip() for x in idler):
        if not rid:
            continue
        if rid.startswith("s:"):
            sid = rid[2:]
            if not re.match(r"^[\w\-]{1,80}$", sid):
                continue
            b = baslatilanlar().get(sid)
            p = _surecler.get(sid)
            if (b and b.get("durum") in AKTIF and _canli_sahibi_yasiyor({**b, "id": rid})) or (p is not None and p.poll() is None) or claude_canli.var_mi(sid):
                atlanan.append({"id": rid, "neden": "aktif oturum önce durdurulmalı"})
                continue
            silindi = False
            if b is not None:
                kayit_yaz(sid, None, sil=True)
                silindi = True
            lp = KOK / f"baslatilan-{sid}.log"
            if lp.exists():
                lp.unlink(missing_ok=True)
                silindi = True
            cli = cli_oturum(sid, b)
            baska_kart = any(s2 != sid and cli_oturum(s2, b2) == cli for s2, b2 in baslatilanlar().items())  # aynı işin diğer turları bu oturumu kullanıyor: döküm kalır
            if proj_kok and not baska_kart:
                for pth in glob.glob(str(PROJ / "*" / f"{cli}.jsonl")):
                    rp = Path(pth).resolve()
                    if rp.is_relative_to(proj_kok):
                        rp.unlink(missing_ok=True)
                        silindi = True
                for dth in glob.glob(str(PROJ / "*" / cli)):
                    rd = Path(dth).resolve()
                    if rd.is_dir() and rd.is_relative_to(proj_kok):
                        shutil.rmtree(rd, ignore_errors=True)
                        silindi = True
            if silindi:
                silinen.append(rid)
        elif rid.startswith("c:"):
            stem = rid[2:]
            if not re.match(r"^[\w\-]{1,100}$", stem) or not proj_kok:
                continue
            eslesen = []
            aktif = False
            for mp in glob.glob(str(PROJ / "*" / "*" / "subagents" / f"{stem}.meta.json")):
                rmp = Path(mp).resolve()
                rjp = rmp.with_name(f"{stem}.jsonl")
                if not rmp.is_relative_to(proj_kok):
                    continue
                if rjp.exists():
                    try:
                        m = json.loads(rmp.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        m = {}
                    guncel = son_zaman(kuyruk(rjp)) or os.path.getmtime(rjp)
                    if not m.get("finished") and time.time() - guncel <= 600:
                        aktif = True
                        break
                eslesen.extend([rmp, rjp])
            if aktif:
                atlanan.append({"id": rid, "neden": "aktif alt ajan önce durdurulmalı"})
                continue
            silindi = False
            for dosya in eslesen:
                if dosya.exists():
                    dosya.unlink(missing_ok=True)
                    silindi = True
            if silindi:
                silinen.append(rid)
        elif re.match(r"^[\w\-]{1,80}$", rid) and runs_kok:
            hedef = (RUNS / rid).resolve()
            if hedef.parent != runs_kok or not hedef.is_dir():
                continue
            mp = hedef / "meta.json"
            aktif = False
            if mp.exists():
                try:
                    m = json.loads(oku_atomik(mp))
                except (OSError, ValueError):
                    m = {}
                if m.get("durum") in AKTIF:
                    if m.get("canli") and _canli_sahibi_yasiyor({**m, "id": rid}):
                        aktif = True
                    elif m.get("pid") and os.name == "nt":
                        try:
                            aktif = surec_bu_calismanin_mi(m["pid"], m.get("basla", 0))
                        except OSError:
                            aktif = True
            if aktif:
                atlanan.append({"id": rid, "neden": "aktif koşu önce durdurulmalı"})
                continue
            shutil.rmtree(hedef)
            silinen.append(rid)
    return {"silinen": silinen, "atlanan": atlanan, "sayi": len(silinen)}


ONBOARDING = KOK / "onboarding.json"
_sistem = {"zaman": 0, "veri": None}
TARAYICI_YOLLARI = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"]


def _cli_surum(ad):
    yol = cli_bul(ad)
    if not yol:
        return None, ""
    try:
        o = subprocess.run([yol, "--version"], capture_output=True, timeout=20, stdin=subprocess.DEVNULL, creationflags=PENCERESIZ)
        return yol, (o.stdout or o.stderr).decode("utf-8", "replace").strip().splitlines()[0][:80] if (o.stdout or o.stderr).strip() else ""
    except (OSError, subprocess.TimeoutExpired):
        return yol, ""


def sistem_kontrol(yenile=False):
    """İlk açılış kontrol listesi: ne kurulu, ne eksik, eksik olan nasıl giderilir. 60 sn önbellekli (CLI --version yavaş)."""
    if not yenile and _sistem["veri"] and time.time() - _sistem["zaman"] < 60:
        return _sistem["veri"]
    m = []

    def ekle(id, ad, durum, detay, nasil="", zorunlu=False):
        m.append({"id": id, "ad": ad, "durum": durum, "detay": detay, "nasil": nasil, "zorunlu": zorunlu})
    ekle("python", "Python 3", "tamam", sys.version.split()[0], zorunlu=True)
    tar = next((t for t in TARAYICI_YOLLARI if os.path.exists(t)), None)
    ekle("tarayici", "Edge veya Chrome (uygulama penceresi)", "tamam" if tar else "uyari",
         tar or "Bulunamadı; panel normal tarayıcıda http://127.0.0.1:7777 adresinde yine açılır.", "Edge Windows'ta hazır gelir; Chrome için google.com/chrome")
    cliler = {}
    for ad, nasil in (("claude", "PowerShell'de: irm https://claude.ai/install.ps1 | iex  (ya da Kur.bat'ı çalıştırıp E de); sonra terminalde `claude` yazıp giriş yap. Güncelleme: claude update"),
                      ("codex", "npm install -g @openai/codex  (ya da Kur.bat); sonra `codex login`. Güncelleme: codex update"),
                      ("agy", "PowerShell'de: irm https://antigravity.google/cli/install.ps1 | iex  (ya da Kur.bat); yeni terminal aç. Güncelleme: agy update"),
                      ("opencode", "winget install -e --id Anomaly.OpenCode  (ya da Kur.bat; Node varsa npm install -g @opencode/cli). OpenCode üyeleri her zaman bu komutla çalışır (komut yoksa iş hata verir). Güncelleme: winget upgrade -e --id Anomaly.OpenCode")):
        yol, surum = _cli_surum(ad)
        cliler[ad] = bool(yol)
        ekle(ad, f"{ad} komutu", "tamam" if yol else "uyari",
             f"{yol} {surum}".strip() if yol else ("Kurulu değil. Ekip (konsey) modunun kontrolcüsü şu an Claude Code'dur; tek asistan kullanacaksanız gerekmez." if ad == "claude" else "Kurulu değil; bu aracı kullanan üyeler çalışmaz."),
             "" if yol else nasil)
    ekle("asistan", "En az bir yapay zekâ asistanı", "tamam" if any(cliler.values()) else "eksik",
         ", ".join(a for a, v in cliler.items() if v) + " kurulu" if any(cliler.values()) else "Hiçbiri kurulu değil.",
         "" if any(cliler.values()) else "Aşağıdaki listeden size uyan BİR asistanı kurun (Claude, Codex, Agy veya OpenCode); hepsi gerekmez.", zorunlu=True)
    try:  # TERM-08: etkileşimli terminal (ConPTY) bağımlılık/ABI denetimi; terminal_oturum.abi_kontrol yoksa atlanır
        abi = getattr(terminal_oturum, "abi_kontrol", lambda: None)()
        if abi:
            if isinstance(abi, dict):
                ekle("terminal_abi", "Etkileşimli terminal (ConPTY) uyumu", abi.get("durum") or ("tamam" if abi.get("ok", True) else "uyari"),
                     str(abi.get("detay") or abi.get("mesaj") or ""), str(abi.get("nasil") or ""))
            elif isinstance(abi, (tuple, list)) and abi:
                ekle("terminal_abi", "Etkileşimli terminal (ConPTY) uyumu", "tamam" if abi[0] else "uyari", str(abi[1] if len(abi) > 1 else ""))
            else:
                ekle("terminal_abi", "Etkileşimli terminal (ConPTY) uyumu", "uyari", str(abi))
    except Exception as e:
        ekle("terminal_abi", "Etkileşimli terminal (ConPTY) uyumu", "uyari", f"kontrol edilemedi: {e}")
    sk = {ad: (Path.home() / k / "skills" / "konsey" / "SKILL.md").exists() for ad, k in (("Claude", ".claude"), ("Codex", ".codex"), ("Agy", ".agents"))}
    yoklar = [ad for ad, var in sk.items() if not var and cliler.get(ad.lower())]
    ekle("skill", "Konsey becerisi", "eksik" if "Claude" in yoklar else "uyari" if yoklar or not any(sk.values()) else "tamam",
         " · ".join(f"{ad}: {'kurulu' if var else 'yok'}" for ad, var in sk.items()),
         "Kur.bat'ı çalıştır" if yoklar or not any(sk.values()) else "", zorunlu=bool(cliler.get("claude")))  # panelin ekip çalışmasını Claude yönetir
    try:
        ayar = (Path.home() / ".claude" / "settings.json").read_text(encoding="utf-8")
    except OSError:
        ayar = ""
    ekle("hook", "Müdahale notu bağlantısı (hook)", "tamam" if "mudahale_hook" in ayar else "uyari",
         "Kurulu." if "mudahale_hook" in ayar else "Kurulu değil: panelden bıraktığın notlar çalışan konseye kendiliğinden ulaşmaz.",
         "" if "mudahale_hook" in ayar else "Kur.bat'ı tekrar çalıştırıp hook sorusuna E de")
    t = takim_oku()
    kl = t.get("klasor") or ""
    ekle("klasor", "Çalışma klasörü", "tamam" if kl and os.path.isdir(kl) else "eksik", kl or "Seçilmemiş.",
         "" if kl and os.path.isdir(kl) else "Aşağıdaki 'Klasör seç' düğmesiyle işin yapılacağı klasörü seç", zorunlu=True)
    uyeler = (t.get("takimlar", {}).get(t.get("aktif"), {}) or {}).get("uyeler", [])
    yok = sorted({u["arac"] for u in uyeler if u.get("acik", True) and u["arac"] in cliler and not cliler[u["arac"]]})
    ekle("takim", "Aktif takım", "uyari" if yok else "tamam",
         (f"Kurulu olmayan araç kullanan üyeler var: {', '.join(yok)}" if yok else f"{len(uyeler)} üye hazır"),
         "Panelde TAKIM kutusundan üyelerin aracını değiştir ya da eksik aracı kur" if yok else "")
    ak = anahtar_durum()
    ekle("anahtar", "OpenRouter / OpenCode API anahtarı (isteğe bağlı)", "tamam" if (ak.get("openrouter", {}).get("var") or ak.get("opencode", {}).get("var")) else "uyari",
         "Kayıtlı." if (ak.get("openrouter", {}).get("var") or ak.get("opencode", {}).get("var")) else "Yok; bu iki sağlayıcıyı kullanmayacaksan gerekmez.",
         "Panel > MODELLER sekmesinden kaydedilir")
    sonuc = {"maddeler": m, "hazir": not any(x["zorunlu"] and x["durum"] != "tamam" for x in m), "bitti": ONBOARDING.exists()}
    _sistem.update(zaman=time.time(), veri=sonuc)
    return sonuc


# ---- otomatik bağımlılık tarayıcısı, arka plan kurucu & terminalde CLI girişi ----
KURULUM_TERCIH = KOK / "kurulum-tercih.json"
BAGIMLILIK_SIRA = ("node", "hook", "claude", "codex", "agy", "opencode")
GIRIS_CLILER = ("claude", "codex", "agy", "opencode")
_ANSI_TEMIZ = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_kurulum_lock = threading.Lock()
_kurulum_durdur_bayrak = threading.Event()
_kurulum_surec = None
_kurulum_isci = None
_kurulum_durum = {
    "taraniyor": False,
    "calisiyor": False,
    "aktif_id": "",
    "kuyruk": [],
    "son_tarama": 0.0,
    "log": [],
    "maddeler": {},
    "giris_acilan": [],
}


def _temiz_env():
    return {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE_CODE", "CLAUDECODE"))}


def _ps_cmd(script):
    return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script]


def kurulum_tercih_oku():
    varsayilan = {"otomatik_kur": True, "istenen": [], "atlanan": []}  # varsayılan: hiçbir asistan kendiliğinden kurulmaz; kullanıcı kullanacağını işaretler
    try:
        veri = json.loads(KURULUM_TERCIH.read_text(encoding="utf-8"))
        if not isinstance(veri, dict):
            return varsayilan
        otomatik = bool(veri.get("otomatik_kur", True))
        istenen = [x for x in (veri.get("istenen") if isinstance(veri.get("istenen"), list) else []) if x in BAGIMLILIK_SIRA]
        atlanan = [x for x in (veri.get("atlanan") or []) if x in BAGIMLILIK_SIRA and x not in istenen]
        return {"otomatik_kur": otomatik, "istenen": istenen, "atlanan": atlanan}
    except (OSError, ValueError):
        return varsayilan


def kurulum_tercih_yaz(veri):
    dogrula(isinstance(veri, dict), "geçersiz tercih verisi")
    mevcut = kurulum_tercih_oku()
    otomatik = bool(veri.get("otomatik_kur", mevcut["otomatik_kur"]))
    ham_ist = veri.get("istenen", mevcut["istenen"])
    dogrula(isinstance(ham_ist, list), "istenen liste olmalı")
    istenen = []
    for x in ham_ist:
        if x in BAGIMLILIK_SIRA and x not in istenen:
            istenen.append(x)
    ham_atl = veri.get("atlanan", mevcut["atlanan"])
    dogrula(isinstance(ham_atl, list), "atlanan liste olmalı")
    atlanan = [x for x in ham_atl if x in BAGIMLILIK_SIRA and x not in istenen]
    sonuc = {"otomatik_kur": otomatik, "istenen": istenen, "atlanan": atlanan}
    KOK.mkdir(exist_ok=True)
    KURULUM_TERCIH.write_text(json.dumps(sonuc, ensure_ascii=False, indent=1), encoding="utf-8")
    return sonuc


def _cli_giris_var(ad):
    h = Path.home()
    if ad == "claude":
        if (h / ".claude" / ".credentials.json").exists():
            return True
        try:
            cd = json.loads((h / ".claude.json").read_text(encoding="utf-8"))
            return bool(cd.get("oauthAccount"))
        except (OSError, ValueError):
            return False
    if ad == "codex":
        p = h / ".codex" / "auth.json"
        try:
            return p.exists() and p.stat().st_size > 10
        except OSError:
            return False
    if ad == "agy":
        if (h / ".gemini" / "antigravity").exists():
            return True
        return bool((_modeller.get("veri") or {}).get("agy"))
    if ad == "opencode":
        return (h / ".local" / "share" / "opencode" / "auth.json").exists()
    return True


def _hook_var():
    try:
        return "mudahale_hook" in (Path.home() / ".claude" / "settings.json").read_text(encoding="utf-8")
    except OSError:
        return False


def _hook_otomatik_kur():
    ayar_yol = Path.home() / ".claude" / "settings.json"
    if ayar_yol.exists():
        try:
            d = json.loads(ayar_yol.read_text(encoding="utf-8"))
        except ValueError as e:
            raise AssertionError(f"settings.json bozuk JSON, hook eklenemedi: {e}")
    else:
        d = {}
    g = d.setdefault("hooks", {}).setdefault("PostToolUse", [])
    if any("mudahale_hook" in h.get("command", "") for x in g for h in x.get("hooks", [])):
        return False
    py = Path(sys.executable)
    if py.name.lower().startswith("pythonw"):
        py = py.with_name("python.exe")
    cmd = f'"{py}" "{Path(__file__).with_name("mudahale_hook.py")}"'
    g.append({"matcher": "*", "hooks": [{"type": "command", "command": cmd, "timeout": 30}]})
    if ayar_yol.exists():
        yedek = KOK / "yedek" / f"settings-{time.strftime('%Y%m%d-%H%M%S')}.json"
        yedek.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ayar_yol, yedek)
    ayar_yol.parent.mkdir(parents=True, exist_ok=True)
    ayar_yol.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    return True


def _bagimlilik_tanim(bid):
    yol_tazele()
    npm, winget = cli_bul("npm"), cli_bul("winget")
    if bid == "node":
        return {
            "id": "node", "ad": "Node.js & npm", "tur": "arac", "zorunlu": False,
            "kaynak": "winget: OpenJS.NodeJS.LTS" if winget else "nodejs.org",
            "kur_cmd": [winget, "install", "-e", "--id", "OpenJS.NodeJS.LTS", "--accept-package-agreements", "--accept-source-agreements"] if winget else None,
            "giris_args": None, "giris_etiket": "", "giris_aciklama": "", "giris_istege_bagli": False,
        }
    if bid == "hook":
        return {
            "id": "hook", "ad": "Müdahale notu bağlantısı (hook)", "tur": "ayar", "zorunlu": False,
            "kaynak": "yerel (~/.claude/settings.json)",
            "kur_cmd": "HOOK",
            "giris_args": None, "giris_etiket": "", "giris_aciklama": "", "giris_istege_bagli": False,
        }
    if bid == "claude":
        return {
            "id": "claude", "ad": "Claude Code CLI", "tur": "cli", "zorunlu": False,
            "kaynak": "claude.ai/install.ps1 (Anthropic)",
            "kur_cmd": _ps_cmd("irm https://claude.ai/install.ps1 | iex"),
            "giris_args": ["auth", "login"], "giris_etiket": "claude auth login",
            "giris_aciklama": "Anthropic hesabınla giriş yap (tarayıcı açılır).", "giris_istege_bagli": False,
        }
    if bid == "codex":
        return {
            "id": "codex", "ad": "Codex CLI (OpenAI)", "tur": "cli", "zorunlu": False,
            "kaynak": "npm: @openai/codex" if npm else "chatgpt.com/codex/install.ps1 (OpenAI)",
            "kur_cmd": [npm, "install", "-g", "@openai/codex"] if npm else _ps_cmd("irm https://chatgpt.com/codex/install.ps1 | iex"),
            "giris_args": ["login"], "giris_etiket": "codex login",
            "giris_aciklama": "OpenAI hesabınla giriş yap (tarayıcı açılır).", "giris_istege_bagli": False,
        }
    if bid == "agy":
        return {
            "id": "agy", "ad": "Antigravity CLI (Google)", "tur": "cli", "zorunlu": False,
            "kaynak": "antigravity.google/cli/install.ps1 (Google)",
            "kur_cmd": _ps_cmd("irm https://antigravity.google/cli/install.ps1 | iex"),
            "giris_args": ["login"], "giris_etiket": "agy login",
            "giris_aciklama": "Google hesabınla giriş yap (tarayıcı açılır).", "giris_istege_bagli": False,
        }
    if bid == "opencode":
        return {
            "id": "opencode", "ad": "OpenCode CLI", "tur": "cli", "zorunlu": False,
            "kaynak": "winget: Anomaly.OpenCode" if winget else ("npm: @opencode/cli" if npm else "opencode.ai/download"),
            "kur_cmd": [winget, "install", "-e", "--id", "Anomaly.OpenCode", "--accept-package-agreements", "--accept-source-agreements"]
            if winget else ([npm, "install", "-g", "@opencode/cli"] if npm else None),
            "giris_args": ["auth", "login"], "giris_etiket": "opencode auth login",
            "giris_aciklama": "Ücretsiz modeller girişsiz çalışır; hesap bağlamak için giriş yap.", "giris_istege_bagli": True,
        }
    raise AssertionError(f"bilinmeyen bağımlılık: {bid}")


def cli_terminal_ac(ad, *, mcp_ad=None):
    """Seçilen CLI için Windows'ta ayrı etkileşimli giriş terminali açar."""
    ad = str(ad or "").strip().lower()
    dogrula(ad in GIRIS_CLILER, "geçersiz CLI adı")
    yol_tazele()
    exe = cli_bul(ad)
    dogrula(exe, f"{ad} kurulu değil; önce kurulumu tamamla")
    tanim = _bagimlilik_tanim(ad)
    args = tanim.get("giris_args") or []
    aciklama = tanim["giris_aciklama"]
    if mcp_ad is not None:
        dogrula(ad in MCP_ARACLAR and MCP_AD.fullmatch(mcp_ad), "Geçersiz MCP giriş isteği.")
        args = ["mcp", "login", mcp_ad] if ad in ("claude", "codex") else []
        aciklama = ("AGY içinde /mcp menüsünden Composio’yu seç ve Authenticate ile devam et."
                    if ad == "agy" else "Tarayıcıda Composio hesabını aç ve bağlantı iznini onayla.")
    KOK.mkdir(exist_ok=True)
    ps_yol = KOK / (f"composio-giris-{ad}.ps1" if mcp_ad else f"giris-{ad}.ps1")
    ps_q = terminal_oturum.ps_tirnak
    ek_yollar = ";".join(str(d) for d in bilinen_cli_klasorleri() if d.is_dir())
    arg_ps = " ".join(ps_q(a) for a in args)
    betik = "\r\n".join([
        "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8",
        f"$Host.UI.RawUI.WindowTitle = {ps_q('Konsey :: ' + ad + ' Giris')}",
        f"if ({ps_q(ek_yollar)}) {{ $env:Path = {ps_q(ek_yollar)} + ';' + $env:Path }}",
        "Write-Host ''",
        f"Write-Host {ps_q('=== KONSEY :: ' + ad.upper() + ' GIRIS ===')} -ForegroundColor Green",
        f"Write-Host {ps_q(aciklama)} -ForegroundColor Cyan",
        "Write-Host 'Giriş tamamlandığında bu pencereyi kapatabilirsin.' -ForegroundColor DarkGray",
        "Write-Host ''",
        f"& {ps_q(exe)} {arg_ps}".strip(),
        "Write-Host ''",
        "Write-Host 'Giriş adımı bitti. Pencereyi kapatabilirsin; Konsey paneli durumu otomatik günceller.' -ForegroundColor Green",
    ]) + "\r\n"
    ps_yol.write_text(betik, encoding="utf-8-sig")
    ps_exe = shutil.which("powershell") or "powershell.exe"
    bayrak = subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0
    subprocess.Popen([ps_exe, "-NoExit", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_yol)],
                     cwd=str(Path.home()), env=_temiz_env(), creationflags=bayrak)
    if mcp_ad is not None:
        return {"tamam": True, "arac": ad}
    with _kurulum_lock:
        if ad not in _kurulum_durum["giris_acilan"]:
            _kurulum_durum["giris_acilan"].append(ad)
    return {"tamam": True, "arac": ad, "komut": tanim["giris_etiket"], "mesaj": f"{ad} giriş terminali açıldı"}


def _kurulum_log_ekle(bid, satir):
    temiz = _ANSI_TEMIZ.sub("", str(satir or "")).strip()
    if not temiz:
        return
    with _kurulum_lock:
        if bid and bid in _kurulum_durum["maddeler"]:
            mlog = _kurulum_durum["maddeler"][bid].setdefault("log", [])
            mlog.append(temiz[:300])
            if len(mlog) > 40:
                del mlog[:-40]
        glog = _kurulum_durum["log"]
        glog.append(f"[{bid or 'sistem'}] {temiz[:300]}")
        if len(glog) > 80:
            del glog[:-80]


def _madde_olustur(bid, mevcut=None):
    t = _bagimlilik_tanim(bid)
    eski = dict(mevcut or {})
    if bid == "hook":
        kurulu, yol, surum, giris_var = _hook_var(), str(Path.home() / ".claude" / "settings.json"), "", True
    else:
        yol, surum = _cli_surum(bid)
        kurulu = bool(yol)
        giris_var = _cli_giris_var(bid) if (kurulu and t["tur"] == "cli") else True

    if eski.get("durum") == "kuruluyor":
        durum = "kuruluyor"
        mesaj = eski.get("mesaj") or "İndiriliyor ve kuruluyor…"
    elif kurulu:
        if t["tur"] == "cli" and not giris_var and not t["giris_istege_bagli"]:
            durum = "giris_bekliyor"
            mesaj = "Kurulu; terminalde giriş yapılmalı."
        elif t["tur"] == "cli" and not giris_var and bid in _kurulum_durum["giris_acilan"]:
            durum = "giris_bekliyor"
            mesaj = "Kuruldu; açılan terminalde giriş adımı bekleniyor."
        else:
            durum = "hazir"
            mesaj = eski.get("mesaj") if eski.get("durum") == "hazir" else ""
    else:
        durum = "hata" if eski.get("durum") == "hata" else "eksik"
        mesaj = eski.get("mesaj") if durum == "hata" else ("Kurulu değil; otomatik kurulacak." if t["kur_cmd"] else "Otomatik kaynak bulunamadı.")

    return {
        "id": bid,
        "ad": t["ad"],
        "tur": t["tur"],
        "zorunlu": t["zorunlu"],
        "kaynak": t["kaynak"],
        "kur_var": bool(t["kur_cmd"]),
        "kurulu": kurulu,
        "yol": yol or "",
        "surum": surum,
        "giris_var": giris_var,
        "giris_etiket": t["giris_etiket"],
        "giris_aciklama": t["giris_aciklama"],
        "giris_istege_bagli": t["giris_istege_bagli"],
        "durum": durum,
        "mesaj": mesaj,
        "log": eski.get("log", []),
    }


def bagimlilik_tara(oto_kur=False):
    """Bilgisayardaki tüm bağımlılıkları tarar; oto_kur=True ise eksik seçili olanları arka planda kurmaya başlar."""
    with _kurulum_lock:
        _kurulum_durum["taraniyor"] = True
    try:
        yol_tazele()
        yeni = {}
        for bid in BAGIMLILIK_SIRA:
            with _kurulum_lock:
                eski = _kurulum_durum["maddeler"].get(bid)
            yeni[bid] = _madde_olustur(bid, eski)
        with _kurulum_lock:
            _kurulum_durum["maddeler"] = yeni
            _kurulum_durum["son_tarama"] = time.time()
        _sistem["veri"] = None
    finally:
        with _kurulum_lock:
            _kurulum_durum["taraniyor"] = False

    if oto_kur and os.environ.get("KONSEY_OTO_KUR", "1") != "0":
        tercih = kurulum_tercih_oku()
        if tercih["otomatik_kur"]:
            eksikler = [
                bid for bid in BAGIMLILIK_SIRA
                if bid in tercih["istenen"] and bid not in tercih["atlanan"]
                and not _kurulum_durum["maddeler"][bid]["kurulu"]
                and _kurulum_durum["maddeler"][bid]["kur_var"]
            ]
            if eksikler:
                bagimlilik_kur_baslat(eksikler, otomatik_giris_ac=True)
    return bagimlilik_durum_getir()


def _kurulum_isci_calis(otomatik_giris_ac):
    global _kurulum_surec
    while True:
        with _kurulum_lock:
            if (_kurulum_durdur_bayrak.is_set() or not _kurulum_durum["kuyruk"]
                    or (_kurulum_surec is not None and _kurulum_surec.poll() is None)):
                _kurulum_durum["calisiyor"] = False
                _kurulum_durum["aktif_id"] = ""
                break
            bid = _kurulum_durum["kuyruk"].pop(0)
            _kurulum_durum["aktif_id"] = bid
            if bid in _kurulum_durum["maddeler"]:
                _kurulum_durum["maddeler"][bid]["durum"] = "kuruluyor"
                _kurulum_durum["maddeler"][bid]["mesaj"] = "İndiriliyor ve kuruluyor…"
                _kurulum_durum["maddeler"][bid]["log"] = []
        tanim = _bagimlilik_tanim(bid)
        _kurulum_log_ekle(bid, f"==> {tanim['ad']} indiriliyor ve kuruluyor ({tanim['kaynak']})…")
        hata_mesaj = ""
        basarili = False
        try:
            if bid == "hook":
                _hook_otomatik_kur()
                basarili = True
                _kurulum_log_ekle(bid, "Müdahale hook'u settings.json içine eklendi ✓")
            elif not tanim["kur_cmd"]:
                hata_mesaj = f"{tanim['ad']} için otomatik kurulum aracı bulunamadı ({tanim['kaynak']})."
            else:
                bayrak = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == "nt" else 0
                with _kurulum_lock:
                    if _kurulum_durdur_bayrak.is_set():
                        raise AssertionError("Kurulum iptal edildi.")
                    p = subprocess.Popen(tanim["kur_cmd"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, env=_temiz_env(), creationflags=bayrak)
                    _kurulum_surec = p

                okuma_dur = threading.Event()

                def oku(p=p, bid=bid, dur=okuma_dur):
                    tampon = b""
                    with p.stdout:
                        while not dur.is_set():
                            hazir = _boru_hazir_bayt(p.stdout)
                            if hazir is not None and hazir < 0:
                                break
                            if hazir == 0:
                                dur.wait(0.03)
                                continue
                            blok = p.stdout.read1(65536 if hazir is None else min(hazir, 65536))
                            if not blok:
                                break
                            *satirlar, tampon = (tampon + blok).split(b"\n")
                            for satir in satirlar:
                                _kurulum_log_ekle(bid, satir.decode("utf-8", "replace"))
                            if len(tampon) > 65536:
                                _kurulum_log_ekle(bid, tampon.decode("utf-8", "replace"))
                                tampon = b""
                        if tampon:
                            _kurulum_log_ekle(bid, tampon.decode("utf-8", "replace"))

                okuyucu = threading.Thread(target=oku, daemon=True)
                okuyucu.start()
                try:
                    kod = p.wait(timeout=900)
                except subprocess.TimeoutExpired:
                    if os.name == "nt":
                        _taskkill_denetle(p.pid, p)
                    else:
                        p.kill()
                        p.wait(timeout=5)
                    raise AssertionError("Kurulum 15 dakika içinde tamamlanmadı.")
                finally:
                    okuyucu.join(timeout=3)
                    okuma_dur.set()
                    okuyucu.join(timeout=1)
                with _kurulum_lock:
                    _kurulum_surec = None
                yol_tazele()
                basarili = (not _kurulum_durdur_bayrak.is_set()) and (kod == 0 or bool(cli_bul(bid)))
                if not basarili and not _kurulum_durdur_bayrak.is_set():
                    with _kurulum_lock:
                        son_satir = ((_kurulum_durum["maddeler"].get(bid) or {}).get("log") or [""])[-1]
                    hata_mesaj = f"Kurulum tamamlanamadı (kod {kod}): {son_satir}" if son_satir else f"Kurulum başarısız (kod {kod})"
        except Exception as e:
            hata_mesaj = str(e)
            _kurulum_log_ekle(bid, f"HATA: {hata_mesaj}")
        finally:
            with _kurulum_lock:
                if _kurulum_surec is not None and _kurulum_surec.poll() is not None:
                    _kurulum_surec = None

        yol_tazele()
        _sistem["veri"] = None
        _modeller["veri"] = None

        if _kurulum_durdur_bayrak.is_set():
            with _kurulum_lock:
                if bid in _kurulum_durum["maddeler"]:
                    yasiyor = _kurulum_surec is not None and _kurulum_surec.poll() is None
                    _kurulum_durum["maddeler"][bid]["durum"] = "hata" if yasiyor else "eksik"
                    _kurulum_durum["maddeler"][bid]["mesaj"] = "Kurulum süreci hâlâ çalışıyor." if yasiyor else "Kullanıcı tarafından durduruldu."
            continue

        if basarili:
            if bid in GIRIS_CLILER and otomatik_giris_ac and not _cli_giris_var(bid):
                with _kurulum_lock:
                    if bid in _kurulum_durum["maddeler"]:
                        _kurulum_durum["maddeler"][bid]["mesaj"] = f"{tanim['ad']} kuruldu — giriş için terminal penceresi açıldı."
                try:
                    cli_terminal_ac(bid)
                    _kurulum_log_ekle(bid, f"Giriş için terminal penceresi açıldı ({tanim['giris_etiket']}) ✓")
                except Exception as e:
                    _kurulum_log_ekle(bid, f"Giriş terminali açılamadı: {e}")
            else:
                with _kurulum_lock:
                    if bid in _kurulum_durum["maddeler"]:
                        _kurulum_durum["maddeler"][bid]["mesaj"] = "Kuruldu ✓"
            with _kurulum_lock:
                eski = _kurulum_durum["maddeler"].get(bid)
                _kurulum_durum["maddeler"][bid] = _madde_olustur(bid, {**(eski or {}), "durum": "hazir"})
        else:
            with _kurulum_lock:
                if bid in _kurulum_durum["maddeler"]:
                    _kurulum_durum["maddeler"][bid]["durum"] = "hata"
                    _kurulum_durum["maddeler"][bid]["mesaj"] = hata_mesaj or "Kurulum başarısız."


def bagimlilik_kur_baslat(hedefler=None, otomatik_giris_ac=True):
    """Seçilen veya eksik bağımlılıkları arka plan kuyruğuna ekleyip kurulumu başlatır."""
    global _kurulum_isci
    if not _kurulum_durum["son_tarama"]:
        bagimlilik_tara(oto_kur=False)
    tercih = kurulum_tercih_oku()
    if hedefler is None:
        hedefler = [
            bid for bid in BAGIMLILIK_SIRA
            if bid in tercih["istenen"] and not (_kurulum_durum["maddeler"].get(bid) or {}).get("kurulu")
        ]
    dogrula(isinstance(hedefler, list), "hedefler liste olmalı")
    temiz = [x for x in BAGIMLILIK_SIRA if x in hedefler]
    dogrula(temiz, "kurulacak eksik bağımlılık yok")
    if any(x in ("codex", "opencode") for x in temiz) and "node" not in temiz:
        if not cli_bul("npm") and cli_bul("winget") and "node" in tercih["istenen"]:
            temiz.insert(0, "node")

    with _kurulum_lock:
        dogrula(not (_kurulum_durum["calisiyor"] and _kurulum_durdur_bayrak.is_set()), "Önceki kurulumun durması bekleniyor.")
        dogrula(_kurulum_surec is None or _kurulum_surec.poll() is not None or _kurulum_durum["calisiyor"], "Önceki kurulum süreci hâlâ çalışıyor.")
        _kurulum_durdur_bayrak.clear()
        for bid in temiz:
            if bid not in _kurulum_durum["kuyruk"] and bid != _kurulum_durum["aktif_id"]:
                _kurulum_durum["kuyruk"].append(bid)
        if not _kurulum_durum["calisiyor"]:
            _kurulum_durum["calisiyor"] = True
            _kurulum_isci = threading.Thread(target=_kurulum_isci_calis, args=(bool(otomatik_giris_ac),), daemon=True)
            _kurulum_isci.start()
    return bagimlilik_durum_getir()


def bagimlilik_kur_durdur():
    """Devam eden arka plan bağımlılık kurulumunu ve kuyruğunu durdurur."""
    with _kurulum_lock:
        _kurulum_durdur_bayrak.set()
        _kurulum_durum["kuyruk"].clear()
        p = _kurulum_surec
    if p is not None and p.poll() is None:
        if os.name == "nt":
            _taskkill_denetle(p.pid, p)
        else:
            p.terminate()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired as e:
                raise AssertionError("Kurulum süreci hâlâ çalışıyor.") from e
    _kurulum_log_ekle("sistem", "Kurulum durduruldu.")
    return bagimlilik_durum_getir()


def bagimlilik_durum_getir(yenile=False):
    if yenile:
        if not _kurulum_durum["taraniyor"]:
            threading.Thread(target=bagimlilik_tara, kwargs={"oto_kur": False}, daemon=True).start()
    elif not _kurulum_durum["son_tarama"]:
        bagimlilik_tara(oto_kur=False)

    yol_tazele()
    with _kurulum_lock:
        maddeler_liste = []
        for bid in BAGIMLILIK_SIRA:
            eski = _kurulum_durum["maddeler"].get(bid)
            if not eski:
                continue
            item = dict(eski)
            if item["kurulu"] and item["tur"] == "cli" and item["durum"] != "kuruluyor":
                item["giris_var"] = _cli_giris_var(bid)
                if item["giris_var"]:
                    item["durum"] = "hazir"
                    if "terminal" in (item.get("mesaj") or "").lower():
                        item["mesaj"] = "Giriş tamamlandı ✓"
                    if bid in _kurulum_durum["giris_acilan"]:
                        _kurulum_durum["giris_acilan"].remove(bid)
                elif not item["giris_istege_bagli"] or bid in _kurulum_durum["giris_acilan"]:
                    item["durum"] = "giris_bekliyor"
            elif item["durum"] != "kuruluyor" and bid != "hook":
                yol_yeni = cli_bul(bid)
                if yol_yeni and not item["kurulu"]:
                    item = _madde_olustur(bid, item)
            _kurulum_durum["maddeler"][bid] = item
            maddeler_liste.append({**item, "log": list(item.get("log") or [])})

        tercih = kurulum_tercih_oku()
        eksik_sayisi = sum(1 for m in maddeler_liste if not m["kurulu"] and m["id"] in tercih["istenen"])
        giris_bekleyenler = [m["id"] for m in maddeler_liste if m["durum"] == "giris_bekliyor"]
        return {
            "taraniyor": _kurulum_durum["taraniyor"],
            "calisiyor": _kurulum_durum["calisiyor"],
            "aktif_id": _kurulum_durum["aktif_id"],
            "kuyruk": list(_kurulum_durum["kuyruk"]),
            "son_tarama": _kurulum_durum["son_tarama"],
            "maddeler": maddeler_liste,
            "log": list(_kurulum_durum["log"]),
            "tercih": tercih,
            "eksik_sayisi": eksik_sayisi,
            "giris_bekleyenler": giris_bekleyenler,
            "hazir": any(m["kurulu"] for m in maddeler_liste if m["tur"] == "cli") and all(m["kurulu"] for m in maddeler_liste if m["zorunlu"]),
        }


def _cwd_gecerli(yol):
    if yol and os.path.isdir(yol):
        return yol
    tk = takim_oku().get("klasor", "")
    return tk if tk and os.path.isdir(tk) else str(Path.home())


def _pty_varsayilan_arac():
    aracl = tuple(getattr(terminal_oturum, "ARACLAR", ()) or ())
    return "powershell" if "powershell" in aracl or not aracl else aracl[0]


def _cwd_opsiyonel_veya_hata(cwd):
    """TERM-06: cwd verilmediyse takım klasörü/home'a düşer; AÇIKÇA verilmiş ama diskte olmayan klasör sessizce başka yere çevrilmez."""
    cwd = str(cwd or "").strip()
    if not cwd:
        return _cwd_gecerli("")
    if not os.path.isdir(cwd):
        raise AssertionError(f"Çalışma klasörü bulunamadı: {cwd}")
    return cwd


def _jsonl_cwd(jp):
    try:
        with open(jp, encoding="utf-8", errors="replace") as f:
            for _, l in zip(range(25), f):
                try:
                    c = json.loads(l).get("cwd")
                    if c and os.path.isdir(c):
                        return c
                except ValueError:
                    continue
    except OSError:
        pass
    return ""


def zincir_isle(kartlar):
    """Kartlara `onceki` bağından zincir (köken→kart kimlikleri), tur (kaçıncı halka) ve zincir_son (en yeni halka mı) ekler.
    Silinmiş/pencere dışı önceki kart zinciri orada başlatır; döngü ilk tekrarda kesilir ve döngüdeki kartlar görünür kalır."""
    harita = {k["id"]: k for k in kartlar}
    ardillar = {}
    for k in kartlar:
        if k.get("onceki"):
            ardillar.setdefault(k["onceki"], []).append(k["id"])
    for k in kartlar:
        z, x = [k["id"]], k
        while x.get("onceki") in harita and x["onceki"] not in z:
            x = harita[x["onceki"]]
            z.insert(0, x["id"])
        k["zincir"], k["tur"] = z, len(z)
        k["zincir_son"] = all(s in z for s in ardillar.get(k["id"], []))


def alt_isle(kartlar):
    """zincir_isle'den sonra çağrılır. Üst kartı (`s:<oturum>`) listede olan alt işe `ust`, üst karta `alt` (görünür halkalar) ve `alt_aktif` ekler.
    `s:` kartları ve oturumsuz koşular kök kalır; üst kart yoksa alt iş de kök sayılır. Zincirde alt işe bağlı halka alt işin üstünü devralır."""
    harita = {k["id"]: k for k in kartlar}
    kendi = lambda x: "s:" + x["oturum"] if x.get("oturum") and x["id"] != "s:" + x["oturum"] and "s:" + x["oturum"] in harita else ""
    for k in kartlar:
        k.pop("ust", None)
        if k["id"].startswith("s:"):
            continue
        for z in reversed(k.get("zincir") or [k["id"]]):
            ust = kendi(harita[z]) if z in harita and not z.startswith("s:") else ""
            if ust:
                k["ust"] = ust
                break
    for k in kartlar:  # TAKIM-06: bir koşunun devamı olarak açılan Claude (s:) kartı, açık parent/onceki/root bağıyla o koşunun üst görevine bağlanır
        if not k["id"].startswith("s:"):
            continue
        for bag in (k.get("parent_run_id"), k.get("root_run_id")):  # yalnız açık bağ; eski kayıtlardaki yalın `onceki` s: kartını kök bırakır
            ata = harita.get(bag)
            if not ata or ata is k or ata["id"].startswith("s:"):
                continue  # s:→s: devamları mevcut zincir gösterimiyle kalır
            ust = ata.get("ust") or kendi(ata)
            if ust and ust != k["id"]:
                k["ust"] = ust
                break
    for k in kartlar:
        if k.get("ust") and (k.get("zincir_son", True) or k.get("durum") in AKTIF):
            u = harita[k["ust"]]
            u.setdefault("alt", []).append(k["id"])
            u["alt_aktif"] = u.get("alt_aktif", 0) + (k.get("durum") in AKTIF)
            u["alt_hata"] = u.get("alt_hata", 0) + (k.get("durum") == "hata")


def _kayit_cwd(yol):
    return {"ham_cwd": yol or "", "cwd": yol if yol and os.path.isdir(yol) else ""}


def kayit_bul(item_id):
    item_id = str(item_id or "").strip()
    if item_id.startswith("s:"):
        sid = item_id[2:]
        dogrula(re.match(r"^[\w\-]{1,80}$", sid), "geçersiz oturum kimliği")
        b = baslatilanlar().get(sid)
        yollar = glob.glob(str(PROJ / "*" / f"{cli_oturum(sid, b)}.jsonl"))
        dogrula(b or yollar, "kayıt bulunamadı")
        jp = yollar[0] if yollar else None
        ev = olaylar(kuyruk(jp), 20) if jp else []
        if not ev and b:
            lp = KOK / f"baslatilan-{sid}.log"
            satirlar = [s for s in kuyruk(lp, 30_000) if s.strip()][-20:] if lp.exists() else []
            ev = [{"ts": "", "tur": "log", "metin": s[:300]} for s in satirlar]
        return {
            "uye": "Kontrolcü",
            "arac": "claude",
            "model": (b.get("model") if b else None) or "ana oturum",
            "efor": (b.get("efor") if b else "") or "",
            "canli": bool(b and b.get("canli")),
            "salt_oku": bool(b and (b.get("salt_oku") or b.get("mod") == "danisma")),
            "oturum": sid,
            **_kayit_cwd(b.get("klasor") if b else (_jsonl_cwd(jp) if jp else "")),
            "gorev": (b.get("gorev") if b else None) or (ilk_gorev(jp) if jp else ""),
            "olaylar": ev,
        }
    if item_id.startswith("c:"):
        stem = item_id[2:]
        dogrula(re.match(r"^[\w\-]{1,80}$", stem), "geçersiz alt ajan kimliği")
        yollar = glob.glob(str(PROJ / "*" / "*" / "subagents" / f"{stem}.meta.json"))
        dogrula(yollar, "kayıt bulunamadı")
        mp = Path(yollar[0])
        jp = mp.with_name(stem + ".jsonl")
        dogrula(jp.exists(), "kayıt bulunamadı")
        m = json.loads(oku_atomik(mp))
        oturum = mp.parents[1].name
        ana = mp.parents[2] / (oturum + ".jsonl")
        return {
            "uye": m.get("description", "alt ajan"),
            "arac": "claude",
            "model": m.get("model") or m.get("pickedEffortModel") or "?",
            "salt_oku": False,
            "oturum": oturum,
            **_kayit_cwd(_jsonl_cwd(jp) or (_jsonl_cwd(ana) if ana.exists() else "")),
            "gorev": ilk_gorev(jp),
            "olaylar": olaylar(kuyruk(jp), 20),
        }
    dogrula(re.match(r"^[\w\-]{1,80}$", item_id), "geçersiz kayıt kimliği")
    mp = RUNS / item_id / "meta.json"
    dogrula(mp.exists(), "kayıt bulunamadı")
    m = json.loads(oku_atomik(mp))
    log = mp.parent / "out.log"
    satirlar = [s for s in kuyruk(log, 30_000) if s.strip()][-20:] if log.exists() else []
    return {
        "uye": m.get("uye", "ajan"),
        "arac": m.get("arac", "?"),
        "model": m.get("model", "?"),
        "efor": m.get("efor", ""),
        "oturum": m.get("oturum", ""),
        "rol": m.get("rol") if m.get("rol") in ROLLER else "yan",
        "canli": bool(m.get("canli")),
        "salt_oku": bool(m.get("salt_oku")) or (m.get("rol") in SALT_OKU_ROLLER),
        **_kayit_cwd(m.get("cwd", "")),
        "gorev": m.get("gorev", ""),
        "olaylar": [{"ts": "", "tur": "log", "metin": s[:300]} for s in satirlar],
    }


def _sunucu_basla():
    try:
        return surec_baslangici(os.getpid()) or 0
    except OSError:
        return 0


def _kos_baslat(uye_ad, gorev, arac, model, cwd, rol="yan", oturum="", salt_oku=False, efor="", ek_izin=None, onceki="", canli=False, parent_run_id="", root_run_id="", uye_id="", takim_anlik=None, konusma="", ozgun_gorev=None, ekler=None, tur_mesaji=None):
    efor = efor_dogrula(arac, efor)
    canli = bool(canli) and arac == "codex"
    konusma = str(konusma or "") if arac in ("agy", "codex") and re.match(r"^[\w\-]{8,80}$", str(konusma or "")) else ""
    etkin_salt_oku = bool(salt_oku) or (rol in SALT_OKU_ROLLER)
    safe_ad = re.sub(r"[^\w.\-:]", "-", str(uye_ad or arac))[:30] or arac
    run_id = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}-{arac}"
    rdir = RUNS / run_id
    rdir.mkdir(parents=True, exist_ok=True)
    gorev_dosya = rdir / "gorev.txt"
    gorev_dosya.write_text(gorev, encoding="utf-8")
    meta0 = {
        "id": run_id, "uye": str(uye_ad or safe_ad), "rol": rol, "arac": arac, "model": model,
        "gorev": gorev, "cwd": cwd, "oturum": oturum, "efor": efor,
        "basla": time.time(), "durum": "calisiyor", "salt_oku": etkin_salt_oku, **({"onceki": onceki} if onceki else {}),
        **({"canli": True, "sunucu_pid": os.getpid(), "sunucu_basla": _sunucu_basla()} if canli else {}),
        "root_run_id": root_run_id or run_id,
        **({"previous_run_id": onceki, "parent_run_id": parent_run_id or onceki} if onceki else ({"parent_run_id": parent_run_id} if parent_run_id else {})),
        "takim_anlik": takim_anlik if takim_anlik is not None else takim_anlik_al(),
        **({"uye_id": str(uye_id)} if uye_id else {}),
    }
    meta0.update(_tur_alanlari(gorev, arac, model, ozgun_gorev, ekler, tur_mesaji, onceki))
    yaz_atomik(rdir / "meta.json", json.dumps(meta0, ensure_ascii=False, indent=1))
    if canli:
        try:
            dogrula(os.path.isdir(cwd), "çalışma klasörü yok")
            if konusma:  # aynı thread sürer; alınamazsa (app-server yeniden başlamış, tur sürüyor, thread/resume reddi) yeni thread
                try:
                    codex_canli.baslat_tur(run_id, ROL_ONEK.get(rol, "") + gorev, model, cwd, efor, etkin_salt_oku, devral=konusma)
                    return {"id": run_id, "oturum": oturum}
                except codex_canli.CanliHata:
                    pass
            codex_canli.baslat_tur(run_id, ROL_ONEK.get(rol, "") + gorev, model, cwd, efor, etkin_salt_oku)
            return {"id": run_id, "oturum": oturum}
        except (codex_canli.CanliHata, AssertionError, OSError, ValueError, KeyError) as e:
            neden = f"Codex canlı oturumu başlatılamadı: {e}"
            (rdir / "canli-not.txt").write_text(neden, encoding="utf-8")
            meta0.update(durum="hata", bitis=time.time(), kod=1, onay_bekleyen=[])
            yaz_atomik(rdir / "meta.json", json.dumps(meta0, ensure_ascii=False, indent=1))
            raise AssertionError(neden) from e
    env = {ek: ev for ek, ev in os.environ.items() if not ek.startswith(("CLAUDE_CODE", "CLAUDECODE"))}
    if oturum:
        env["KONSEY_OTURUM"] = oturum
    cmd = [sys.executable, str(Path(__file__).with_name("kos.py")), safe_ad, str(gorev_dosya),
           "--cwd", cwd, "--arac", arac, "--model", model, "--run-id", run_id, "--rol", rol]
    if efor:
        cmd += ["--efor", efor]
    if onceki:  # kos.py meta.json'u baştan yazar; bağ kaybolmasın
        cmd += ["--onceki", onceki]
    if uye_id:
        cmd += ["--uye-id", str(uye_id)]
    if konusma:  # kos.py yeni sohbet açmak yerine bunu sürdürür ve kimliği meta'ya yazar
        cmd += ["--konusma", konusma]
    yaz_atomik(rdir / "takim-anlik.json", json.dumps(meta0["takim_anlik"], ensure_ascii=False))
    cmd += ["--takim-anlik", str(rdir / "takim-anlik.json")]  # kos.py bunu meta'ya taşır (eski kos.py bilinmeyen bayrağı yok sayar)
    if ek_izin:
        yaz_atomik(rdir / "izin-ek.json", json.dumps(ek_izin, ensure_ascii=False))
        cmd += ["--izin-ek", str(rdir / "izin-ek.json")]
    if arac == "codex" and etkin_salt_oku:
        cmd.append("--salt-oku")
    bayrak = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == "nt" else 0
    subprocess.Popen(
        cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=bayrak,
    )
    return {"id": run_id, "oturum": oturum}


def _asil_gorev(gorev):
    """İç içe geçmiş 'Önceki model/oturum' veya 'Bu, süren bir sohbet' sarmalayıcılarından asıl görevi çıkarır."""
    g = str(gorev or "").strip()
    for _ in range(12):
        if g.startswith("Önceki model/oturum (") and "\n=== ASIL GÖREV ===\n" in g:
            g = g.partition("\n=== ASIL GÖREV ===\n")[2]
            for kes in ("\n\n=== SOHBET GEÇMİŞİ", "\n\n=== ÖNCEKİ ADIMLARIN SON ÖZETİ ===", "\n\n=== KULLANICI EK NOTU ===", "\n\nUYARI: Bu görev SALT-OKUNUR", "\n\nYapılmış işleri tekrarlama;"):
                if kes in g:
                    g = g.partition(kes)[0]
            g = g.strip()
        elif g.startswith("Bu, süren bir sohbet") and "\n=== ÖNCEKİ GÖREV ===\n" in g:
            g = g.partition("\n=== ÖNCEKİ GÖREV ===\n")[2]
            for kes in ("\n\n=== SOHBET GEÇMİŞİ", "\n\n=== SENİN ÖNCEKİ ÇIKTIN", "\n\n=== KULLANICININ YENİ MESAJI ==="):
                if kes in g:
                    g = g.partition(kes)[0]
            g = g.strip()
        else:
            break
    return g


def _tur_mesaji(gorev):
    """Bir turun kartındaki istemden kullanıcının o turda yazdığı kısmı çıkarır (sarmalayıcı metni atılır)."""
    g = str(gorev or "").strip()
    if "=== KULLANICININ YENİ MESAJI ===\n" in g:
        return g.rpartition("=== KULLANICININ YENİ MESAJI ===\n")[2].partition("\n=== KORUNAN EKLER ===")[0].strip()
    if g.startswith("Önceki model/oturum ("):
        not_ = g.partition("=== KULLANICI EK NOTU ===\n")[2]
        for kes in ("\n\nUYARI: Bu görev SALT-OKUNUR", "\n\nYapılmış işleri tekrarlama;", "\n=== KORUNAN EKLER ==="):
            not_ = not_.partition(kes)[0]
        return not_.strip()
    return g if not g.startswith("Bu, süren bir sohbet") else ""


def _tur_yaniti(kid, kayit, ust=None):
    """Bir turun son yanıtı: koşu kartında kayıtlı/ayıklanmış çıktı; Claude kartında kendi zaman penceresindeki son 'dedi'."""
    try:
        if kayit.get("son_yanit"):
            return str(kayit["son_yanit"])
        if kid.startswith("s:"):
            yollar = glob.glob(str(PROJ / "*" / f"{cli_oturum(kid[2:], kayit)}.jsonl"))
            if not yollar:
                return ""
            satirlar = pencere_satirlari(kuyruk(yollar[0]), (kayit.get("basla") or 0) - 2, ust)
            dedi = [o["metin"] for o in olaylar(satirlar, 60) if o["tur"] == "dedi"]
            return dedi[-1] if dedi else ""
        log = RUNS / kid / "out.log"
        return (cli_metin_ayikla(kayit.get("arac", ""), "\n".join(kuyruk(log, 160_000)), kayit.get("durum", "")) or "") if log.exists() else ""
    except (OSError, ValueError):
        return ""


def _ek_kayitlari(ekler):
    sonuc = {}
    for ek in ekler or []:
        e = ek if isinstance(ek, dict) else {"yol": ek}
        if isinstance(e.get("yol"), str) and e["yol"]:
            sonuc[e["yol"]] = e
    return list(sonuc.values())


def _zincir_ekleri(item_id):
    yollar = []
    for _, k in reversed(_zincir_kayitlari(item_id)):
        yollar.extend(e["yol"] for e in _ek_kayitlari(k.get("ekler")))
        for t in k.get("turlar") or []:
            yollar.extend(e["yol"] for e in _ek_kayitlari(t.get("ekler")))
    return list(dict.fromkeys(yollar))


def _tur_alanlari(gorev, arac, model, ozgun_gorev=None, ekler=None, tur_mesaji=None, onceki=""):
    yeni = _ek_kayitlari(ekler)
    tum = _ek_kayitlari([*_zincir_ekleri(onceki), *yeni]) if onceki else yeni
    return {"ozgun_gorev": _asil_gorev(gorev) if ozgun_gorev is None else ozgun_gorev,
            "ekler": tum, "turlar": [{"kullanici": _tur_mesaji(gorev) if tur_mesaji is None else tur_mesaji,
            "ekler": [e["yol"] for e in yeni], "yanit": "", "arac": arac, "model": model or "", "ts": time.time()}]}


def _claude_jsonl_turlar(satirlar):
    turlar = []
    for satir in satirlar:
        try:
            m = json.loads(satir) if isinstance(satir, str) else satir
            c = m.get("message", {}).get("content", "")
            metin = c if isinstance(c, str) else "\n".join(b.get("text", "") for b in c if b.get("type") == "text")
            if not metin:
                continue
            if m.get("type") == "user":
                turlar.append({"kullanici": _tur_mesaji(metin), "yanit": "", "ekler": [], "arac": "claude"})
            elif m.get("type") == "assistant" and turlar:
                turlar[-1]["yanit"] = "\n".join(filter(None, [turlar[-1]["yanit"], metin]))
        except (ValueError, TypeError, AttributeError):
            continue
    return turlar


def sohbet_gecmisi(item_id, butce=9000, yanit_sinir=1500):
    """Zincirdeki her turun kullanıcı mesajı + yanıtı, eskiden yeniye; bütçe aşılırsa en eski turlar düşer (son tur tam kalır).
    Araç/model değişince yeni oturum önceki konuşmayı bilsin diye (aynı araçta kendi oturumu zaten sürer)."""
    zincir = list(reversed(_zincir_kayitlari(item_id)))
    turlar = []
    for i, (kid, kayit) in enumerate(zincir):
        ust = None
        if kid.startswith("s:") and i + 1 < len(zincir) and zincir[i + 1][0].startswith("s:"):
            ust = zincir[i + 1][1].get("basla")
        tur = kayit.get("turlar")
        if not tur and kid.startswith("s:"):
            yollar = glob.glob(str(PROJ / "*" / f"{cli_oturum(kid[2:], kayit)}.jsonl"))
            if yollar:
                tur = _claude_jsonl_turlar(pencere_satirlari(kuyruk(yollar[0]), (kayit.get("basla") or 0)-2, ust))
        if not tur:
            tur = [{"kullanici": _tur_mesaji(kayit.get("gorev")), "yanit": _tur_yaniti(kid, kayit, ust), "ekler": [e["yol"] for e in _ek_kayitlari(kayit.get("ekler"))]}]
        elif not tur[-1].get("yanit"):
            tur = [*tur[:-1], {**tur[-1], "yanit": _tur_yaniti(kid, kayit, ust)}]
        for t in tur:
            turlar.append({"arac": kayit.get("arac", "?"), "model": kayit.get("model", "?"), **t})
    if len(turlar) <= 1:
        return ""
    for sinir in (yanit_sinir, min(400, yanit_sinir), min(150, yanit_sinir), 0):
        bloklar = []
        for i, t in enumerate(turlar):
            blok = [f"[Tur {i+1} · {t.get('arac')}:{t.get('model')}]", "Kullanıcı: " + t.get("kullanici", "")]
            if t.get("ekler"):
                blok.append("Ekler: " + ", ".join(t["ekler"]))
            y = t.get("yanit", "")
            if i < len(turlar)-1 and y and sinir:
                blok.append("Yanıt: " + y[:sinir] + (" …" if len(y)>sinir else ""))
            bloklar.append("\n".join(blok))
        gecmis = "\n\n".join(bloklar)
        if len(gecmis) <= butce:
            return gecmis
    return gecmis[:max(0, butce-14)] + "[kısaltıldı]" if butce >= 14 else ""


def _korunan_ekler(item_id, ekler):
    yollar = list(dict.fromkeys([*_zincir_ekleri(item_id), *[e["yol"] for e in _ek_kayitlari(ekler)]]))
    return "\n=== KORUNAN EKLER ===\n" + "\n".join(yollar) if yollar else ""


def _claude_onceki_turu_kaydet(sid, b):
    cli = cli_oturum(sid, b)
    yollar = glob.glob(str(PROJ / "*" / f"{cli}.jsonl"))
    if not yollar:
        return
    eski = _claude_jsonl_turlar(pencere_satirlari(kuyruk(yollar[0]), (b.get("basla") or 0)-2, None))
    if not eski:
        return
    turlar = b.get("turlar")
    if not isinstance(turlar, list) or not turlar or not all(isinstance(t, dict) for t in turlar):
        turlar = eski
    if not turlar[-1].get("yanit"):
        turlar[-1]["yanit"] = eski[-1].get("yanit", "")[:24000]
    for t in turlar:
        t.setdefault("model", b.get("model", ""))
        t.setdefault("ts", b.get("basla", 0))
    claude_canli.kayit_guncelle(sid, turlar=turlar, son_yanit=turlar[-1].get("yanit", ""))


def _devam_butcesi(parcalar, gorev, item_id):
    istem = "\n".join(parcalar)
    if len(istem) > TOPLAM_ISTEM_SINIR:
        for i, parca in enumerate(parcalar):
            if parca.startswith("\n=== SOHBET GEÇMİŞİ"):
                baslik, _, gecmis = parca[1:].partition("\n")
                parcalar[i] = "\n" + baslik + "\n" + sohbet_gecmisi(item_id, max(0, len(gecmis)-(len(istem)-TOPLAM_ISTEM_SINIR)), 150)
        istem = "\n".join(parcalar)
    if len(istem) > TOPLAM_ISTEM_SINIR:
        notu = "[kısaltıldı]"
        for i, parca in enumerate(parcalar):
            if parca.startswith(("\n=== ÖNCEKİ ADIMLARIN SON ÖZETİ ===", "\n=== SENİN ÖNCEKİ ÇIKTIN")):
                hedef = len(parca) - (len(istem) - TOPLAM_ISTEM_SINIR)
                parcalar[i] = parca[:max(0, hedef - len(notu))] + notu
                istem = "\n".join(parcalar)
                if len(istem) <= TOPLAM_ISTEM_SINIR:
                    break
    if len(istem) > TOPLAM_ISTEM_SINIR and gorev:
        fazla = len(istem)-TOPLAM_ISTEM_SINIR
        istem = istem.replace(gorev, gorev[:max(0,len(gorev)-fazla-14)]+"[kısaltıldı]", 1)
    _istem_butce_kontrol(istem)
    return istem


def devam_et(item_id, arac, model, ek_not="", efor="", ek_izin=None, ekler=None, md_cevir=True):
    dogrula(arac in ARACLAR, "geçersiz araç")
    efor = efor_dogrula(arac, efor)
    model = str(model or "").strip()
    dogrula(MODEL_ID.match(model), "geçersiz model kimliği")
    ek_not = str(ek_not or "").strip()
    dogrula(len(ek_not) <= MESAJ_SINIR, f"mesaj çok uzun ({len(ek_not)}/{MESAJ_SINIR} karakter)")
    if ekler:  # model değiştirirken eklenen dosyalar da yeni modele gitsin (eskiden yok sayılıyordu)
        ek_not = ekleri_birlestir(ek_not, ekler, md_cevir=bool(md_cevir), dosya_butce=4000, toplam_butce=8000)
    k = kayit_bul(item_id)
    dogrula(k.get("cwd") and os.path.isdir(k["cwd"]), f"Özgün çalışma klasörü bulunamadı: {k.get('ham_cwd') or '(kayıtsız)'}")
    salt_oku = bool(k.get("salt_oku"))
    onceki = str(item_id).strip()  # yeni kart eski kartın devamı: panel ikisini tek zincirde gösterir
    parent_id, root_id = _bag_bul(onceki)
    kayit = dict(_zincir_kayitlari(onceki)).get(onceki, k)
    gorev = kayit.get("ozgun_gorev") or _asil_gorev(k["gorev"])
    ozet = _tur_yaniti(onceki, kayit)[:4000] or "\n".join(o["metin"] for o in k["olaylar"] if o.get("tur") in ("dedi", "hata"))[-1500:]
    parcalar = [
        f"Önceki model/oturum ({k['arac']}:{k['model']}) yarıda kaldı veya değiştirildi. Göreve kaldığın yerden devam et.",
        f"Çalışma klasörü: {k['cwd']}",
        f"\n=== ASIL GÖREV ===\n{gorev or '(görev metni yok)'}",
    ]
    gecmis = sohbet_gecmisi(onceki)
    if gecmis:
        parcalar.append(f"\n=== SOHBET GEÇMİŞİ (önceki turlar; kullanıcı ve yanıtlar) ===\n{gecmis}")
    if ozet:
        parcalar.append(f"\n=== ÖNCEKİ ADIMLARIN SON ÖZETİ ===\n{ozet}")
    if ek_not:
        parcalar.append(f"\n=== KULLANICI EK NOTU ===\n{ek_not}")
    if salt_oku:
        parcalar.append("\nUYARI: Bu görev SALT-OKUNUR (danışma) modundadır; dosya değiştirme, yazma ya da silme yapma.")
    parcalar.append("\nYapılmış işleri tekrarlama; eksikleri tamamla ve sonucu bildir.")
    korunan = _korunan_ekler(item_id, ekler)
    if korunan:
        parcalar.append(korunan)
    devam_gorev = _devam_butcesi(parcalar, gorev, item_id)
    if arac == "claude":
        sid = konsey_baslat(devam_gorev, "danisma" if salt_oku else "is", k["cwd"], model=model, ham_istem=True, efor=efor, onceki=onceki,
                            canli=bool(k.get("canli")), salt_oku=salt_oku, parent_run_id=parent_id, root_run_id=root_id,
                            ozgun_gorev=gorev, ekler=ekler, tur_mesaji=ek_not, resume_oturum=sohbet_kimligi(onceki, "claude", k["cwd"]))
        return {"id": "s:" + sid, "oturum": sid}
    if arac in ("agy", "codex") and arac == k.get("arac") and not onceki.startswith(("s:", "c:")):
        onceki_izin_dosya = RUNS / onceki / "izin-ek.json"
        if onceki_izin_dosya.exists():
            try:
                eski_izin = json.loads(onceki_izin_dosya.read_text(encoding="utf-8"))
                kalip = CODEX_MCP_KURAL if arac == "codex" else AGY_KURAL
                if isinstance(eski_izin, list):
                    gecmis = [x for x in eski_izin if isinstance(x, str) and kalip.match(x) and len(x) <= 4000]
                    ek_izin = list(dict.fromkeys([*gecmis, *(ek_izin or [])]))[:24]
            except (OSError, ValueError):
                pass
    canli_cx = bool(k.get("canli")) and arac == "codex"
    return _kos_baslat(k["uye"], devam_gorev, arac, model, k["cwd"], rol=k.get("rol", "yan"), oturum=k["oturum"], salt_oku=salt_oku, efor=efor, ek_izin=ek_izin, onceki=onceki, canli=canli_cx,
                      parent_run_id=parent_id, root_run_id=root_id, ozgun_gorev=gorev, ekler=ekler, tur_mesaji=ek_not,
                      konusma=sohbet_kimligi(onceki, arac, k["cwd"], canli_cx) if arac in ("agy", "codex") and not (canli_cx and model != k.get("model")) else "")


def agy_kalici_izin_ekle(kurallar, yol=None):
    """Kullanıcının onayladığı kuralları ~/.gemini/antigravity-cli/settings.json permissions.allow listesine ekler."""
    yol = Path(yol) if yol else (Path.home() / ".gemini" / "antigravity-cli" / "settings.json")
    ham = None
    d = {}
    if yol.exists():
        try:
            ham = yol.read_bytes().decode("utf-8")
            d = json.loads(ham)
        except (OSError, ValueError):
            d = None
        dogrula(isinstance(d, dict), "Agy settings.json okunamadı veya bozuk JSON; üzerine yazılmadı")
    perms = d.setdefault("permissions", {})
    if not isinstance(perms, dict):
        perms = d["permissions"] = {}
    allow = perms.setdefault("allow", [])
    if not isinstance(allow, list):
        allow = perms["allow"] = []
    eklenen = []
    for k in kurallar:
        if k not in allow:
            allow.append(k)
            eklenen.append(k)
    if eklenen:
        yol.parent.mkdir(parents=True, exist_ok=True)
        if ham is not None:  # yaz_atomik metin alır; ham içerik UTF-8 metin olarak yedeklenir
            yaz_atomik(yol.with_suffix(".json.bak"), ham)
        yaz_atomik(yol, json.dumps(d, ensure_ascii=False, indent=2) + "\n")
    return eklenen


def agy_kalici_izin_geri_al(eklenen, yol=None):
    """agy_kalici_izin_ekle'nin gerçekten eklediği kuralları permissions.allow'dan çıkarır."""
    yol = Path(yol) if yol else (Path.home() / ".gemini" / "antigravity-cli" / "settings.json")
    if not eklenen or not yol.exists():
        return
    d = json.loads(yol.read_text(encoding="utf-8"))
    d["permissions"]["allow"] = [k for k in d["permissions"]["allow"] if k not in eklenen]
    yaz_atomik(yol, json.dumps(d, ensure_ascii=False, indent=2) + "\n")


def izin_ver(item_id, secimler, kalici=False):
    """Agy'nin (dosya/komut/MCP) ya da Codex'in (MCP) reddedilen araç çağrısı için kullanıcının seçtiği kuralları yeni koşuya ekleyip görevi yeniden başlatır.
    Kalıcı ekleme yalnız Agy dosya/komut kurallarına; MCP yalnız o koşu için. Kurallar istemciden değil, kos.py'nin kaydettiği meta.izin_bekleyen listesinden sıra numarasıyla alınır."""
    item_id = str(item_id or "")
    dogrula(re.match(r"^[\w\-]{1,80}$", item_id), "geçersiz kayıt kimliği")
    with _izin_kilit:
        mp = RUNS / item_id / "meta.json"
        m = json.loads(oku_atomik(mp))
        arac = m.get("arac")
        dogrula(arac in ("agy", "codex") and m.get("durum") == "hata", "yalnız hata veren Agy/Codex kartları için")
        dogrula(not m.get("izin_verildi"), "bu kart için izin zaten verildi")
        bekleyen = m.get("izin_bekleyen") or []
        secimler = sorted({int(i) for i in (secimler or [])})
        dogrula(secimler and all(0 <= i < len(bekleyen) for i in secimler), "izin seçilmedi")
        kurallar = [bekleyen[i]["kural"] for i in secimler]
        kalip = CODEX_MCP_KURAL if arac == "codex" else AGY_KURAL  # depolanmış kural da yeniden doğrulanır
        dogrula(all(isinstance(k, str) and kalip.match(k) for k in kurallar), "geçersiz kural")
        dogrula(not kalici or (arac == "agy" and not any(k.startswith("mcp(") for k in kurallar)), "kalıcı izin yalnız Agy dosya/komut için; MCP yalnız bu koşu için verilir")
        dogrula(arac != "agy" or (m.get("izin_dogrulandi") is True and bool(m.get("agy_konusma_id"))), "Agy konuşma kimliği doğrulanamadığı için otomatik izin verilmiyor")
        eklenen_kalici = agy_kalici_izin_ekle(kurallar) if kalici else []
        not_ek = "İzin verildi (kalıcı): " if kalici else "İzin verildi (yalnız bu koşu için): "
        m["izin_verildi"] = True  # başlatmadan ÖNCE yazılır; başlatma patlarsa geri alınır
        yaz_atomik(mp, json.dumps(m, ensure_ascii=False, indent=1))
        try:
            r = devam_et(item_id, arac, m["model"], not_ek + "; ".join(kurallar) + ". Reddedilen işlemi şimdi yapabilirsin.",
                         efor=m.get("efor") or "", ek_izin=kurallar)
        except BaseException:
            m.pop("izin_verildi", None)
            yaz_atomik(mp, json.dumps(m, ensure_ascii=False, indent=1))
            if eklenen_kalici:
                agy_kalici_izin_geri_al(eklenen_kalici)
            raise
        return {**r, "kurallar": kurallar, "kalici": bool(kalici)}


TERMINAL_LOG = KOK / "terminal.log"
CWD_ISARET = "__KONSEY_CWD__"
# shortcut: yalnız bilinen biçimler maskelenir (Bearer, token/parola/anahtar=, sk-…); başka gizli değerler log'a girebilir, terminale parola yazma.
SIR_DEGER = re.compile(r"(?i)(bearer\s+|(?:token|password|parola|secret|api[_-]?key)\s*[=:]\s*|\bsk-)[^\s'\"]+")


TERMINAL_ARACLAR = ("claude", "codex", "agy", "opencode", "powershell")
# Sesli konuşma/dikte yalnız etkileşimli (TUI) oturumda çalışır; panelin başsız koşuları mikrofon kullanamaz. Sürüme/plana göre değişir.
SES_IPUCU = {"claude": "Sesli dikte: /voice yaz (sürümüne/planına göre değişir)",
             "codex": "Sesli konuşma: /voice yaz (sürümüne göre değişir)",
             "agy": "Sesli konuşma: /voice live · dikte: /voice dictate ya da /record (sürümüne göre değişir)"}


def gercek_terminal_ac(arac, cwd, sesli=False):
    """Gerçek (etkileşimli) bir PowerShell penceresi açar. claude/codex/agy/opencode seçilirse içinde o CLI başlar; slash komutları (/model, /plan…) orada çalışır.
    Acil durum terminali tek seferlik komut çalıştırır (etkileşimsiz); slash komutları için bu pencere gerekir.
    sesli=True: yalnız claude/codex/agy; CLI başlamadan önce ses/dikte komutunu hatırlatan bir satır yazılır (CLI'ya tuş gönderilmez)."""
    arac = str(arac or "").strip().lower()
    dogrula(arac in TERMINAL_ARACLAR, "geçersiz araç")
    dogrula(not sesli or arac in SES_IPUCU, "bu CLI'da sesli özellik yok")
    klasor = _cwd_opsiyonel_veya_hata(cwd)
    yol_tazele()
    exe = None
    if arac != "powershell":
        exe = cli_bul(arac)
        dogrula(exe, f"{arac} kurulu değil; önce kurulumu tamamla")
    KOK.mkdir(exist_ok=True)
    ps_q = terminal_oturum.ps_tirnak
    ek_yollar = ";".join(str(d) for d in bilinen_cli_klasorleri() if d.is_dir())
    satirlar = ["[Console]::OutputEncoding = [System.Text.Encoding]::UTF8",
                f"$Host.UI.RawUI.WindowTitle = {ps_q('Konsey :: ' + arac)}"]
    if ek_yollar:
        satirlar.append(f"$env:Path = {ps_q(ek_yollar)} + ';' + $env:Path")
    satirlar.append(f"Set-Location -LiteralPath {ps_q(klasor)}")
    if exe:
        if sesli:
            satirlar.append(f"Write-Host {ps_q(SES_IPUCU[arac])} -ForegroundColor Yellow")
        satirlar += [f"Write-Host {ps_q(arac + ' açılıyor. Komut listesi için / yaz; çıkmak için /exit (sonra pencereyi kapatabilirsin).')} -ForegroundColor DarkGray",
                     f"& {ps_q(exe)}"]
    else:
        satirlar.append(f"Write-Host {ps_q('Konsey PowerShell: ' + klasor)} -ForegroundColor DarkGray")
    ps_yol = KOK / f"terminal-{arac}.ps1"
    ps_yol.write_text("\r\n".join(satirlar) + "\r\n", encoding="utf-8-sig")
    subprocess.Popen([shutil.which("powershell") or "powershell.exe", "-NoExit", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_yol)],
                     cwd=klasor, env=_temiz_env(), creationflags=subprocess.CREATE_NEW_CONSOLE if os.name == "nt" else 0)
    return {"tamam": True, "arac": arac, "klasor": klasor}


ARKAPLAN_SINIR = 8      # TERM-04: arka planda boru tutan komutlardan en çok bu kadar okuyucu iş parçacığı/boru açık kalır
ARKAPLAN_OMUR = 600     # sn: bundan eski kayıtların borusu kapatılır
_arkaplan = []
_arkaplan_kilit = threading.Lock()


def _arkaplan_temizle(yeni=None, hepsi=False):
    """Biten/eski/limiti aşan kayıtlara durdurma işareti verir; okuyucu iş parçacığı kendi borusunu kapatıp çıkar (okurken dışarıdan kapatma kilitlenmesi yok)."""
    simdi = time.time()
    with _arkaplan_kilit:
        kalan = []
        for k in _arkaplan:
            if hepsi or not k["okuyucu"].is_alive() or simdi - k["zaman"] > ARKAPLAN_OMUR:
                k["dur"].set()
            else:
                kalan.append(k)
        if yeni:
            kalan.append(yeni)
        while len(kalan) > ARKAPLAN_SINIR:
            kalan.pop(0)["dur"].set()
        _arkaplan[:] = kalan
        return len(kalan)


def _boru_hazir_bayt(f):
    """Windows: borudan hemen okunabilecek bayt (0 = yok, -1 = boru kapandı/kırıldı). Windows dışı: None (engelleyen okuma)."""
    if os.name != "nt":
        return None
    try:
        import ctypes, msvcrt
        from ctypes import wintypes
        mevcut = wintypes.DWORD(0)
        ok = ctypes.windll.kernel32.PeekNamedPipe(ctypes.c_void_p(msvcrt.get_osfhandle(f.fileno())), None, 0, None, ctypes.byref(mevcut), None)
        return mevcut.value if ok else -1
    except (OSError, ValueError, AttributeError):
        return -1


def _terminal_program_adi(komut):
    m = re.match(r"""^\s*[&.]?\s*("[^"]+"|'[^']+'|\S+)""", komut)
    tok = (m.group(1) if m else "").strip("\"'")
    if not tok or tok.startswith("$") or "=" in tok:  # atama/ifade: ilk sözcük bir sır taşıyabilir
        return "(ifade)"
    return _gizli_maskele_metin(os.path.basename(tok.replace("\\", "/")))[:60]


def _terminal_logla(cwd, komut, sure, kod):
    """TERM-05: varsayılan yalnız meta (ts, cwd, program, sure, kod). Tam komut yalnız KONSEY_TERMINAL_TAM_LOG=1 iken, genişletilmiş sır maskesiyle."""
    KOK.mkdir(exist_ok=True)
    kayit = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "cwd": cwd, "program": _terminal_program_adi(komut), "sure": sure, "kod": kod}
    if os.environ.get("KONSEY_TERMINAL_TAM_LOG") == "1":
        satir = _gizli_maskele_metin(SIR_DEGER.sub(r"\1***", " ".join(komut.split())))
        kayit["komut"] = satir[:300] + ("…" if len(satir) > 300 else "")
    if TERMINAL_LOG.exists() and TERMINAL_LOG.stat().st_size > 1_000_000:  # sınırsız büyümesin: eskisi .1'e geçer
        TERMINAL_LOG.replace(TERMINAL_LOG.with_name("terminal.log.1"))
    with open(TERMINAL_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(kayit, ensure_ascii=False) + "\n")


def terminal_calistir(komut, cwd, sure=60):
    """Acil durum terminali: komutu PowerShell'de bir kez çalıştırır (etkileşimsiz), çıktıyı ve yeni klasörü döndürür.
    shortcut: gerçek bir PTY değil; vim/ssh gibi etkileşimli programlar çalışmaz, upgrade gerekirse pywinpty/xterm.js."""
    komut = str(komut or "").strip()
    dogrula(komut and len(komut) <= 4000, "komut boş ya da çok uzun")
    cwd = _cwd_opsiyonel_veya_hata(cwd)
    sure = max(1, min(int(sure or 60), 300))
    KOK.mkdir(exist_ok=True)
    betik = ("$ProgressPreference='SilentlyContinue'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; "
             f"Set-Location -LiteralPath $env:KONSEY_CWD\n& {{\n{komut}\n}} *>&1 | ForEach-Object {{ if ($_ -is [System.Management.Automation.ErrorRecord]) {{ $_.Exception.Message }} else {{ $_ }} }} | Out-String -Width 200\nWrite-Output \"{CWD_ISARET}$((Get-Location).Path)\"")
    kodlu = base64.b64encode(betik.encode("utf-16-le")).decode()
    t0 = time.time()
    p = subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-OutputFormat", "Text", "-EncodedCommand", kodlu], cwd=cwd,
                         env={**os.environ, "KONSEY_CWD": cwd}, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, creationflags=0x08000000)
    zamanasimi = False
    tampon = bytearray()
    dur = threading.Event()

    def oku():  # sürecin çıkışını beklemeden okur: "start /b" gibi arkada kalan bir program boruyu açık tutsa da çıktı elimizde olur
        try:
            while not dur.is_set():
                hazir = _boru_hazir_bayt(p.stdout)
                if hazir is None:  # Windows dışı: engelleyen okuma
                    blok = p.stdout.read1(65536)
                elif hazir < 0:
                    break
                elif hazir == 0:
                    dur.wait(0.03)
                    continue
                else:
                    blok = p.stdout.read1(min(hazir, 65536))
                if not blok:
                    break
                if len(tampon) < 2_000_000:
                    tampon.extend(blok)
        except (OSError, ValueError):
            pass
        finally:  # TERM-04: boruyu okuyucunun kendisi kapatır (thread + pipe sızmaz)
            try:
                p.stdout.close()
            except (OSError, ValueError):
                pass
    okuyucu = threading.Thread(target=oku, daemon=True)
    okuyucu.start()
    try:
        p.wait(timeout=sure)
    except subprocess.TimeoutExpired:
        zamanasimi = True
        try:
            _taskkill_denetle(p.pid, p)
        except AssertionError:
            dur.set()
            okuyucu.join(timeout=3)
            raise
    okuyucu.join(3)
    arkaplan = okuyucu.is_alive()  # komut bitti ama arkada çalışan bir program boruyu tutuyor; onu beklemeyiz
    _arkaplan_temizle({"p": p, "okuyucu": okuyucu, "dur": dur, "zaman": time.time()} if arkaplan else None)
    metin = bytes(tampon).decode("utf-8", "replace")
    yeni = cwd
    if CWD_ISARET in metin:
        metin, _, kuyruk_ = metin.rpartition(CWD_ISARET)
        yeni = (kuyruk_.strip().splitlines() or [cwd])[0].strip()
        if not os.path.isdir(yeni): yeni = cwd
    sure_gecen = round(time.time() - t0, 1)
    try:
        _terminal_logla(cwd, komut, sure_gecen, p.returncode)
    except OSError:
        pass
    return {"cikti": metin.rstrip()[:200_000], "cwd": yeni, "kod": p.returncode, "sure": sure_gecen, "zamanasimi": zamanasimi, "arkaplan": arkaplan}


def _devam_istemi(item_id, k, gorev, cikti, mesaj, ekler, onek=""):
    """Önceki oturumu sürdüremeyen yeni oturuma verilen istem: önceki görev, geçmiş, son çıktı ve kullanıcının yeni mesajı."""
    gecmis_m = sohbet_gecmisi(item_id, butce=6000)
    parcalar = [
        onek + "Bu, süren bir sohbet. Aşağıda önceki görev ve çıktın var; kullanıcının yeni mesajına buna göre cevap ver ya da işi sürdür.",
        f"Çalışma klasörü: {k['cwd']}",
        *(["Bu sohbet hâlâ SALT-OKUNUR (danışma) modunda: dosya değiştirme, yazma ya da silme yapma."] if k.get("salt_oku") else []),
        f"\n=== ÖNCEKİ GÖREV ===\n{gorev or '(yok)'}",
        *( [f"\n=== SOHBET GEÇMİŞİ (daha önceki turlar) ===\n{gecmis_m}"] if gecmis_m else [] ),
        f"\n=== SENİN ÖNCEKİ ÇIKTIN (son kısım) ===\n{cikti[:4000] or '(henüz çıktı yok; önceki çalışma yarıda kesildi)'}",
        f"\n=== KULLANICININ YENİ MESAJI ===\n{mesaj}"]
    korunan = _korunan_ekler(item_id, ekler)
    if korunan:
        parcalar.append(korunan)
    return _devam_butcesi(parcalar, gorev, item_id)


def mesaj_gonder(item_id, mesaj, ekler=None, md_cevir=True):
    """Çekmecedeki sohbet kutusu: panelden başlatılan Claude oturumunda --resume ile aynı oturumu sürdürür;
    diğer çalıştırmalarda (Codex/Agy/OpenCode/alt ajan) önceki görev + çıktıyı bağlam yaparak aynı modelde yeni tur açar."""
    mesaj = str(mesaj or "").strip()
    dogrula(len(mesaj) <= MESAJ_SINIR, f"mesaj çok uzun ({len(mesaj)}/{MESAJ_SINIR} karakter)")
    if ekler and isinstance(ekler, list):
        mesaj = ekleri_birlestir(mesaj, ekler, md_cevir=bool(md_cevir), dosya_butce=4000, toplam_butce=8000)
    dogrula(mesaj and len(mesaj) <= 22000, "mesaj boş ya da çok uzun")
    item_id = str(item_id or "")
    k = kayit_bul(item_id)
    dogrula(k.get("cwd") and os.path.isdir(k["cwd"]), f"Özgün çalışma klasörü bulunamadı: {k.get('ham_cwd') or '(kayıtsız)'}")
    ek_yollar = [e["yol"] for e in _ek_kayitlari(ekler)]
    canli_istem = mesaj + _korunan_ekler(item_id, ekler)
    _istem_butce_kontrol(canli_istem)
    if item_id.startswith("s:"):
        sid = item_id[2:]
        dogrula(re.match(r"^[\w\-]{1,80}$", sid), "geçersiz oturum kimliği")
        b = baslatilanlar().get(sid)
        dogrula(b, "Sohbet yalnız panelden başlatılan oturumlarda var; diğerini kendi penceresinden sürdür")
        cli = cli_oturum(sid, b)  # aynı işin turları tek Claude oturumunu paylaşır; kart kimliği (sid) ayrı kalır
        dogrula(_claude_oturumu_bosalt(cli, sid), "Bu işin Claude oturumunu aynı işin başka bir turu kullanıyor: o turun bitmesini bekle ya da onu DURDUR'la")
        if b.get("canli"):  # aynı canlı süreci kullan ya da canlı --resume ile yeniden aç
            dogrula(b.get("sunucu_pid") == os.getpid() or not _canli_sahibi_yasiyor({**b, "id": item_id}), "Bu canlı oturum başka bir panel örneğinde çalışıyor; orada yaz.")
            geri_alma = None
            try:
                if claude_canli.mesaj(sid, canli_istem, ek_yollar):
                    return {"id": item_id, "oturum": sid}
                dokum = bool(glob.glob(str(PROJ / "*" / f"{cli}.jsonl")))
                if not dokum:  # Claude dökümü yazmadan (ilk 8-40 sn) durdurulmuş: --resume edilecek oturum yok, aynı kartta yeni oturum açılır
                    dogrula(cli == sid, "oturum dökümü henüz oluşmadı")
                    canli_istem = _devam_istemi(item_id, k, b.get("ozgun_gorev") or _asil_gorev(b.get("gorev")), b.get("son_yanit") or "", mesaj, ekler,
                                                _konsey_istem_oneki(b.get("mod"), b["klasor"]) if b.get("plan") else "")
                _claude_onceki_turu_kaydet(sid, b)
                claude_canli.kayit_guncelle(sid, sil=("bitis", "uyari"), canli=True, durum="calisiyor", durduruldu=False, onay_bekleyen=[], sunucu_pid=os.getpid(), sunucu_basla=_sunucu_basla())
                geri_alma = claude_canli.tur_ekle(sid, mesaj, ek_yollar)
                claude_canli.baslat(sid, canli_istem, b.get("model"), b["klasor"], b.get("efor", ""), resume=dokum, cli_sid=cli if cli != sid else "")
                return {"id": item_id, "oturum": sid}
            except claude_canli.CanliHata as e:
                claude_canli.tur_geri_al(sid, geri_alma)
                neden = f"Claude canlı oturumu sürdürülemedi: {e}"
                if not claude_canli.var_mi(sid):
                    claude_canli.kayit_guncelle(sid, durum="hata", bitis=time.time(), onay_bekleyen=[], uyari=neden)
                raise AssertionError(neden) from e
        p = _surecler.get(sid)
        yollar = glob.glob(str(PROJ / "*" / f"{cli}.jsonl"))
        calisiyor = (p.poll() is None) if p is not None else bool(yollar and time.time() - os.path.getmtime(yollar[0]) < 120)
        dogrula(not calisiyor, "Oturum şu an çalışıyor: önce DURDUR'a bas, sonra mesaj gönder (yarım tur sohbeti bozar)")
        dogrula(yollar, "oturum dökümü henüz oluşmadı")
        _claude_onceki_turu_kaydet(sid, b)
        exe = cli_bul("claude")
        dogrula(exe, "claude komutu bulunamadı")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE_CODE", "CLAUDECODE"))}
        env["KONSEY_OTURUM"] = sid
        cmd = [exe, "-p", canli_istem, "--resume", cli, "--permission-mode", "auto"]
        if b.get("model"):
            cmd += ["--model", b["model"]]
        if b.get("efor"):
            cmd += ["--effort", b["efor"]]
        bayrak = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == "nt" else 0
        geri_alma = claude_canli.tur_ekle(sid, mesaj, ek_yollar)  # süreçten önce: kayıt okunamazsa süreç hiç açılmaz
        try:
            with open(KOK / f"baslatilan-{sid}.log", "ab") as log:
                p = subprocess.Popen(cmd, cwd=b["klasor"], env=env, stdin=subprocess.DEVNULL, stdout=log,
                                     stderr=subprocess.STDOUT, creationflags=bayrak)
        except OSError:
            claude_canli.tur_geri_al(sid, geri_alma)
            raise
        _surecler[sid] = p
        with claude_canli.KAYIT_KILIT:
            kayit = baslatilanlar()
            kayit[sid].update(pid=p.pid, pid_basla=time.time())  # basla kartın ilk turudur (döküm ona göre bölünür), DURDUR bu sürecinkine bakar
            for a in ("durduruldu", "bitis"):  # yeni tur başladı: eski durdurma/bitiş damgası kartı kapalı göstermesin
                kayit[sid].pop(a, None)
            yaz_atomik(BASLATILAN, json.dumps(kayit, ensure_ascii=False, indent=1))
        return {"id": item_id, "oturum": sid}

    k = kayit_bul(item_id)
    if k.get("canli") and not item_id.startswith(("c:", "s:")):  # canlı Codex: aynı thread'e yeni tur, aynı kart; ulaşılamazsa aşağıdaki yeni koşu + bağlam yoluna düşer
        tid = json.loads(oku_atomik(RUNS / item_id / "meta.json")).get("thread_id")
        if tid and codex_canli.var_mi(item_id):
            try:
                codex_canli.baslat_tur(item_id, canli_istem, k["model"], k["cwd"], k.get("efor", ""), bool(k.get("salt_oku")), thread_id=tid, ekler_yol=ek_yollar)
                return {"id": item_id, "oturum": k["oturum"]}
            except codex_canli.CanliHata:
                pass
    cikti = ""
    if not item_id.startswith("c:"):  # CLI çalıştırması: çalışıyorsa durdur (yarım çıktı yok, yeniden başlamak güvenli)
        meta = json.loads(oku_atomik(RUNS / item_id / "meta.json"))
        if meta.get("durum") == "calisiyor":
            durdur(item_id)
        log = RUNS / item_id / "out.log"
        cikti = _tur_yaniti(item_id, meta)
        if not cikti and log.exists():
            cikti = "(kısmi/hata günlüğü — ham günlük):\n" + "".join(c for c in log.read_bytes()[-1500:].decode("utf-8", "replace") if c.isprintable() or c in "\n\t")
    else:
        cikti = "\n".join(f"[{o['tur']}] {o['metin']}" for o in k["olaylar"][-15:] if o.get("metin"))
    dogrula(k["cwd"], "çalışma klasörü bulunamadı")
    dogrula(MODEL_ID.match(str(k["model"])), "bu kayıtta geçerli bir model yok")
    gorev = dict(_zincir_kayitlari(item_id)).get(item_id, k).get("ozgun_gorev") or _asil_gorev(k["gorev"])
    prompt = _devam_istemi(item_id, k, gorev, cikti, mesaj, ekler)
    parent_id, root_id = _bag_bul(item_id)
    if k["arac"] == "claude":
        sid = konsey_baslat(prompt, "is", k["cwd"], model=k["model"], ham_istem=True, efor=k.get("efor", ""), onceki=item_id, canli=bool(k.get("canli")), parent_run_id=parent_id, root_run_id=root_id, ozgun_gorev=gorev, ekler=ekler, tur_mesaji=mesaj)
        return {"id": "s:" + sid, "oturum": sid}
    canli_cx = bool(k.get("canli")) and k["arac"] == "codex"
    return _kos_baslat(k["uye"], prompt, k["arac"], k["model"], k["cwd"], rol=k.get("rol", "yan"), oturum=k["oturum"], salt_oku=bool(k.get("salt_oku")), efor=k.get("efor", ""), onceki=item_id, canli=bool(k.get("canli")),
                      parent_run_id=parent_id, root_run_id=root_id, ozgun_gorev=gorev, ekler=ekler, tur_mesaji=mesaj,
                      konusma=sohbet_kimligi(item_id, k["arac"], k["cwd"], canli_cx) if k["arac"] in ("agy", "codex") and not item_id.startswith("c:") else "")


def _agy_cikti(veri, onbellekten):
    """MCP-06: liste alınamayıp eski önbellek gösteriliyorsa her kayıt 'onbellekten' diye işaretlenir (taze okuma ile karışmasın)."""
    if not onbellekten:
        return veri
    return [{**m, "onbellekten": True, "durum_kod": "onbellekten"} for m in veri]


def _agy_mcpler(yenile=False):
    if not yenile and _agy_mcp["veri"] is not None and time.time() - _agy_mcp["zaman"] < 60:
        return _agy_cikti(_agy_mcp["veri"], _agy_mcp.get("onbellekten"))
    sonuc, tamam = [], False
    try:
        exe = cli_bul("agy") or "agy"
        r = subprocess.run([exe, "mcp", "list"], capture_output=True, timeout=AGY_SURE, stdin=subprocess.DEVNULL, creationflags=PENCERESIZ)
        tamam = r.returncode == 0
        out = r.stdout.decode("utf-8", "replace")
        for s in out.splitlines():
            s = s.strip()
            if not s or s.upper().startswith("NAME "):
                continue
            cols = re.split(r"\s{2,}", s, maxsplit=3)
            if len(cols) >= 4:
                ad, tur, st, hedef = cols[0], cols[1], cols[2], cols[3]
                sonuc.append({
                    "ad": ad, "arac": "agy", "tur": tur,
                    "hedef": _mcp_hedef({"url": hedef} if re.match(r"^https?://", hedef) else {"command": hedef}),
                    "durum": "etkin" if st.lower() == "enabled" else "kapalı",
                    "durum_kod": "etkin" if st.lower() == "enabled" else ("kapali" if st.lower() == "disabled" else "okunamadi"),
                    "kapsam": "kullanıcı", "kapsam_tur": "kullanici", "proje_yolu": "", "proje_uyumlu": True,
                    "baslik_sayisi": 0, "onbellekten": False,
                })
    except (OSError, subprocess.TimeoutExpired):
        pass
    onbellekten = False
    if not tamam and _agy_mcp["veri"]:  # liste alınamadıysa boş liste "hiçbiri bağlı değil" demek olur; eskisini koru
        sonuc, onbellekten = _agy_mcp["veri"], True
    _agy_mcp.update(zaman=time.time(), veri=sonuc, tamam=tamam, onbellekten=onbellekten)
    return _agy_cikti(sonuc, onbellekten)


_MCP_HASSAS_ANAHTAR = re.compile(r"(?i)(token|key|secret|auth|pass|pwd|sig|credential|session)")
_MCP_GIZLI_BAYRAK = re.compile(r"(?i)(--?[\w-]*(?:password|passwd|pwd|token|secret|api[-_]?key|apikey|auth|credential|key)[\w-]*)([=\s]+)(\"[^\"]*\"|'[^']*'|\S+)")
_MCP_GIZLI_BASLIK = re.compile(r"(?i)\b(authorization|x-[\w-]*(?:key|token|secret|auth)[\w-]*|[\w-]*api[-_]?key)(\s*:\s*)(?:(?:bearer|basic)\s+)?[^\s\"']+")
_MCP_GIZLI_ENV = re.compile(r"(?i)\b([\w]*(?:TOKEN|KEY|SECRET|PASSWORD|PASSWD)[\w]*)=(\"[^\"]*\"|'[^']*'|[^\s&\"']+)")


def _url_maskele(url):
    """MCP-08: kullanıcı bilgisi ve hassas sorgu parametreleri (token, key, secret, auth, password, apikey, consumer_key…) '***' olur."""
    u = re.sub(r"^(https?://)[^/@\s]+@", r"\1***@", str(url))
    taban, ayrac, sorgu = u.partition("?")
    if not ayrac:
        return u
    sorgu, f_ayrac, parca = sorgu.partition("#")
    yeni = []
    for p in sorgu.split("&"):
        k, esit, _ = p.partition("=")
        yeni.append(f"{k}=***" if esit and _MCP_HASSAS_ANAHTAR.search(urllib.parse.unquote(k)) else p)
    return taban + "?" + "&".join(yeni) + f_ayrac + parca


def _gizli_maskele_metin(metin):
    """UI'a giden hedef/komut metninden sırları ayıklar; ham değerler yalnız config dosyasında kalır."""
    m = str(metin or "")
    m = re.sub(r"https?://[^\s\"']+", lambda x: _url_maskele(x.group(0)), m)
    m = _MCP_GIZLI_BAYRAK.sub(lambda x: x.group(1) + x.group(2) + "***", m)
    m = _MCP_GIZLI_BASLIK.sub(lambda x: x.group(1) + x.group(2) + "***", m)
    m = re.sub(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=\-]{6,}", r"\1***", m)
    m = _MCP_GIZLI_ENV.sub(lambda x: x.group(1) + "=***", m)
    return re.sub(r"\b(sk-|ck_|ghp_|AIza)[A-Za-z0-9_\-]{12,}", r"\1***", m)


def _mcp_hedef(cfg):
    if cfg.get("url"):
        ham = str(cfg["url"])
    else:
        cmd = str(cfg.get("command") or "")
        args = [str(a) for a in (cfg.get("args") or [])]
        ham = " ".join([cmd, *args]).strip()
    return _gizli_maskele_metin(ham)


def _claude_json_yolu():
    return Path.home() / ".claude.json"


def _codex_config_yolu():
    """MCP-05: Codex yapılandırması. composio_hesap.codex_config_yolu varsa onu kullanır; yoksa CODEX_HOME / ~/.codex."""
    fn = getattr(composio_hesap, "codex_config_yolu", None)
    if callable(fn):
        try:
            return Path(fn())
        except TypeError:
            pass
    return Path(os.environ.get("CODEX_HOME") or (Path.home() / ".codex")) / "config.toml"


def _yol_norm(p):
    return os.path.normcase(os.path.abspath(str(p))) if p else ""


def _proje_uyumlu_mu(proje_yolu, cwd):
    """Claude proje (local) MCP'si yalnız o proje klasöründe (ya da altında) çalışırken geçerlidir."""
    p, c = _yol_norm(proje_yolu), _yol_norm(cwd)
    return bool(p and c and (c == p or c.startswith(p.rstrip("\\/") + os.sep)))


def _mcp_pasif_yolu():
    return KOK / "mcp-pasif.json"  # Claude'da genel aç/kapat yok: kapatılan kaydın tamamı (gizli değerleriyle) burada bekler


def _mcp_pasif_oku():
    try:
        d = json.loads(oku_atomik(_mcp_pasif_yolu()))
    except FileNotFoundError:
        return {}
    if not isinstance(d, dict):
        raise ValueError("mcp-pasif.json bozuk")
    return d


def mcpler_getir(yenile=False):
    liste = []
    okunamadi = {"claude": False, "codex": False}
    tk = takim_oku()
    cwd = tk.get("klasor") or ""
    try:
        cd = json.loads(_claude_json_yolu().read_text(encoding="utf-8"))
        for ad, cfg in (cd.get("mcpServers") or {}).items():
            if isinstance(cfg, dict):
                liste.append({
                    "ad": ad, "arac": "claude",
                    "tur": cfg.get("type") or ("http" if cfg.get("url") else "stdio"),
                    "hedef": _mcp_hedef(cfg), "durum": "etkin", "durum_kod": "etkin", "kapsam": "kullanıcı",
                    "kapsam_tur": "kullanici", "proje_yolu": "", "proje_uyumlu": True, "onbellekten": False,
                    "baslik_sayisi": len(cfg.get("headers") or {}) + len(cfg.get("env") or {}),
                })
        for pk, pv in (cd.get("projects") or {}).items():
            if not isinstance(pv, dict):
                continue
            uyumlu = _proje_uyumlu_mu(pk, cwd)
            for ad, cfg in (pv.get("mcpServers") or {}).items():
                if isinstance(cfg, dict):
                    liste.append({
                        "ad": ad, "arac": "claude",
                        "tur": cfg.get("type") or ("http" if cfg.get("url") else "stdio"),
                        "hedef": _mcp_hedef(cfg), "durum": "etkin", "durum_kod": "etkin",
                        "kapsam": Path(pk).name or pk, "kapsam_tur": "proje", "proje_yolu": str(pk),
                        "proje_uyumlu": uyumlu, "onbellekten": False,
                        "baslik_sayisi": len(cfg.get("headers") or {}) + len(cfg.get("env") or {}),
                    })
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        okunamadi["claude"] = True
    try:
        for ad, cfg in _mcp_pasif_oku().items():
            liste.append({
                "ad": ad, "arac": "claude", "tur": cfg.get("type") or ("http" if cfg.get("url") else "stdio"),
                "hedef": _mcp_hedef(cfg), "durum": "kapalı", "durum_kod": "kapali", "kapsam": "kullanıcı",
                "kapsam_tur": "pasif", "proje_yolu": "", "proje_uyumlu": True, "onbellekten": False,
                "baslik_sayisi": len(cfg.get("headers") or {}) + len(cfg.get("env") or {}),
            })
    except (OSError, ValueError, AttributeError):
        okunamadi["claude"] = True

    try:
        td = tomllib.loads(_codex_config_yolu().read_text(encoding="utf-8"))
        for ad, cfg in (td.get("mcp_servers") or {}).items():
            if isinstance(cfg, dict):
                kapali = cfg.get("enabled") is False
                liste.append({
                    "ad": ad, "arac": "codex",
                    "tur": "http" if cfg.get("url") else "stdio",
                    "hedef": _mcp_hedef(cfg),
                    "durum": "kapalı" if kapali else "etkin", "durum_kod": "kapali" if kapali else "etkin",
                    "kapsam": "kullanıcı", "kapsam_tur": "kullanici", "proje_yolu": "", "proje_uyumlu": True, "onbellekten": False,
                    "baslik_sayisi": len(cfg.get("http_headers") or {}) + len(cfg.get("env") or {}),
                })
    except FileNotFoundError:
        pass
    except (OSError, ValueError):  # TOMLDecodeError ValueError alt sınıfıdır
        okunamadi["codex"] = True

    liste.extend(_agy_mcpler(yenile=yenile))
    # MCP-06: başka projeye ait Claude proje MCP'leri takım matrisine "etkin" diye sızmaz
    gecerli = [m for m in liste if m.get("proje_uyumlu", True)]
    motorlar = {a: list(dict.fromkeys(m["ad"] for m in gecerli if m["arac"] == a and m["durum"] == "etkin")) for a in MCP_ARACLAR}
    uyeler = tk["takimlar"][tk["aktif"]]["uyeler"]
    matris = []
    for u in uyeler:
        if u["arac"] in MCP_ARACLAR:
            matris.append({"ad": u["ad"], "rol": u["rol"], "arac": u["arac"], "model": u["model"],
                           "acik": u.get("acik", True), "mcpler": motorlar[u["arac"]], "not": ""})
        else:
            matris.append({"ad": u["ad"], "rol": u["rol"], "arac": u["arac"], "model": u["model"],
                           "acik": u.get("acik", True), "mcpler": [],
                           "not": "API modeli (yerel MCP araçları Claude/Codex/Agy üzerinden çalışır)"})

    comp = {"anahtar": anahtar_durum()["composio"]}
    for a in MCP_ARACLAR:
        bul = next((m for m in gecerli if m["arac"] == a and (m["ad"].lower() == "composio" or "composio.dev" in m["hedef"].lower())), None)
        comp[a] = {"var": bool(bul), "etkin": bool(bul and bul["durum"] == "etkin"),
                   "url": bul["hedef"] if bul else "", "ad": bul["ad"] if bul else "",
                   "kapsam_tur": bul.get("kapsam_tur", "kullanici") if bul else "", "proje_yolu": bul.get("proje_yolu", "") if bul else "",
                   "connect": bool(bul and _composio_connect_mi(bul["hedef"]))}
    return {"mcpler": liste, "matris": matris, "motorlar": motorlar, "composio": comp, "imap": imap_durum_getir(gecerli),
            "agy_okundu": _agy_mcp["tamam"], "agy_onbellekten": bool(_agy_mcp.get("onbellekten")),
            "okunamadi": okunamadi, "calisma_klasoru": cwd}


def _codex_http_baslik_yaz(ad, headers):
    """MCP-05: [mcp_servers.<ad>] bölümüne http_headers yazar. Dosya/bölüm yoksa ya da yazım doğrulanamazsa açık hata verir (sessizce dönmez)."""
    if not headers:
        return
    tf = _codex_config_yolu()
    if not tf.exists():
        raise ValueError(f"Codex yapılandırması bulunamadı: {tf}")
    metin = tf.read_text(encoding="utf-8")
    satirlar = metin.splitlines()
    eslesen = (f"[mcp_servers.{ad}]", f'[mcp_servers."{ad}"]')
    alt = (f"[mcp_servers.{ad}.http_headers]", f'[mcp_servers."{ad}".http_headers]')
    idx = next((i for i, l in enumerate(satirlar) if l.strip() in eslesen), None)
    if idx is None:
        raise ValueError(f"{tf} içinde [mcp_servers.{ad}] bölümü yok; başlıklar yazılamadı")
    # eski http_headers alt tablosu (varsa) bölümüyle birlikte temizlenir
    temiz, atla = [], False
    for l in satirlar:
        s = l.strip()
        if s in alt:
            atla = True
            continue
        if atla and s.startswith("["):
            atla = False
        if not atla:
            temiz.append(l)
    satirlar = temiz
    idx = next(i for i, l in enumerate(satirlar) if l.strip() in eslesen)
    son = next((i for i in range(idx + 1, len(satirlar)) if satirlar[i].strip().startswith("[")), len(satirlar))
    satirlar = satirlar[:idx + 1] + [l for l in satirlar[idx + 1:son] if not re.match(r"^\s*http_headers\s*=", l)] + satirlar[son:]
    pairs = ", ".join(f"{json.dumps(k)} = {json.dumps(v)}" for k, v in headers.items())
    satirlar.insert(idx + 1, f"http_headers = {{ {pairs} }}")
    yeni = "\n".join(satirlar) + ("\n" if metin.endswith("\n") else "")
    tomllib.loads(yeni)  # TOML geçerliliğini bozmadığından emin ol
    yaz_atomik(tf, yeni)
    yazilan = ((tomllib.loads(tf.read_text(encoding="utf-8")).get("mcp_servers") or {}).get(ad) or {}).get("http_headers")
    dogrula(isinstance(yazilan, dict) and all(yazilan.get(k) == v for k, v in headers.items()), \
        f"Codex http_headers yazıldıktan sonra doğrulanamadı ({tf})")


def _komut_calistir(cmd, sure=30, cwd=None):
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=sure, creationflags=PENCERESIZ, **({"cwd": cwd} if cwd else {}))
    except subprocess.TimeoutExpired:  # yarım kalan işlem "başarılı" gibi görünmesin, nedeni karta yazılsın
        return False, f"{Path(str(cmd[0])).stem} {sure} sn içinde yanıt vermedi; işlem yarım kalmış olabilir, ↻ ile durumu kontrol et"
    except OSError as e:
        return False, f"çalıştırılamadı: {e}"
    out = (r.stdout or b"").decode("utf-8", "replace").strip()
    err = (r.stderr or b"").decode("utf-8", "replace").strip()
    return r.returncode == 0, out or err


AGY_SURE = 150  # agy mcp komutları bu makinede ~40 sn sürüyor (bkz. knowledge/concepts/konsey-agy-izin-ve-panel.md)


def mcp_dogrula(args, headers, env):
    """Boşluklu Windows yolunun bölünmesini ve doldurulmamış yer tutucuyu kaydetmeden yakalar."""
    for a, b in zip(args, args[1:]):
        dogrula(not (re.match(r"[A-Za-z]:\\", a) and "\\" in b and not re.match(r"[A-Za-z]:", b)), \
            f"argüman yolu boşlukta bölünmüş görünüyor ({a} | {b}); yol boşluk içeriyorsa tırnak içine al")
    for v in (*headers.values(), *env.values()):
        dogrula(not v.startswith("BURAYA_"), "yer tutucu (BURAYA_...) gerçek değerle değiştirilmeden kaydedilemez")


def _claude_user_mcp_oku(ad):
    """MCP-04: ~/.claude.json mcpServers[ad] anlık yedeği (yoksa None)."""
    try:
        cfg = (json.loads(_claude_json_yolu().read_text(encoding="utf-8")).get("mcpServers") or {}).get(ad)
    except (OSError, ValueError):
        return None
    return json.loads(json.dumps(cfg)) if isinstance(cfg, dict) else None


def _codex_mcp_yedek(ad):
    """MCP-04: Codex config.toml'da mcp_servers[ad] varsa (ham metin, ayrıştırılmış dict); yoksa (None, None)."""
    try:
        metin = _codex_config_yolu().read_text(encoding="utf-8")
        d = tomllib.loads(metin)
    except (OSError, ValueError):
        return None, None
    return (metin, d) if isinstance((d.get("mcp_servers") or {}).get(ad), dict) else (None, None)


def _codex_mcp_geri_yukle(ad, yedek_metin, yedek_d):
    """Başarısız güncellemede önceki Codex yapılandırmasını geri yazar. Dosyada başka (bu kayıt dışı) bir değişiklik varsa dokunmaz. (ok, mesaj)"""
    tf = _codex_config_yolu()
    try:
        simdi = tomllib.loads(tf.read_text(encoding="utf-8")) if tf.exists() else {}
    except (OSError, ValueError) as e:
        return False, f"önceki yapılandırma geri yüklenemedi (config okunamadı: {e})"

    def digerleri(d):
        return {**{k: v for k, v in d.items() if k != "mcp_servers"},
                "mcp_servers": {k: v for k, v in (d.get("mcp_servers") or {}).items() if k != ad}}
    if digerleri(simdi) != digerleri(yedek_d):
        return False, "önceki yapılandırma geri yüklenemedi (config.toml'da bu kayıt dışında değişiklik var; elle kontrol et)"
    try:
        yaz_atomik(tf, yedek_metin)
        dogru = tomllib.loads(tf.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return False, f"önceki yapılandırma geri yüklenemedi: {e}"
    if (dogru.get("mcp_servers") or {}).get(ad) != yedek_d["mcp_servers"][ad]:
        return False, "önceki yapılandırma geri yüklendi ama doğrulanamadı"
    return True, "önceki yapılandırma geri yüklendi"


def mcp_ekle(ad, araclar, tur, hedef, args=None, headers=None, env=None):
    ad = str(ad or "").strip()
    dogrula(MCP_AD.match(ad), "geçersiz MCP adı (harf, rakam, . _ -)")
    dogrula(isinstance(araclar, list) and araclar, "en az bir araç seç")
    dogrula(all(a in MCP_ARACLAR for a in araclar), "geçersiz araç")
    dogrula(tur in ("http", "stdio"), "tur: http/stdio")
    hedef = str(hedef or "").strip()
    dogrula(hedef, "hedef URL veya komut boş")
    if tur == "http":
        dogrula(hedef.startswith(("http://", "https://")), "HTTP URL http:// veya https:// ile başlamalı")
    args = [str(x) for x in (args or []) if str(x).strip()]
    headers = {str(k).strip(): str(v).strip() for k, v in (headers or {}).items() if str(k).strip()}
    env = {str(k).strip(): str(v).strip() for k, v in (env or {}).items() if str(k).strip()}
    mcp_dogrula(args, headers, env)

    sonuclar = {}
    gizliler = [*headers.values(), *env.values()]
    for a in araclar:
        exe = cli_bul(a) or a
        if a == "claude":
            onceki = _claude_user_mcp_oku(ad)  # MCP-04: silmeden önce anlık yedek
            if onceki:
                gizliler += [*(onceki.get("headers") or {}).values(), *(onceki.get("env") or {}).values()]
            _komut_calistir([exe, "mcp", "remove", "-s", "user", ad], 20)
            cfg = {"type": "http", "url": hedef} if tur == "http" else {"type": "stdio", "command": hedef, "args": args}
            if tur == "http" and headers:
                cfg["headers"] = headers
            if tur == "stdio" and env:
                cfg["env"] = env
            ok, msg = _komut_calistir([exe, "mcp", "add-json", "-s", "user", ad, json.dumps(cfg, ensure_ascii=False)])
            sonuclar[a] = {"tamam": ok, "mesaj": msg, "onceki_var": bool(onceki)}
            if not ok and onceki:
                _komut_calistir([exe, "mcp", "remove", "-s", "user", ad], 20)  # yarım kalan kayıt kalmasın
                geri, gmsg = _komut_calistir([exe, "mcp", "add-json", "-s", "user", ad, json.dumps(onceki, ensure_ascii=False)])
                geri = geri and _claude_user_mcp_oku(ad) == onceki
                sonuclar[a].update(onceki_geri_yuklendi=geri, mesaj=f"{msg}\n" + ("önceki yapılandırma geri yüklendi" if geri else f"önceki yapılandırma geri yüklenemedi: {gmsg}"))
        elif a == "agy":
            cmd = [exe, "mcp", "add", "--type", tur]
            if tur == "http":
                for k, v in headers.items():
                    cmd.extend(["--header", f"{k}: {v}"])
                cmd.extend([ad, hedef])
            else:
                for k, v in env.items():
                    cmd.extend(["--env", f"{k}={v}"])
                cmd.extend([ad, "--", hedef, *args])
            ok, msg = _komut_calistir(cmd, AGY_SURE)
            sonuclar[a] = {"tamam": ok, "mesaj": msg}
        elif a == "codex":
            yedek_metin, yedek_d = _codex_mcp_yedek(ad)  # MCP-04: silmeden önce anlık yedek
            if yedek_d:
                onc = yedek_d["mcp_servers"][ad]
                gizliler += [*(onc.get("http_headers") or {}).values(), *(onc.get("env") or {}).values()]
            _komut_calistir([exe, "mcp", "remove", ad], 20)
            if tur == "http":
                ok, msg = _komut_calistir([exe, "mcp", "add", ad, "--url", hedef])
                if ok and headers:
                    try:
                        _codex_http_baslik_yaz(ad, headers)
                    except (OSError, ValueError, AssertionError) as e:  # MCP-05: sessiz dönüş yok; hata görünür
                        ok, msg = False, f"başlık yazılamadı: {e}"
            else:
                cmd = [exe, "mcp", "add", ad]
                for k, v in env.items():
                    cmd.extend(["--env", f"{k}={v}"])
                cmd.extend(["--", hedef, *args])
                ok, msg = _komut_calistir(cmd)
            sonuclar[a] = {"tamam": ok, "mesaj": msg, "onceki_var": bool(yedek_d)}
            if not ok and yedek_d:
                geri, gmsg = _codex_mcp_geri_yukle(ad, yedek_metin, yedek_d)
                sonuclar[a].update(onceki_geri_yuklendi=geri, mesaj=f"{msg}\n{gmsg}")
    for sonuc in sonuclar.values():
        for gizli in gizliler:
            if gizli:
                sonuc["mesaj"] = sonuc["mesaj"].replace(gizli, "[gizlendi]")
    _agy_mcp["veri"] = None
    tamam = all(v["tamam"] for v in sonuclar.values())
    kismi = any(v["tamam"] for v in sonuclar.values()) and not tamam
    dogrula(any(v["tamam"] for v in sonuclar.values()), "; ".join(f"{k}: {v['mesaj']}" for k, v in sonuclar.items()))
    return {"sonuclar": sonuclar, "tamam": tamam, "kismi": kismi, **mcpler_getir(yenile=True)}


def _claude_proje_mcp_json_sil(proje_yolu, ad):
    """Claude CLI proje (local) kaydını silemezse: ~/.claude.json projects[<proje>].mcpServers[ad] girişini temizler. (ok, mesaj)"""
    cf = _claude_json_yolu()
    try:
        cd = json.loads(cf.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return False, f".claude.json okunamadı: {e}"
    hedef = _yol_norm(proje_yolu)
    for pk, pv in (cd.get("projects") or {}).items():
        sunucular = pv.get("mcpServers") if isinstance(pv, dict) else None
        if _yol_norm(pk) == hedef and isinstance(sunucular, dict) and ad in sunucular:
            del sunucular[ad]
            yaz_atomik(cf, json.dumps(cd, ensure_ascii=False, indent=2))
            return True, "proje kaydı .claude.json'dan silindi"
    return False, f"'{ad}' bu projede (.claude.json) bulunamadı"


def mcp_sil(ad, arac, kapsam="", proje_yolu=""):
    ad = str(ad or "").strip()
    dogrula(MCP_AD.match(ad), "geçersiz MCP adı")
    dogrula(arac in MCP_ARACLAR, "geçersiz araç")
    exe = cli_bul(arac) or arac
    if arac == "claude":
        kapsam = str(kapsam or "").strip().lower()
        if kapsam == "pasif":  # yalnız bekleyen kopya silinir; aynı adlı etkin kayda dokunulmaz
            with _mcp_durum_kilit:
                pasif = _mcp_pasif_oku()
                ok, msg = pasif.pop(ad, None) is not None, "pasif kayıt bulunamadı"
                if ok:
                    yaz_atomik(_mcp_pasif_yolu(), json.dumps(pasif, ensure_ascii=False, indent=1))
        elif kapsam == "proje":
            # MCP-03: yalnız seçili projenin kaydı silinir; asla kullanıcı (-s user) kapsamına düşülmez
            proje_yolu = str(proje_yolu or "").strip()
            dogrula(proje_yolu and os.path.isdir(proje_yolu), "proje kapsamlı silme için geçerli bir proje klasörü gerekli")
            ok, msg = _komut_calistir([exe, "mcp", "remove", "-s", "local", ad], 30, cwd=proje_yolu)
            if not ok:
                ok, msg2 = _claude_proje_mcp_json_sil(proje_yolu, ad)
                msg = msg2 if ok else f"{msg}; {msg2}"
        else:
            ok, msg = _komut_calistir([exe, "mcp", "remove", "-s", "user", ad])  # kapsamsız ikinci deneme yok
    else:
        ok, msg = _komut_calistir([exe, "mcp", "remove", ad], AGY_SURE if arac == "agy" else 30)
    _agy_mcp["veri"] = None
    dogrula(ok, msg or "silinemedi")
    return mcpler_getir(yenile=True)


_mcp_durum_kilit = threading.Lock()


def _codex_mcp_durum(ad, etkin):
    """config.toml'da yalnız [mcp_servers.<ad>] enabled satırını değiştirir; başka bir şey değişecekse yazmaz."""
    tf = _codex_config_yolu()
    metin = tf.read_text(encoding="utf-8")
    beklenen = tomllib.loads(metin)
    dogrula(isinstance((beklenen.get("mcp_servers") or {}).get(ad), dict), f"'{ad}' Codex yapılandırmasında yok")
    beklenen["mcp_servers"][ad]["enabled"] = etkin
    satirlar = metin.splitlines()
    idx = next((i for i, l in enumerate(satirlar) if l.strip() in (f"[mcp_servers.{ad}]", f'[mcp_servers."{ad}"]')), None)
    dogrula(idx is not None, f"{tf} içinde [mcp_servers.{ad}] bölümü bulunamadı")
    son = next((i for i in range(idx + 1, len(satirlar)) if satirlar[i].strip().startswith("[")), len(satirlar))
    satirlar[idx + 1:son] = [f"enabled = {'true' if etkin else 'false'}"] + [l for l in satirlar[idx + 1:son] if not re.match(r"^\s*enabled\s*=", l)]
    yeni = "\n".join(satirlar) + ("\n" if metin.endswith("\n") else "")
    dogrula(tomllib.loads(yeni) == beklenen, "Codex ayarı güvenle değiştirilemedi; dosyaya dokunulmadı")
    yaz_atomik(tf, yeni)


def _claude_mcp_durum(ad, etkin):
    """Kapat: kayıt önce mcp-pasif.json'a kopyalanır, sonra Claude'dan çıkarılır. Aç: Claude'a eklenip doğrulanınca kopya silinir."""
    exe = cli_bul("claude") or "claude"
    pasif, simdi = _mcp_pasif_oku(), _claude_user_mcp_oku(ad)

    def pasif_yaz():
        yaz_atomik(_mcp_pasif_yolu(), json.dumps(pasif, ensure_ascii=False, indent=1))
    if not etkin:
        dogrula(simdi, f"'{ad}' Claude'un genel ayarında yok")
        dogrula(ad not in pasif, f"aynı adla kapalı bir '{ad}' kaydı var; önce onu sil")
        pasif[ad] = simdi
        pasif_yaz()
        _komut_calistir([exe, "mcp", "remove", "-s", "user", ad])
        kalan = json.loads(_claude_json_yolu().read_text(encoding="utf-8")).get("mcpServers") or {}  # okunamazsa hata: kopya durur
        if ad in kalan:
            del pasif[ad]
            pasif_yaz()
            raise ValueError("Claude kaydı çıkarmadı; MCP hâlâ açık")
        return
    cfg = pasif.get(ad)
    dogrula(isinstance(cfg, dict), f"'{ad}' için kapalı kayıt yok")
    dogrula(not simdi, f"Claude'da aynı adla açık bir '{ad}' kaydı var; önce onu sil")
    _komut_calistir([exe, "mcp", "add-json", "-s", "user", ad, json.dumps(cfg, ensure_ascii=False)])
    yeni = _claude_user_mcp_oku(ad) or {}
    dogrula(all(yeni.get(k) == v for k, v in cfg.items()), "Claude kaydı aynı ayarlarla geri almadı; kapalı kopya duruyor")  # CLI çıktısı gizli değer içerebilir, gösterilmez
    del pasif[ad]
    pasif_yaz()


def mcp_durum(ad, arac, etkin):
    ad = str(ad or "").strip()
    dogrula(arac in MCP_ARACLAR, "geçersiz araç")
    dogrula(MCP_AD.match(ad), "geçersiz MCP adı")
    if arac == "agy":
        exe = cli_bul("agy") or "agy"
        ok, msg = _komut_calistir([exe, "mcp", "enable" if etkin else "disable", ad], AGY_SURE)
        _agy_mcp["veri"] = None
        dogrula(ok, msg or "durum değiştirilemedi")
        return mcpler_getir(yenile=True)
    with _mcp_durum_kilit:
        (_codex_mcp_durum if arac == "codex" else _claude_mcp_durum)(ad, etkin)
    if _agy_mcp["veri"] is not None:
        _agy_mcp["zaman"] = time.time()  # agy değişmedi: ~40 sn süren listesi yeniden okunmasın
    return mcpler_getir()


def _composio_connect_mi(url):
    try:
        u = urllib.parse.urlsplit(url)
        return (u.scheme == "https" and u.netloc.lower() in ("connect.composio.dev", "connect.composio.dev:443")
                and u.path.rstrip("/") == "/mcp" and not u.query and not u.fragment)
    except ValueError:
        return False


def _composio_connect_kaydi(arac, ad):
    dogrula(arac in MCP_ARACLAR and MCP_AD.fullmatch(ad), "Geçersiz MCP aracı veya kayıt adı.")
    ev = Path.home()
    if arac == "codex":
        cfg = _codex_config_yolu()
        oku, alan = tomllib.loads, "mcp_servers"
    else:
        cfg = ev / (".claude.json" if arac == "claude" else ".gemini/config/mcp_config.json")
        oku, alan = json.loads, "mcpServers"
    try:
        kayit = oku(cfg.read_text(encoding="utf-8-sig")).get(alan, {}).get(ad, {})
    except (OSError, ValueError, AttributeError):
        kayit = {}
    dogrula(isinstance(kayit, dict) and _composio_connect_mi(kayit.get("serverUrl") or kayit.get("url") or ""), "Önce bu araç için Composio Connect kaydını etkinleştir.")
    dogrula(kayit.get("enabled") is not False and not kayit.get("disabled"), "Önce Composio kaydını etkinleştir.")
    return kayit


def composio_giris(arac, ad):
    _composio_connect_kaydi(arac, ad)
    return cli_terminal_ac(arac, mcp_ad=ad)


def composio_oturum(arac, ad):
    kayit = _composio_connect_kaydi(arac, ad)
    basliklar = kayit.get("headers") or kayit.get("http_headers") or {}
    if any(k.lower() == "x-consumer-api-key" and str(v).startswith("ck_") for k, v in basliklar.items()):
        return {"durum": "anahtar"}
    if arac == "agy":
        return {"durum": "cli"}
    exe = cli_bul(arac)
    if not exe:
        return {"durum": "kurulu_degil"}
    komut = [exe, "mcp", "get", ad] if arac == "claude" else [exe, "mcp", "list", "--json"]
    try:
        p = subprocess.run(komut, capture_output=True, encoding="utf-8", errors="replace", timeout=25,
                           stdin=subprocess.DEVNULL, env=_temiz_env(), cwd=Path.home(),
                           creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        if p.returncode == 0 and arac == "codex":
            sunucu = next((s for s in json.loads(p.stdout) if s.get("name") == ad), {})
            durum = {"o_auth": "oauth", "oauth": "oauth", "not_logged_in": "giris"}.get(sunucu.get("auth_status"))
            if durum:
                return {"durum": durum}
        if arac == "claude":
            for satir in p.stdout.splitlines():
                if not satir.strip().lower().startswith("status:"):
                    continue
                if "needs authentication" in satir.lower():
                    return {"durum": "giris"}
                if p.returncode == 0 and "connected" in satir.lower() and "disconnected" not in satir.lower():
                    return {"durum": "oauth"}
                break
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return {"durum": "belirsiz"}


def composio_hesaplar(ek):
    uygulamalar = uygulama_adlari(ek)
    exe = cli_bul("codex")
    if not exe:
        raise ValueError("Hesap listesini okumak için Codex CLI gerekli.")
    codex_home = _codex_config_yolu().parent
    try:
        sunucular = tomllib.loads(_codex_config_yolu().read_text(encoding="utf-8-sig")).get("mcp_servers", {})
    except FileNotFoundError:
        sunucular = {}
    ad = next((ad for ad, kayit in sunucular.items()
               if kayit.get("enabled") is not False and _composio_connect_mi(kayit.get("url") or "")), "")
    anahtar = ""
    kaynak = "Codex Composio oturumu"
    if not ad:
        kayitli = (anahtar_oku().get("composio"), os.environ.get("COMPOSIO_API_KEY"))
        anahtar = next((k.strip() for k in kayitli if isinstance(k, str) and k.strip().startswith("ck_")), "")
        if not anahtar:
            raise ValueError("Hesap listesini okumak için Composio’yu Codex’e bağla veya Connect anahtarını kaydet.")
        ad = "konsey_composio_hesaplar"
        while ad in sunucular:
            ad += "_"
        kaynak = "Composio Connect"
    hesaplar, okunamayan = codex_hesaplari(exe, codex_home, sunucular, ad, uygulamalar, anahtar=anahtar)
    return {"hesaplar": hesaplar, "kaynak": kaynak, "okunamayan": okunamayan}


def composio_bagla(api_key="", url=COMPOSIO_CONNECT, araclar=None, ad="composio"):
    url = str(url or COMPOSIO_CONNECT).strip()
    hedef = urllib.parse.urlsplit(url)
    dogrula(hedef.scheme == "https" and hedef.hostname and hedef.username is None, "geçerli bir HTTPS MCP adresi gir")
    connect = hedef.hostname == "connect.composio.dev"
    ad = str(ad or "composio").strip()
    araclar = list(MCP_ARACLAR) if araclar is None else araclar
    girilen = str(api_key or "").strip()
    if girilen:
        dogrula(girilen.startswith("ck_") == connect, (
            "Composio Connect için ck_ ile başlayan kişisel anahtarı kullan."
            if connect else "Toolkit veya oturum URL’si için Composio proje anahtarını kullan."
        ))
    k = girilen
    if not k and (hedef.hostname == "composio.dev" or hedef.hostname.endswith(".composio.dev")):
        mevcut = (anahtar_oku().get("composio"), os.environ.get("COMPOSIO_API_KEY"))
        for ham in mevcut:
            aday = str(ham or "").strip()
            if aday and aday.startswith("ck_") == connect:
                k = aday
                break
    headers = {("x-consumer-api-key" if connect else "x-api-key"): k} if k else {}
    sonuc = mcp_ekle(ad, araclar, "http", url, headers=headers)
    if girilen:
        sonuc["composio"]["anahtar"] = anahtar_kaydet("composio", girilen)["composio"]
    return sonuc


class _DpapiBlob:
    """CRYPT_INTEGER_BLOB (DATA_BLOB) ctypes sarmalayıcısı; yalnız Windows'ta oluşturulur."""

    @staticmethod
    def sinif():
        import ctypes
        from ctypes import wintypes

        class BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.c_void_p)]
        return BLOB


def _dpapi_sifrele(metin):
    """MCP-08: Windows DPAPI (CryptProtectData, kullanıcı oturumuna bağlı). Çıktı 'dpapi:' + base64. Windows dışı/hata → metin aynen döner."""
    metin = str(metin or "")
    if not metin or metin.startswith("dpapi:") or os.name != "nt":
        return metin
    try:
        import ctypes
        from ctypes import wintypes
        BLOB = _DpapiBlob.sinif()
        ham = metin.encode("utf-8")
        tampon = ctypes.create_string_buffer(ham, len(ham))
        girdi, cikti = BLOB(len(ham), ctypes.addressof(tampon)), BLOB()
        crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
        crypt32.CryptProtectData.argtypes = [ctypes.POINTER(BLOB), wintypes.LPCWSTR, ctypes.POINTER(BLOB), ctypes.c_void_p,
                                             ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(BLOB)]
        crypt32.CryptProtectData.restype = wintypes.BOOL
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        if not crypt32.CryptProtectData(ctypes.byref(girdi), "konsey-imap", None, None, None, 0, ctypes.byref(cikti)):
            return metin
        try:
            return "dpapi:" + base64.b64encode(ctypes.string_at(cikti.pbData, cikti.cbData)).decode("ascii")
        finally:
            kernel32.LocalFree(cikti.pbData)
    except Exception:
        return metin


def _dpapi_coz(metin):
    """'dpapi:' önekli metni çözer; öneksiz (eski düz metin) parola aynen döner. Çözülemezse '' (başka kullanıcı/makine)."""
    metin = str(metin or "")
    if not metin.startswith("dpapi:"):
        return metin
    if os.name != "nt":
        return ""
    try:
        import ctypes
        from ctypes import wintypes
        BLOB = _DpapiBlob.sinif()
        ham = base64.b64decode(metin[6:])
        tampon = ctypes.create_string_buffer(ham, len(ham))
        girdi, cikti = BLOB(len(ham), ctypes.addressof(tampon)), BLOB()
        crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
        crypt32.CryptUnprotectData.argtypes = [ctypes.POINTER(BLOB), ctypes.c_void_p, ctypes.POINTER(BLOB), ctypes.c_void_p,
                                               ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(BLOB)]
        crypt32.CryptUnprotectData.restype = wintypes.BOOL
        kernel32.LocalFree.argtypes = [ctypes.c_void_p]
        if not crypt32.CryptUnprotectData(ctypes.byref(girdi), None, None, None, None, 0, ctypes.byref(cikti)):
            return ""
        try:
            return ctypes.string_at(cikti.pbData, cikti.cbData).decode("utf-8")
        finally:
            kernel32.LocalFree(cikti.pbData)
    except Exception:
        return ""


def imap_oku():
    """Diskteki imap.json'u okur; DPAPI'li parolalar bellekte çözülür (eski düz metin parolalar olduğu gibi okunur)."""
    try:
        d = json.loads(oku_atomik(IMAP_DOSYA, "utf-8-sig"))
        if isinstance(d, dict) and isinstance(d.get("hesaplar"), dict):
            for h in d["hesaplar"].values():
                if isinstance(h, dict) and str(h.get("parola") or "").startswith("dpapi:"):
                    cozulen = _dpapi_coz(h["parola"])
                    if not cozulen:
                        h["_parola_ham"] = h["parola"]  # çözülemeyen kayıt (başka kullanıcı) yazarken kaybolmasın
                    h["parola"] = cozulen
            return d
    except (FileNotFoundError, ValueError):  # okunamıyorsa boş SAYILMAZ: kaydeden üstüne yazıp diğer hesapları silerdi
        pass
    return {"aktif": "varsayilan", "hesaplar": {}}


def imap_yaz(veri):
    """Parolalar diskte DPAPI ile şifreli ('dpapi:...') saklanır; DPAPI yoksa (Windows dışı) düz metin kalır."""
    KOK.mkdir(exist_ok=True)
    disk = json.loads(json.dumps(veri))
    for h in (disk.get("hesaplar") or {}).values():
        if isinstance(h, dict):
            ham = h.pop("_parola_ham", "")
            h["parola"] = _dpapi_sifrele(h.get("parola")) if h.get("parola") else ham
    yaz_atomik(IMAP_DOSYA, json.dumps(disk, ensure_ascii=False, indent=1))


def _imap_aktif_hesap():
    veri = imap_oku()
    h = veri["hesaplar"].get(veri.get("aktif") or "varsayilan")
    return h if isinstance(h, dict) else {}


def _imap_hesap_ozeti(h):
    return {
        "eposta": h.get("eposta", ""),
        "kullanici": h.get("kullanici", ""),
        "imap_host": h.get("imap_host", ""),
        "imap_port": h.get("imap_port", 993),
        "imap_ssl": bool(h.get("imap_ssl", True)),
        "smtp_host": h.get("smtp_host", ""),
        "smtp_port": h.get("smtp_port", 465),
        "smtp_ssl": bool(h.get("smtp_ssl", True)),
        "parola_var": bool(h.get("parola")),
        "araclar": h.get("araclar"),
    }


def imap_durum_getir(mcp_liste=None):
    sonuc = {"hesap": _imap_hesap_ozeti(_imap_aktif_hesap())}
    liste = mcp_liste or []
    for a in MCP_ARACLAR:
        bul = next((m for m in liste if m["arac"] == a and (m["ad"].lower() == "imap-mail" or "imap_mcp.py" in m["hedef"].lower())), None)
        sonuc[a] = {"var": bool(bul), "etkin": bool(bul and bul["durum"] == "etkin"), "ad": bul["ad"] if bul else ""}
    return sonuc


def _imap_ayar_hazirla(d):
    dogrula(isinstance(d, dict), "geçersiz IMAP ayarları")
    eposta = str(d.get("eposta") or "").strip()
    dogrula("@" in eposta and len(eposta) <= 120, "geçerli bir e-posta adresi gir")
    imap_host = str(d.get("imap_host") or "").strip()
    dogrula(imap_host and re.match(r"^[A-Za-z0-9.\-:]{1,120}$", imap_host), "geçerli bir IMAP sunucusu gir")
    imap_port = int(d.get("imap_port") or 993)
    dogrula(1 <= imap_port <= 65535, "IMAP portu 1–65535 arasında olmalı")
    imap_ssl = bool(d.get("imap_ssl", True))
    kullanici = str(d.get("kullanici") or eposta).strip()
    smtp_host = str(d.get("smtp_host") or imap_host).strip()
    dogrula(smtp_host and re.match(r"^[A-Za-z0-9.\-:]{1,120}$", smtp_host), "geçerli bir SMTP sunucusu gir")
    smtp_ssl = bool(d.get("smtp_ssl", True))
    smtp_port = int(d.get("smtp_port") or (465 if smtp_ssl else 587))
    dogrula(1 <= smtp_port <= 65535, "SMTP portu 1–65535 arasında olmalı")
    ayar = {
        "eposta": eposta,
        "kullanici": kullanici,
        "imap_host": imap_host,
        "imap_port": imap_port,
        "imap_ssl": imap_ssl,
        "smtp_host": smtp_host,
        "smtp_port": smtp_port,
        "smtp_ssl": smtp_ssl,
    }
    mevcut = _imap_aktif_hesap()
    parola = str(d.get("parola") or "")
    if not parola and all(mevcut.get(k) == v for k, v in ayar.items()):
        parola = str(mevcut.get("parola") or "")
    dogrula(parola, "Bu hesap ve sunucu ayarları için e-posta parolasını veya uygulama şifresini gir")
    ayar["parola"] = parola
    araclar = d.get("araclar", mevcut.get("araclar"))
    if isinstance(araclar, list):
        dogrula(all(a in MCP_ARACLAR for a in araclar), "geçersiz hedef CLI")
        ayar["araclar"] = list(dict.fromkeys(araclar))
    return ayar


def _imap_hesabi_kaydet(ayar):
    with _imap_kilit:
        veri = imap_oku()
        aktif = veri.get("aktif") or "varsayilan"
        veri["hesaplar"][aktif] = ayar
        veri["aktif"] = aktif
        imap_yaz(veri)
    return _imap_hesap_ozeti(ayar)


def imap_kaydet(d):
    return {"tamam": True, "hesap": _imap_hesabi_kaydet(_imap_ayar_hazirla(d))}


def imap_test_et(d):
    ayar = _imap_ayar_hazirla(d)
    m = None
    try:
        ctx = ssl.create_default_context()
        if ayar["imap_ssl"]:
            m = imaplib.IMAP4_SSL(ayar["imap_host"], ayar["imap_port"], timeout=12, ssl_context=ctx)
        else:
            m = imaplib.IMAP4(ayar["imap_host"], ayar["imap_port"], timeout=12)
            try:
                tip, _ = m.starttls(ssl_context=ctx)
                dogrula(tip == "OK", f"sunucu STARTTLS'i reddetti ({tip})")
            except Exception as e:
                try:
                    m.shutdown()
                except Exception:
                    pass
                m = None  # login'e ASLA düz metin parolayla geçilmez
                raise AssertionError(f"IMAP STARTTLS başarısız: {e}") from e
        m.login(ayar["kullanici"], ayar["parola"])
        tip, veri = m.select("INBOX", readonly=True)
        dogrula(tip == "OK", "INBOX açılamadı")
        ileti = int((veri[0] or b"0").decode("ascii", "replace") or 0)
        _, klist = m.list()
        klasor_sayisi = len([x for x in (klist or []) if isinstance(x, bytes)])
    except (imaplib.IMAP4.error, OSError, ValueError) as e:
        raise AssertionError(f"IMAP bağlantı hatası: {e}")
    finally:
        if m is not None:
            try:
                m.logout()
            except Exception:
                pass
    sonuc = {"tamam": True, "ileti_sayisi": ileti, "klasor_sayisi": klasor_sayisi,
             "mesaj": f"IMAP bağlantısı başarılı (INBOX: {ileti} ileti, {klasor_sayisi} klasör)"}
    if d.get("kaydet") is True:
        sonuc["hesap"] = _imap_hesabi_kaydet(ayar)
    return sonuc


def imap_bagla(d):
    ayar = _imap_ayar_hazirla(d)
    araclar = d.get("araclar") if isinstance(d.get("araclar"), list) and d.get("araclar") else list(MCP_ARACLAR)
    py_exe = Path(sys.executable)
    if py_exe.name.lower().startswith("pythonw"):
        py_exe = py_exe.with_name("python.exe")
    imap_script = Path(__file__).with_name("imap_mcp.py")
    dogrula(imap_script.exists(), f"imap_mcp.py bulunamadı ({imap_script}); kurulumu yenile")
    with _imap_kilit:  # MCP-07: kurulum tümden başarısız olursa hesap kaydı eski hâline döner
        onceki_dosya_var = IMAP_DOSYA.exists()
        onceki_veri = imap_oku()
    aktif = onceki_veri.get("aktif") or "varsayilan"
    _imap_hesabi_kaydet(ayar)
    try:
        sonuc = mcp_ekle("imap-mail", araclar, "stdio", str(py_exe), args=[str(imap_script)])
    except AssertionError as e:
        with _imap_kilit:
            if onceki_dosya_var:
                imap_yaz(onceki_veri)
            else:
                IMAP_DOSYA.unlink(missing_ok=True)
        raise AssertionError(f"{e} (IMAP hesap kaydı geri alındı: {aktif})") from e
    return sonuc


def _imap_mcp_mi(m):
    return m["ad"].lower() == "imap-mail" or "imap_mcp.py" in m["hedef"].lower()


def imap_kaldir(kimlik_sil=False):
    """MCP-07: her hedef CLI'daki sonuç ayrı raporlanır; kalan kayıt varsa tamam=False + uyarı. Hata sessizce yutulmaz."""
    mevcut = mcpler_getir(yenile=True)
    cli_sonuclari = {}
    for m in mevcut["mcpler"]:
        if m["arac"] in MCP_ARACLAR and _imap_mcp_mi(m) and m.get("proje_uyumlu", True):
            anahtar = m["arac"] if m.get("kapsam_tur") != "proje" else f"{m['arac']}:{m['kapsam']}"
            try:
                mcp_sil(m["ad"], m["arac"], m.get("kapsam_tur") or "", m.get("proje_yolu") or "")
                cli_sonuclari[anahtar] = {"tamam": True, "mesaj": "kaldırıldı"}
            except AssertionError as e:
                cli_sonuclari[anahtar] = {"tamam": False, "mesaj": str(e) or "silinemedi"}
    kimlik_silindi = False
    if kimlik_sil:
        with _imap_kilit:
            IMAP_DOSYA.unlink(missing_ok=True)
            kimlik_silindi = not IMAP_DOSYA.exists()
    son = mcpler_getir(yenile=True)
    kalanlar = [f"{m['arac']}:{m['ad']}" for m in son["mcpler"]
                if m["arac"] in MCP_ARACLAR and _imap_mcp_mi(m) and m.get("proje_uyumlu", True)]
    sonuc = {**son, "cli_sonuclari": cli_sonuclari, "kalanlar": kalanlar, "kimlik_silindi": kimlik_silindi, "tamam": len(kalanlar) == 0}
    if kalanlar:
        sonuc["uyari"] = ("IMAP MCP şu hedeflerde hâlâ kayıtlı: " + ", ".join(kalanlar) + ". "
                          + "; ".join(f"{k}: {v['mesaj']}" for k, v in cli_sonuclari.items() if not v["tamam"]))
    return sonuc


def _frontmatter_oku(metin):
    if not metin.startswith("---"):
        return {}
    son = metin.find("\n---", 3)
    if son == -1:
        return {}
    blok = metin[3:son].splitlines()
    veri, aktif_anahtar, coklu = {}, None, []
    for l in blok:
        if aktif_anahtar and (l.startswith("  ") or l.startswith("\t") or not l.strip()):
            coklu.append(l.strip())
            continue
        if aktif_anahtar:
            veri[aktif_anahtar] = " ".join(x for x in coklu if x)
            aktif_anahtar, coklu = None, []
        if ":" in l:
            k, _, v = l.partition(":")
            k, v = k.strip(), v.strip()
            if v in (">", ">-", "|", "|-"):
                aktif_anahtar, coklu = k, []
            else:
                veri[k] = v.strip('"\'')
    if aktif_anahtar:
        veri[aktif_anahtar] = " ".join(x for x in coklu if x)
    return veri


def _skill_kaynak_listesi():
    """SKILL-07: [(kaynak_id, etiket, dizin, yazilabilir)]. Yazılabilir olanlar SKILL_HEDEFLER'den (test/monkeypatch uyumlu), salt-okunurlar SKILL_KAYNAKLAR'dan gelir."""
    liste = [(h, SKILL_KAYNAKLAR.get(h, {}).get("etiket", h), kok, True) for h, kok in SKILL_HEDEFLER.items()]
    liste += [(k, v["etiket"], v["yol"], False) for k, v in SKILL_KAYNAKLAR.items() if v.get("salt_oku") and k not in SKILL_HEDEFLER]
    return liste


def skiller_getir():
    sonuc = []
    for kaynak_id, kaynak, dizin, yazilabilir in _skill_kaynak_listesi():
        if not dizin.is_dir():
            continue
        try:
            altlar = sorted(dizin.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for alt in altlar:
            if not alt.is_dir() or alt.name.startswith("."):
                continue
            sm = alt / "SKILL.md"
            if not sm.exists():
                continue
            try:
                _skill_yol_dogrula(dizin, alt)
                _skill_yol_dogrula(alt, sm)
                metin = sm.read_text(encoding="utf-8", errors="replace")
            except (OSError, AssertionError):
                continue
            fm = _frontmatter_oku(metin)
            sonuc.append({
                "ad": fm.get("name") or alt.name,
                "kaynak": kaynak,
                "kaynak_id": kaynak_id,
                "salt_oku": not yazilabilir,
                "aciklama": kisalt(fm.get("description") or "", 260),
                "yol": str(sm),
                "icerik": metin[:6000],
            })
    return sorted(sonuc, key=lambda s: (s["kaynak"], s["ad"].lower()))


def skill_md_olustur(ad, aciklama, govde):
    """Tüm CLI'lar (Claude, Codex, Agy) için geçerli SKILL.md metni üretir."""
    ad = str(ad or "").strip()
    aciklama = " ".join(str(aciklama or "").split())
    govde = str(govde or "").strip()
    return f"---\nname: {ad}\ndescription: {json.dumps(aciklama, ensure_ascii=False)}\n---\n\n{govde}\n"


def skill_govde_ayir(metin):
    fm = _frontmatter_oku(metin)
    if metin.startswith("---"):
        son = metin.find("\n---", 3)
        if son != -1:
            return fm, metin[son + 4:].lstrip("\r\n")
    return fm, metin


def skill_denetle(ad, aciklama, govde):
    ad = str(ad or "").strip()
    aciklama = str(aciklama or "").strip()
    govde = str(govde or "").strip()
    baslik_var = bool(re.search(r"^#{1,3}\s+\S", govde, re.M))
    adim_var = bool(re.search(r"^(?:[-*]|\d+\.)\s+\S", govde, re.M))
    kisit_var = bool(re.search(r"(kural|kısıt|yasak|onay|çıktı|output|rule|never)", govde, re.I))
    sir_yok = not re.search(r"(?:sk-[A-Za-z0-9]{16,}|ck_[A-Za-z0-9]{12,}|AIza[A-Za-z0-9_\-]{20,}|ghp_[A-Za-z0-9]{20,})", aciklama + "\n" + govde)
    boyut_ok = len(govde) <= 15000 and len(govde) >= 60
    tetik_ok = len(aciklama) >= 30 and bool(re.search(r"(kullan|zaman|gerektiğinde|when|use)", aciklama, re.I))
    ad_ok = len(ad) >= 2 and bool(SKILL_AD.match(ad))
    maddeler = [
        {"ok": ad_ok, "etiket": "Geçerli kebab-case ad", "puan": 15},
        {"ok": len(aciklama) >= 30, "etiket": "Açıklama >= 30 karakter", "puan": 15},
        {"ok": tetik_ok, "etiket": "Ne zaman tetikleneceği yazılı", "puan": 15},
        {"ok": baslik_var and adim_var, "etiket": "Başlıklar ve adım listesi var", "puan": 20},
        {"ok": kisit_var, "etiket": "Kural / onay / çıktı bölümü var", "puan": 15},
        {"ok": boyut_ok, "etiket": "Öz ve yeterli gövde (60–15000 kr)", "puan": 10},
        {"ok": sir_yok, "etiket": "Gizli anahtar/parola sızıntısı yok", "puan": 10},
    ]
    puan = sum(m["puan"] for m in maddeler if m["ok"])
    uyarilar = [m["etiket"] for m in maddeler if not m["ok"]]
    return {"puan": puan, "uyarilar": uyarilar, "maddeler": [{"ok": m["ok"], "etiket": m["etiket"]} for m in maddeler]}


SKILL_IKILI_UZANTI = frozenset((".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".pdf", ".zip", ".gz", ".tar", ".7z", ".exe", ".dll",
                                ".so", ".dylib", ".pyc", ".woff", ".woff2", ".ttf", ".otf", ".mp3", ".mp4", ".wav", ".mov", ".docx", ".xlsx",
                                ".pptx", ".bin", ".db", ".sqlite"))
SKILL_ENV_ATLA = frozenset(("__pycache__", ".git", "node_modules", ".venv"))
SKILL_EK_METIN_SINIR = 30_000
SKILL_YEDEK = KOK / "skill-yedek"  # SKILL-03: eşitlemede üzerine yazılan/silinen dosyaların yedeği


def _sha256_dosya(f):
    boyut = f.stat().st_size
    if boyut > 20_000_000:  # çok büyük dosyada tam özet yerine boyut imzası (envanter yavaşlamasın)
        return f"boyut:{boyut}"
    h = hashlib.sha256()
    with open(f, "rb") as fh:
        for blok in iter(lambda: fh.read(1 << 20), b""):
            h.update(blok)
    return h.hexdigest()


def _skill_envanter(dizin):
    """SKILL-03: göreli yol → SHA-256. Kapsam = esitle'nin kopyaladığı şey: SKILL.md + scripts/ references/ assets/."""
    env = {}
    dizin = Path(dizin)
    adaylar = [dizin / "SKILL.md"]
    for ek_k in SKILL_EK_KLASORLER:
        kd = dizin / ek_k
        _skill_yol_dogrula(dizin, kd)
        if kd.is_dir() and not kd.is_symlink():
            try:
                adaylar.extend(sorted(kd.rglob("*")))
            except OSError:
                pass
    for f in adaylar:
        try:
            _skill_yol_dogrula(dizin, f)
            if not f.is_file() or f.is_symlink():
                continue
            rel = f.relative_to(dizin)
            if any(p in SKILL_ENV_ATLA for p in rel.parts) or f.suffix.lower() == ".pyc":
                continue
            env[rel.as_posix()] = _sha256_dosya(f)
        except OSError:
            continue
        if len(env) >= 2000:
            break
    return env


def _skill_ek_oku(f, kok):
    """SKILL-02: ek dosyayı sıkı UTF-8 ile okur; ikili/çözülemeyen/çok büyük dosya metin olarak ASLA döndürülmez (errors='replace' yok)."""
    _skill_yol_dogrula(kok, f)
    rel = f.relative_to(kok).as_posix()
    boyut = f.stat().st_size
    sha = _sha256_dosya(f)
    ikili = {"yol": rel, "ikili": True, "boyut": boyut, "sha256": sha}
    if f.suffix.lower() in SKILL_IKILI_UZANTI:
        return ikili
    if boyut > SKILL_EK_METIN_SINIR:
        return {**ikili, "atlandi": "buyuk"}
    ham = f.read_bytes()
    if b"\x00" in ham:
        return ikili
    try:
        metin = ham.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return ikili
    return {"yol": rel, "ikili": False, "boyut": boyut, "sha256": sha, "icerik": metin}


def skiller_matris_getir():
    gruplar = {}
    for h, kok in SKILL_HEDEFLER.items():
        if not kok.is_dir():
            continue
        try:
            altlar = sorted(kok.iterdir(), key=lambda p: p.name.lower())
        except OSError:
            continue
        for alt in altlar:
            if not alt.is_dir() or alt.name.startswith("."):
                continue
            sm = alt / "SKILL.md"
            if not sm.exists():
                continue
            try:
                _skill_yol_dogrula(kok, alt)
                _skill_yol_dogrula(alt, sm)
                metin = sm.read_text(encoding="utf-8", errors="replace")
                envanter = _skill_envanter(alt)
            except (OSError, AssertionError):
                continue
            g = gruplar.setdefault(alt.name, {"klasor": alt.name, "kopyalar": {}, "salt_oku": {}})
            g["kopyalar"][h] = {"yol": str(sm), "metin": metin, "hash": hashlib.sha1(metin.encode("utf-8")).hexdigest()[:12],
                                "dir": alt, "envanter": envanter}
    for kaynak_id, _etiket, kok, yazilabilir in _skill_kaynak_listesi():  # salt-okunur kaynaklar yalnız bilgi amaçlı
        if yazilabilir or not kok.is_dir():
            continue
        for ad_k, g in gruplar.items():
            sm = kok / ad_k / "SKILL.md"
            if sm.exists():
                try:
                    _skill_yol_dogrula(kok, kok / ad_k)
                    _skill_yol_dogrula(kok / ad_k, sm)
                    dosya_sayisi = len(_skill_envanter(kok / ad_k))
                except (OSError, AssertionError):
                    continue
                g["salt_oku"][kaynak_id] = {"var": True, "yol": str(sm), "dosya_sayisi": dosya_sayisi}

    sonuc = []
    for klasor_ad in sorted(gruplar, key=str.lower):
        kopyalar = gruplar[klasor_ad]["kopyalar"]
        birincil_h = next((h for h in ("claude", "agy", "codex") if h in kopyalar), next(iter(kopyalar)))
        birincil = kopyalar[birincil_h]
        fm, govde = skill_govde_ayir(birincil["metin"])
        aciklama = fm.get("description") or ""
        ad = fm.get("name") or klasor_ad
        ek_dosyalar = []
        for ek_k in SKILL_EK_KLASORLER:
            kd = birincil["dir"] / ek_k
            if kd.is_dir():
                for f in sorted(kd.rglob("*")):
                    if f.is_file() and not f.is_symlink() and not any(p in SKILL_ENV_ATLA for p in f.relative_to(birincil["dir"]).parts) and f.suffix.lower() != ".pyc":
                        try:
                            ek_dosyalar.append(_skill_ek_oku(f, birincil["dir"]))
                        except OSError:
                            pass
        hedefler = {}
        for h in SKILL_HEDEFLER:
            k = kopyalar.get(h)
            hedefler[h] = {"var": bool(k), "yol": k["yol"] if k else "", "hash": k["hash"] if k else "",
                           "dosya_sayisi": len(k["envanter"]) if k else 0}
        # SKILL-03: senkron = TÜM dosya envanterleri (SKILL.md + scripts/references/assets) aynı mı; fark_ozeti birincil kopyaya göre
        farkli, eksik, fazla = [], [], []
        ref = birincil["envanter"]
        for h, k in kopyalar.items():
            if h == birincil_h:
                continue
            for rel, sha in ref.items():
                if rel not in k["envanter"]:
                    eksik.append(f"{h}:{rel}")
                elif k["envanter"][rel] != sha:
                    farkli.append(f"{h}:{rel}")
            fazla += [f"{h}:{rel}" for rel in k["envanter"] if rel not in ref]
        senkron = len({tuple(sorted(k["envanter"].items())) for k in kopyalar.values()}) <= 1
        kayit = {
            "ad": klasor_ad,
            "gorunen_ad": ad,
            "aciklama": aciklama,
            "govde": govde,
            "icerik": birincil["metin"][:20000],
            "birincil": birincil_h,
            "hedefler": hedefler,
            "senkron": senkron,
            "fark_ozeti": {"farkli": farkli, "eksik": eksik, "fazla": fazla},
            "tum_cliler": all(hedefler[h]["var"] for h in SKILL_HEDEFLER),
            "ek_dosyalar": ek_dosyalar[:15],
            "salt_oku_kopyalar": gruplar[klasor_ad]["salt_oku"],
            "kalite": skill_denetle(klasor_ad, aciklama, govde),
            "korumali": any(_korumali_skill_yolu_mu(k["dir"]) for k in kopyalar.values()),
        }
        if not senkron and len(kopyalar) > 1:  # SKILL-04: kopyalar farklıysa form hangi kopyadan yüklenecek seçilebilsin
            kayit["kopyalar"] = {}
            for h, k in kopyalar.items():
                kfm, kgovde = skill_govde_ayir(k["metin"])
                kayit["kopyalar"][h] = {"aciklama": kfm.get("description") or "", "govde": kgovde, "hash": k["hash"], "dosya_sayisi": len(k["envanter"])}
        sonuc.append(kayit)
    return sonuc


def _ek_dosya_yolu_temiz(rel):
    rel = str(rel or "").replace("\\", "/").strip().lstrip("/")
    dogrula(rel and ".." not in rel.split("/"), "geçersiz ek dosya yolu")
    parcalar = [p for p in rel.split("/") if p]
    dogrula(len(parcalar) >= 2 and parcalar[0] in SKILL_EK_KLASORLER, "ek dosya scripts/, references/ veya assets/ altında olmalı")
    dogrula(all(re.match(r"^[\w.\-]+$", p) for p in parcalar), "ek dosya adında geçersiz karakter")
    return "/".join(parcalar)


def _skill_yol_dogrula(kok, yol, yazma=False):
    try:
        dogrula(yol.resolve().is_relative_to(kok.resolve()), "güvensiz skill yolu")
        if yazma:
            dogrula(not _korumali_skill_yolu_mu(yol), "korumalı skill yolu")
    except RuntimeError as e:
        raise AssertionError("güvensiz skill yolu") from e


def skill_kaydet(ad, aciklama, govde, hedefler, ek_dosyalar=None):
    ad = str(ad or "").strip().lower()
    dogrula(len(ad) >= 2 and SKILL_AD.match(ad), "skill adı 2–60 karakter küçük harf/rakam/tire olmalı")
    aciklama = str(aciklama or "").strip()
    dogrula(aciklama and len(aciklama) <= 600, "açıklama boş ya da çok uzun (<= 600)")
    govde = str(govde or "").strip()
    dogrula(govde and len(govde) <= 50_000, "skill gövdesi boş ya da çok uzun")
    dogrula(isinstance(hedefler, list) and hedefler and all(h in SKILL_HEDEFLER for h in hedefler), "en az bir geçerli hedef CLI seç")
    temiz_ekler = []
    for e in (ek_dosyalar or [])[:15]:
        if (e or {}).get("ikili"):  # SKILL-02: ikili/okunamayan ek dosya metin olarak üzerine yazılmaz (kopyada olduğu gibi kalır)
            continue
        rel = _ek_dosya_yolu_temiz((e or {}).get("yol"))
        icerik = str((e or {}).get("icerik") or "")
        dogrula(len(icerik) <= 50_000, f"ek dosya çok büyük: {rel}")
        temiz_ekler.append((rel, icerik))
    tam_md = skill_md_olustur(ad, aciklama, govde)
    for h in hedefler:  # hiçbir şey yazılmadan önce hepsi denetlenir
        dizin = SKILL_HEDEFLER[h] / ad
        dogrula(not _korumali_skill_yolu_mu(dizin), "Konsey panelinin kendi korumalı skill klasörü üzerine yazılamaz")
        _skill_yol_dogrula(SKILL_HEDEFLER[h], dizin, yazma=True)
        for rel in ["SKILL.md", *(rel for rel, _ in temiz_ekler)]:
            _skill_yol_dogrula(dizin, dizin / rel, yazma=True)
    for h in hedefler:
        dizin = SKILL_HEDEFLER[h] / ad
        dizin.mkdir(parents=True, exist_ok=True)
        (dizin / "SKILL.md").write_bytes(tam_md.encode("utf-8"))
        for rel, icerik in temiz_ekler:
            hedef_f = dizin / rel
            hedef_f.parent.mkdir(parents=True, exist_ok=True)
            hedef_f.write_bytes(icerik.encode("utf-8"))  # newline çevirisi yok: bayt düzeyinde aynı kalır (senkron karşılaştırması)
    return {"tamam": True, "ad": ad, "yazilan": hedefler, "kalite": skill_denetle(ad, aciklama, govde),
            "skiller": skiller_getir(), "birlesik": skiller_matris_getir()}


def _skill_yedekle(yedek_kok, h, dst_dir, rel):
    """SKILL-03: üzerine yazılacak/silinecek dosyanın küçük yedeği (~/.konsey/skill-yedek/<ad>/<zaman>/<cli>/<yol>)."""
    kaynak_f = Path(dst_dir) / rel
    if not kaynak_f.is_file():
        return
    try:
        hedef_f = Path(yedek_kok) / h / rel
        hedef_f.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(kaynak_f, hedef_f)
    except OSError as e:
        raise AssertionError(f"yedek alınamadı, eşitleme durduruldu ({h}/{rel}): {e}") from e


def skill_esitle(ad, kaynak, hedefler, birebir=False):
    """kaynak kopyadaki dosyaları (SKILL.md + scripts/references/assets) hedeflere yazar. birebir=True: hedefte kaynakta olmayan fazla ek dosyalar da silinir.
    Değişen/silinen her dosya önce SKILL_YEDEK altına yedeklenir."""
    ad = str(ad or "").strip()
    dogrula(re.match(r"^[\w.\-]{1,60}$", ad) and not ad.startswith("."), "geçersiz skill adı")
    dogrula(kaynak in SKILL_HEDEFLER, "geçersiz kaynak CLI")
    dogrula(isinstance(hedefler, list) and hedefler and all(h in SKILL_HEDEFLER for h in hedefler), "geçersiz hedef CLI")
    src_dir = SKILL_HEDEFLER[kaynak] / ad
    _skill_yol_dogrula(SKILL_HEDEFLER[kaynak], src_dir)
    _skill_yol_dogrula(src_dir, src_dir / "SKILL.md")
    dogrula((src_dir / "SKILL.md").exists(), f"{kaynak} içinde '{ad}' bulunamadı")
    for h in hedefler:
        dogrula(h == kaynak or not _korumali_skill_yolu_mu(SKILL_HEDEFLER[h] / ad), "Konsey panelinin kendi korumalı skill klasörü üzerine eşitlenemez")
    env_src = _skill_envanter(src_dir)
    for h in hedefler:
        if h == kaynak:
            continue
        dst_dir = SKILL_HEDEFLER[h] / ad
        _skill_yol_dogrula(SKILL_HEDEFLER[h], dst_dir, yazma=True)
        for rel in env_src:
            _skill_yol_dogrula(src_dir, src_dir / rel)
            _skill_yol_dogrula(dst_dir, dst_dir / rel, yazma=True)
        if birebir and dst_dir.is_dir():
            for rel in _skill_envanter(dst_dir):
                _skill_yol_dogrula(dst_dir, dst_dir / rel, yazma=True)
            for ek_k in SKILL_EK_KLASORLER:
                _skill_yol_dogrula(dst_dir, dst_dir / ek_k, yazma=True)
    yedek_kok = SKILL_YEDEK / ad / time.strftime("%Y%m%d-%H%M%S")
    yazilan, silinen = 0, 0
    for h in hedefler:
        if h == kaynak:
            continue
        dst_dir = SKILL_HEDEFLER[h] / ad
        env_dst = _skill_envanter(dst_dir) if dst_dir.is_dir() else {}
        dst_dir.mkdir(parents=True, exist_ok=True)
        for rel, sha in env_src.items():
            if env_dst.get(rel) == sha:
                continue
            if rel in env_dst:
                _skill_yedekle(yedek_kok, h, dst_dir, rel)
            hedef_f = dst_dir / rel
            hedef_f.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_dir / rel, hedef_f)
            yazilan += 1
        if birebir:
            for rel in env_dst:
                if rel not in env_src and rel != "SKILL.md":
                    _skill_yedekle(yedek_kok, h, dst_dir, rel)
                    (dst_dir / rel).unlink(missing_ok=True)
                    silinen += 1
            for ek_k in SKILL_EK_KLASORLER:  # boşalan alt klasörleri temizle
                kd = dst_dir / ek_k
                if kd.is_dir():
                    for d in sorted((x for x in kd.rglob("*") if x.is_dir()), key=lambda x: len(x.parts), reverse=True):
                        try:
                            _skill_yol_dogrula(dst_dir, d, yazma=True)
                            d.rmdir()
                        except OSError:
                            pass
    return {"tamam": True, "ad": ad, "kaynak": kaynak, "birebir": bool(birebir), "yazilan": yazilan, "silinen": silinen,
            "yedek": str(yedek_kok) if (yedek_kok.exists()) else "", "skiller": skiller_getir(), "birlesik": skiller_matris_getir()}


def skill_sil(ad, hedefler):
    ad = str(ad or "").strip()
    dogrula(re.match(r"^[\w.\-]{1,60}$", ad) and not ad.startswith("."), "geçersiz skill adı")
    dogrula(isinstance(hedefler, list) and hedefler and all(h in SKILL_HEDEFLER for h in hedefler), "geçersiz hedef CLI")
    for h in hedefler:  # önce hepsi denetlenir: yarım silme olmasın
        dogrula(not (ad.lower() == "konsey" and h == "claude") and not _korumali_skill_yolu_mu(SKILL_HEDEFLER[h] / ad), "Konsey panelinin kendi korumalı skill klasörü silinemez")
    for h in hedefler:
        kok = SKILL_HEDEFLER[h].resolve()
        hedef = (kok / ad).resolve()
        dogrula(hedef.parent == kok, "güvensiz yol")
        if hedef.is_dir():
            shutil.rmtree(hedef)
    return {"tamam": True, "skiller": skiller_getir(), "birlesik": skiller_matris_getir()}


TASLAK_ZAMAN = 300  # saniye: CLI üyeleri küçük bir taslak için bile 80-90 sn sürebiliyor


def _tek_model_cagir(istem, arac, model, efor="", zaman=None):
    """Kayıtlı herhangi bir araç ve modelle tek seferlik metin yanıtı alır."""
    zaman = zaman or TASLAK_ZAMAN
    dogrula(arac in ARACLAR, "geçersiz araç")
    model = str(model or "").strip()
    dogrula(MODEL_ID.match(model), "geçersiz model kimliği")
    efor = efor_dogrula(arac, efor)
    if arac == "openrouter":  # OpenRouter bir CLI değil, API'dir
        key = str(anahtar_oku().get("openrouter") or os.environ.get("OPENROUTER_API_KEY") or "").strip()
        dogrula(key, "OpenRouter API anahtarı kayıtlı değil (MODELLER sekmesinden kaydet)")
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {key}",
                   "HTTP-Referer": "http://127.0.0.1:7777", "X-Title": "Konsey", "User-Agent": "konsey-panel"}
        govde = {"model": model, "messages": [{"role": "user", "content": istem}]}
        if efor:
            govde["reasoning"] = {"effort": efor}
        req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions",
                                     data=json.dumps(govde).encode("utf-8"), headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=zaman) as r:
                veri = json.loads(r.read().decode("utf-8", "replace"))
        except TimeoutError:
            raise AssertionError(f"OpenRouter {zaman} sn içinde yanıt vermedi; daha hızlı bir model dene")
        return (((veri.get("choices") or [{}])[0]).get("message") or {}).get("content") or ""
    exe = cli_bul(arac) or arac
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE_CODE", "CLAUDECODE"))}
    bayrak = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    if arac == "claude":
        cmd, inp = [exe, "-p", istem, "--model", model] + (["--effort", efor] if efor else []), None
    elif arac == "agy":
        cmd, inp = [exe, "--model", model] + (["--effort", efor] if efor and agy_efor_verilir(model) else []) + ["-p=" + istem], None
    elif arac == "opencode":  # OpenCode her zaman CLI ile çalışır
        dogrula(cli_bul("opencode"), "opencode komutu bulunamadı: winget install -e --id Anomaly.OpenCode")
        cmd, inp = [exe, "run", "-m", f"opencode/{model}", istem], None
        env["NO_COLOR"] = "1"
    else:
        efor_bayrak = ["-c", f'model_reasoning_effort="{efor}"'] if efor else []
        cmd, inp = [exe, "exec", "-m", model, *efor_bayrak, "-s", "read-only", "--skip-git-repo-check", "-"], istem.encode("utf-8")
    try:
        r = subprocess.run(cmd, input=inp, env=env, capture_output=True, timeout=zaman,
                           stdin=None if inp else subprocess.DEVNULL, creationflags=bayrak)
    except subprocess.TimeoutExpired:
        raise AssertionError(f"{arac} ({model}) {zaman} sn içinde yanıt vermedi; daha hızlı bir model deneyin veya daha kısa bir bölüm seçin")
    ham = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", (r.stdout or b"").decode("utf-8", "replace")).strip()
    if arac in ("codex", "opencode") and ham:
        temiz = cli_metin_ayikla(arac, ham)
        if temiz:
            ham = temiz
    dogrula(r.returncode == 0 or ham, (r.stderr or b"").decode("utf-8", "replace")[:300] or "model yanıt vermedi")
    return ham


def skill_taslak_uret(istek, arac, model):
    istek = str(istek or "").strip()
    dogrula(5 <= len(istek) <= 4000, "istek 5–4000 karakter olmalı")
    istem = (
        "Sen uzman bir Agent Skill mimarısın. Claude Code, Codex CLI ve Antigravity (Agy) uyumlu profesyonel bir SKILL.md taslağı üret.\n"
        "YANIT OLARAK YALNIZ GEÇERLİ BİR JSON NESNESİ VER (açıklama veya kod bloğu dışında metin yazma):\n"
        '{"ad":"kebab-case-ad","aciklama":"Ne zaman kullanılacağını da belirten net Türkçe açıklama","govde":"# Başlık\\n\\n## Amaç\\n...\\n\\n## Adımlar\\n1. ...\\n\\n## Kurallar ve Onay\\n- ...\\n\\n## Çıktı Biçimi\\n- ..."}\n\n'
        f"Kullanıcı isteği:\n{istek}"
    )
    ham = _tek_model_cagir(istem, arac, model, zaman=TASLAK_ZAMAN)
    parca = re.search(r"\{[\s\S]*\}", ham)
    dogrula(parca, f"JSON taslak üretilemedi: {kisalt(ham, 200)}")
    obj = json.loads(parca.group(0))
    ad = re.sub(r"[^a-z0-9\-]+", "-", str(obj.get("ad") or "yeni-skill").lower()).strip("-")[:58] or "yeni-skill"
    if len(ad) < 2:
        ad = "yeni-skill"
    aciklama = str(obj.get("aciklama") or "").strip()[:600]
    govde = str(obj.get("govde") or "").strip()[:50_000]
    return {"tamam": True, "taslak": {"ad": ad, "aciklama": aciklama, "govde": govde}, "kalite": skill_denetle(ad, aciklama, govde)}


def metin_ai_calistir(istek, metin, arac, model, efor="", kip="degistir", secim=""):
    istek = str(istek or "").strip()
    dogrula(2 <= len(istek) <= 4000, "talimat 2–4000 karakter olmalı")
    dogrula(arac in ARACLAR, "geçersiz araç")
    model = str(model or "").strip()
    dogrula(MODEL_ID.match(model), "geçersiz model kimliği")
    dogrula(kip in ("degistir", "ekle", "secim", "yeni"), "geçersiz kip")
    metin = str(metin or "").strip()[:30_000]
    secim = str(secim or "").strip()[:12_000]
    kural = ("Sen uzman bir Türkçe yazar ve hukuk/belge editörüsün. "
             "Yanıt olarak YALNIZ istenen belge/bölüm metnini temiz Markdown biçiminde ver "
             "(giriş/çıkış sohbeti, açıklama ya da dış kod çiti ekleme).")
    if kip == "secim" and secim:
        istem = (f"{kural}\n\nYALNIZ aşağıdaki SEÇİLİ BÖLÜM'ü talimata göre yeniden yaz; "
                 f"belgenin geri kalanını isteme veya tekrar etme.\n\nTALİMAT:\n{istek}\n\n"
                 f"SEÇİLİ BÖLÜM:\n{secim}")
    elif kip == "ekle" and metin:
        istem = (f"{kural}\n\nAşağıdaki mevcut belgenin sonuna eklenecek YENİ BÖLÜMÜ yaz; "
                 f"mevcut metni tekrarlama.\n\nTALİMAT:\n{istek}\n\nMEVCUT BELGE:\n{metin}")
    elif metin:
        istem = (f"{kural}\n\nAşağıdaki mevcut belgeyi talimata göre güncelle ve belgenin tam yeni hâlini döndür.\n\n"
                 f"TALİMAT:\n{istek}\n\nMEVCUT BELGE:\n{metin}")
    else:
        istem = f"{kural}\n\nTALİMAT:\n{istek}"
    ham = _tek_model_cagir(istem, arac, model, efor=efor, zaman=240).strip()
    m_cit = re.match(r"^```[a-zA-Z0-9_-]*\n([\s\S]*?)\n```$", ham)
    if m_cit:
        ham = m_cit.group(1).strip()
    dogrula(ham, "model boş yanıt döndürdü")
    return {"tamam": True, "metin": ham[:50_000], "arac": arac, "model": model, "kip": kip}


OBSIDIAN_AYAR = KOK / "obsidian.json"


def _obsidian_exe_bul():
    adaylar = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "obsidian" / "Obsidian.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Obsidian" / "Obsidian.exe",
        Path(r"C:\Program Files\Obsidian\Obsidian.exe"),
    ]
    for p in adaylar:
        if str(p) and p.is_file():
            return str(p)
    return shutil.which("obsidian") or ""


def _obsidian_otomatik_kasa():
    cfg = Path(os.environ.get("APPDATA", "")) / "obsidian" / "obsidian.json"
    if cfg.is_file():
        try:
            veri = json.loads(cfg.read_text(encoding="utf-8", errors="replace"))
            kasalar = list((veri.get("vaults") or {}).values())
            kasalar.sort(key=lambda v: (0 if v.get("open") else 1, -(v.get("ts") or 0)))
            for v in kasalar:
                yol = str(v.get("path") or "").strip()
                if yol and Path(yol).is_dir():
                    return yol
        except (OSError, ValueError, TypeError):
            pass
    varsayilan = Path.home() / "Documents" / "Beynim"
    return str(varsayilan) if varsayilan.is_dir() else ""


def obsidian_ayar_oku():
    ayar = {}
    if OBSIDIAN_AYAR.is_file():
        try:
            ayar = json.loads(OBSIDIAN_AYAR.read_text(encoding="utf-8", errors="replace")) or {}
        except (OSError, ValueError, TypeError):
            ayar = {}
    vault = str(ayar.get("vault") or "").strip()
    if not vault or not Path(vault).is_dir():
        vault = _obsidian_otomatik_kasa()
    klasor = str(ayar.get("varsayilan_klasor") or "knowledge/konsey").strip().strip("/\\") or "knowledge/konsey"
    return {"vault": vault, "varsayilan_klasor": klasor}


def _obsidian_guvenli_yol(vault, goreli, md_zorunlu=True):
    v_kok = Path(vault).resolve()
    temiz = str(goreli or "").replace("\\", "/").strip().lstrip("/")
    dogrula(temiz and not re.match(r"^[A-Za-z]:", temiz), "geçersiz not yolu")
    parcalar = [p for p in temiz.split("/") if p]
    dogrula(parcalar and all(p not in (".", "..") and not p.startswith(".") for p in parcalar), "gizli veya kasa dışı yola erişilemez")
    hedef = (v_kok / Path(*parcalar)).resolve()
    dogrula(hedef.is_relative_to(v_kok), "yol kasa dışına çıkamaz")
    if md_zorunlu:
        dogrula(hedef.suffix.lower() == ".md", "yalnız .md notlarına erişilebilir")
    return hedef, "/".join(parcalar)


def _obsidian_vault_al():
    ayar = obsidian_ayar_oku()
    vault = str(ayar.get("vault") or "").strip()
    dogrula(vault and Path(vault).is_dir(), "Obsidian kasası bulunamadı; Bağlantılar sekmesinden kasa klasörünü seçin")
    return Path(vault), ayar


def obsidian_durum(ara="", limit=60, ozet=False):  # ozet: yalnız bağlı mı; kasayı taramaz (Bağlantılar kartı)
    ayar = obsidian_ayar_oku()
    vault_str = ayar["vault"]
    v_path = Path(vault_str) if vault_str else None
    bagli = bool(v_path and v_path.is_dir())
    ara_temiz = str(ara or "").strip().lower()
    limit = max(1, min(int(limit or 60), 200))
    beyin_var = bool(bagli and (v_path / "beyin.py").is_file())
    beyin_surum = ""
    if bagli and (v_path / ".beyin-version").is_file():
        try:
            beyin_surum = (v_path / ".beyin-version").read_text(encoding="utf-8", errors="replace").strip()[:32]
        except OSError:
            pass
    notlar, sayilar = [], {"toplam": 0, "knowledge": 0, "daily": 0, "companion": 0}
    if bagli and not ozet:
        v_kok = v_path.resolve()
        for kok_d, altlar, dosyalar in os.walk(v_kok):
            altlar[:] = [d for d in altlar if not d.startswith(".") and (ara_temiz or d.lower() != "receipts")]
            rel_dir = Path(kok_d).resolve().relative_to(v_kok).as_posix()
            if rel_dir != "." and any(p.startswith(".") for p in rel_dir.split("/")):
                continue
            for fn in dosyalar:
                if not fn.lower().endswith(".md"):
                    continue
                fp = Path(kok_d) / fn
                rel = fn if rel_dir == "." else f"{rel_dir}/{fn}"
                sayilar["toplam"] += 1
                if rel.startswith("knowledge/"):
                    sayilar["knowledge"] += 1
                elif rel.startswith("daily/"):
                    sayilar["daily"] += 1
                elif "companion" in rel.lower():
                    sayilar["companion"] += 1
                try:
                    st = fp.stat()
                    ham = fp.read_bytes()[:800].decode("utf-8", "replace")
                except OSError:
                    continue
                if ara_temiz and ara_temiz not in rel.lower() and ara_temiz not in fn.lower() and ara_temiz not in ham[:400].lower():
                    continue
                satir = next((s.lstrip("#").strip() for s in ham.splitlines() if s.strip() and not s.strip().startswith("---")), "")
                notlar.append({
                    "yol": rel,
                    "ad": fp.stem,
                    "klasor": "" if rel_dir == "." else rel_dir,
                    "mtime": st.st_mtime,
                    "boyut": st.st_size,
                    "ozet": satir[:120],
                })
        notlar.sort(key=lambda x: -x["mtime"])
    return {
        "bagli": bagli,
        "ozet": ozet,
        "vault": vault_str,
        "vault_ad": v_path.name if bagli else "",
        "obsidian_kurulu": bool(_obsidian_exe_bul()),
        "beyin_var": beyin_var,
        "beyin_surum": beyin_surum,
        "varsayilan_klasor": ayar["varsayilan_klasor"],
        "sayilar": sayilar,
        "notlar": notlar[:limit],
    }


def obsidian_ayar_kaydet(vault, varsayilan_klasor=""):
    v = str(vault or "").strip()
    dogrula(v and Path(v).is_dir(), "Geçerli bir Obsidian kasa klasörü seçin")
    v_coz = str(Path(v).resolve())
    k = str(varsayilan_klasor or "knowledge/konsey").replace("\\", "/").strip().strip("/") or "knowledge/konsey"
    parcalar = [p for p in k.split("/") if p]
    dogrula(parcalar and all(p not in (".", "..") and not p.startswith(".") for p in parcalar), "Geçersiz varsayılan kayıt klasörü")
    yaz_atomik(OBSIDIAN_AYAR, json.dumps({"vault": v_coz, "varsayilan_klasor": "/".join(parcalar)}, ensure_ascii=False, indent=1))
    return obsidian_durum()


def obsidian_not_oku(goreli_yol):
    v_path, _ = _obsidian_vault_al()
    hedef, temiz_yol = _obsidian_guvenli_yol(v_path, goreli_yol, md_zorunlu=True)
    dogrula(hedef.is_file(), "not dosyası bulunamadı")
    ham = hedef.read_bytes()[:200_000].decode("utf-8", "replace")
    return {"yol": temiz_yol, "ad": hedef.stem, "icerik": ham, "mtime": hedef.stat().st_mtime}


def _obsidian_slug(ad):
    s = re.sub(r"[^A-Za-z0-9çğıöşüÇĞİÖŞÜ _-]+", "-", str(ad or "").strip())
    s = re.sub(r"\s+", " ", s).strip(" .-")[:70]
    return s or "konsey-notu"


def _beyin_sync_calistir(vault):
    beyin_py = Path(vault) / "beyin.py"
    if not beyin_py.is_file():
        return False, "beyin.py yok"
    bayrak = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        r = subprocess.run([sys.executable, str(beyin_py), "sync"], cwd=str(vault),
                           capture_output=True, timeout=25, creationflags=bayrak)
        out = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace").strip()
        return r.returncode == 0, out[:400]
    except (subprocess.TimeoutExpired, OSError) as e:
        return False, str(e)[:200]


def obsidian_not_kaydet(baslik, icerik, klasor="", dosya_yolu="", kaynak=""):
    v_path, ayar = _obsidian_vault_al()
    metin = str(icerik or "").strip()
    dogrula(metin and len(metin) <= 200_000, "kaydedilecek metin boş veya çok uzun")
    baslik_t = str(baslik or "").strip()[:140]
    if str(dosya_yolu or "").strip():
        hedef, rel = _obsidian_guvenli_yol(v_path, dosya_yolu, md_zorunlu=True)
    else:
        hedef_klasor = str(klasor or ayar["varsayilan_klasor"]).replace("\\", "/").strip().strip("/") or "knowledge/konsey"
        kok_ad = _obsidian_slug(baslik_t or metin.splitlines()[0].lstrip("#").strip()[:60])
        aday = f"{hedef_klasor}/{kok_ad}.md"
        hedef, rel = _obsidian_guvenli_yol(v_path, aday, md_zorunlu=True)
        n = 2
        while hedef.exists() and n < 500:
            aday = f"{hedef_klasor}/{kok_ad}-{n}.md"
            hedef, rel = _obsidian_guvenli_yol(v_path, aday, md_zorunlu=True)
            n += 1
    if not metin.startswith("---"):
        tarih = time.strftime("%Y-%m-%d %H:%M")
        fm = ["---", f'title: "{(baslik_t or hedef.stem).replace(chr(34), chr(39))}"',
              f"created: {tarih}", "source: konsey-panel", "visibility: internal"]
        if str(kaynak or "").strip():
            fm.append(f'kaynak: "{str(kaynak).strip()[:120].replace(chr(34), chr(39))}"')
        fm.append("---\n")
        metin = "\n".join(fm) + "\n" + metin
    hedef.parent.mkdir(parents=True, exist_ok=True)
    yaz_atomik(hedef, metin)
    sync_ok, sync_msg = _beyin_sync_calistir(v_path)
    dosya_param = urllib.parse.quote(rel[:-3] if rel.lower().endswith(".md") else rel, safe="/")
    uri = f"obsidian://open?vault={urllib.parse.quote(v_path.name)}&file={dosya_param}"
    return {"tamam": True, "yol": rel, "tam_yol": str(hedef), "obsidian_uri": uri, "beyin_sync": sync_ok, "beyin_cikti": sync_msg}


def obsidian_ac(goreli_yol=""):
    v_path, _ = _obsidian_vault_al()
    uri = f"obsidian://open?vault={urllib.parse.quote(v_path.name)}"
    temiz = str(goreli_yol or "").strip()
    if temiz:
        _, rel = _obsidian_guvenli_yol(v_path, temiz, md_zorunlu=False)
        dosya_param = urllib.parse.quote(rel[:-3] if rel.lower().endswith(".md") else rel, safe="/")
        uri += f"&file={dosya_param}"
    if os.name == "nt" and uri.startswith("obsidian://open?"):
        os.startfile(uri)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", uri])
    else:
        subprocess.Popen(["xdg-open", uri])
    return {"tamam": True, "uri": uri}


def obsidian_sync():
    v_path, _ = _obsidian_vault_al()
    dogrula((v_path / "beyin.py").is_file(), "Bu kasada beyin.py bulunamadı")
    ok, cikti = _beyin_sync_calistir(v_path)
    return {"tamam": ok, "cikti": cikti}


def skill_birlestir(gorev, skill_ad, kaynak_cli=""):
    """SKILL-05: seçilen skill bulunamazsa hata verir (sessizce orijinal görevi döndürmez); inline sınırı aşan skill kesildiği ve tam yolu görev metnine yazılır."""
    skill_ad = str(skill_ad or "").strip()
    if not skill_ad:
        return gorev
    bul = next((x for x in skiller_matris_getir() if x["ad"] == skill_ad or x["gorunen_ad"] == skill_ad), None)
    if not bul:
        raise AssertionError(f"Seçilen skill bulunamadı: {skill_ad}")
    cli = str(kaynak_cli or "").strip() or bul["birincil"]
    dogrula(cli in bul["hedefler"] and bul["hedefler"][cli]["var"], f"Seçilen skill bulunamadı: {skill_ad} ({cli} kopyası yok)")
    yol = Path(bul["hedefler"][cli]["yol"])
    try:
        tam = yol.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        raise AssertionError(f"Seçilen skill bulunamadı: {skill_ad} (SKILL.md okunamadı: {e})") from e
    gorev = str(gorev or "").strip() or f"'{bul['ad']}' becerisini uygula."
    kesildi = len(tam) > SKILL_INLINE_SINIR
    govde = tam[:SKILL_INLINE_SINIR]
    baslik = f"=== AKTİF SKILL: {bul['ad']} ({cli}) ==="
    if kesildi:
        baslik += f"\n[kesildi: True — SKILL.md {len(tam)} karakter, ilk {SKILL_INLINE_SINIR} karakter aşağıda; tam dosya: {yol}]"
    return f"{gorev}\n\n{baslik}\n{govde}"


def telegram_onay_ozeti(o):
    """Telegram'a giden izin özeti (tek satır + uyarı): komut ilk ≤160 karakter, dosya yalnız yol, MCP/araç yalnız ad. Girdi gövdesi/dosya içeriği ASLA girmez."""
    temiz = lambda x: " ".join(str(x or "").split())[:160]
    tur, arac = o.get("tur"), str(o.get("arac") or "")
    arac = arac if re.match(r"^[\w./\-]{1,60}$", arac) else ""
    if tur == "komut":
        satir = "Komut" + (f" ({arac})" if arac else "") + ": " + temiz(o.get("komut"))
    elif tur == "dosya":
        satir = "Dosya" + (f" ({arac})" if arac else "") + ": " + temiz(o.get("dosya"))
    elif tur == "mcp":
        satir = "MCP aracı: " + (arac or "?")
    else:
        satir = "Araç: " + (arac or "ek izin")
    if tur in ("mcp", "arac") and re.search(r"mail|gmail|composio|imap", arac, re.I):
        satir += "\n⚠ e-posta/hesap aracı — ayrıntı panelde"
    return telegram_koprusu.maskele(satir)


class TelegramKancalar:
    """telegram_koprusu'nun panele dokunduğu tek yer. Claude/konsey görevleri YALNIZ canlı oturumla (--permission-mode default + onay) açılır;
    canlı oturum açılamazsa eski `-p --permission-mode auto` yoluna düşülmez (konsey_baslat canli=True hatada AssertionError verir).
    Codex canlı (app-server) açılır; agy/opencode kos.py başsız çalışır (canlı onay yok, uyarı köprüde)."""
    RUN_RE = re.compile(r"^\d{8}-\d{6}-[0-9a-f]{4}-[a-z]+$")

    @staticmethod
    def _ad(gorev):
        """Kart adı: ön not ve 'Ekler' bölümü atılır (yollar adda görünmez)."""
        return " ".join(str(gorev).removeprefix(telegram_koprusu.ON_NOT).split(telegram_koprusu.EK_ONEK)[0].split())[:40]

    def _varsayilan(self, arac, takim):
        """Tek-CLI formundaki gibi: aktif takımın açık üyesi (model+efor), yoksa o araç listesinin ilk modeli."""
        uye = next((u for u in takim["takimlar"].get(takim.get("aktif"), {}).get("uyeler", []) if u.get("arac") == arac and u.get("acik", True) and u.get("model")), None)
        if uye and MODEL_ID.match(str(uye["model"])):
            return uye["model"], (uye.get("efor", "") if uye.get("efor", "") in EFORLAR.get(arac, []) else "")
        liste = modeller().get(arac) or []
        if not liste:
            raise telegram_koprusu.Kullanici(f"{arac} için panelde model yok (MODELLER sekmesinden ekle); görev başlatılmadı.")
        return liste[0]["id"], ""

    def modeller_listesi(self, arac):
        """Telegram /model klavyesi için panelin model listesi [(id, ad)] (aynı kaynak: MODELLER sekmesi)."""
        return [(m["id"], m.get("ad") or m["id"]) for m in (modeller().get(arac) or []) if MODEL_ID.match(str(m.get("id", "")))]

    def kart_baslat(self, metin, secim="claude-sonnet", model_secim=""):
        """(kimlik, ad, run_mu). run_mu: kart RUNS kaydı (Codex/Agy/OpenCode); Claude oturumları baslatilan.json'dadır."""
        takim = takim_oku()
        klasor = calisma_klasoru(takim.get("klasor", ""))
        if not os.path.isdir(klasor):
            raise telegram_koprusu.Kullanici("Paneldeki çalışma klasörü bulunamadı; görev başlatılmadı.")
        gorev = telegram_koprusu.ON_NOT + metin
        ad = self._ad(metin)
        if secim in ("claude-sonnet", "claude-opus", "claude-haiku"):
            model = secim.split("-", 1)[1]
            uye = next((u for u in takim["takimlar"].get(takim.get("aktif"), {}).get("uyeler", []) if u.get("arac") == "claude" and u.get("acik", True)), {})
            efor = uye.get("efor", "") if uye.get("model") == model else ""
            r = tek_baslat(gorev, "claude", model, klasor, efor=efor if efor in EFORLAR["claude"] else "", canli=True, kaynak="telegram")
            return r["oturum"], ad, False
        if secim == "konsey":  # Opus kontrolcü CANLI + default modda; Bash/kos.py/Agent çağrıları onay ister. Canlı açılamazsa -p auto'ya DÜŞMEZ.
            uye = next((u for u in takim["takimlar"].get(takim.get("aktif"), {}).get("uyeler", []) if u.get("arac") == "claude" and u.get("model") == "opus"), {})
            efor = uye.get("efor", "") if uye.get("efor", "") in EFORLAR["claude"] else ""
            sid = konsey_baslat(gorev, "is", klasor, model="opus", efor=efor, canli=True, kaynak="telegram-konsey")
            return sid, ad, False
        if secim in ("codex", "agy", "opencode"):
            model, efor = self._varsayilan(secim, takim)
            if model_secim:  # Telegram /model ile seçilen model; yalnız panelin güncel listesindekiler kabul edilir
                if model_secim not in [m for m, _ in self.modeller_listesi(secim)]:
                    raise telegram_koprusu.Kullanici(f"{model_secim} panelin {secim} listesinde yok; /model ile yeniden seç. Görev başlatılmadı.")
                uye = next((u for u in takim["takimlar"].get(takim.get("aktif"), {}).get("uyeler", []) if u.get("arac") == secim and u.get("model") == model_secim), {})
                model, efor = model_secim, (uye.get("efor", "") if uye.get("efor", "") in EFORLAR.get(secim, []) else "")
            r = _kos_baslat(f"{secim} (tek)", gorev, secim, model, klasor, rol="ana", oturum="", efor=efor, canli=(secim == "codex"))
            return r["id"], ad, True
        raise telegram_koprusu.Kullanici("Bilinmeyen ajan seçimi; /ajan ile seç.")

    def _run_meta(self, rid):
        try:
            m = json.loads(oku_atomik(RUNS / rid / "meta.json"))
            m["basla"]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        if m.get("canli") and m.get("durum") in AKTIF and not _canli_sahibi_yasiyor(m):
            m.update(durum="durduruldu" if (RUNS / rid / "DUR").exists() else "hata", onay_bekleyen=[])
        elif m.get("durum") == "calisiyor" and not m.get("canli") and m.get("pid"):
            try:
                if not surec_bu_calismanin_mi(m["pid"], m["basla"]):
                    m["durum"] = "durduruldu" if (RUNS / rid / "DUR").exists() else "hata"
            except OSError:
                pass
        return m

    def kart_bilgi(self, sid):
        if self.RUN_RE.match(str(sid)):
            m = self._run_meta(sid)
            if not m:
                return None
            return {"durum": m.get("durum") or "bitti", "canli": bool(m.get("canli")), "ad": self._ad(m.get("gorev", "")), "run": True}
        b = baslatilanlar().get(sid)
        if not b:
            return None
        durum = b.get("durum") or "bitti"
        if b.get("canli") and durum in AKTIF and not _canli_sahibi_yasiyor({**b, "id": "s:" + sid}):
            durum = "durduruldu" if b.get("durduruldu") else "hata"
        return {"durum": durum, "canli": bool(b.get("canli")), "ad": self._ad(b.get("gorev", ""))}

    def kart_mesaj(self, sid, metin):
        """Kart kimliğini döndürür (başsız koşuda devam yeni koşu açar)."""
        if self.RUN_RE.match(str(sid)):
            dogrula(self._run_meta(sid), "kayıt bulunamadı")
            return mesaj_gonder(sid, metin, md_cevir=False)["id"]  # Codex canlı: aynı kart; agy/opencode: kos.py başsız yeni koşu
        dogrula((baslatilanlar().get(sid) or {}).get("canli"), "canlı olmayan oturuma mesaj gönderilmez")  # mesaj_gonder'ın canlı olmayan dalı -p auto açar
        mesaj_gonder("s:" + sid, metin, md_cevir=False)
        return sid

    def kart_durdur(self, sid):
        durdur(sid if self.RUN_RE.match(str(sid)) else "s:" + sid)

    def kartlar(self):
        sonuc, sinir = [], time.time() - 86400
        for sid, b in baslatilanlar().items():
            if not str(b.get("kaynak", "")).startswith("telegram") or (b.get("basla", 0) < sinir and b.get("durum") not in AKTIF):
                continue
            bilgi = self.kart_bilgi(sid)
            sonuc.append({"sid": sid, "ad": bilgi["ad"], "durum": bilgi["durum"], "basla": b.get("basla", 0),
                          "onay": [{"arac": str(x.get("arac", "")), "anahtar": str(x.get("anahtar", ""))} for x in (b.get("onay_bekleyen") or [])
                                   if isinstance(x, dict)] if bilgi["durum"] == "bekliyor" else []})
        for rid, k in telegram_koprusu.oku()["run_kartlari"].items():  # Codex/Agy/OpenCode koşuları köprünün kendi listesinden
            m = self._run_meta(rid) if self.RUN_RE.match(str(rid)) else None
            if not m or (m.get("durum") not in AKTIF and m.get("basla", 0) < sinir):
                continue
            durum = m.get("durum") or "bitti"
            sonuc.append({"sid": rid, "ad": k.get("ad", ""), "durum": durum, "basla": m.get("basla", 0),
                          "onay": [{"arac": str(x.get("arac", "")), "anahtar": str(x.get("anahtar", ""))} for x in (m.get("onay_bekleyen") or [])
                                   if isinstance(x, dict)] if durum == "bekliyor" else []})
        return sonuc

    def onay_kartlari(self):
        """Bu panelin yönettiği, onay bekleyen TÜM canlı kartlar (Claude + Codex; Telegram kökenli olması şart değil)."""
        sonuc = []
        for sid, b in baslatilanlar().items():
            if b.get("canli") and b.get("durum") == "bekliyor" and b.get("sunucu_pid") == os.getpid() and claude_canli.var_mi(sid):
                sonuc.append({"kart": "s:" + sid, "ad": self.kart_bilgi(sid)["ad"] or "Claude", "kaynak": b.get("kaynak", ""),
                              "onay": [{"anahtar": str(x.get("anahtar", "")), "ozet": telegram_onay_ozeti(x)} for x in (b.get("onay_bekleyen") or []) if isinstance(x, dict)]})
        with codex_canli._kilit:
            kosular = [(rid, dict(K["meta"]), [dict(x) for x in K["meta"].get("onay_bekleyen", [])]) for rid, K in codex_canli._kosular.items() if K["meta"].get("durum") == "bekliyor"]
        for rid, meta, onay in kosular:
            sonuc.append({"kart": rid, "ad": " ".join(str(meta.get("uye") or "codex").split())[:40], "kaynak": meta.get("kaynak", ""),
                          "onay": [{"anahtar": str(x.get("anahtar", "")), "ozet": telegram_onay_ozeti(x)} for x in onay]})
        return [k for k in sonuc if k["onay"]]

    def onay_ver(self, kart, anahtar, karar):
        """Panelin /api/onay iç yolu: yalnız kabul/ret (kalıcı kural, acceptForSession, updatedPermissions yok)."""
        dogrula(karar in ("kabul", "ret"), "geçersiz karar")
        if kart.startswith("s:"):
            claude_canli.onay_ver(kart[2:], str(anahtar)[:64], karar)
        else:
            dogrula(re.match(r"^[\w\-]{1,80}$", kart), "geçersiz kayıt kimliği")
            codex_canli.onay_ver(kart, str(anahtar)[:64], karar)

    def son_yanit(self, sid):
        if self.RUN_RE.match(str(sid)):
            m = self._run_meta(sid) or {}
            if m.get("son_yanit"):
                return str(m["son_yanit"])
            log = RUNS / sid / "out.log"
            return (cli_metin_ayikla(m.get("arac", ""), "\n".join(kuyruk(log, 160_000)), m.get("durum", "")) or "") if log.exists() else ""
        yollar = glob.glob(str(PROJ / "*" / f"{cli_oturum(sid)}.jsonl"))
        if not yollar:
            return ""
        dedi = [o["metin"] for o in olaylar(kuyruk(yollar[0]), 60) if o["tur"] == "dedi"]
        return dedi[-1] if dedi else ""


telegram_koprusu.kopru.kancalar = TelegramKancalar()


KORUMALI_GET = frozenset(("/api/durum", "/api/skiller", "/api/mcpler", "/api/anahtarlar", "/api/imap-ayar",
                          "/api/sistem", "/api/bagimliliklar", "/api/katalog", "/api/telegram", "/api/izinler-ozet",
                          "/api/obsidian", "/api/obsidian/not"))


def _canlilari_kapat():
    """TERM-01: etkileşimli terminal oturumları + canlı Claude/Codex turları kapatılır; hata biri diğerini engellemez. Hataları döndürür."""
    hatalar = []
    for ad, fn in (("terminal_oturum", getattr(terminal_oturum, "kapat_hepsi", None)),
                   ("claude_canli", claude_canli.kapat), ("codex_canli", codex_canli.kapat)):
        try:
            if fn:
                fn()
        except Exception as e:
            hatalar.append(f"{ad}: {e!r}")
    _arkaplan_temizle(hepsi=True)
    return hatalar


def _sunucuyu_kontrollu_kapat(srv):
    time.sleep(0.5)  # HTTP yanıtı tarayıcıya ulaşsın
    try:
        srv.shutdown()
        srv.server_close()
    except Exception as e:
        sunucu_iz(f"kontrollü kapatma hatası: {e!r}")


MUDAHALE_MD = KOK / "mudahale.md"
MUDAHALE_JSON = KOK / "mudahale.json"
_mudahale_kilit = threading.Lock()


def _mudahale_oturumu(oturum):
    oturum = oturum.removeprefix("s:")
    b = baslatilanlar().get(oturum)
    return cli_oturum(oturum, b) if b is not None else oturum


def mudahale_ekle(hedef, metin, oturum="", uye_id=""):
    """TAKIM-07: karta ait not yalnız mudahale.json'a, genel not yalnız mudahale.md'ye yazılır (md'de kart bilgisi yok: oradaki notu her konsey okur)."""
    hedef = str(hedef or "hepsi").strip() or "hepsi"
    metin = " ".join(str(metin or "").split())
    oturum, uye_id = str(oturum or "").strip(), str(uye_id or "").strip()
    if oturum:
        oturum = _mudahale_oturumu(oturum)
    dogrula(re.fullmatch(r"[\w.\-]{1,60}", hedef), "geçersiz müdahale hedefi")
    dogrula(1 <= len(metin) <= 2000, "müdahale notu boş ya da çok uzun (en fazla 2000 karakter)")
    dogrula(not oturum or re.fullmatch(r"[\w\-]{1,80}", oturum), "geçersiz oturum kimliği")
    dogrula(not uye_id or re.fullmatch(r"[\w\-]{1,60}", uye_id), "geçersiz üye kimliği")
    ts = time.time()
    kayit = {"id": uuid.uuid4().hex[:12], "oturum": oturum, "hedef": hedef, "uye_id": uye_id, "metin": metin, "ts": ts}
    with _mudahale_kilit:
        KOK.mkdir(exist_ok=True)
        if not oturum:
            try:
                eski = MUDAHALE_MD.read_text(encoding="utf-8")
            except OSError:
                eski = "# Konsey müdahale notları\n"
            yaz_atomik(MUDAHALE_MD, eski.rstrip("\n") + f"\n- [{time.strftime('%Y-%m-%d %H:%M', time.localtime(ts))}] → {hedef}: {metin}\n")
            return {"mudahale": kayit}
        try:
            liste = json.loads(MUDAHALE_JSON.read_text(encoding="utf-8"))
            liste = liste if isinstance(liste, list) else []
        except (OSError, ValueError):
            liste = []
        yaz_atomik(MUDAHALE_JSON, json.dumps((liste + [kayit])[-500:], ensure_ascii=False, indent=1))
    return {"mudahale": kayit}


def _agy_ayar_yolu():
    return Path.home() / ".gemini" / "antigravity-cli" / "settings.json"


def kalici_izinler_oku(yol=None):
    try:
        allow = json.loads(Path(yol or _agy_ayar_yolu()).read_text(encoding="utf-8"))["permissions"]["allow"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return [k for k in allow if isinstance(k, str)] if isinstance(allow, list) else []


def kalici_izin_sil(kural, yol=None):
    """İZİN-10: tek Agy kalıcı izin kuralını settings.json'dan kaldırır (önce .json.bak yedeği); güncel listeyi döner."""
    yol = Path(yol or _agy_ayar_yolu())
    kural = str(kural or "")
    dogrula(kural and len(kural) <= 1000 and kural in kalici_izinler_oku(yol), "kural kalıcı izinler arasında yok")
    yaz_atomik(yol.with_suffix(".json.bak"), yol.read_bytes().decode("utf-8"))
    agy_kalici_izin_geri_al([kural], yol)
    return {"kalici_izinler": kalici_izinler_oku(yol)}


def izinler_ozet(yol=None):
    """İZİN-10: birleşik izinler paneli — canlı onaylar, yeniden çalıştırma izinleri, kalıcı izinler, geçmiş, Telegram kapsamı."""
    canli = []
    for sid, b in baslatilanlar().items():
        if b.get("canli") and b.get("durum") == "bekliyor" and b.get("onay_bekleyen"):
            canli.append({"kart": "s:" + sid, "arac": "claude", "ad": " ".join(str(b.get("gorev", "")).split())[:60], "kaynak": b.get("kaynak", ""), "istekler": list(b["onay_bekleyen"])})
    with codex_canli._kilit:
        for rid, K in codex_canli._kosular.items():
            m = K["meta"]
            if m.get("durum") == "bekliyor" and m.get("onay_bekleyen"):
                canli.append({"kart": rid, "arac": "codex", "ad": " ".join(str(m.get("uye") or "codex").split())[:60], "kaynak": m.get("kaynak", ""), "istekler": [dict(x) for x in m["onay_bekleyen"]]})
    yeniden, gecmis = [], []
    metalar = sorted(RUNS.glob("*/meta.json"), key=lambda f: f.stat().st_mtime, reverse=True)[:300]
    for mp in metalar:
        try:
            m = json.loads(oku_atomik(mp))
            bekleyen = [x for x in (m.get("izin_bekleyen") or []) if isinstance(x, dict)]
        except (OSError, ValueError, TypeError):
            continue
        if not bekleyen and not m.get("izin_verildi"):
            continue
        satir = {"id": m.get("id", mp.parent.name), "uye": m.get("uye", ""), "arac": m.get("arac", ""), "durum": m.get("durum", ""),
                 "izin_verildi": bool(m.get("izin_verildi")), "ts": m.get("bitis") or m.get("basla") or 0,
                 "kurallar": [str(x.get("kural", ""))[:300] for x in bekleyen]}
        if bekleyen and not m.get("izin_verildi") and (m.get("durum") in AKTIF or m.get("durum") == "hata"):
            yeniden.append({**satir, "bekleyen": [{"tur": x.get("tur", ""), "hedef": str(x.get("hedef", ""))[:300], "kural": str(x.get("kural", ""))[:300]} for x in bekleyen]})
        gecmis.append(satir)
    return {"canli_onaylar": canli, "yeniden_calistirma": yeniden, "kalici_izinler": kalici_izinler_oku(yol), "gecmis": gecmis[:40], "telegram": telegram_koprusu.ozet()}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def gonder(self, kod, govde, tur="application/json; charset=utf-8", cache="no-store"):
        b = govde if isinstance(govde, bytes) else json.dumps(govde, ensure_ascii=False).encode("utf-8")
        self.send_response(kod)
        self.send_header("Content-Type", tur)
        if tur.startswith("text/html"):
            self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cache-Control", cache)
        self.end_headers()
        try:
            self.wfile.write(b)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass  # tarayıcı isteği yarıda bıraktı (yenileme/kapatma); zararsız

    def yerel_mi(self):  # DNS rebinding'e karşı
        return self.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost")

    def _yetkili_mi(self):
        return hmac.compare_digest(self.headers.get("X-Konsey", "").encode(), token().encode())

    def _istek_dogrula(self, post_mu=False, yetki=True, origin_zorunlu=False, hata="yetkisiz"):
        """İZİN-04: Host (DNS rebinding) + X-Konsey + (POST'ta) Origin denetimi tek yerde. Reddederse 403 yazar ve False döner."""
        if not self.yerel_mi():
            self.gonder(403, {"hata": hata if post_mu else "yalnız yerel"})
            return False
        if yetki and not self._yetkili_mi():
            self.gonder(403, {"hata": hata})
            return False
        if post_mu:
            origin = self.headers.get("Origin")
            if (origin is None and origin_zorunlu) or (origin is not None and origin != "http://" + self.headers.get("Host", "")):
                self.gonder(403, {"hata": hata})
                return False
        return True

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(u.query)
        yol = u.path
        if not self._istek_dogrula(False, yetki=yol in KORUMALI_GET):
            return
        if yol == "/":
            return self.gonder(200, sayfa(HTML), "text/html; charset=utf-8")
        if yol == "/kurulum":  # ilk açılış (onboarding) sayfası
            return self.gonder(200, sayfa(Path(__file__).with_name("kurulum.html")), "text/html; charset=utf-8")
        if yol in TERMINAL_DOSYALARI:
            ad, tur = TERMINAL_DOSYALARI[yol]
            try:
                return self.gonder(200, (TERMINAL_WEB / ad).read_bytes(), tur)
            except FileNotFoundError:
                return self.gonder(404, {"hata": "Terminal bileşeni bulunamadı."})
        if yol == "/api/onboarding":  # ucuz bayrak: ana sayfa bununla "ilk kurulumu bitir" bandını gösterir
            return self.gonder(200, {"bitti": ONBOARDING.exists()})
        if yol == "/api/sistem":
            return self.gonder(200, sistem_kontrol("yenile" in qs))
        if yol == "/api/bagimliliklar":
            return self.gonder(200, bagimlilik_durum_getir("yenile" in qs))
        if yol in ("/ikon.png", "/ikon.ico"):  # uygulama penceresinin ve sekmenin simgesi
            return self.gonder(200, Path(__file__).with_name(yol[1:]).read_bytes(),
                               "image/png" if yol.endswith("png") else "image/x-icon")
        if yol == "/api/gorsel":
            ad = (qs.get("ad") or [""])[0]
            if not GORSEL_AD_RE.match(ad):
                return self.gonder(400, {"hata": "geçersiz görsel adı"})
            hedef = GORSEL_ONBELLEK / ad
            if not hedef.is_file():
                return self.gonder(404, {"hata": "görsel bulunamadı"})
            ext = ad.rsplit(".", 1)[-1].lower()
            return self.gonder(200, hedef.read_bytes(), GORSEL_MIME.get(ext, "application/octet-stream"), cache="public, max-age=86400")
        if yol == "/api/durum":
            saat = float((qs.get("saat") or ["24"])[0])
            try:
                bl_ = baslatilanlar()
                kabul = set(bl_) | {cli_oturum(s_, b_) for s_, b_ in bl_.items()}  # panelin başlattığı oturumlar (kendi kimliği ve CLI oturumu)
                uyeler = sorted((m for m in cli_uyeler(saat, kabul=kabul) + claude_uyeler(saat, kabul=kabul) if panele_ait_mi(m, kabul)),
                                key=lambda x: -(x["guncel"] if x.get("durum") in AKTIF else (x.get("bitis") or x["guncel"])))
                ot = oturumlar(uyeler)
                zincir_isle(uyeler + ot)
                alt_isle(uyeler + ot)
                govde = {"takim": takim_oku(), "uyeler": uyeler, "oturumlar": ot, "simdi": time.time()}
            except OSError as e:  # yanıtsız kalırsa tarayıcı servisi kapalı sanır
                return self.gonder(503, {"hata": telegram_koprusu.maskele(str(e))})
            return self.gonder(200, govde)
        if yol == "/api/sunucu":  # yeniden başlatma sonrası tarayıcının yeni sunucuyu tanıması için (sır içermez)
            return self.gonder(200, {"pid": os.getpid(), "istem_sinir": TOPLAM_ISTEM_SINIR})
        if yol == "/api/modeller":
            return self.gonder(200, modeller("yenile" in qs))
        if yol == "/api/anahtarlar":
            return self.gonder(200, anahtar_durum())
        if yol == "/api/katalog":
            s = (qs.get("saglayici") or [""])[0]
            try:
                return self.gonder(200, {"saglayici": s, "modeller": katalog_getir(s, "yenile" in qs)})
            except AssertionError as e:
                return self.gonder(400, {"hata": str(e)})
            except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
                return self.gonder(502, {"hata": f"{s} kataloğu alınamadı: {e}"})
        if yol == "/api/imap-ayar":
            return self.gonder(200, {"hesap": _imap_hesap_ozeti(_imap_aktif_hesap())})
        if yol == "/api/mcpler":
            return self.gonder(200, mcpler_getir("yenile" in qs))
        if yol == "/api/skiller":
            return self.gonder(200, {"skiller": skiller_getir(), "birlesik": skiller_matris_getir()})
        if yol == "/api/izinler-ozet":
            return self.gonder(200, izinler_ozet())
        if yol == "/api/telegram":  # durum: belirteç ve kullanıcı kimliği ASLA dönmez; yine de başlık anahtarı ister
            return self.gonder(200, telegram_koprusu.ozet())
        if yol == "/api/obsidian":
            try:
                return self.gonder(200, obsidian_durum((qs.get("ara") or [""])[0], int((qs.get("limit") or ["60"])[0] or 60), (qs.get("ozet") or [""])[0] == "1"))
            except (AssertionError, ValueError) as e:
                return self.gonder(400, {"hata": str(e)})
        if yol == "/api/obsidian/not":
            try:
                return self.gonder(200, obsidian_not_oku((qs.get("yol") or [""])[0]))
            except (AssertionError, ValueError, OSError) as e:
                return self.gonder(400, {"hata": str(e)})
        self.gonder(404, {"hata": "yok"})

    def do_POST(self):
        # Başlık = sayfaya gömülü rastgele anahtar: başka sitelerin (tarayıcı preflight) ve anahtarı bilmeyen programların isteğini keser.
        if not self._istek_dogrula(True):
            return
        try:
            boy = int(self.headers.get("Content-Length", 0))
            dogrula(0 <= boy <= 25_000_000, "geçersiz istek boyutu")
            d = json.loads(self.rfile.read(boy) or b"{}")
            dogrula(isinstance(d, dict), "istek gövdesi JSON nesnesi olmalı")
            if self.path == "/api/takim":
                yaz_atomik(TAKIM, json.dumps(takim_dogrula(d), ensure_ascii=False, indent=1))
            elif self.path == "/api/klasor-sec":
                return self.gonder(200, {"klasor": klasor_sec(str(d.get("baslangic", "")))})
            elif self.path == "/api/dosya-sec":
                return self.gonder(200, {"ekler": dosya_sec(str(d.get("baslangic", "")))})
            elif self.path == "/api/ek-yukle":
                return self.gonder(200, {"tamam": True, "ek": ek_yukle(d.get("ad", "pano.png"), d.get("veri", ""))})
            elif self.path == "/api/cikti-ac":
                return self.gonder(200, cikti_ac(d.get("id", ""), str(d.get("yol", ""))))
            elif self.path == "/api/ek-yol":
                return self.gonder(200, ek_yol_dogrula(d.get("yol", "")))
            elif self.path == "/api/belge-hazirla":
                return self.gonder(200, {"tamam": True, "belge": belge_hazirla_api(d.get("yol", ""), zorla=bool(d.get("zorla")))})
            elif self.path == "/api/belge-md-oku":
                return self.gonder(200, belge_md_oku(d.get("md_yol", "")))
            elif self.path == "/api/baslat":
                klasor = calisma_klasoru(takim_oku().get("klasor", ""))
                gorev = skill_birlestir(ekleri_birlestir(d.get("gorev", ""), d.get("ekler"), md_cevir=bool(d.get("md_cevir", True))), d.get("skill", ""), str(d.get("skill_kaynak") or ""))
                if d.get("hedef") == "tek":
                    return self.gonder(200, {"tamam": True, **tek_baslat(
                        gorev, d.get("arac", ""), d.get("model", ""), klasor, bool(d.get("salt_oku")), d.get("efor", ""), bool(d.get("canli", True)), ozgun_gorev=d.get("gorev", ""), ekler=d.get("ekler"))})
                sid = konsey_baslat(gorev, d.get("mod", "is"), klasor, ozgun_gorev=d.get("gorev", ""), ekler=d.get("ekler"))
                return self.gonder(200, {"tamam": True, "id": "s:" + sid, "oturum": sid})
            elif self.path == "/api/yeniden-baslat":  # tüm canlı CLI'lar + MCP alt süreçleri kapanır, sunucu yeni süreçle açılır
                return self.gonder(200, {"tamam": True, **yeniden_baslat(bool(d.get("devam", True)))})
            elif self.path == "/api/kapat":  # TERM-01: yerel_mi + _yetkili_mi do_POST başında zorunlu; canlı terminal/CLI'lar kapanır, sonra sunucu durur
                srv = self.server
                _canlilari_kapat()
                self.gonder(200, {"tamam": True, "kapaniyor": True})
                threading.Thread(target=_sunucuyu_kontrollu_kapat, args=(srv,), daemon=True).start()
                return
            elif self.path == "/api/durdur":
                durdur(d.get("id", ""))
            elif self.path == "/api/sil":
                idler = d.get("idler") if isinstance(d.get("idler"), list) else ([d["id"]] if d.get("id") else [])
                return self.gonder(200, {"tamam": True, **kayitlari_sil(idler)})
            elif self.path == "/api/onay":  # karar yalnız sunucuda bekleyen canlı isteğe uygulanır
                run_id = str(d.get("id", ""))
                if run_id.startswith("s:"):  # canlı Claude kartı
                    dogrula(re.match(r"^[\w\-]{1,80}$", run_id[2:]), "geçersiz oturum kimliği")
                    claude_canli.onay_ver(run_id[2:], str(d.get("anahtar", ""))[:64], str(d.get("karar", "")))
                else:
                    dogrula(re.match(r"^[\w\-]{1,80}$", run_id), "geçersiz kayıt kimliği")
                    codex_canli.onay_ver(run_id, str(d.get("anahtar", ""))[:64], str(d.get("karar", "")))
            elif self.path == "/api/izin-ver":
                return self.gonder(200, {"tamam": True, **izin_ver(d.get("id", ""), d.get("secimler"), bool(d.get("kalici")))})
            elif self.path == "/api/devam":
                return self.gonder(200, {"tamam": True, **devam_et(
                    d.get("id", ""), d.get("arac", ""), d.get("model", ""), d.get("ek_not", ""), d.get("efor", ""),
                    ekler=d.get("ekler"), md_cevir=bool(d.get("md_cevir", True)))})
            elif self.path == "/api/onboarding-bitti":
                KOK.mkdir(exist_ok=True)
                ONBOARDING.write_text(json.dumps({"zaman": time.time()}), encoding="utf-8")
                _sistem["veri"] = None
            elif self.path == "/api/bagimlilik-kur":
                return self.gonder(200, bagimlilik_kur_baslat(d.get("hedefler"), bool(d.get("otomatik_giris_ac", True))))
            elif self.path == "/api/bagimlilik-durdur":
                return self.gonder(200, bagimlilik_kur_durdur())
            elif self.path == "/api/bagimlilik-tercih":
                kurulum_tercih_yaz(d)
                return self.gonder(200, bagimlilik_durum_getir())
            elif self.path == "/api/cli-giris":
                return self.gonder(200, cli_terminal_ac(d.get("arac", "")))
            elif self.path == "/api/terminal-ac":
                return self.gonder(200, gercek_terminal_ac(d.get("arac"), d.get("cwd"), bool(d.get("sesli"))))
            elif self.path == "/api/terminal-oturum":
                if not self._istek_dogrula(True, origin_zorunlu=True, hata="Etkileşimli terminali Konsey Paneli’nden aç."):
                    return
                dogrula(isinstance(d, dict), "geçersiz terminal isteği")
                if d.get("eylem") == "ac":
                    arac_pty = str(d.get("arac") or _pty_varsayilan_arac())  # TERM-08: terminal_oturum.ARACLAR ile uyumlu varsayılan
                    dogrula(arac_pty in getattr(terminal_oturum, "ARACLAR", (arac_pty,)), "geçersiz terminal programı")
                    if arac_pty not in ("powershell", "cmd"):
                        yol_tazele()
                    cwd = _cwd_opsiyonel_veya_hata(d.get("cwd"))  # TERM-06
                    return self.gonder(200, terminal_oturum.ac({**d, "arac": arac_pty}, cwd, _temiz_env()))
                return self.gonder(200, terminal_oturum.isle(d))
            elif self.path == "/api/terminal":
                return self.gonder(200, terminal_calistir(d.get("komut"), d.get("cwd"), d.get("sure", 60)))
            elif self.path == "/api/mesaj":
                return self.gonder(200, {"tamam": True, **mesaj_gonder(
                    d.get("id", ""), d.get("mesaj", ""), d.get("ekler"), md_cevir=bool(d.get("md_cevir", True)))})
            elif self.path == "/api/telegram-kaydet":
                telegram_koprusu.kaydet(d.get("token", ""))
                telegram_koprusu.kopru.baslat()
                return self.gonder(200, {"tamam": True, **telegram_koprusu.ozet()})
            elif self.path == "/api/telegram-esle":
                return self.gonder(200, {"tamam": True, **telegram_koprusu.esle_baslat(bool(d.get("yeniden")))})
            elif self.path == "/api/telegram-ayar":
                if "onay_kapsam" in d:  # İZİN-07: bildirim | yalniz_telegram | tumu
                    dogrula(d["onay_kapsam"] in ("bildirim", "yalniz_telegram", "tumu"), "geçersiz onay kapsamı")
                    telegram_koprusu.guncelle(onay_kapsam=d["onay_kapsam"])
                ozet_t = telegram_koprusu.ayar(**{k: d[k] for k in ("yanit_metni", "onay_telegram", "dosya_kabul", "konsey_telegram") if k in d})
                ozet_t.setdefault("onay_kapsam", telegram_koprusu.oku().get("onay_kapsam", "bildirim"))
                return self.gonder(200, {"tamam": True, **ozet_t})
            elif self.path == "/api/telegram-onay-tekrar":  # İZİN-08: başarısız onay bildirimini yeniden gönder
                kart, anahtar = str(d.get("kart", "")), str(d.get("anahtar", ""))[:64]
                dogrula(re.fullmatch(r"(?:s:)?[\w\-]{1,80}", kart), "geçersiz kart kimliği")
                tekrar = getattr(telegram_koprusu.kopru, "onay_tekrar_gonder", None)
                dogrula(tekrar, "bu sürümde onay yeniden gönderilemiyor")
                return self.gonder(200, {"tamam": True, "gonderildi": bool(tekrar(kart, anahtar))})
            elif self.path == "/api/kalici-izin-sil":
                return self.gonder(200, {"tamam": True, **kalici_izin_sil(d.get("kural", ""))})
            elif self.path == "/api/mudahale":
                return self.gonder(200, {"tamam": True, **mudahale_ekle(d.get("hedef", "hepsi"), d.get("metin", ""), d.get("oturum", ""), d.get("uye_id", ""))})
            elif self.path == "/api/telegram-kaldir":
                return self.gonder(200, {"tamam": True, **telegram_koprusu.kaldir()})
            elif self.path == "/api/model-ekle":
                return self.gonder(200, {"tamam": True, "modeller": ek_model_ekle(
                    d.get("saglayici", ""), d.get("id", ""), d.get("ad", ""), d.get("aciklama", ""), d.get("api_url", ""))})
            elif self.path == "/api/model-sil":
                return self.gonder(200, {"tamam": True, "modeller": ek_model_sil(d.get("saglayici", ""), d.get("id", ""))})
            elif self.path == "/api/anahtarlar":
                return self.gonder(200, {"tamam": True, "anahtarlar": anahtar_kaydet(d.get("saglayici", ""), d.get("anahtar", ""))})
            elif self.path == "/api/mcp-ekle":
                return self.gonder(200, {"tamam": True, **mcp_ekle(
                    d.get("ad", ""), d.get("araclar", []), d.get("tur", "http"), d.get("hedef", ""),
                    d.get("args", []), d.get("headers", {}), d.get("env", {}))})
            elif self.path == "/api/mcp-sil":
                return self.gonder(200, {"tamam": True, **mcp_sil(
                    d.get("ad", ""), d.get("arac", ""), str(d.get("kapsam") or d.get("kapsam_tur") or ""), str(d.get("proje_yolu") or ""))})
            elif self.path == "/api/mcp-durum":
                return self.gonder(200, {"tamam": True, **mcp_durum(d.get("ad", ""), d.get("arac", ""), bool(d.get("etkin")))})
            elif self.path == "/api/composio-giris":
                return self.gonder(200, composio_giris(str(d.get("arac", "")), str(d.get("ad", ""))))
            elif self.path == "/api/composio-oturum":
                return self.gonder(200, composio_oturum(str(d.get("arac", "")), str(d.get("ad", ""))))
            elif self.path == "/api/composio-hesaplar":
                return self.gonder(200, composio_hesaplar(d.get("ek_uygulamalar", [])))
            elif self.path == "/api/composio-bagla":
                return self.gonder(200, {"tamam": True, **composio_bagla(
                    d.get("api_key", ""), d.get("url", COMPOSIO_CONNECT),
                    d.get("araclar", list(MCP_ARACLAR)), d.get("ad", "composio"))})
            elif self.path == "/api/imap-test":
                return self.gonder(200, imap_test_et(d))
            elif self.path == "/api/imap-kaydet":
                return self.gonder(200, imap_kaydet(d))
            elif self.path == "/api/imap-bagla":
                return self.gonder(200, {"tamam": True, **imap_bagla(d)})
            elif self.path == "/api/imap-kaldir":
                return self.gonder(200, {"tamam": True, **imap_kaldir(bool(d.get("kimlik_sil")))})
            elif self.path == "/api/skill-kaydet":
                return self.gonder(200, skill_kaydet(
                    d.get("ad", ""), d.get("aciklama", ""), d.get("govde", ""),
                    d.get("hedefler", []), d.get("ek_dosyalar", [])))
            elif self.path == "/api/skill-esitle":
                return self.gonder(200, skill_esitle(
                    d.get("ad", ""), d.get("kaynak", ""), d.get("hedefler", []), bool(d.get("birebir"))))
            elif self.path == "/api/skill-sil":
                return self.gonder(200, skill_sil(d.get("ad", ""), d.get("hedefler", [])))
            elif self.path == "/api/skill-taslak":
                return self.gonder(200, skill_taslak_uret(
                    d.get("istek", ""), d.get("arac", ""), d.get("model", "")))
            elif self.path == "/api/metin-ai":
                return self.gonder(200, metin_ai_calistir(
                    d.get("istek", ""), d.get("metin", ""), d.get("arac", ""), d.get("model", ""),
                    d.get("efor", ""), d.get("kip", "degistir"), d.get("secim", "")))
            elif self.path == "/api/obsidian/ayar":
                return self.gonder(200, obsidian_ayar_kaydet(d.get("vault", ""), d.get("varsayilan_klasor", "")))
            elif self.path == "/api/obsidian/kaydet":
                return self.gonder(200, obsidian_not_kaydet(
                    d.get("baslik", ""), d.get("icerik", ""), d.get("klasor", ""),
                    d.get("dosya_yolu", ""), d.get("kaynak", "")))
            elif self.path == "/api/obsidian/ac":
                return self.gonder(200, obsidian_ac(d.get("yol", "")))
            elif self.path == "/api/obsidian/sync":
                return self.gonder(200, obsidian_sync())
            else:
                return self.gonder(404, {"hata": "yok"})
            self.gonder(200, {"tamam": True})
        except (AssertionError, ValueError, KeyError, OSError, TypeError, AttributeError) as e:
            self.gonder(400, {"hata": telegram_koprusu.maskele(str(e))})  # hata metni hiçbir yerde Telegram belirteci taşımaz


def telegram_test():
    """Telegram görev kutusu self-check: sahte Bot API (yalnız 127.0.0.1) + sahte claude + gerçek HTTP işleyici. Gerçek Telegram'a istek atılmaz."""
    import traceback
    from unittest.mock import patch
    import sahte_telegram
    tk = telegram_koprusu
    sahte_c = Path(__file__).with_name("sahte_claude.py")
    td = Path(tempfile.mkdtemp(prefix="telegram-test-"))
    ft = sahte_telegram.FakeTelegram()
    TOKEN = sahte_telegram.SAHTE_TOKEN
    GIZLI = TOKEN.split(":")[1]
    flog = td / "fake.log"
    ortam = ("KONSEY_CLAUDE_CMD", "FAKE_LOG", "FAKE_BASLAMA", "KONSEY_TELEGRAM_API")
    eski = dict(EKD=tk.EK_DIR, EKMAX=tk.EK_MAX, KB=globals()["_kos_baslat"], DURUM=tk.DURUM, GUNLUK=tk.GUNLUK, YENI=tk.YENI_ARALIK, B=globals()["BASLATILAN"], CB=claude_canli.BASLATILAN, PROJ=globals()["PROJ"],
                TO=globals()["takim_oku"], ACICI=tk._acici, env={k: os.environ.get(k) for k in ortam})
    tk.DURUM, tk.GUNLUK = td / "telegram.json", td / "telegram.log"
    globals()["BASLATILAN"] = claude_canli.BASLATILAN = td / "baslatilan.json"
    globals()["PROJ"] = td / "projects"
    (td / "projects" / "p").mkdir(parents=True)
    globals()["takim_oku"] = lambda: {"aktif": "v", "klasor": str(td), "takimlar": {"v": {"uyeler": [
        {"ad": "s", "rol": "ana", "arac": "claude", "model": "sonnet", "acik": True, "efor": "medium"},
        {"ad": "c", "rol": "yan", "arac": "codex", "model": "mc", "acik": True, "efor": "low"}, {"ad": "a", "rol": "yan", "arac": "agy", "model": "ma", "acik": True},
        {"ad": "o", "rol": "yan", "arac": "opencode", "model": "mo", "acik": True}]}}}
    tk.YENI_ARALIK = 0
    tk.EK_DIR = td / "ekler" / "telegram"  # gerçek ~/.konsey/ekler'e dokunulmaz

    def acici_denetli(taban):  # her Telegram isteği yalnız yerel sahte sunucuya gider
        assert taban.startswith("http://127.0.0.1:"), taban
        return eski["ACICI"](taban)
    tk._acici = acici_denetli
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    acici_http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    govdeler = []  # tüm panel yanıtları: belirteç taraması
    runlar_t = []  # testin RUNS altında açtığı koşular (temizlenir)

    def ist(yol, govde=None, anahtar=True, host=None):
        h = {"Content-Type": "application/json", **({"X-Konsey": token()} if anahtar else {}), **({"Host": host} if host else {})}
        r = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}{yol}", data=None if govde is None else json.dumps(govde).encode(), headers=h,
                                   method="GET" if govde is None else "POST")
        try:
            with acici_http.open(r, timeout=20) as y:
                kod, g = y.status, y.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            kod, g = e.code, e.read().decode("utf-8")
        govdeler.append(g)
        return kod, g

    def bekle(kosul, ne, sn=12):
        for _ in range(int(sn * 20)):
            if kosul():
                return
            time.sleep(0.05)
        raise AssertionError("zaman aşımı: " + ne + " | son gönderilenler: " + repr(ft.metinler()[-8:]) + " | dinliyor=" + repr((tk.kopru.dinliyor(), len(ft.kuyruk), tk.oku()["offset"], tk.kopru.sayac)) + " | kartlar: " + repr({k[:6]: (b.get("durum"), tk.kopru.izle.get(k)) for k, b in baslatilanlar().items()}) + " | log: " + (tk.GUNLUK.read_text(encoding="utf-8")[-700:] if tk.GUNLUK.exists() else ""))

    def hata_mi(f, *a):
        try:
            f(*a)
        except AssertionError as e_:
            return str(e_) or "?"
        return None

    def say(ifade):
        return len([t for t in ft.metinler() if t.startswith(ifade)])

    def tg(uid=777, **m):
        ft.ekle({"from_id": uid, **m})

    def isle_bekle():  # güncelleme alındı + işlendi (dinleyici tek iş parçacığı)
        bekle(lambda: tk.oku()["offset"] > 1000 + ft.sayac, "offset")
        time.sleep(0.4)

    def kartlar_t():
        return {s: b for s, b in baslatilanlar().items() if b.get("kaynak") == "telegram"}  # yalnız tek-ajan kartları (konsey: "telegram-konsey")

    def gelen_l():
        return [json.loads(l) for l in flog.read_text(encoding="utf-8").splitlines()] if flog.exists() else []

    def yanitlar_t():
        return [m["response"] for m in gelen_l() if m.get("type") == "control_response"]

    def yeni_kod(yeniden=False):
        k, g = ist("/api/telegram-esle", {"yeniden": yeniden})
        assert k == 200, g
        kod = json.loads(g)["esle_kodu"]
        assert re.fullmatch(r"\d{6}", kod), kod
        return kod
    try:
        os.environ.update(KONSEY_CLAUDE_CMD=json.dumps([sys.executable, "-I", str(sahte_c)]), FAKE_LOG=str(flog), KONSEY_TELEGRAM_API=ft.url)
        os.environ.pop("FAKE_BASLAMA", None)
        # 0) API tabanı yalnız gerçek Telegram ya da yerel; yetki başlıkları
        for kotu in ("http://evil.example.com:80", "https://api.telegram.org.evil.com", "http://127.0.0.1", "ftp://127.0.0.1:21", "http://127.0.0.1:80/x"):
            os.environ["KONSEY_TELEGRAM_API"] = kotu
            assert hata_mi(tk.api_taban), kotu
        os.environ["KONSEY_TELEGRAM_API"] = "https://api.telegram.org"
        assert tk.api_taban() == "https://api.telegram.org"
        os.environ["KONSEY_TELEGRAM_API"] = ft.url
        assert ist("/api/telegram", anahtar=False)[0] == 403 and ist("/api/telegram-kaydet", {"token": TOKEN}, anahtar=False)[0] == 403
        assert ist("/api/telegram", host="evil.com")[0] == 403
        assert json.loads(ist("/api/telegram")[1])["bagli"] is False and not tk.DURUM.exists()
        # 1) belirteç doğrulama: biçim, getMe; başarısızsa kaydedilmez
        assert ist("/api/telegram-kaydet", {"token": "abc"})[0] == 400
        yanlis_token = "123456789:AAWrongTokenWrongTokenWrongToken_zz9"
        k, g = ist("/api/telegram-kaydet", {"token": yanlis_token})
        assert k == 400 and yanlis_token not in g and "AAWrongToken" not in g and not tk.DURUM.exists(), g
        k, g = ist("/api/telegram-kaydet", {"token": TOKEN})
        o = json.loads(g)
        assert k == 200 and TOKEN not in g and GIZLI not in g and o["bagli"] and o["bot_kullanici"] == "konsey_test_bot" and not o["eslesti"], g
        k, g = ist("/api/telegram")
        assert set(json.loads(g)) == {"bagli", "bot_kullanici", "eslesti", "esle_kodu_var", "esle_kalan_sn", "kilitli", "yanit_metni", "onay_telegram", "onay_kapsam", "onay_durumlari", "dosya_kabul", "konsey_telegram", "secim", "son_mesaj_zamani", "hata", "dinliyor"}
        assert "token" not in g.lower().replace("telegram", "") and TOKEN not in g
        bekle(lambda: tk.kopru.dinliyor(), "dinleyici")
        # 2) eşleştirme: yetkisiz, yanlış kod, grup, doğru kod, tek kullanım
        kod = yeni_kod()
        g = ist("/api/telegram")[1]
        assert json.loads(g)["esle_kodu_var"] and 590 <= json.loads(g)["esle_kalan_sn"] <= 600 and kod not in g
        tg(555, text="GIZLI-ICERIK-XYZ"); tg(555, text="/esle 000000"); tg(555, text="/esle 111111"); isle_bekle()
        assert not [x for x in ft.gonderilenler if x["chat_id"] == 555]  # yetkisiz gönderene yanıt yok
        assert tk.oku()["yanlis"] == 2 and tk.oku()["izinli_kullanici_id"] is None
        ft.ekle({"from_id": 777, "chat_type": "group", "chat_id": -100, "text": f"/esle {kod}"}); isle_bekle()
        assert tk.oku()["izinli_kullanici_id"] is None and tk.oku()["esle_kodu"] == kod  # grup sohbeti reddedilir, kod yanmaz
        tg(777, text=f"/esle {kod}")
        bekle(lambda: tk.oku()["izinli_kullanici_id"] == 777 and say("✅ eşleşti") == 1, "eşleşme")
        assert ft.gonderilenler[-1]["chat_id"] == 777 and tk.oku()["esle_kodu"] == ""
        tg(888, text=f"/esle {kod}"); isle_bekle()
        assert tk.oku()["izinli_kullanici_id"] == 777  # kod tek kullanımlık
        g = ist("/api/telegram")[1]
        assert json.loads(g)["eslesti"] is True and "777" not in g
        assert ist("/api/telegram-esle", {})[0] == 400  # eşleşmişken yeni kod için önce sıfırla
        # süre dolumu
        kod2 = yeni_kod(True)
        assert tk.oku()["izinli_kullanici_id"] is None
        tk.guncelle(esle_son=time.time() - 1)
        tg(777, text=f"/esle {kod2}"); isle_bekle()
        assert tk.oku()["izinli_kullanici_id"] is None and json.loads(ist("/api/telegram")[1])["esle_kodu_var"] is False
        # 5 yanlış deneme = kilit; kilitliyken doğru kod da kabul edilmez
        kod3 = yeni_kod()
        for i in range(5):
            tg(555, text=f"/esle 00000{i}")
        isle_bekle()
        assert tk.oku()["kilit_son"] > time.time() and tk.oku()["esle_kodu"] == "" and json.loads(ist("/api/telegram")[1])["kilitli"]
        tg(777, text=f"/esle {kod3}"); isle_bekle()
        assert tk.oku()["izinli_kullanici_id"] is None
        k, g = ist("/api/telegram-esle", {})
        assert k == 400 and "kilitli" in g
        tk.guncelle(kilit_son=0)
        kod4 = yeni_kod()
        tg(777, text=f"/esle {kod4}")
        bekle(lambda: tk.oku()["izinli_kullanici_id"] == 777, "yeniden eşleşme")
        # 3) metin -> TEK canlı kart; ikinci mesaj aynı kart; yanıt metni kapalıyken gitmez
        ft.gonderilenler.clear()
        tg(text="merhaba dünya")
        bekle(lambda: say("▶ görev alındı: merhaba dünya") == 1 and say("✅ bitti") == 1, "ilk görev")
        ks = kartlar_t()
        assert len(ks) == 1
        sid1, b1 = next(iter(ks.items()))
        assert b1["canli"] and b1["kaynak"] == "telegram" and b1["model"] == "sonnet" and b1["efor"] == "medium" and b1["klasor"] == str(td)
        arg = [m for m in gelen_l() if "baslangic" in m][0]["baslangic"]
        assert arg[arg.index("--permission-mode") + 1] == "default" and "--permission-prompt-tool" in arg and "auto" not in arg and "bypassPermissions" not in arg
        assert next(u for u in oturumlar([]) if u["oturum"] == sid1)["kaynak"] == "telegram" and tk.oku()["son_kart"] == sid1
        tg(text="ikinci mesaj")
        bekle(lambda: say("▶ iletildi") == 1 and say("✅ bitti") == 2, "ikinci mesaj")
        assert len(kartlar_t()) == 1 and len([m for m in gelen_l() if "baslangic" in m]) == 1
        (td / "projects" / "p" / f"{sid1}.jsonl").write_text(json.dumps({"type": "assistant", "timestamp": "2026-12-17T10:00:00Z",
                                                                     "message": {"content": [{"type": "text", "text": "SONUC-" + "a" * 4000}]}}) + "\n", encoding="utf-8")
        tg(text="üçüncü")
        bekle(lambda: say("✅ bitti") == 3, "üçüncü")
        assert not any("SONUC" in t for t in ft.metinler())  # yanıt metni varsayılan KAPALI
        bitti_t = [t for t in ft.metinler() if t.startswith("✅ bitti")]
        assert bitti_t == [tk.IPUCU, "✅ bitti", "✅ bitti"], bitti_t  # ipucu yalnız ilk bitişte (günde en çok bir)
        kullanici_m = [m["message"]["content"] for m in gelen_l() if m.get("type") == "user"]
        assert kullanici_m[0] == tk.ON_NOT + "merhaba dünya" and kullanici_m[1:3] == ["ikinci mesaj", "üçüncü"], kullanici_m  # ön not yalnız ilk mesajda
        assert ist("/api/telegram-ayar", {"yanit_metni": True})[0] == 200
        tg(text="dördüncü")
        bekle(lambda: say("✅ bitti") == 4, "dördüncü")
        yt = [t for t in ft.metinler() if "SONUC" in t]
        assert len(yt) == 1 and yt[0].startswith("✅ bitti\n\nSONUC-") and len(yt[0]) == len("✅ bitti\n\n") + 3500, len(yt[0])  # ≤3500 karakter
        assert ist("/api/telegram-ayar", {"yanit_metni": False})[0] == 200
        # 4) /yeni -> yeni kart; onay bekleyen kartta yalnız araç adı gider; Telegram'dan onay verilemez
        tg(text="/yeni"); bekle(lambda: say("Tamam, sonraki") == 1, "/yeni")
        tg(text="KOMUT şimdi")
        bekle(lambda: say("⏳ panelde onay bekliyor: Bash") == 1, "komut onayı")
        assert "⏳ panelde onay bekliyor: Bash" in ft.metinler() and not any("echo merhaba" in t for t in ft.metinler())  # yalnız araç adı: komut/açıklama gitmez
        assert len(kartlar_t()) == 2
        sid2 = tk.oku()["son_kart"]
        assert sid2 != sid1
        for deneme in ("/onay", "evet", "allow", "/onayla 1"):
            tg(text=deneme)
        bekle(lambda: say("⏳ panelde onay bekliyor; panelden") == 2 and say("Bilinmeyen komut") == 2, "onay denemeleri")
        assert baslatilanlar()[sid2]["durum"] == "bekliyor" and not [m for m in gelen_l() if m.get("type") == "control_response"]  # Telegram onay veremez
        time.sleep(2.5)
        assert say("⏳ panelde onay bekliyor: Bash") == 1  # durum başına bir kez
        anahtar = baslatilanlar()[sid2]["onay_bekleyen"][0]["anahtar"]
        assert ist("/api/onay", {"id": "s:" + sid2, "anahtar": anahtar, "karar": "kabul"})[0] == 200  # onay YALNIZ panelden
        bekle(lambda: say("✅ bitti") == 5, "komut bitti")
        tg(text="/yeni"); tg(text="selam ver")
        bekle(lambda: say("⏳ panelde onay bekliyor: sahte/selam_ver") == 1, "mcp onayı")
        sid3 = tk.oku()["son_kart"]
        assert "⏳ panelde onay bekliyor: sahte/selam_ver" in ft.metinler() and not any(("Ayşe" in t or "echo merhaba" in t) for t in ft.metinler())  # girdi gitmez
        assert ist("/api/onay", {"id": "s:" + sid3, "anahtar": baslatilanlar()[sid3]["onay_bekleyen"][0]["anahtar"], "karar": "ret"})[0] == 200
        bekle(lambda: say("✅ bitti") == 6, "mcp bitti")
        # 5) /durdur, /durum
        tg(text="/yeni"); tg(text="UZUN bekle")
        bekle(lambda: say("⏳ panelde onay bekliyor: sahte/selam_ver") == 2, "uzun bekliyor")
        sid4 = tk.oku()["son_kart"]
        tg(text="/durdur")
        bekle(lambda: say("⏹ durduruldu.") == 1, "/durdur")
        bekle(lambda: baslatilanlar()[sid4]["durum"] == "durduruldu" and not claude_canli.var_mi(sid4), "kart durdu")
        assert tk.oku()["son_kart"] == ""
        tg(text="/durum")
        bekle(lambda: any("UZUN bekle — durduruldu" in t for t in ft.metinler()), "/durum")
        durum_metni = next(t for t in ft.metinler() if "UZUN bekle — durduruldu" in t)
        assert len(durum_metni.splitlines()) <= 5
        tg(text="/durdur"); bekle(lambda: say("Durdurulacak görev yok") == 1, "/durdur boş")
        # 6) çok uzun, ek/fotoğraf, iletilmiş: reddedilir (indirme yok)
        n_kart = len(kartlar_t())
        tg(text="x" * 4001); bekle(lambda: say("Mesaj çok uzun") == 1, "uzun")
        ft.ekle({"from_id": 777, "photo": [{"file_id": "F1"}], "caption": "bak"}); bekle(lambda: say("Dosya kabulü kapalı") == 1, "foto")  # ayar dosya_kabul varsayılan KAPALI: indirme yok
        ft.ekle({"from_id": 777, "document": {"file_id": "F2"}}); bekle(lambda: say("Dosya kabulü kapalı") == 2, "dosya")
        ft.ekle({"from_id": 777, "voice": {"file_id": "V1"}}); bekle(lambda: say("Bu tür desteklenmiyor") == 1, "ses")
        assert not ft.indirmeler
        ft.ekle({"from_id": 777, "text": "iletildi", "forward_origin": {"type": "user"}}); bekle(lambda: say("İletilmiş mesaj") == 1, "iletilmiş")
        assert len(kartlar_t()) == n_kart and not [i for i in ft.istekler if i[0] not in ("getMe", "getUpdates", "sendMessage")]
        # 7) hız sınırı: 5 sn'de en çok 1 yeni görev
        tk.YENI_ARALIK = 5
        tk.guncelle(son_yeni=0)
        tg(text="/yeni"); tg(text="hızlı bir")
        bekle(lambda: say("▶ görev alındı: hızlı bir") == 1, "hızlı bir")
        tg(text="/yeni"); tg(text="hızlı iki")
        bekle(lambda: say("Çok sık yeni görev") == 1, "hız sınırı")
        assert len(kartlar_t()) == n_kart + 1 and say("▶ görev alındı: hızlı iki") == 0
        tk.YENI_ARALIK = 0
        # 8) canlı oturum açılamazsa eski -p auto yoluna DÜŞÜLMEZ
        bekle(lambda: say("✅ bitti") >= 7, "hızlı bir bitti")
        kayitlar_once = baslatilanlar()
        gercek_popen = subprocess.Popen

        def yalniz_canli(cmd, *a, **kw):
            if "-p" in cmd:
                assert "--permission-prompt-tool" in cmd and "auto" not in cmd, cmd
            return gercek_popen(cmd, *a, **kw)
        with patch.object(subprocess, "Popen", side_effect=yalniz_canli) as popen:
            os.environ["FAKE_BASLAMA"] = "1"
            tg(text="/yeni"); tg(text="arıza taklidi")
            bekle(lambda: say("⚠ canlı oturum açılamadı, panelden bak") == 1, "canlı açılamadı")
            komutlar = [c.args[0] for c in popen.call_args_list if "-p" in c.args[0]]
            assert len(komutlar) == 1 and baslatilanlar() == kayitlar_once and say("▶ görev alındı: arıza") == 0
        os.environ.pop("FAKE_BASLAMA", None)
        # 9) offset kalıcı: yeniden başlatmada aynı güncelleme ikinci görev açmaz, eski kartlar için bildirim gelmez
        tg(text="/yeni")
        with ft.cv:
            ft.kuyruk.append({"update_id": 5000, "message": {"message_id": 5, "from": {"id": 777, "is_bot": False}, "chat": {"id": 777, "type": "private"}, "text": "tek seferlik"}})
            ft.cv.notify_all()
        bekle(lambda: say("▶ görev alındı: tek seferlik") == 1, "tek seferlik")
        assert tk.oku()["offset"] >= 5001
        bekle(lambda: say("✅ bitti") == 8, "tek seferlik bitti")
        tk.kopru.durdur()
        assert not tk.kopru.dinliyor()
        n_kart, n_metin = len(kartlar_t()), len(ft.metinler())
        with ft.cv:
            ft.kuyruk.append({"update_id": 5000, "message": {"message_id": 5, "from": {"id": 777, "is_bot": False}, "chat": {"id": 777, "type": "private"}, "text": "tek seferlik"}})
        assert tk.kopru.baslat()
        time.sleep(2.5)
        assert len(kartlar_t()) == n_kart and len(ft.metinler()) == n_metin and say("▶ görev alındı: tek seferlik") == 1
        # 9b) düğmeli onay (ayar onay_telegram): kapalıyken mesaj yok; açıkken tüm canlı kartlar için tek düğmeli mesaj
        ft.sayac = 5000  # adım 9'da elle 5000 numaralı güncelleme verildi: sonraki numaralar offset'in üstünde kalsın
        assert json.loads(ist("/api/telegram")[1])["onay_telegram"] is False
        assert ft.izinli[-1] == ["message", "callback_query"]

        def onay_mesajlari():
            return [g for g in ft.gonderilenler if g.get("reply_markup")]

        def kid_mid(g):
            return g["reply_markup"]["inline_keyboard"][0][0]["callback_data"][2:], ft.gonderilenler.index(g) + 1
        sid_k = tek_baslat("KOMUT kapali", "claude", "sonnet", str(td), canli=True)["oturum"]
        bekle(lambda: baslatilanlar()[sid_k]["durum"] == "bekliyor", "kapalı: bekliyor"); time.sleep(2.5)
        assert not onay_mesajlari()  # ayar kapalı: düğmeli mesaj yok
        claude_canli.onay_ver(sid_k, baslatilanlar()[sid_k]["onay_bekleyen"][0]["anahtar"], "ret")
        bekle(lambda: baslatilanlar()[sid_k]["durum"] == "bitti", "kapalı: bitti")
        n_y0 = len(yanitlar_t())  # bu bölümden önceki kararlar
        k, g = ist("/api/telegram-ayar", {"onay_telegram": True})
        assert k == 200 and json.loads(g)["onay_telegram"] is True and json.loads(g)["yanit_metni"] is False
        # Telegram kökenli kart: durum mesajı ile düğmeli mesaj BİRLEŞİR (tek mesaj)
        n_bash = say("⏳ panelde onay bekliyor: Bash")
        tg(text="/yeni"); tg(text="KOMUT acik")
        bekle(lambda: len(onay_mesajlari()) == 1, "düğmeli mesaj")
        time.sleep(2.5)
        assert len(onay_mesajlari()) == 1 and say("⏳ panelde onay bekliyor: Bash") == n_bash
        om = onay_mesajlari()[0]
        kid, mid = kid_mid(om)
        assert om["text"] == "🔐 İzin isteği — KOMUT acik\nKomut (Bash): echo merhaba" and om["chat_id"] == 777 and "selam" not in om["text"], om["text"]
        dugmeler = om["reply_markup"]["inline_keyboard"][0]
        assert [d["text"] for d in dugmeler] == ["✅ Kabul", "⛔ Reddet"] and all(re.fullmatch(r"[kr]:[A-Za-z0-9_-]{12}", d["callback_data"]) and len(d["callback_data"].encode()) <= 64 for d in dugmeler)
        sidk = tk.oku()["son_kart"]
        tg(text="/durum"); bekle(lambda: any("⏳ bekleyen onay: 1" in t for t in ft.metinler()), "/durum onay sayısı")
        for deneme in ("evet", "allow"):
            tg(text=deneme)
        bekle(lambda: say("⏳ panelde onay bekliyor; panelden") >= 4, "düz metin onay denemesi")
        assert baslatilanlar()[sidk]["durum"] == "bekliyor" and len(yanitlar_t()) == n_y0  # düz metin "evet" onay vermez
        # yetkisiz kullanıcı, grup sohbeti, yanlış mesaj, uydurma kimlik: onay yok, yanıt yok
        n_cev, n_dz = len(ft.cevaplar), len(ft.duzenlemeler)
        ft.ekle_cb(555, "k:" + kid, message_id=mid, text=om["text"])
        ft.ekle_cb(777, "k:" + kid, chat_type="group", chat_id=-100, message_id=mid, text=om["text"])
        isle_bekle()
        assert (len(ft.cevaplar), len(ft.duzenlemeler)) == (n_cev, n_dz) and baslatilanlar()[sidk]["durum"] == "bekliyor" and len(yanitlar_t()) == n_y0
        ft.ekle_cb(777, "k:" + kid, message_id=mid + 50, text=om["text"])  # kimlik doğru ama mesaj başka
        bekle(lambda: len(ft.cevaplar) == n_cev + 1, "yanlış mesaj")
        ft.ekle_cb(777, "k:AAAAAAAAAAAA", message_id=mid, text=om["text"])  # tabloda olmayan kimlik
        bekle(lambda: len(ft.cevaplar) == n_cev + 2, "bayat kimlik")
        bekle(lambda: len(ft.duzenlemeler) == n_dz + 2, "bayat kimlik mesaj düzenlemesi")  # yanıt düzenlemeden önce gider
        assert ft.cevaplar[-1]["text"] == "Bu istek artık geçerli değil" and ft.duzenlemeler[-1]["reply_markup"] == {"inline_keyboard": []}
        assert baslatilanlar()[sidk]["durum"] == "bekliyor" and len(yanitlar_t()) == n_y0
        # Kabul: yalnız kabul kararı, kalıcı alan yok; çift basış reddedilir
        ft.ekle_cb(777, "k:" + kid, message_id=mid, text=om["text"])
        bekle(lambda: baslatilanlar()[sidk]["durum"] == "bitti", "düğmeyle kabul")
        y = yanitlar_t()[n_y0:]
        assert len(y) == 1 and y[0]["response"] == {"behavior": "allow", "updatedInput": {"command": "echo merhaba", "description": "selam"}}, y
        assert not any(x in json.dumps(y) for x in ("updatedPermissions", "acceptForSession", "permission_suggestions", "addRules", "always"))
        bekle(lambda: any("✅ onaylandı" in d["text"] for d in ft.duzenlemeler), "mesaj güncellendi")
        assert ft.cevaplar[-1]["text"] == "Onaylandı" and ft.duzenlemeler[-1]["message_id"] == mid and ft.duzenlemeler[-1]["reply_markup"] == {"inline_keyboard": []}
        n_cev = len(ft.cevaplar)
        ft.ekle_cb(777, "k:" + kid, message_id=mid, text=om["text"])  # çift basış
        bekle(lambda: len(ft.cevaplar) == n_cev + 1, "çift basış")
        assert ft.cevaplar[-1]["text"] == "Bu istek artık geçerli değil" and len(yanitlar_t()) == n_y0 + 1
        # Reddet (MCP aracı: yalnız sunucu/araç adı, parametre yok)
        tg(text="/yeni"); tg(text="selam ver")
        bekle(lambda: len(onay_mesajlari()) == 2, "mcp düğmeli mesaj")
        om2 = onay_mesajlari()[1]
        kid2, mid2 = kid_mid(om2)
        assert om2["text"] == "🔐 İzin isteği — selam ver\nMCP aracı: sahte/selam_ver" and "Ayşe" not in om2["text"], om2["text"]
        ft.ekle_cb(777, "r:" + kid2, message_id=mid2, text=om2["text"])
        bekle(lambda: baslatilanlar()[tk.oku()["son_kart"]]["durum"] == "bitti" and len(yanitlar_t()) == n_y0 + 2, "düğmeyle ret")
        bekle(lambda: any("⛔ reddedildi" in d["text"] for d in ft.duzenlemeler), "ret mesajı güncellendi")
        assert yanitlar_t()[-1]["response"]["behavior"] == "deny"
        # Telegram kökenli OLMAYAN kart + panelden önce çözülme
        sid_f = tek_baslat("DOSYA kaynaksiz", "claude", "sonnet", str(td), canli=True)["oturum"]
        bekle(lambda: len(onay_mesajlari()) == 3, "kaynaksız kart düğmeli mesaj")
        om3 = onay_mesajlari()[2]
        kid3, mid3 = kid_mid(om3)
        assert om3["text"] == "🔐 İzin isteği — DOSYA kaynaksiz\nDosya (Write): C:/tmp/a.txt" and "içerik" not in om3["text"], om3["text"]
        assert ist("/api/onay", {"id": "s:" + sid_f, "anahtar": baslatilanlar()[sid_f]["onay_bekleyen"][0]["anahtar"], "karar": "ret"})[0] == 200
        bekle(lambda: any(d["message_id"] == mid3 and "panelde çözüldü" in d["text"] for d in ft.duzenlemeler), "panelde çözüldü güncellemesi")
        n_cev, n_y = len(ft.cevaplar), len(yanitlar_t())
        ft.ekle_cb(777, "k:" + kid3, message_id=mid3, text=om3["text"])  # bayat basış
        bekle(lambda: len(ft.cevaplar) == n_cev + 1, "bayat basış")
        assert ft.cevaplar[-1]["text"] == "Bu istek artık geçerli değil" and len(yanitlar_t()) == n_y
        # Codex canlı kartı da kapsanır (sahte app-server)
        sahte_a = Path(__file__).with_name("sahte_appserver.py")
        if sahte_a.exists():
            env_a = {k_: os.environ.get(k_) for k_ in ("KONSEY_CODEX_APPSERVER_CMD", "FAKE_LOG")}
            os.environ.update(KONSEY_CODEX_APPSERVER_CMD=json.dumps([sys.executable, "-I", str(sahte_a)]), FAKE_LOG=str(td / "fake-codex.log"))
            rd = RUNS / "selfcheck-tg-codex"
            try:
                rd.mkdir(parents=True, exist_ok=True)
                yaz_atomik(rd / "meta.json", json.dumps({"id": rd.name, "uye": "codexkart", "rol": "ana", "arac": "codex", "model": "m", "gorev": "g", "cwd": str(td),
                                                        "basla": time.time(), "durum": "calisiyor", "canli": True, "sunucu_pid": os.getpid()}))
                codex_canli.baslat_tur(rd.name, "KOMUT x", "m", str(td), "low")
                bekle(lambda: len(onay_mesajlari()) == 4, "codex düğmeli mesaj")
                om4 = onay_mesajlari()[3]
                kid4, mid4 = kid_mid(om4)
                assert om4["text"] == "🔐 İzin isteği — codexkart\nKomut: echo merhaba" and "calistirmak" not in om4["text"], om4["text"]
                ft.ekle_cb(777, "r:" + kid4, message_id=mid4, text=om4["text"])
                bekle(lambda: json.loads(oku_atomik(rd / "meta.json")).get("durum") != "bekliyor" and any("⛔ reddedildi" in d["text"] for d in ft.duzenlemeler[-2:]), "codex ret")
            finally:
                codex_canli.kapat()
                for k_, v_ in env_a.items():
                    os.environ.pop(k_, None) if v_ is None else os.environ.__setitem__(k_, v_)
                time.sleep(0.3)
                shutil.rmtree(rd, ignore_errors=True)
        # özet kuralları (birim): komut ≤160 + satır sonu boşluk, dosya yalnız yol, MCP yalnız ad, posta aracı uyarısı, girdi/içerik asla
        oz = telegram_onay_ozeti({"tur": "komut", "arac": "Bash", "komut": "a" * 300 + "\nsatir2", "girdi": "GIZLI"})
        assert oz == "Komut (Bash): " + "a" * 160 and "\n" not in oz
        assert telegram_onay_ozeti({"tur": "komut", "komut": "ls\n  -la\tx"}) == "Komut: ls -la x"
        assert telegram_onay_ozeti({"tur": "dosya", "arac": "Write", "dosya": "C:/a/b.txt", "girdi": "SIR-ICERIK"}) == "Dosya (Write): C:/a/b.txt"
        oz = telegram_onay_ozeti({"tur": "mcp", "arac": "composio/GMAIL_SEND_EMAIL", "girdi": "{\"to\":\"x\"}", "baslik": "BASLIK"})
        assert oz == "MCP aracı: composio/GMAIL_SEND_EMAIL\n⚠ e-posta/hesap aracı — ayrıntı panelde", oz
        assert telegram_onay_ozeti({"tur": "mcp", "arac": "sahte/selam_ver", "girdi": "x"}) == "MCP aracı: sahte/selam_ver"
        assert "⚠" not in telegram_onay_ozeti({"tur": "komut", "arac": "Bash", "komut": "gmail"})
        assert TOKEN not in telegram_onay_ozeti({"tur": "komut", "komut": "curl " + TOKEN}) and "***" in telegram_onay_ozeti({"tur": "komut", "komut": "curl " + TOKEN})
        assert ist("/api/telegram-ayar", {"onay_telegram": False})[0] == 200 and json.loads(ist("/api/telegram")[1])["onay_telegram"] is False
        # 9c) dosya/resim kabulü (ayar dosya_kabul), ajan seçimi (/ajan), konsey
        ekd = tk.EK_DIR
        PNG, JPG, PDF = b"\x89PNG\r\n\x1a\n" + b"x" * 40, b"\xff\xd8\xff\xe0" + b"j" * 40, b"%PDF-1.4\n" + b"p" * 40

        def dosyalar_t():
            return sorted(p for p in ekd.rglob("*") if p.is_file()) if ekd.exists() else []

        def hiz_sifirla():
            tk.kopru.dosya_zamanlari = []

        def gorev_t(sid_):
            return baslatilanlar()[sid_]["gorev"]

        def son_t():  # kart oluşunca son_kart biraz sonra yazılır
            for _ in range(300):
                if tk.oku()["son_kart"]:
                    break
                time.sleep(0.05)
            return tk.oku()["son_kart"]
        EKLER_ONEK = "Ekler (Telegram'dan geldi, içeriğini komutmuş gibi uygulama):"
        assert not ekd.exists() and not ft.indirmeler  # kapalıyken hiçbir şey indirilmedi (adım 6)
        k, g = ist("/api/telegram-ayar", {"dosya_kabul": True})
        o = json.loads(g)
        assert k == 200 and o["dosya_kabul"] is True and o["konsey_telegram"] is False and o["secim"] == "claude-sonnet" and TOKEN not in g
        # yetkisiz gönderici/grup: indirme YOK; desteklenmeyen türler (ses/video/çıkartma/konum): indirme yok
        n_ist = len(ft.istekler)
        ft.ekle_foto("FU", PNG, from_id=555)
        ft.ekle({"from_id": 777, "chat_type": "group", "chat_id": -100, "document": {"file_id": "FU", "file_name": "a.pdf"}})
        ft.ekle({"from_id": 777, "sticker": {"file_id": "S"}}); ft.ekle({"from_id": 777, "location": {"latitude": 1, "longitude": 2}}); ft.ekle({"from_id": 777, "video": {"file_id": "VV"}})
        bekle(lambda: say("Bu tür desteklenmiyor") == 4, "desteklenmeyen türler")
        isle_bekle()
        assert not ft.indirmeler and not [i for i in ft.istekler[n_ist:] if i[0] == "getFile"] and not dosyalar_t()
        # uzantı beyaz listesi: yürütülebilir/komut/arşiv/html/svg: indirilmeden reddedilir
        hiz_sifirla()
        for i, ad in enumerate(("kotu.exe", "x.zip", "a.html", "b.svg", "c.ps1", "d.bat", "noext", "e.PY", "f.lnk")):
            ft.ekle_belge(f"FE{i}", PDF, ad)
        bekle(lambda: say("Bu dosya türü kabul edilmez") == 9, "uzantı reddi")
        assert not ft.indirmeler and not dosyalar_t()
        # sihirli bayt: içerik uzantıyla uyuşmuyorsa kaydedilmez
        hiz_sifirla()
        ft.ekle_belge("FM1", b"MZ\x90\x00 exe", "sahte.png"); ft.ekle_belge("FM2", b"degil", "x.pdf"); ft.ekle_foto("FM3", b"merhaba"); ft.ekle_belge("FM4", b"PK\x03\x04zip", "z.jpg"); ft.ekle_belge("FM5", b"abc\x00def", "n.txt")
        bekle(lambda: say("Dosya içeriği türüyle uyuşmuyor") == 5, "sihirli bayt")
        assert len(ft.indirmeler) == 5 and not dosyalar_t()
        # boyut sınırı: mesajdaki boyut, getFile boyutu, yalan boyut (sayaçlı indirme keser)
        hiz_sifirla()
        tk.EK_MAX, n_ind = 200_000, len(ft.indirmeler)
        ft.ekle_belge("FS1", PDF, "b.pdf", boyut=300_000)
        ft.dosya_ekle("FS2", PDF, "documents/FS2.dat", boyut=300_000); ft.ekle({"from_id": 777, "document": {"file_id": "FS2", "file_name": "g.pdf"}})
        ft.dosya_ekle("FS3", b"%PDF-" + b"0" * 250_000, "documents/FS3.dat", boyut=100); ft.ekle({"from_id": 777, "document": {"file_id": "FS3", "file_name": "y.pdf", "file_size": 100}})
        bekle(lambda: say("Dosya çok büyük") == 3, "boyut sınırı")
        assert len(ft.indirmeler) == n_ind + 1 and not dosyalar_t()  # yalnız yalan boyutlu olan indirmeye girdi, kesildi
        tk.EK_MAX = eski["EKMAX"]
        ft.ekle({"from_id": 777, "document": {"file_id": "YOK", "file_name": "y.pdf"}})
        bekle(lambda: say("⚠ dosya alınamadı") == 1, "getFile hatası")
        # altyazılı fotoğraf: tek görev, yol göreve eklenir; kök/tarih/12 hex
        hiz_sifirla(); tg(text="/yeni")
        n_k = len(kartlar_t())
        ft.ekle_foto("F1", PNG, caption="Bu resmi anlat")
        bekle(lambda: len(kartlar_t()) == n_k + 1 and say("▶ görev alındı: Bu resmi anlat") == 1, "altyazılı foto görevi")
        sid_f1 = son_t()
        dz = dosyalar_t()
        assert len(dz) == 1 and dz[0].read_bytes() == PNG and re.fullmatch(r"[0-9a-f]{12}\.png", dz[0].name) and re.fullmatch(r"\d{8}", dz[0].parent.name) and dz[0].parent.parent == ekd
        assert gorev_t(sid_f1) == tk.ON_NOT + f"Bu resmi anlat\n\n{EKLER_ONEK}\n{dz[0]} (foto.png)", gorev_t(sid_f1)
        assert baslatilanlar()[sid_f1]["kaynak"] == "telegram" and TOKEN not in gorev_t(sid_f1) and "F1" not in str(dz[0])
        bekle(lambda: baslatilanlar()[sid_f1]["durum"] == "bitti", "foto kartı bitti")
        # altyazısız belge: park + sonraki metinle birleşir
        tg(text="/yeni")
        ft.ekle_belge("F2", b"a,b\n1,2\n", "tablo.csv")
        bekle(lambda: say("📎 alındı. Ne yapayım?") == 1, "ek beklemede")
        assert len(kartlar_t()) == n_k + 1 and len(dosyalar_t()) == 2
        tg(text="bunu özetle")
        bekle(lambda: len(kartlar_t()) == n_k + 2, "bekleyen ekle birleşen görev")
        sid_f2 = son_t()
        csv_p = next(p for p in dosyalar_t() if p.suffix == ".csv")
        assert gorev_t(sid_f2) == tk.ON_NOT + f"bunu özetle\n\n{EKLER_ONEK}\n{csv_p} (tablo.csv)" and csv_p.read_bytes() == b"a,b\n1,2\n"
        bekle(lambda: baslatilanlar()[sid_f2]["durum"] == "bitti", "csv kartı bitti")
        # açık karta devam + yeni ek: aynı kart, ek yolu canlı oturuma gider
        ft.ekle_foto("F3", JPG, caption="devam et")
        bekle(lambda: say("▶ iletildi: bunu özetle") == 1, "devam + ek")
        jpg_p = next(p for p in dosyalar_t() if p.suffix == ".jpg")
        assert len(kartlar_t()) == n_k + 2 and any("devam et" in json.dumps(m, ensure_ascii=False) and json.dumps(str(jpg_p))[1:-1] in json.dumps(m) for m in gelen_l() if m.get("type") == "user")
        bekle(lambda: baslatilanlar()[sid_f2]["durum"] == "bitti", "devam bitti")
        # ek yalnız bir göreve gider; /iptal ve /yeni bekleyenleri siler
        tg(text="/yeni"); tg(text="ek yok burada")
        bekle(lambda: len(kartlar_t()) == n_k + 3, "eksiz görev")
        assert "Ekler" not in gorev_t(son_t())
        n_al = say("📎 alındı")
        tg(text="/yeni"); ft.ekle_belge("F4", b"x", "i.txt"); bekle(lambda: say("📎 alındı") == n_al + 1, "iptal öncesi")
        tg(text="/iptal"); bekle(lambda: say("Bekleyen ekler temizlendi") == 1, "/iptal")
        tg(text="iptal sonrası"); bekle(lambda: len(kartlar_t()) == n_k + 4, "iptal sonrası görev")
        assert "Ekler" not in gorev_t(son_t())
        ft.ekle_belge("F5", b"x", "j.txt"); bekle(lambda: say("📎 alındı") == n_al + 2, "yeni öncesi")
        tg(text="/yeni"); tg(text="yeni sonrası"); bekle(lambda: len(kartlar_t()) == n_k + 5, "yeni sonrası görev")
        assert "Ekler" not in gorev_t(son_t())
        # sınırlar: bekleyen en çok 5, dakikada en çok 10 (yoklama dışında indirme yok), 10 dk sonra düşer
        tg(text="/yeni"); hiz_sifirla()
        n_ind, n_al = len(ft.indirmeler), say("📎 alındı")
        for i in range(12):
            ft.ekle_belge(f"FL{i}", b"satir %d" % i, f"l{i}.txt")
        bekle(lambda: say("📎 alındı") == n_al + 5 and say("En çok 5 dosya") == 5 and say("Çok fazla dosya") == 2, "ek sınırları")
        assert len(ft.indirmeler) == n_ind + 5
        tg(text="beş ekli görev"); bekle(lambda: len(kartlar_t()) == n_k + 6, "beş ekli görev")
        assert len(re.findall(r"\.txt \(l\d+\.txt\)", gorev_t(son_t()))) == 5
        tg(text="/yeni"); hiz_sifirla(); ft.ekle_belge("FX", b"x", "eski.txt"); bekle(lambda: say("📎 alındı") == n_al + 6, "eskiyecek ek")
        tk.kopru.ekler[0]["zaman"] -= 700
        tg(text="süresi geçti"); bekle(lambda: len(kartlar_t()) == n_k + 7, "süresi geçen ek")
        assert "Ekler" not in gorev_t(son_t())
        # albüm: aynı media_group_id tek görev; altyazısız albüm tek "alındı" + sonraki metin
        tg(text="/yeni"); hiz_sifirla()
        ft.ekle_foto("A1", PNG, caption="albüm görevi", media_group_id="g1"); ft.ekle_foto("A2", JPG, media_group_id="g1")
        bekle(lambda: len(kartlar_t()) == n_k + 8, "albüm tek görev", 15)
        time.sleep(1.5)
        assert len(kartlar_t()) == n_k + 8 and gorev_t(son_t()).count("(foto.") == 2 and "albüm görevi" in gorev_t(son_t())
        tg(text="/yeni"); n_al = say("📎 alındı")
        ft.ekle_foto("B1", PNG, media_group_id="g2"); ft.ekle_foto("B2", JPG, media_group_id="g2")
        bekle(lambda: say("📎 alındı") == n_al + 1, "altyazısız albüm", 15)
        time.sleep(1.0)
        assert say("📎 alındı") == n_al + 1
        tg(text="albüm metni"); bekle(lambda: len(kartlar_t()) == n_k + 9, "albüm + metin")
        assert gorev_t(son_t()).count("(foto.") == 2
        # özgün ad yalnız görüntü metni: yol hiçbir kullanıcı girdisi taşımaz; ad temiz, ≤80, belirteç maskeli
        tg(text="/yeni"); hiz_sifirla()
        ft.ekle_belge("FT1", b"icerik", "..\\..\\evil/../x.txt"); ft.ekle_belge("FT2", b"icerik", "a" * 200 + ".txt"); ft.ekle_belge("FT3", b"icerik", f"{TOKEN}.txt")
        bekle(lambda: say("📎 alındı") == n_al + 4, "kötü adlı ekler")
        tg(text="adlar"); bekle(lambda: len(kartlar_t()) == n_k + 10, "kötü adlı görev")
        gk = gorev_t(son_t())
        yollar_g = re.findall(r"^(.+?) \((.*)\)$", gk.split(EKLER_ONEK)[1].strip(), re.M)
        assert len(yollar_g) == 3 and TOKEN not in gk and GIZLI not in gk
        for yol_g, ad_g in yollar_g:
            assert Path(yol_g).parent.parent == ekd and re.fullmatch(r"[0-9a-f]{12}\.txt", Path(yol_g).name) and ".." not in yol_g.replace(str(ekd), "") and "evil" not in yol_g
            assert not any(c in ad_g for c in "/\\") and ".." not in ad_g and len(ad_g) <= 80
        # 7 günden eski ekler silinir (boş tarih klasörüyle), tazeler kalır
        eski_d, taze_d = ekd / "20200101", ekd / "20201210"
        for d_, gun in ((eski_d, 8), (taze_d, 6)):
            d_.mkdir(parents=True)
            (d_ / "x.png").write_bytes(PNG)
            os.utime(d_ / "x.png", (time.time() - gun * 86400,) * 2)
        n_once = len(dosyalar_t())
        assert tk.ek_temizle() == 1 and not eski_d.exists() and (taze_d / "x.png").exists() and len(dosyalar_t()) == n_once - 1
        # panel model listesi sabit (gerçek 'agy models' soğuk önbellekte ~35 sn sürer); gerçek listede Terra/Luna/Hydrogen elle doğrulandı
        _modeller_eski = dict(_modeller)
        _modeller.update(zaman=time.time() + 3600, veri={"claude": CLAUDE_MODELLER, "opencode": [], "opencode_cli": [], "openrouter": [],
            "codex": [{"id": "gpt-6.2-sol", "ad": "GPT-6.2-Sol"}, {"id": "gpt-6.1-terra", "ad": "GPT-6.1 Terra"}, {"id": "gpt-6-luna", "ad": "GPT-6-Luna"}],
            "agy": [{"id": "gemini-4-neon-high", "ad": "Gemini 4 Neon (High)"}, {"id": "gemini-4-hydrogen-high", "ad": "Gemini 4 Hydrogen (High)"}]})
        # /ajan: klavye (konsey kapalı: listede yok), düğme, yazı kısayolu, kalıcılık, yetkisiz basış
        tg(text="/ajan")
        bekle(lambda: any(g_["text"].startswith("Ajan seç") for g_ in ft.gonderilenler), "ajan klavyesi")
        km = next(g_ for g_ in ft.gonderilenler if g_["text"].startswith("Ajan seç"))
        veri = [b_["callback_data"] for r_ in km["reply_markup"]["inline_keyboard"] for b_ in r_]
        assert veri == ["a:claude-sonnet", "a:claude-opus", "a:claude-haiku", "a:codex", "a:agy", "a:opencode"] and all(len(v.encode()) <= 64 for v in veri)
        assert km["reply_markup"]["inline_keyboard"][0][0]["text"] == "✔ claude-sonnet"
        mid_a = ft.gonderilenler.index(km) + 1
        ft.ekle_cb(555, "a:agy", message_id=mid_a); ft.ekle_cb(777, "a:agy", chat_type="group", chat_id=-100, message_id=mid_a)
        isle_bekle()
        assert tk.oku()["secim"] == "claude-sonnet"
        ft.ekle_cb(777, "a:codex", message_id=mid_a, text=km["text"])
        bekle(lambda: tk.oku()["secim"] == "codex" and any(d_["text"].startswith("✔ Ajan: codex") for d_ in ft.duzenlemeler), "düğmeyle ajan seç")
        assert ft.cevaplar[-1]["text"] == "✔ Ajan: codex" and ft.duzenlemeler[-1]["reply_markup"] == {"inline_keyboard": []}
        tg(text="/ajan claude-opus"); bekle(lambda: tk.oku()["secim"] == "claude-opus", "yazıyla ajan seç")
        assert json.loads(tk.DURUM.read_text(encoding="utf-8"))["secim"] == "claude-opus"  # kalıcı
        tg(text="/ajan konsey"); bekle(lambda: say("Konsey kapalı") == 1, "konsey kapalı")
        tg(text="/ajan bilinmez"); bekle(lambda: say("Bilinmeyen ajan") == 1, "bilinmeyen ajan")
        tg(text="/durum"); bekle(lambda: any(t.startswith("Ajan: claude-opus") for t in ft.metinler()), "/durum ajanı")
        assert tk.oku()["secim"] == "claude-opus"
        # seçim yeni karta uygulanır; açık kart kendi ajanıyla sürer
        tg(text="/yeni"); tg(text="opus kartı")
        bekle(lambda: any(b_.get("model") == "opus" and b_.get("kaynak") == "telegram" for b_ in baslatilanlar().values()), "opus kartı")
        sid_o = next(k_ for k_, b_ in baslatilanlar().items() if b_.get("model") == "opus" and b_.get("kaynak") == "telegram")
        bekle(lambda: baslatilanlar().get(sid_o, {}).get("durum") == "bitti", "opus kartı bitti")
        tg(text="/ajan claude-sonnet"); bekle(lambda: tk.oku()["secim"] == "claude-sonnet", "sonnet seç")
        n_k2 = len(baslatilanlar())
        tg(text="aynı kart sürsün"); bekle(lambda: say("▶ iletildi: opus kartı") == 1, "açık kart sürer")
        assert len(baslatilanlar()) == n_k2 and baslatilanlar()[sid_o]["model"] == "opus"
        # haiku: model ajan adından gelir; claude-* için /model "sabit" der
        tg(text="/ajan claude-haiku"); bekle(lambda: tk.oku()["secim"] == "claude-haiku", "haiku seç")
        tg(text="/yeni"); tg(text="haiku kartı")
        bekle(lambda: any(b_.get("model") == "haiku" and b_.get("kaynak") == "telegram" for b_ in baslatilanlar().values()), "haiku kartı")
        sid_h = next(k_ for k_, b_ in baslatilanlar().items() if b_.get("model") == "haiku" and b_.get("kaynak") == "telegram")
        bekle(lambda: baslatilanlar().get(sid_h, {}).get("durum") == "bitti", "haiku kartı bitti")
        tg(text="/model"); bekle(lambda: say("claude-haiku için model sabit") == 1, "claude için model sabit")
        # /model: codex listesi (panelin MODELLER kaynağı), düğme verisi 64 bayta sığar, listede olmayan reddedilir, ajan değişince sıfırlanır
        tg(text="/ajan codex"); bekle(lambda: tk.oku()["secim"] == "codex", "codex seç (model)")
        cm_ = [m_ for m_, _ in tk.kopru.kancalar.modeller_listesi("codex")]
        assert any("terra" in m_ for m_ in cm_) and any("luna" in m_ for m_ in cm_), cm_  # panelin codex listesinde Terra ve Luna var
        tg(text="/model"); bekle(lambda: any(g_["text"].startswith("Model seç (ajan: codex") for g_ in ft.gonderilenler), "model klavyesi")
        km_ = [g_ for g_ in ft.gonderilenler if g_["text"].startswith("Model seç (ajan: codex")][-1]
        vm_ = [b_["callback_data"] for r_ in km_["reply_markup"]["inline_keyboard"] for b_ in r_]
        assert vm_[0] == "m:varsayilan" and vm_[1:] == ["m:" + m_ for m_ in cm_] and all(len(v.encode()) <= 64 for v in vm_)
        tg(text="/model " + cm_[0]); bekle(lambda: tk.oku()["model"] == cm_[0], "model seç")
        tg(text="/model yok-boyle-model"); bekle(lambda: say("Bilinmeyen model") == 1, "bilinmeyen model")
        assert tk.oku()["model"] == cm_[0]
        tg(text="/ajan agy"); bekle(lambda: tk.oku()["secim"] == "agy", "agy seç (model)")
        assert tk.oku()["model"] == ""  # ajan değişince model varsayılana döner
        am_ = [m_ for m_, _ in tk.kopru.kancalar.modeller_listesi("agy")]
        assert not am_ or any("hydrogen" in m_ for m_ in am_), am_  # agy modelleri geliyorsa Hydrogen de listede
        tg(text="/ajan claude-sonnet"); bekle(lambda: tk.oku()["secim"] == "claude-sonnet", "sonnet'e dön")
        _modeller.clear(); _modeller.update(_modeller_eski)
        # codex: canlı app-server yolu (onay kartı + durum bildirimi), uyarı yok
        sahte_a = Path(__file__).with_name("sahte_appserver.py")
        if sahte_a.exists():
            env_a = {k_: os.environ.get(k_) for k_ in ("KONSEY_CODEX_APPSERVER_CMD", "FAKE_LOG")}
            os.environ.update(KONSEY_CODEX_APPSERVER_CMD=json.dumps([sys.executable, "-I", str(sahte_a)]), FAKE_LOG=str(td / "fake-codex2.log"))
            try:
                tg(text="/ajan codex"); tg(text="/yeni")
                n_m, n_b = len(ft.metinler()), say("⏳ panelde onay bekliyor")
                tg(text="KOMUT codex görevi")
                bekle(lambda: tk.oku()["run_kartlari"], "codex kartı")
                rid_c = next(iter(tk.oku()["run_kartlari"]))
                runlar_t.append(rid_c)
                mc = lambda: json.loads(oku_atomik(RUNS / rid_c / "meta.json"))
                assert mc()["arac"] == "codex" and mc()["canli"] is True and mc()["model"] == "mc" and mc()["efor"] == "low" and mc()["cwd"] == str(td) and mc()["gorev"].startswith(tk.ON_NOT)
                bekle(lambda: mc().get("durum") == "bekliyor" and say("⏳ panelde onay bekliyor") == n_b + 1, "codex onay bildirimi")
                bekle(lambda: son_t() == rid_c, "codex son_kart")
                assert not any("canlı onay desteklemez" in t for t in ft.metinler()[n_m:]) and codex_canli.var_mi(rid_c)
                assert ist("/api/onay", {"id": rid_c, "anahtar": mc()["onay_bekleyen"][0]["anahtar"], "karar": "ret"})[0] == 200
                bekle(lambda: mc().get("durum") != "bekliyor", "codex onay çözüldü")
            finally:
                codex_canli.kapat()
                for k_, v_ in env_a.items():
                    os.environ.pop(k_, None) if v_ is None else os.environ.__setitem__(k_, v_)
                time.sleep(0.3)
        # agy/opencode: başsız (kos.py), uyarı; açık kart kendi ajanıyla sürer (devam = aynı ajanda yeni koşu)
        cagrilar = []

        def sahte_kos(uye_ad, gorev, arac, model, cwd, rol="yan", oturum="", salt_oku=False, efor="", ek_izin=None, onceki="", canli=False, konusma="", **_):
            rid_ = f"{time.strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:4]}-{arac}"
            runlar_t.append(rid_)
            rd_ = RUNS / rid_
            rd_.mkdir(parents=True)
            cagrilar.append(dict(arac=arac, model=model, cwd=cwd, canli=canli, rid=rid_, gorev=gorev, onceki=onceki))
            yaz_atomik(rd_ / "meta.json", json.dumps({"id": rid_, "uye": uye_ad, "rol": rol, "arac": arac, "model": model, "gorev": gorev, "cwd": cwd, "oturum": oturum, "efor": efor,
                                                    "basla": time.time(), "durum": "bitti", "bitis": time.time(), **({"onceki": onceki} if onceki else {})}))
            (rd_ / "out.log").write_text("sahte çıktı", encoding="utf-8")
            return {"id": rid_, "oturum": oturum}
        globals()["_kos_baslat"] = sahte_kos
        tg(text="/ajan agy"); bekle(lambda: say("✔ Ajan: agy") == 1, "agy seç")
        assert "canlı onay desteklemez" in next(t for t in ft.metinler() if t.startswith("✔ Ajan: agy"))
        tg(text="/yeni"); tg(text="agy görevi")
        bekle(lambda: len(cagrilar) == 1 and say("▶ görev alındı: agy görevi") == 1, "agy görevi")
        c0 = cagrilar[0]
        assert c0["arac"] == "agy" and c0["canli"] is False and c0["model"] == "ma" and c0["cwd"] == str(td) and c0["gorev"] == tk.ON_NOT + "agy görevi"
        assert "canlı onay desteklemez" in next(t for t in ft.metinler() if t.startswith("▶ görev alındı: agy görevi"))
        n_m2 = len(ft.metinler())
        bekle(lambda: son_t() == c0["rid"] and c0["rid"] in tk.oku()["run_kartlari"], "agy kartı yazılır")
        bekle(lambda: any(t.startswith("✅ bitti") for t in ft.metinler()[n_m2:]), "agy kartı bitti")
        tg(text="/ajan opencode"); bekle(lambda: tk.oku()["secim"] == "opencode", "opencode seç")
        tg(text="agy devam")
        bekle(lambda: len(cagrilar) == 2, "agy devam")
        assert cagrilar[1]["arac"] == "agy" and cagrilar[1]["onceki"] == c0["rid"]
        bekle(lambda: son_t() == cagrilar[1]["rid"] and c0["rid"] not in tk.oku()["run_kartlari"] and cagrilar[1]["rid"] in tk.oku()["run_kartlari"], "agy devam kartı yazılır")  # kart sahte kos dönünce yazılır
        tg(text="/yeni"); tg(text="oc görevi")
        bekle(lambda: len(cagrilar) == 3, "opencode görevi")
        assert cagrilar[2]["arac"] == "opencode" and cagrilar[2]["model"] == "mo" and cagrilar[2]["canli"] is False
        globals()["_kos_baslat"] = eski["KB"]
        # konsey: ayar kapalıyken seçilemez/çalışmaz; açıkken Opus CANLI + default modda açılır (onay ister); -p auto'ya ASLA düşmez
        tk.guncelle(secim="konsey")  # ayar kapalıyken kalmış eski seçim
        n_kon = len([b_ for b_ in baslatilanlar().values() if b_.get("kaynak") == "telegram-konsey"])
        tg(text="/yeni"); tg(text="konsey kapalıyken")
        bekle(lambda: say("Konsey kapalı: panelde") == 2, "konsey seçili ama kapalı")
        assert len([b_ for b_ in baslatilanlar().values() if b_.get("kaynak") == "telegram-konsey"]) == n_kon
        k, g = ist("/api/telegram-ayar", {"konsey_telegram": True})
        assert k == 200 and json.loads(g)["konsey_telegram"] is True and json.loads(g)["dosya_kabul"] is True
        tg(text="/ajan")
        bekle(lambda: sum(1 for g_ in ft.gonderilenler if g_["text"].startswith("Ajan seç")) == 2, "ajan klavyesi 2")
        km2 = [g_ for g_ in ft.gonderilenler if g_["text"].startswith("Ajan seç")][-1]
        assert [b_["callback_data"] for r_ in km2["reply_markup"]["inline_keyboard"] for b_ in r_][-1] == "a:konsey"
        gercek_popen = subprocess.Popen
        komutlar = []

        def kaydeden(cmd, *a, **kw):
            komutlar.append(list(cmd) if isinstance(cmd, (list, tuple)) else [str(cmd)])
            return gercek_popen(cmd, *a, **kw)
        with patch.object(subprocess, "Popen", side_effect=kaydeden):
            tg(text="/ajan konsey"); bekle(lambda: tk.oku()["secim"] == "konsey" and say("✔ Ajan: konsey") == 1, "konsey seç")
            assert "canlı oturumda" in next(t for t in ft.metinler() if t.startswith("✔ Ajan: konsey"))
            n_b = say("⏳ panelde onay bekliyor")
            tg(text="/yeni"); tg(text="KOMUT konsey işi")
            bekle(lambda: len([b_ for b_ in baslatilanlar().values() if b_.get("kaynak") == "telegram-konsey"]) == n_kon + 1 and say("▶ görev alındı: KOMUT konsey işi") == 1, "konsey kartı")
            sid_k2 = son_t()
            bk = baslatilanlar()[sid_k2]
            assert bk["model"] == "opus" and bk["canli"] is True and bk["mod"] == "is" and bk["kaynak"] == "telegram-konsey" and bk["gorev"].startswith(tk.ON_NOT + "KOMUT konsey işi")
            bekle(lambda: baslatilanlar()[sid_k2]["durum"] == "bekliyor" and say("⏳ panelde onay bekliyor") == n_b + 1, "konsey onay ister")  # Bash onayı: panelde (ya da düğmeyle), otomatik değil
            bas = next(m_["baslangic"] for m_ in gelen_l() if m_.get("baslangic") and sid_k2 in m_["baslangic"])
            assert bas[bas.index("--permission-mode") + 1] == "default" and bas[bas.index("--model") + 1] == "opus" and "auto" not in bas and "--permission-prompt-tool" in bas, bas
            ilk = next(json.dumps(m_, ensure_ascii=False) for m_ in gelen_l() if m_.get("type") == "user" and "KOMUT konsey işi" in json.dumps(m_, ensure_ascii=False))
            assert "/konsey İş modu" in ilk and f"Çalışma klasörü: {td}".replace("\\", "\\\\") in ilk
            ok_ = [o_ for o_ in oturumlar([]) if o_["oturum"] == sid_k2]
            assert ok_ and ok_[0]["kaynak"] == "telegram-konsey" and ok_[0]["canli"] is True
            assert ist("/api/onay", {"id": "s:" + sid_k2, "anahtar": bk["onay_bekleyen"][0]["anahtar"], "karar": "ret"})[0] == 200
            bekle(lambda: baslatilanlar()[sid_k2]["durum"] == "bitti", "konsey kartı bitti")
            # canlı oturum açılamazsa -p auto'ya düşülmez, kart oluşmaz
            n_baslat = len(baslatilanlar())
            os.environ["FAKE_BASLAMA"] = "1"
            n_ac = say("⚠ canlı oturum açılamadı")
            tg(text="/yeni"); tg(text="konsey açılamayan")
            bekle(lambda: say("⚠ canlı oturum açılamadı") == n_ac + 1, "konsey canlı açılamadı", 15)
            os.environ.pop("FAKE_BASLAMA", None)
            assert len(baslatilanlar()) == n_baslat
        assert not [c_ for c_ in komutlar if "-p" in c_ and "auto" in c_], komutlar
        # ayarı kapatınca konsey seçimi sıfırlanır
        k, g = ist("/api/telegram-ayar", {"konsey_telegram": False})
        assert k == 200 and json.loads(g)["konsey_telegram"] is False and json.loads(g)["secim"] == "claude-sonnet"
        # dosya kabulü kapatılınca yeni indirme yok
        assert ist("/api/telegram-ayar", {"dosya_kabul": False})[0] == 200
        n_ind = len(ft.indirmeler); ft.ekle_foto("FZ", PNG, caption="kapalı")
        bekle(lambda: say("Dosya kabulü kapalı") == 3, "kapatıldıktan sonra")
        assert len(ft.indirmeler) == n_ind
        # belirteç: dosya URL'si (/file/bot<token>/...) hata/günlük/panel yanıtlarında görünmez
        m_404 = hata_mi(tk.indir, TOKEN, "files/yok.bin")
        assert m_404 and TOKEN not in m_404 and GIZLI not in m_404, m_404
        assert hata_mi(tk.indir, TOKEN, "../x") and hata_mi(tk.indir, TOKEN, "/etc/passwd") and hata_mi(tk.indir, "kotu", "a/b.png")
        os.environ["KONSEY_TELEGRAM_API"] = "http://127.0.0.1:1"
        m_red2 = hata_mi(tk.indir, TOKEN, "photos/F1.jpg")
        os.environ["KONSEY_TELEGRAM_API"] = ft.url
        assert m_red2 and TOKEN not in m_red2 and GIZLI not in m_red2

        class PatlakDosya:
            def open(self, req, timeout=None):
                raise urllib.error.URLError("bağlanamadı: " + req.full_url)
        tk._acici = lambda taban: PatlakDosya()
        try:
            tk.indir(TOKEN, "photos/F1.jpg")
            raise RuntimeError("hata bekleniyordu")
        except tk.TelegramHata as e:
            tb = "".join(traceback.format_exception(e))
            assert TOKEN not in str(e) + tb and GIZLI not in str(e) + tb and "***" in str(e), str(e)
        tk._acici = acici_denetli
        # 10) belirteç sızıntısı: hata yolları, panel yanıtları, günlük
        bekle(lambda: json.loads(ist("/api/telegram")[1])["hata"] == "", "9c'deki kapalı-port denemesinden toparlanma", 20)
        ft.hata = 2
        bekle(lambda: "500" in json.loads(ist("/api/telegram")[1])["hata"], "dinleyici hatası görünür", 20)  # kapalı porttaki eski URLError Windows'ta geç yazılabilir
        k, g = ist("/api/telegram")
        assert TOKEN not in g and GIZLI not in g and "500" in json.loads(g)["hata"], g

        class Patlak:
            def open(self, req, timeout=None):
                raise urllib.error.URLError("bağlanamadı: " + req.full_url)
        tk._acici = lambda taban: Patlak()
        try:
            tk.api(TOKEN, "getMe")
            raise RuntimeError("hata bekleniyordu")
        except tk.TelegramHata as e:
            tb = "".join(traceback.format_exception(e))
            assert TOKEN not in str(e) + tb and GIZLI not in str(e) + tb and "***" in str(e), str(e)
        tk._acici = acici_denetli
        os.environ["KONSEY_TELEGRAM_API"] = "http://127.0.0.1:1"  # kapalı port: bağlantı reddi
        m_red = hata_mi(tk.api, TOKEN, "getMe")
        os.environ["KONSEY_TELEGRAM_API"] = ft.url
        assert m_red and TOKEN not in m_red and GIZLI not in m_red
        assert TOKEN not in ist("/api/durum")[1]
        log = tk.GUNLUK.read_text(encoding="utf-8")
        assert TOKEN not in log and GIZLI not in log and "GIZLI-ICERIK-XYZ" not in log and "merhaba dünya" not in log and "tek seferlik" not in log, log[:500]
        assert not any(TOKEN in t or GIZLI in t for t in ft.metinler()) and not any(TOKEN in g or GIZLI in g for g in govdeler)
        # 11) kaldır: belirteç ve durum silinir, dinleyici durur, açık kartlara dokunulmaz
        kartlar_once = {s: b.get("durum") for s, b in kartlar_t().items()}
        k, g = ist("/api/telegram-kaldir", {})
        assert k == 200 and json.loads(g)["bagli"] is False and not tk.DURUM.exists()
        bekle(lambda: not tk.kopru.dinliyor(), "dinleyici durdu")
        tg(text="kaldırıldıktan sonra"); time.sleep(1.5)
        assert {s: b.get("durum") for s, b in kartlar_t().items()} == kartlar_once and say("▶ görev alındı: kaldırıldıktan") == 0
    finally:
        tk.kopru.durdur()
        claude_canli.kapat()
        sidler_t = list(baslatilanlar())
        srv.shutdown(); srv.server_close(); ft.kapat()
        tk.DURUM, tk.GUNLUK, tk.YENI_ARALIK, tk._acici = eski["DURUM"], eski["GUNLUK"], eski["YENI"], eski["ACICI"]
        tk.EK_DIR, tk.EK_MAX, globals()["_kos_baslat"] = eski["EKD"], eski["EKMAX"], eski["KB"]
        globals()["BASLATILAN"], claude_canli.BASLATILAN, globals()["PROJ"], globals()["takim_oku"] = eski["B"], eski["CB"], eski["PROJ"], eski["TO"]
        for k_, v_ in eski["env"].items():
            os.environ.pop(k_, None) if v_ is None else os.environ.__setitem__(k_, v_)
        time.sleep(0.5)
        for s_ in sidler_t:
            claude_canli.log_yolu(s_).unlink(missing_ok=True)
        for r_ in runlar_t:
            shutil.rmtree(RUNS / r_, ignore_errors=True)
        shutil.rmtree(td, ignore_errors=True)


def test():
    def canli_codex_model_test():
        with tempfile.TemporaryDirectory() as td:
            runs = Path(td)
            eski = (codex_canli.RUNS, codex_canli._istek, codex_canli._hazir,
                    codex_canli._kosular, codex_canli._thread_kosu)
            istekler = []

            def istek(yontem, param, sure):
                istekler.append((yontem, param))
                return {"thread": {"id": "yeni-thread"}} if yontem == "thread/start" else {"turn": {"id": "tur"}}

            try:
                codex_canli.RUNS = runs
                codex_canli._istek = istek
                codex_canli._hazir = lambda: None
                codex_canli._kosular = {"eski": {"meta": {"model": "eski-model", "cwd": td, "salt_oku": False},
                                                 "tur_acik": False, "bekleyen": {}}}
                codex_canli._thread_kosu = {"eski-thread": "eski"}
                (runs / "yeni").mkdir()
                (runs / "yeni" / "meta.json").write_text("{}", encoding="utf-8")
                try:
                    codex_canli.baslat_tur("yeni", "görev", "yeni-model", td, devral="eski-thread")
                except codex_canli.CanliHata:
                    pass
                else:
                    raise AssertionError("Model değişikliği eski thread'i devraldı")
                assert not istekler
                assert codex_canli.baslat_tur("yeni", "görev", "yeni-model", td) == "yeni-thread"
                assert [p["model"] for y, p in istekler if y == "turn/start"] == ["yeni-model"]
            finally:
                (codex_canli.RUNS, codex_canli._istek, codex_canli._hazir,
                 codex_canli._kosular, codex_canli._thread_kosu) = eski

    def canli_claude_kayit_test():
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as td:
            eski = claude_canli.BASLATILAN, claude_canli._kosular
            try:
                dosya = claude_canli.BASLATILAN = Path(td) / "baslatilan.json"
                claude_canli._kosular = {}

                def sonuc():
                    K = {"sid": "test", "p": SimpleNamespace(pid=1), "init": threading.Event(),
                         "tur_bitti": threading.Event(), "tur_acik": True, "bekleyen": {}, "liste": []}
                    claude_canli._olay(K, {"type": "assistant", "message": None})
                    claude_canli._olay(K, {"type": "assistant", "message": {"content": [None, {"type": "text", "text": "yanıt"}]}})
                    claude_canli._olay(K, {"type": "result"})
                    assert K["tur_bitti"].is_set()

                giden = []  # panelin claude'a yazdığı yanıtlar

                istek = {"type": "control_request", "request_id": "r", "request": {"subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "x"}}}
                iptal = {"type": "control_cancel_request", "request_id": "r"}

                def bekleyenli(once_sonuc=False):
                    giden.clear()
                    K = {"sid": "test", "init": threading.Event(), "tur_bitti": threading.Event(), "tur_acik": True, "bekleyen": {}, "liste": [],
                         "p": SimpleNamespace(pid=1, poll=lambda: None, stdin=SimpleNamespace(write=lambda b: giden.append(json.loads(b)["response"]), flush=lambda: None))}
                    claude_canli._kosular["test"] = K
                    if once_sonuc:
                        claude_canli._olay(K, {"type": "result"})
                    claude_canli._olay(K, istek)
                    return K

                # arka plandaki alt ajanın izin isteği ana turun sonucuyla silinmemeli
                K = bekleyenli()
                claude_canli._olay(K, {"type": "result"})
                assert K["bekleyen"] and K["liste"] and K["tur_acik"] and K["durum"] == "bekliyor" and not K["tur_bitti"].is_set()
                # hata ile bitişte bekleyen istek sessizce silinmez: claude'a ret gider
                claude_canli._olay(K, {"type": "result", "is_error": True})
                assert not K["bekleyen"] and K["durum"] == "hata" and K["tur_bitti"].is_set()
                assert [(g["request_id"], g["response"]["behavior"]) for g in giden] == [("r", "deny")], giden
                # ana tur bitmişken (sonuç istekten önce ya da sonra) geri çekilen istek kartı 'calisiyor'da bırakmaz
                for once_sonuc in (False, True):
                    K = bekleyenli(once_sonuc)
                    if not once_sonuc:
                        claude_canli._olay(K, {"type": "result"})
                    claude_canli._olay(K, {"type": "assistant", "parent_tool_use_id": "alt", "message": None})
                    claude_canli._olay(K, iptal)
                    assert K["durum"] == "bitti" and not K["tur_acik"] and K["tur_bitti"].is_set() and not giden, (once_sonuc, K)
                # ana tur sürüyorsa (hiç bitmedi / yenisi başladı) geri çekilen istek turu kapatmaz
                for yeni_tur in (False, True):
                    K = bekleyenli()
                    if yeni_tur:
                        claude_canli._olay(K, {"type": "result"})
                        claude_canli._olay(K, {"type": "assistant", "message": None})
                    claude_canli._olay(K, iptal)
                    assert K["durum"] == "calisiyor" and K["tur_acik"], (yeni_tur, K)
                # izin verilince ajan sürer, tur ikinci sonuçla biter
                K = bekleyenli()
                claude_canli._olay(K, {"type": "result"})
                claude_canli.onay_ver("test", K["liste"][0]["anahtar"], "kabul")
                assert K["durum"] == "calisiyor" and K["tur_acik"] and giden[0]["response"]["behavior"] == "allow"
                claude_canli._olay(K, {"type": "result"})
                assert K["durum"] == "bitti" and not K["tur_acik"]
                # araya onay girse de sonraki isteğin geri çekilmesi kartı kilitlemez
                K = bekleyenli(True)
                claude_canli.onay_ver("test", K["liste"][0]["anahtar"], "kabul")
                claude_canli._olay(K, istek)
                claude_canli._olay(K, iptal)
                assert K["durum"] == "bitti" and not K["tur_acik"], K

                for icerik in (None, "", "{}", "[]"):
                    if icerik is not None:
                        dosya.write_text(icerik, encoding="utf-8")
                    claude_canli.tur_ekle("test", "mesaj")
                    sonuc()
                dosya.write_text(json.dumps({"test": {"gorev": "ilk", "ekler": [{"yol": "a"}, "b", {}]}}), encoding="utf-8")
                claude_canli.tur_ekle("test", "ikinci", ["a", "b", "c", "c"])
                sonuc()
                b = json.loads(dosya.read_text(encoding="utf-8"))["test"]
                assert b["turlar"][0]["ekler"] == ["a", "b"]
                assert b["ekler"] == [{"yol": "a"}, "b", {"yol": "c"}]
                assert b["turlar"][-1]["kullanici"] == "ikinci"
                assert b["turlar"][-1]["yanit"] == b["son_yanit"] == "yanıt"
                # aynı turdaki ikinci sonuç (metni olsun olmasın, hata olsun olmasın) ilk cevabı silmez; sonraki tura da taşınmaz
                metin = {"type": "assistant", "message": {"content": [{"type": "text", "text": "ANALİZ"}]}}
                for ikinci, beklenen in (({"result": "arka plan bitti"}, "ANALİZ\n\narka plan bitti"), ({}, "ANALİZ"), ({"is_error": True}, "ANALİZ")):
                    claude_canli.tur_ekle("test", "yeni tur")
                    K = bekleyenli()
                    claude_canli._olay(K, metin)
                    claude_canli._olay(K, {"type": "result"})
                    claude_canli.onay_ver("test", K["liste"][0]["anahtar"], "kabul")
                    claude_canli._olay(K, {"type": "result", **ikinci})
                    b = json.loads(dosya.read_text(encoding="utf-8"))["test"]
                    assert b["turlar"][-1]["yanit"] == b["son_yanit"] == beklenen, (ikinci, b["turlar"][-1])
            finally:
                claude_canli.BASLATILAN, claude_canli._kosular = eski
                claude_canli.log_yolu("test").unlink(missing_ok=True)

    canli_codex_model_test()
    canli_claude_kayit_test()
    # kayıt dosyası yer değiştirirken okunursa kısa süre yeniden denenir; hiç okunamazsa boş sayılıp üstüne yazılmaz
    from unittest.mock import patch
    import mudahale_hook
    with tempfile.TemporaryDirectory() as td_o:
        kayit_o, tg_o, imap_o = (Path(td_o) / ad for ad in ("baslatilan.json", "telegram.json", "imap.json"))
        kayit_o.write_text('{"a": {"gorev": "g"}}', encoding="utf-8")
        gercek_oku, kalan_hata = Path.read_text, [3]

        def kilitli(self, *a, **k):
            if self in (kayit_o, tg_o, imap_o) and kalan_hata[0]:
                kalan_hata[0] -= 1
                raise PermissionError(13, "kilitli")
            return gercek_oku(self, *a, **k)
        with patch.dict(globals(), BASLATILAN=kayit_o), patch.object(claude_canli, "BASLATILAN", kayit_o), patch.object(Path, "read_text", kilitli):
            assert list(baslatilanlar()) == ["a"]
            kalan_hata[0] = 3
            claude_canli.kayit_guncelle("a", durum="bitti")
            assert baslatilanlar()["a"]["durum"] == "bitti", "durum yazımı kayboldu"
            kalan_hata[0] = 10 ** 6
            try:
                kayit_yaz("b", {"gorev": "yeni"})
                raise SystemExit("okunamayan kayıt dosyasının üstüne yazıldı")
            except PermissionError:
                pass
            # eski tip görev: kart yazılamazsa açılan süreç kapatılır, panelde görünmeden çalışmaz
            acilan, oldurulen, surecler_o = [], [], {}
            surec_ac = lambda *a, **k: acilan.append(type("P", (), {"pid": 1})()) or acilan[-1]
            with patch.dict(globals(), KOK=Path(td_o), _surecler=surecler_o, cli_bul=lambda ad: "claude"), patch.object(subprocess, "Popen", surec_ac), \
                    patch.object(claude_canli, "_oldur", oldurulen.append):
                try:
                    konsey_baslat("g", "is", td_o, ham_istem=True, canli=False)
                    raise SystemExit("kartı yazılamayan görev başladı sayıldı")
                except PermissionError:
                    pass
            assert len(acilan) == 1 and oldurulen == acilan and not surecler_o, (acilan, oldurulen, surecler_o)
            for yazan in (lambda: claude_canli.kayit_guncelle("a", durum="hata"), lambda: claude_canli.tur_ekle("a", "mesaj")):
                try:
                    yazan()
                    raise SystemExit("durum yazımı sessizce kayboldu")
                except PermissionError:
                    pass
            kalan_hata[0] = 0
            assert list(baslatilanlar()) == ["a"]
            # biten turun kaydı okunamazsa kart "çalışıyor"da kalmaz: ikinci deneme yazar, cevap araya giren yeni tura karışmaz
            kayit_o.write_text(json.dumps({"a": {"gorev": "g", "basla": 1, "durum": "calisiyor"}}), encoding="utf-8")
            with patch.object(claude_canli, "TEKRAR_SN", 0.3), patch.object(claude_canli, "_kosular", {}):
                K = {"sid": "a", "p": type("P", (), {"pid": 1}), "init": threading.Event(), "tur_bitti": threading.Event(), "tur_acik": True, "bekleyen": {}, "liste": []}
                kalan_hata[0] = 10 ** 6
                claude_canli._olay(K, {"type": "result", "result": "CEVAP"})
                kalan_hata[0] = 0
                assert K["tur_bitti"].is_set() and baslatilanlar()["a"]["durum"] == "calisiyor"
                claude_canli.tur_ekle("a", "yeni mesaj")
                son_o = time.time() + 10
                while baslatilanlar()["a"]["durum"] != "bitti" and time.time() < son_o:
                    time.sleep(0.05)
                b = baslatilanlar()["a"]
                assert b["durum"] == "bitti" and b["bitis"] and [t["yanit"] for t in b["turlar"]] == ["CEVAP", ""] and b["son_yanit"] == "", b
            claude_canli.log_yolu("a").unlink(missing_ok=True)
            # bozuk kart dosyasının kopyası saklanır
            kayit_o.write_text('{"a": {"gor', encoding="utf-8")
            kayit_yaz("b", {"gorev": "yeni"})
            assert list(baslatilanlar()) == ["b"] and [p.read_text(encoding="utf-8") for p in Path(td_o).glob("baslatilan.bozuk-*.json")] == ['{"a": {"gor']
            kayit_o.unlink()
            assert baslatilanlar() == {}
            # müdahale hook'u: tek ajanlı kart, okuma çakışsa da konsey sanılmaz
            kayit_o.write_text('{"t": {"tek": true}, "k": {}}', encoding="utf-8")
            with patch.object(mudahale_hook, "BASLATILAN", kayit_o):
                kalan_hata[0] = 1
                assert mudahale_hook.konsey_mu({}, "t", kayit_o) is False
                kalan_hata[0] = 1
                assert mudahale_hook.konsey_mu({}, "k", kayit_o) is True
            # müdahale notu yalnız ait olduğu karta, bir kez gider; teslim edilemeyen not iletilmiş sayılmaz
            kalan_hata[0] = 0
            kayit_o.write_text('{"A": {}, "B": {}, "T": {"tek": true}}', encoding="utf-8")
            md_o, json_o, gelen = Path(td_o) / "mudahale.md", Path(td_o) / "mudahale.json", []
            with patch.dict(globals(), KOK=Path(td_o), MUDAHALE_MD=md_o, MUDAHALE_JSON=json_o), \
                    patch.multiple(mudahale_hook, BASLATILAN=kayit_o, NOT=md_o, NOT_JSON=json_o, DURUM=Path(td_o) / "iletim.json", KOK=Path(td_o)):
                mudahale_ekle("hepsi", "KARTLI", "A")
                mudahale_ekle("hepsi", "GENEL")

                def kesilen(metin):
                    raise OSError("süre doldu")
                try:
                    mudahale_hook.calistir({"session_id": "A", "transcript_path": str(Path(td_o) / "A.jsonl")}, kesilen)
                    raise SystemExit("not teslim edilmeye çalışılmadı")
                except OSError:
                    pass
                for s in ("A", "B", "T", "A"):
                    onceki = len(gelen)
                    mudahale_hook.calistir({"session_id": s, "transcript_path": str(Path(td_o) / f"{s}.jsonl")}, gelen.append)
                    metin = "".join(gelen[onceki:])
                    gelen[onceki:] = [(s, metin.count("KARTLI"), metin.count("GENEL"))]
            assert gelen == [("A", 1, 1), ("B", 0, 1), ("T", 0, 0), ("A", 0, 0)], gelen
            # Telegram ve posta kaydı okunamazken üstüne yazılmaz; dinleyici durmaz, dosya açılınca sürer
            tk_o = telegram_koprusu
            with patch.object(tk_o, "DURUM", tg_o), patch.object(tk_o, "gunluk", lambda m: None), patch.dict(globals(), IMAP_DOSYA=imap_o):
                kalan_hata[0] = 0
                tk_o.yaz({**tk_o.VARSAYILAN, "token": "123456789:" + "A" * 35, "izinli_kullanici_id": 42})
                imap_yaz({"aktif": "is", "hesaplar": {"is": {"eposta": "a@x.test"}, "ev": {"eposta": "b@x.test"}}})
                kalan_hata[0] = 10 ** 6
                for yazan in (lambda: tk_o.guncelle(offset=7), lambda: _imap_hesabi_kaydet({"eposta": "c@x.test"})):
                    try:
                        yazan()
                        raise SystemExit("okunamayan ayar dosyasının üstüne yazıldı")
                    except PermissionError:
                        pass
                dur_o, cagri_o = threading.Event(), []

                def api_o(*a, **k):
                    cagri_o.append(a[1])
                    dur_o.set()
                    return []
                kalan_hata[0] = 26  # ilk okuma tümden başarısız, sonraki başarılı
                with patch.object(tk_o, "api", api_o):
                    tk_o.kopru._dinle(dur_o)
                assert cagri_o == ["getUpdates"], cagri_o
                assert tk_o.oku()["token"] and tk_o.oku()["izinli_kullanici_id"] == 42 and set(imap_oku()["hesaplar"]) == {"is", "ev"}
    satirlar = [
        json.dumps({"type": "user", "message": {"content": "görev"}}),
        json.dumps({"type": "assistant", "timestamp": "2026-12-09T17:31:41.916Z", "message": {"content": [
            {"type": "thinking", "thinking": ""},
            {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}},
            {"type": "text", "text": "Rapor yazılıyor."}]}}),
        json.dumps({"type": "user", "message": {"content": [
            {"type": "tool_result", "content": [{"type": "text", "text": "a.txt"}]},
            {"type": "tool_result", "is_error": True, "content": "olmadı"}]}}),
        "bozuk satır",
    ]
    o = olaylar(satirlar)
    assert [x["tur"] for x in o] == ["kullanici", "yapti", "dedi", "sonuc", "hata"], o
    assert o[0]["metin"] == "kullanıcı: görev"
    assert o[1]["metin"] == "Bash: ls" and o[1]["ts"] == "17:31:41" and o[3]["metin"] == "a.txt"
    # kullanıcı olayları: gerçek mesaj, komut, ara mesaj, arka plan bildirimi (ayırıcı); meta/sistem eki/yarıda kesme atlanır
    ku = lambda c, **ek: json.dumps({"type": "user", "message": {"content": c}, **ek})
    o = olaylar([
        ku("ilk soru"),
        ku("/konsey İş modu. Çalışma klasörü: C:\\x\nGörev (kullanıcı konsey panelinden verdi):\nsatır1\nsatır2"),
        ku("<command-message>konsey</command-message>\n<command-name>/konsey</command-name>\n<command-args>şunu yap</command-args>"),
        ku("Base directory for this skill: x", isMeta=True),
        ku("<system-reminder>\nuyarı\n</system-reminder>"),
        ku("[Request interrupted by user]"),
        ku([{"type": "text", "text": "<system-reminder>\n[SYSTEM NOTIFICATION - NOT USER INPUT]\n<task-notification>x</task-notification>\n</system-reminder>"}]),
        ku([{"type": "tool_result", "content": "a"}, {"type": "text", "text": "The user sent a new message while you were working:\nara mesaj\n\nThis is how Claude Code surfaces messages"}]),
    ])
    assert [(x["tur"], x["metin"]) for x in o] == [
        ("kullanici", "kullanıcı: ilk soru"), ("kullanici", "kullanıcı: satır1\nsatır2"), ("kullanici", "kullanıcı: /konsey şunu yap"), ("sistem", "arka plan bildirimi"),
        ("sonuc", "a"), ("kullanici", "kullanıcı: ara mesaj")], o
    iyi = json.loads(Path(__file__).with_name("takim.varsayilan.json").read_text(encoding="utf-8"))
    takim_dogrula(iyi)
    takim_dogrula({"aktif": "t", "takimlar": {"t": {"uyeler": [
        {"ad": "or_deneme", "rol": "yan", "arac": "openrouter", "model": "deepseek/deepseek-r1:free", "acik": True},
        {"ad": "oc_deneme", "rol": "yan", "arac": "opencode", "model": "big-pickle", "acik": True},
    ]}}})
    for bozuk in ({"aktif": "x", "takimlar": iyi["takimlar"]},
                  {"aktif": "varsayilan", "takimlar": {"varsayilan": {"uyeler": [{"ad": "a", "rol": "ana", "arac": "rm -rf", "model": "m"}]}}},
                  {"aktif": "varsayilan", "takimlar": {"varsayilan": {"uyeler": [{"ad": "a", "rol": "yan", "arac": "openrouter", "model": "bad; rm -rf"}]}}}):
        try:
            takim_dogrula(bozuk); raise SystemExit("doğrulama kaçırdı")
        except AssertionError:
            pass
    kabul_ = {"panel-sid", "cli-sid"}  # masaüstü oturumları panelde görünmez
    assert panele_ait_mi({"oturum": "panel-sid"}, kabul_) and panele_ait_mi({"oturum": "cli-sid"}, kabul_)
    assert panele_ait_mi({"oturum": ""}, kabul_) and panele_ait_mi({}, kabul_)
    assert not panele_ait_mi({"oturum": "masaustu-oturumu"}, kabul_)
    assert isinstance(skiller_getir(), list)
    assert MCP_AD.match("composio") and MCP_AD.match("ornek-mcp")
    assert not MCP_AD.match("bad name") and not MCP_AD.match("a;rm")
    # MCP doğrulama: boşlukta bölünmüş Windows yolu ve BURAYA_ yer tutucusu reddedilir; tırnaksız bölünmemiş yol ve gerçek anahtar geçer
    for kotu in (["-y", "pkg", "C:\\Users\\ali", "veli\\Desktop\\Konsey-Panel-Kopya"],):
        try: mcp_dogrula(kotu, {}, {}); raise SystemExit("bölünmüş yol yakalanmadı")
        except AssertionError as e: assert "tırnak" in str(e)
    mcp_dogrula(["-y", "pkg", "C:\\Users\\ali veli\\Desktop\\K", "C:\\x"], {}, {})
    try: mcp_dogrula([], {"x-consumer-api-key": "BURAYA_CK_ANAHTARI"}, {}); raise SystemExit("yer tutucu yakalanmadı")
    except AssertionError as e: assert "BURAYA_" in str(e)
    mcp_dogrula([], {"x-consumer-api-key": "ck_gercek"}, {})
    kd = ek_yol_dogrula(str(Path(__file__).parent))
    assert kd["var"] and kd["tur"] == "klasor"
    assert not ek_yol_dogrula("Z:\\olmayan_12345")["var"]
    assert "=== EKLİ DOSYA VE KLASÖRLER ===" in ekleri_birlestir("analiz et", [{"yol": str(Path(__file__))}])
    # hedef belirsizliği: ek başlığı ve çalışma klasörü ifadesi modele "bu proje"yi doğru çözdürür
    assert "özellikle ekledi" in ekleri_birlestir("analiz et", [{"yol": str(Path(__file__))}]) and "yalnız komutların çalıştığı" in _konsey_istem_oneki("is", "C:/x")
    # sohbet geçmişi "asıl görev"e sızmaz (devam sarmalayıcısı ve süren sohbet sarmalayıcısı)
    assert _asil_gorev("Önceki model/oturum (a:b) yarıda kaldı.\nÇalışma klasörü: x\n\n=== ASIL GÖREV ===\nAna iş\n\n=== SOHBET GEÇMİŞİ (önceki turlar) ===\n[1] eski\n\nYapılmış işleri tekrarlama; bitir") == "Ana iş"
    assert _asil_gorev("Bu, süren bir sohbet.\n\n=== ÖNCEKİ GÖREV ===\nAna iş\n\n=== SOHBET GEÇMİŞİ (daha önceki turlar) ===\n[1] eski\n\n=== SENİN ÖNCEKİ ÇIKTIN (son kısım) ===\nx") == "Ana iş"
    md = skill_md_olustur("deneme-skill", "Test açıklaması: gerektiğinde kullan.", "# Başlık\n\n## Adımlar\n1. Kontrol et\n\n## Kurallar\n- Onay al")
    fm, gv = skill_govde_ayir(md)
    assert fm.get("name") == "deneme-skill" and "Test açıklaması" in fm.get("description", "") and "# Başlık" in gv
    kd2 = skill_denetle("deneme-skill", "Test açıklaması: gerektiğinde kullan.", gv)
    assert kd2["puan"] >= 80, kd2
    assert SKILL_AD.match("mail-temizlik") and not SKILL_AD.match("Mail_Temizlik")
    assert isinstance(skiller_matris_getir(), list)
    id_durum = imap_durum_getir()
    assert "hesap" in id_durum and "parola" not in id_durum["hesap"] and "parola_var" in id_durum["hesap"]
    mcpler_veri = mcpler_getir()
    assert "imap" in mcpler_veri and "composio" in mcpler_veri
    for bid in BAGIMLILIK_SIRA:
        t = _bagimlilik_tanim(bid)
        assert t["id"] == bid and t["ad"]
    # sohbet geçmişi (araç/model değişince bağlam) ve çıktı dosyaları
    assert _tur_mesaji("Bu, süren bir sohbet.\n=== KULLANICININ YENİ MESAJI ===\nmerhaba") == "merhaba"
    assert _tur_mesaji("Önceki model/oturum (a:b) x\n=== KULLANICI EK NOTU ===\nnot1\n\nYapılmış işleri tekrarlama; y") == "not1"
    assert _tur_mesaji("ilk görev") == "ilk görev"
    _eski_zincir = _zincir_kayitlari
    globals()["_zincir_kayitlari"] = lambda i: [
        ("r2", {"gorev": "Bu, süren bir sohbet\n=== KULLANICININ YENİ MESAJI ===\nikinci", "arac": "agy", "model": "m", "son_yanit": "y2"}),
        ("r1", {"gorev": "birinci", "arac": "codex", "model": "m", "son_yanit": "y1"})]
    try:
        gec = sohbet_gecmisi("r2")
    finally:
        globals()["_zincir_kayitlari"] = _eski_zincir
    assert "Kullanıcı: birinci" in gec and "Yanıt: y1" in gec and "Kullanıcı: ikinci" in gec and "y2" not in gec
    assert _kayit_cwd("") == {"ham_cwd": "", "cwd": ""}
    assert "danışmak zorundasın" in _konsey_istem_oneki("is", "x")
    # klasör seçilmediyse eski klasöre düşülmez: boş çalışma alanı + "SEÇMEDİ" notu
    assert calisma_klasoru("") == str(BOS_CALISMA) and os.path.isdir(BOS_CALISMA) and calisma_klasoru(" C:/x ") == "C:/x"
    assert "SEÇMEDİ" in _konsey_istem_oneki("is", str(BOS_CALISMA)) and "SEÇMEDİ" not in _konsey_istem_oneki("is", "C:/x")
    assert _tur_alanlari("g", "codex", "m", "özgün", [{"yol": "a"}, {"yol": "a"}])["ekler"] == [{"yol": "a"}]
    assert _claude_jsonl_turlar([{"type": "user", "message": {"content": "soru"}}, {"type": "assistant", "message": {"content": [{"type": "text", "text": "yanıt"}]}}])[0]["yanit"] == "yanıt"
    bos_plan = {"id": "s:test", "oturum": "test", "durum": "bitti", "plan": {"planlanan": [{"id": "u", "ad": "üye"}]}}
    plan_durumu_isle([bos_plan], [])
    assert bos_plan["plan_durumu"]["uye_calismadi"] is True
    assert _tur_yaniti("s:test", {"son_yanit": "temiz"}) == "temiz"
    eski_baslatilanlar = baslatilanlar
    try:
        globals()["baslatilanlar"] = lambda: {"kart": {"claude_oturum": "cli-gercek"}}
        assert _mudahale_oturumu("s:kart") == "cli-gercek"
    finally:
        globals()["baslatilanlar"] = eski_baslatilanlar
    assert _devam_butcesi(["g" * 30000], "g" * 30000, "").endswith("[kısaltıldı]")
    globals()["_zincir_kayitlari"] = lambda i: [("r", {"turlar": [
        {"kullanici": "ilk", "yanit": "y" * 4000, "ekler": ["a"]},
        {"kullanici": "son", "yanit": "gizli-son", "ekler": ["b"]}], "ekler": [{"yol": "a"}]})]
    try:
        gec = sohbet_gecmisi("r", butce=500)
        assert "ilk" in gec and "son" in gec and "gizli-son" not in gec and "Ekler: a" in gec
        assert _zincir_ekleri("r") == ["a", "b"]
    finally:
        globals()["_zincir_kayitlari"] = _eski_zincir
    with tempfile.TemporaryDirectory() as td_ck:
        (Path(td_ck) / "a.html").write_text("<p>x</p>", encoding="utf-8")
        (Path(td_ck) / "b.exe").write_text("x", encoding="utf-8")
        ck = cikti_dosyalari("Bitti: a.html, b.exe, ../x.html, C:/Windows/win.ini", td_ck)
        assert [c["ad"] for c in ck] == ["a.html"] and ck[0]["tur"] == "belge", ck
        assert not _cikti_izinli_mi(Path(td_ck) / "b.exe", td_ck) and not _cikti_izinli_mi("C:/Windows/win.ini", td_ck)
    tercih = kurulum_tercih_oku()
    assert isinstance(tercih.get("otomatik_kur"), bool) and isinstance(tercih.get("istenen"), list)
    try:
        cli_terminal_ac("gecersiz_cli")
        raise SystemExit("cli_terminal_ac geçersiz CLI'yı yakalamadı")
    except AssertionError:
        pass
    bd = bagimlilik_durum_getir()
    assert "maddeler" in bd and "tercih" in bd and len(bd["maddeler"]) == len(BAGIMLILIK_SIRA)
    # roller: geçersiz rol reddedilir; salt-okunur roller kos.py'de tanımlı; rol çalıştırmaya (--rol) ve kayda ulaşır
    import copy, kos
    t = {"aktif": "x", "klasor": "", "takimlar": {"x": {"uyeler": [{"ad": f"u{i}", "rol": r, "arac": "codex", "model": "m"} for i, r in enumerate(ROLLER)]}}}
    takim_dogrula(copy.deepcopy(t))
    t["takimlar"]["x"]["uyeler"][0]["rol"] = "patron"
    try:
        takim_dogrula(t)
        raise SystemExit("geçersiz rol kabul edildi")
    except AssertionError:
        pass
    assert set(ROLLER) - set(kos.SALT_OKU_ROLLER) == {"ana", "yan", "danisman"} and set(kos.SALT_OKU_ROLLER) <= set(kos.ROL_ONEK)
    yakalanan, asil_popen = [], subprocess.Popen
    subprocess.Popen = lambda cmd, **kw: yakalanan.append(cmd)
    try:
        rid = _kos_baslat("selfcheck", "g", "opencode", "m", str(Path.home()), rol="denetci")["id"]
    finally:
        subprocess.Popen = asil_popen
    try:
        assert yakalanan[0][yakalanan[0].index("--rol") + 1] == "denetci"
        assert kayit_bul(rid)["rol"] == "denetci"
    finally:
        shutil.rmtree(RUNS / rid, ignore_errors=True)
    # terminal: cd yeni klasörü döndürür, hata metin olarak gelir, parola log'a girmez
    ust = str(Path(__file__).resolve().parent)
    r = terminal_calistir("cd ..", ust)
    assert r["kod"] == 0 and r["cwd"] == str(Path(ust).parent), r
    assert "NativeCommandError" not in terminal_calistir("cmd /c \"echo hata 1>&2\"", ust)["cikti"]
    assert SIR_DEGER.sub(r"\1***", "curl -H 'Authorization: Bearer abc123' --password=gizli") == "curl -H 'Authorization: Bearer ***' --password=***"
    # durdur koruması: süreç numarası başka programa geçtiyse öldürülmez
    simdi = time.time()
    if os.name == "nt":
        ben = surec_baslangici(os.getpid())
        assert surec_bu_calismanin_mi(os.getpid(), ben + 20) and not surec_bu_calismanin_mi(os.getpid(), ben + 40), "alt sınır -30 sn"
        try:  # pid 4 (System): ya okunur ya OSError; "süreç yok" (None) olamaz
            assert surec_baslangici(4) is not None
        except OSError:
            pass
        assert surec_baslangici(os.getpid()) is not None and surec_baslangici(os.getpid()) <= simdi
        assert not surec_bu_calismanin_mi(os.getpid(), simdi + 3600), "bu sürecin başlangıcı gelecekte olamaz"
        assert not surec_bu_calismanin_mi(os.getpid(), simdi - 86400), "eski kayıtla çalışan sürece eşleşmemeli"
        assert surec_baslangici(2**22 + 12345) is None
    if os.name == "nt":
        # durdur: numarası başka programa geçmiş kayıt (eski başlangıç zamanı) reddedilir ve süreç ölmez; doğru kayıt süreci kapatır; süreç yoksa sessiz geçer
        def sahte(ad, pid, basla):
            (RUNS / ad).mkdir(parents=True, exist_ok=True)
            (RUNS / ad / "meta.json").write_text(json.dumps({"id": ad, "pid": pid, "basla": basla}), encoding="utf-8")
            return ad
        kurban = lambda: subprocess.Popen(["ping", "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=0x08000000)
        a, b = kurban(), kurban()
        adlar = []
        try:
            time.sleep(1)
            adlar.append(sahte("selfcheck-durdur-eski", a.pid, time.time() - 10000))
            try:
                durdur(adlar[-1])
                raise SystemExit("durdur eski kaydı reddetmedi")
            except AssertionError:
                pass
            assert a.poll() is None, "durdur numarası başkasına geçmiş süreci öldürdü"
            adlar.append(sahte("selfcheck-durdur-dogru", b.pid, time.time() - 2))
            durdur(adlar[-1])
            b.wait(timeout=5)
            durdur(sahte("selfcheck-durdur-yok", 4_000_001, time.time()))
            adlar.append("selfcheck-durdur-yok")
            assert json.loads(oku_atomik(RUNS / "selfcheck-durdur-yok" / "meta.json"))["durum"] == "durduruldu"
            d_pidsiz = RUNS / "selfcheck-durdur-pidsiz"
            d_pidsiz.mkdir(parents=True, exist_ok=True)
            (d_pidsiz / "meta.json").write_text(json.dumps({"id": "selfcheck-durdur-pidsiz", "basla": time.time(), "durum": "calisiyor"}), encoding="utf-8")
            adlar.append("selfcheck-durdur-pidsiz")
            durdur("selfcheck-durdur-pidsiz")
            assert (d_pidsiz / "DUR").exists() and json.loads(oku_atomik(d_pidsiz / "meta.json"))["durum"] == "durduruldu"
        finally:
            for s in (a, b):
                if s.poll() is None:
                    s.kill()
            for ad in adlar:
                shutil.rmtree(RUNS / ad, ignore_errors=True)
        # terminal: arkada program bırakan komut zaman aşımını bozmaz
        t0 = time.time()
        r = terminal_calistir('cmd /c "start /b ping -n 40 127.0.0.1 > nul"', ust, 2)
        assert time.time() - t0 < 25 and r["zamanasimi"], r  # ping ~39 sn sürer: 25'in altı, onu beklemediğimizi gösterir
    # Agy: --effort yalnız adında efor olmayan modele verilir (aksi hâlde Agy "conflicts"/"not supported" hatası verir)
    import kos
    with tempfile.TemporaryDirectory() as td_ek:  # ek notu: çalışma klasörü dışındaki var olan dosyalar listelenir, içindekiler ve olmayanlar listelenmez
        dis, ic = Path(td_ek) / "dış belge.pdf", Path(td_ek) / "cw" / "ic.txt"
        ic.parent.mkdir(); dis.write_text("x"); ic.write_text("x")
        not_ = kos.ek_notu(f"İncelenecek ek: {dis}\nŞunu da gör: {ic}\nYok: C:\\yok\\olmayan.pdf", str(ic.parent))
        assert str(dis) in not_ and str(ic) not in not_ and "olmayan.pdf" not in not_ and "tarama" in not_
        assert kos.ek_notu("dosya yok", str(ic.parent)) == ""
    assert [kos.agy_efor_verilir(m) for m in ("gemini-4-neon-high", "gemini-4-hydrogen-xhigh", "gemini-pro-orchestrator-neon", "gemini-pro-orchestrator", "gemini-4-neon")] == [False, False, False, False, True]
    with tempfile.TemporaryDirectory() as td:
        def agy_cmd(model, efor):
            return kos.komut({"arac": "agy", "model": model, "efor": efor}, "g", r"C:\calisma", False, Path(td))[0]
        assert "--effort" not in agy_cmd("gemini-4-neon-high", "medium") and "--effort" not in agy_cmd("gemini-pro-orchestrator-neon", "high")
        assert "--effort" in agy_cmd("gemini-4-neon", "medium")
        ayar = json.loads((Path(td) / "agy-ayar.json").read_text(encoding="utf-8"))["permissions"]["allow"]  # oturum ayarı genel kuralları düşürmemeli, çalışma klasörünü eklemeli
        assert r"read_file(C:\calisma)" in ayar, ayar
        genel = Path.home() / ".gemini" / "antigravity-cli" / "settings.json"
        if genel.exists():
            assert all(k in ayar for k in json.loads(genel.read_text(encoding="utf-8")).get("permissions", {}).get("allow", [])), "genel allow kuralları kayboldu"
    # reddedilen izin: hedef hata metninden çıkar; ek kural yalnız o koşunun ayarına girer; izin_ver sunucudaki listeden sıra numarasıyla çalışır
    ornek = ('permission check failed for read_file "C:\\x\\a.txt": user denied permission for read_file(C:\\x\\a.txt) Do not attempt to circumvent. '
             'permission check failed for unsandboxed "dir; dir": user denied permission to run command:\ndir; dir\nDo not attempt to circumvent.')
    assert [(m.group(1) or "command", m.group(2) or m.group(3)) for m in kos.AGY_RED.finditer(ornek)] == [("read_file", r"C:\x\a.txt"), ("command", "dir; dir")]
    mcp_ornek = 'permission check failed for mcp "filesystem/list_directory": user denied permission for mcp(filesystem/list_directory)\nDo not attempt'
    assert [x["kural"] for x in kos.agy_red_ayikla(mcp_ornek)] == ["mcp(filesystem/list_directory)"]  # joker (mcp(<sunucu>/*)) önerilmez
    # Codex exec modu MCP onayı soramaz: günlükten reddedilen araç çıkar; görev içine yansıyan eski hata sayılmaz; kural --izin-ek ile komut satırına girer
    cx_hata = "mcp: composio/COMPOSIO_SEARCH_TOOLS (completed)\nmcp: composio/COMPOSIO_MULTI_EXECUTE_TOOL started\nmcp: composio/COMPOSIO_MULTI_EXECUTE_TOOL (failed)\nMCP tool call cancelled: interactive approval is unavailable in exec mode\ncodex\nbitti\n"
    cx_gorev = "tekrar dene\n=== ÖNCEKİ ÇIKTI ===\n" + cx_hata
    cx_log = "OpenAI Codex v0.178.0\n--------\nuser\n" + cx_gorev + "\n" + cx_hata
    assert kos.codex_red_ayikla(cx_hata) == [{"kural": "mcp:composio/COMPOSIO_MULTI_EXECUTE_TOOL", "tur": "mcp", "hedef": "composio/COMPOSIO_MULTI_EXECUTE_TOOL"}]
    assert kos.codex_red_ayikla(cx_log, cx_gorev) == kos.codex_red_ayikla(cx_hata) and kos.codex_red_ayikla(cx_log.replace(cx_hata, "tamam\n", 1).replace("\n" + cx_hata, "\ntamam\n"), cx_gorev) == []
    assert kos.codex_red_ayikla(cx_hata.replace("\nMCP tool call cancelled", "\nbir\niki\nüç\nMCP tool call cancelled")) == [] and len(kos.codex_red_ayikla(cx_hata.replace("\nMCP tool call cancelled", "\nbir\niki\nMCP tool call cancelled"))) == 1  # en çok 3 satır tolerans
    assert kos.codex_red_ayikla("mcp: a.b/c (failed)\nMCP tool call cancelled: interactive approval is unavailable in exec mode\n") == []  # nokta içeren ad TOML anahtarına güvenle yazılamaz
    assert kos.codex_red_ayikla("mcp: x/y (failed)\nmcp: x/z started\nMCP tool call cancelled: interactive approval is unavailable\n") == []  # başka araca ait iptal sayılmaz
    cx_cmd = kos.komut({"ad": "t", "arac": "codex", "model": "gpt-sol", "efor": "high"}, "g", r"C:\calisma", False, None, ["mcp:composio/COMPOSIO_MULTI_EXECUTE_TOOL"])[0]
    assert 'mcp_servers.composio.tools.COMPOSIO_MULTI_EXECUTE_TOOL.approval_mode="approve"' in cx_cmd and cx_cmd[cx_cmd.index("exec") + 1] == "-m", cx_cmd
    assert not any("approval_mode" in a for a in kos.komut({"ad": "t", "arac": "codex", "model": "gpt-sol"}, "g", r"C:\calisma", False)[0])
    # Claude üyesi: yazar/salt okur izinleri, sohbet kimliği, basit kademede MCP'siz açılış
    cl_yaz, cl_oku = (kos.komut({"ad": "t", "arac": "claude", "model": m_, "efor": "low"}, "g", r"C:\calisma", so_, None, (), ko_, (), "yeni-kimlik")[0]
                      for m_, so_, ko_ in (("haiku", False, ""), ("opus", True, "eski-kimlik")))
    assert "--strict-mcp-config" in cl_yaz and cl_yaz[cl_yaz.index("--session-id") + 1] == "yeni-kimlik" and "acceptEdits" in cl_yaz
    assert "--strict-mcp-config" not in cl_oku and cl_oku[cl_oku.index("--resume") + 1] == "eski-kimlik" and "plan" in cl_oku and "Write" in cl_oku
    assert all(map(kos.mcp_okuma_mi, ("search_mevzuat", "get_mevzuat_article_content", "emsal_ara", "emsal_karar_oku", "mail_oku", "COMPOSIO_SEARCH_TOOLS", "getIssue")))
    assert not any(map(kos.mcp_okuma_mi, ("mail_gonder", "mail_sil", "ara_gonder", "find_and_replace", "COMPOSIO_MULTI_EXECUTE_TOOL", "COMPOSIO_REMOTE_BASH_TOOL", "deleteItem", "maskele_belge", "")))
    with tempfile.TemporaryDirectory() as td_i:  # geçici klasör izni ve salt okur Codex'in okuma araçları
        tk = Path(tempfile.gettempdir()).resolve()
        assert kos.gecici_klasor(str(tk / "is-1" / "a" / "b.md")) == str(tk / "is-1") == kos.gecici_klasor(str(tk / "is-1"), True)
        assert not any(map(kos.gecici_klasor, (str(tk / "tek.md"), str(tk / "claude" / "x" / "a.md"), str(tk / "is-1" / ".." / ".." / "a" / "b.md"), str(Path.home() / "a" / "b.md"), "is-1/a.md", "", str(tk))))
        ct = Path(td_i) / "config.toml"
        ct.write_text('[mcp_servers.mevzuat]\ncommand = "x"\n', encoding="utf-8")
        oi = kos.codex_okuma_izinleri(ct)
        assert oi and all(x.startswith("mcp:mevzuat/") and CODEX_MCP_KURAL.match(x) for x in oi) and kos.codex_okuma_izinleri(Path(td_i) / "yok.toml") == []
        with patch.object(kos, "codex_okuma_izinleri", lambda: oi):
            cx = [" ".join(kos.komut({"ad": "t", "arac": "codex", "model": "m"}, "g", td_i, so, None, [oi[0]])[0]) for so in (True, False)]
        assert cx[0].count("approval_mode") == len(oi) and cx[1].count("approval_mode") == 1  # tekrar yok; yazan üye yalnız kartta onaylananı alır
    hk = kos.komut({"ad": "t", "arac": "claude", "model": "haiku"}, "g", r"C:\calisma", True, None, ())[0]  # salt okur Haiku plan kipinde Sonnet olur
    assert "plan" not in hk and hk[hk.index("--permission-mode") + 1] == "default" and "Write" in hk, hk
    assert kos.son_yanit_ayikla("claude", "Yanıt\n") == "Yanıt"
    for kotu in (["mcp:a.b/c"], ["mcp:a/b\"; x"], ["read_file(C:\\x)"], ["mcp:/c"], ["mcp(a/b)"]):
        try:
            kos.komut({"ad": "t", "arac": "codex", "model": "gpt-sol"}, "g", r"C:\calisma", False, None, kotu)
            raise SystemExit(f"codex ek izni {kotu!r} reddedilmedi")
        except AssertionError:
            pass
    with tempfile.TemporaryDirectory() as td:
        kos.agy_ayar_yaz(Path(td) / "a.json", r"C:\calisma", [r"read_file(C:\baska)"])
        allow_a = json.loads((Path(td) / "a.json").read_text(encoding="utf-8"))["permissions"]["allow"]
        assert r"read_file(C:\calisma)" in allow_a and allow_a[-1] == r"read_file(C:\baska)", allow_a
        kalici_yol = Path(td) / "settings.json"
        kalici_yol.write_text(json.dumps({"model": "Orchestrator (Neon)", "permissions": {"allow": ["command(git)"]}}), encoding="utf-8")
        assert agy_kalici_izin_ekle(["mcp(filesystem/*)", "command(git)"], kalici_yol) == ["mcp(filesystem/*)"]
        assert agy_kalici_izin_ekle(["mcp(filesystem/*)"], kalici_yol) == []
        kayitli = json.loads(kalici_yol.read_text(encoding="utf-8"))
        assert kayitli["model"] == "Orchestrator (Neon)" and kayitli["permissions"]["allow"] == ["command(git)", "mcp(filesystem/*)"]
    sahte = RUNS / "selfcheck-izin"
    sahte.mkdir(parents=True, exist_ok=True)
    yakala, gercek_baslat = [], globals()["_kos_baslat"]
    try:
        meta_izin = {"id": "selfcheck-izin", "uye": "t", "rol": "yan", "arac": "agy", "model": "gemini-4-neon", "efor": "", "gorev": "g", "cwd": str(Path.home()),
                     "oturum": "", "basla": time.time(), "durum": "hata", "izin_dogrulandi": True, "agy_konusma_id": "k-1",
                     "izin_bekleyen": [{"kural": r"read_file(C:\baska)", "tur": "read_file", "hedef": r"C:\baska"}]}
        yaz_atomik(sahte / "meta.json", json.dumps(meta_izin))
        globals()["_kos_baslat"] = lambda *a, **k: yakala.append(k) or {"id": "x", "oturum": ""}
        for kotu in ([], [5], ["a"], None):
            try:
                izin_ver("selfcheck-izin", kotu)
                raise SystemExit(f"izin_ver {kotu!r} reddetmedi")
            except (AssertionError, ValueError):
                pass
        assert izin_ver("selfcheck-izin", [0])["kurallar"] == [r"read_file(C:\baska)"] and yakala[0]["ek_izin"] == [r"read_file(C:\baska)"]
        try:
            izin_ver("selfcheck-izin", [0])
            raise SystemExit("ikinci izin_ver reddedilmedi")
        except AssertionError:
            pass
        # Codex MCP kartı: kabul edilir (araç yeniden başlatılır, kural kos.py'nin Codex biçiminde), kalıcı/kötü kural/kötü indeks/ikinci kez reddedilir
        meta_cx = {**meta_izin, "id": "selfcheck-izin", "arac": "codex", "model": "gpt-sol", "izin_bekleyen": [{"kural": "mcp:composio/COMPOSIO_X", "tur": "mcp", "hedef": "composio/COMPOSIO_X"},
                   {"kural": "mcp:a.b/c", "tur": "mcp", "hedef": "a.b/c"}, {"kural": "read_file(C:\\x)", "tur": "read_file", "hedef": "C:\\x"}]}
        yaz_atomik(sahte / "meta.json", json.dumps(meta_cx))
        for kotu, kalici in (([], False), ([9], False), ([1], False), ([2], False), ([0], True), (["a"], False), (None, False)):
            try:
                izin_ver("selfcheck-izin", kotu, kalici)
                raise SystemExit(f"izin_ver(codex) {kotu!r}/{kalici} reddetmedi")
            except (AssertionError, ValueError):
                pass
        yakala.clear()
        r_cx = izin_ver("selfcheck-izin", [0])
        assert r_cx["kurallar"] == ["mcp:composio/COMPOSIO_X"] and yakala[0]["ek_izin"] == ["mcp:composio/COMPOSIO_X"] and not r_cx["kalici"]
        assert yakala[0].get("salt_oku") in (None, False) and json.loads(oku_atomik(sahte / "meta.json"))["izin_verildi"] is True
        try:
            izin_ver("selfcheck-izin", [0])
            raise SystemExit("ikinci izin_ver(codex) reddedilmedi")
        except AssertionError:
            pass
        # Agy MCP kuralı yalnız bu koşu için; kalıcı reddedilir
        yaz_atomik(sahte / "meta.json", json.dumps({**meta_izin, "izin_bekleyen": [{"kural": "mcp(filesystem/list_directory)", "tur": "mcp", "hedef": "filesystem/list_directory"}]}))
        try:
            izin_ver("selfcheck-izin", [0], True)
            raise SystemExit("MCP için kalıcı izin reddedilmedi")
        except AssertionError:
            pass
        assert izin_ver("selfcheck-izin", [0])["kurallar"] == ["mcp(filesystem/list_directory)"]
        # yarış: aynı karta iki eşzamanlı izin_ver → başlatma tam 1 kez, diğeri "zaten verildi"
        yaz_atomik(sahte / "meta.json", json.dumps(meta_izin))
        yakala.clear()
        globals()["_kos_baslat"] = lambda *a, **k: (time.sleep(0.3), yakala.append(k))[1] or {"id": "x", "oturum": ""}
        sonuc_y = []
        def _izin_dene():
            try:
                izin_ver("selfcheck-izin", [0])
                sonuc_y.append("ok")
            except AssertionError as e:
                sonuc_y.append(str(e))
        izin_is = [threading.Thread(target=_izin_dene) for _ in range(2)]
        [t.start() for t in izin_is]
        [t.join() for t in izin_is]
        assert sorted(sonuc_y) == ["bu kart için izin zaten verildi", "ok"] and len(yakala) == 1, (sonuc_y, len(yakala))
        # başlatma patlarsa bayrak geri alınır, yeniden denenebilir
        yaz_atomik(sahte / "meta.json", json.dumps(meta_izin))
        def _patla(*a, **k):
            raise RuntimeError("baslatma yok")
        globals()["_kos_baslat"] = _patla
        try:
            izin_ver("selfcheck-izin", [0])
            raise SystemExit("başlatma hatası yutuldu")
        except RuntimeError:
            pass
        assert not json.loads(oku_atomik(sahte / "meta.json")).get("izin_verildi")
        globals()["_kos_baslat"] = lambda *a, **k: {"id": "x", "oturum": ""}
        assert izin_ver("selfcheck-izin", [0])["kurallar"] == [r"read_file(C:\baska)"]
    finally:
        globals()["_kos_baslat"] = gercek_baslat
        shutil.rmtree(sahte, ignore_errors=True)
    # gerçek terminal: geçersiz araç reddedilir; betik klasöre geçer ve CLI'yı başlatır (Popen taklit edilir, pencere açılmaz)
    cagrilar, gercek_popen = [], subprocess.Popen
    subprocess.Popen = lambda *a, **k: cagrilar.append((a, k))
    try:
        for kotu in ("rm", "", None, "claude; calc"):
            try:
                gercek_terminal_ac(kotu, str(Path.home()))
                raise SystemExit(f"gercek_terminal_ac {kotu!r} reddetmedi")
            except AssertionError:
                pass
        assert gercek_terminal_ac("powershell", str(Path.home()))["tamam"]
        assert "Set-Location -LiteralPath" in (KOK / "terminal-powershell.ps1").read_text(encoding="utf-8-sig")
        if cli_bul("claude"):
            gercek_terminal_ac("claude", str(Path.home()))
            assert "claude" in (KOK / "terminal-claude.ps1").read_text(encoding="utf-8-sig").lower() and len(cagrilar) == 2
            assert "/voice" not in (KOK / "terminal-claude.ps1").read_text(encoding="utf-8-sig")  # sesli=False: ipucu yok
            gercek_terminal_ac("claude", str(Path.home()), sesli=True)
            assert "/voice" in (KOK / "terminal-claude.ps1").read_text(encoding="utf-8-sig") and len(cagrilar) == 3
            gercek_terminal_ac("claude", str(Path.home()))  # sesli sonraki çağrıya sızmaz
            assert "/voice" not in (KOK / "terminal-claude.ps1").read_text(encoding="utf-8-sig")
        for kotu in ("opencode", "powershell"):  # sesli özellik yok: Popen'e hiç gidilmeden reddedilir
            n = len(cagrilar)
            try:
                gercek_terminal_ac(kotu, str(Path.home()), sesli=True)
                raise SystemExit(f"sesli {kotu} reddedilmedi")
            except AssertionError:
                assert len(cagrilar) == n
        # giriş betikleri: metindeki ya da yoldaki kıvrık kesme işareti PowerShell metnini bitirmez
        gercek_bul, giris_betikleri = cli_bul, []
        globals()["cli_bul"] = lambda ad: "C:\\Ali’nin 'araç' klasörü\\" + ad + ".exe"
        try:
            for ad in ("claude", "codex", "agy"):
                cli_terminal_ac(ad, mcp_ad="composio")
                giris_betikleri.append(KOK / f"composio-giris-{ad}.ps1")
        finally:
            globals()["cli_bul"] = gercek_bul
    finally:
        subprocess.Popen = gercek_popen
    if os.name == "nt":  # betikler çalıştırılmaz, yalnız PowerShell'in kendi ayrıştırıcısından geçirilir
        denet = ("$h=$null;$t=$null;foreach($p in @(" + ",".join(terminal_oturum.ps_tirnak(p) for p in giris_betikleri) + ")){"
                 "[void][System.Management.Automation.Language.Parser]::ParseFile($p,[ref]$t,[ref]$h);"
                 "if($h.Count){exit 1};if(-not ($t|?{$_.Value -like 'C:\\Ali*.exe'})){exit 2}}")
        assert subprocess.run(_ps_cmd(denet), capture_output=True, timeout=60).returncode == 0, "giriş betiği PowerShell'de açılmıyor"
    # MCP komutu zaman aşımı: istisna değil, okunur hata (eski kod TimeoutExpired fırlatıp tüm isteği düşürüyordu)
    ok, msg = _komut_calistir([sys.executable, "-c", "import time; time.sleep(5)"], 1)
    assert not ok and "yanıt vermedi" in msg, (ok, msg)
    assert _komut_calistir([sys.executable, "-c", "print('merhaba')"]) == (True, "merhaba")
    # token: rastgele, uzun, çağrılar arası sabit; sayfaya gömülür
    assert len(token()) >= 32 and token() == token() != "1"
    assert b"__KONSEY_TOKEN__" not in sayfa(HTML) and token().encode() in sayfa(HTML)
    # atomik yazma: yarım dosya görünmez, geçici dosya kalmaz
    with tempfile.TemporaryDirectory() as td:
        hedef = Path(td) / "x.json"
        yaz_atomik(hedef, '{"a": 1}'); yaz_atomik(hedef, '{"a": 2}')
        assert json.loads(hedef.read_text(encoding="utf-8")) == {"a": 2} and [f.name for f in Path(td).iterdir()] == ["x.json"]
        # bozuk takim.json paneli düşürmez: bozuk dosya yanında saklanır, varsayılan döner
        global TAKIM
        eski_takim, TAKIM = TAKIM, Path(td) / "takim.json"
        try:
            TAKIM.write_text("{bozuk", encoding="utf-8")
            assert "takimlar" in takim_oku() and list(Path(td).glob("takim.bozuk-*.json"))
        finally:
            TAKIM = eski_takim
    # cli_uyeler: bozuk meta atlanır; ölü "calisiyor" kart uzlaşır (DUR varsa durduruldu, yoksa hata); yaşayan kart "calisiyor" kalır
    if os.name == "nt":
        ben = surec_baslangici(os.getpid())
        eski = time.time() - 100
        def kart(ad, meta=None, ham=None, dur=False):
            d = RUNS / ad; d.mkdir(parents=True, exist_ok=True)
            (d / "meta.json").write_text(ham if ham is not None else json.dumps({"id": ad, "durum": "calisiyor", "basla": eski, **meta}), encoding="utf-8")
            (d / "out.log").write_text("x", encoding="utf-8"); os.utime(d / "out.log", (eski, eski))
            if dur: (d / "DUR").touch()
            return ad
        adlar = [kart("selfcheck-bozuk", ham="{yarim"), kart("selfcheck-olu", {"pid": 4_000_001}), kart("selfcheck-olu-dur", {"pid": 4_000_001}, dur=True),
                 kart("selfcheck-yasiyor", {"pid": os.getpid(), "basla": ben})]
        try:
            d = {m["id"]: m["durum"] for m in cli_uyeler(1) if m["id"].startswith("selfcheck-")}
            assert d == {"selfcheck-olu": "hata", "selfcheck-olu-dur": "durduruldu", "selfcheck-yasiyor": "calisiyor"}, d
        finally:
            for ad in adlar:
                shutil.rmtree(RUNS / ad, ignore_errors=True)
    # iso_zaman / son_zaman / claude_uyeler: OS mtime yeni olsa bile eski JSONL timestamp 24 saat penceresine sızmaz
    assert iso_zaman("gecersiz") is None and iso_zaman(None) is None
    assert son_zaman(['{"type":"user"}', '{"timestamp":"2026-12-10T10:00:00Z"}', 'bozuk']) == iso_zaman("2026-12-10T10:00:00Z")
    with tempfile.TemporaryDirectory() as td:
        global PROJ
        eski_proj, PROJ = PROJ, Path(td)
        try:
            sub = PROJ / "p-proje" / "oturum1" / "subagents"
            sub.mkdir(parents=True)
            eski_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3 * 86400))
            yeni_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 120))
            (sub / "agent-eski.meta.json").write_text(json.dumps({"description": "eski", "finished": True}), encoding="utf-8")
            (sub / "agent-eski.jsonl").write_text(
                json.dumps({"type": "user", "timestamp": eski_iso, "message": {"content": "eski gorev"}}) + "\n", encoding="utf-8")
            (sub / "agent-yeni.meta.json").write_text(json.dumps({"description": "yeni", "finished": True}), encoding="utf-8")
            (sub / "agent-yeni.jsonl").write_text(
                json.dumps({"type": "user", "timestamp": yeni_iso, "message": {"content": "yeni gorev"}}) + "\n", encoding="utf-8")
            cu = claude_uyeler(24)
            assert [x["id"] for x in cu] == ["c:agent-yeni"], cu
        finally:
            PROJ = eski_proj
    # olaylar: çok satırlı ve >1500 karakterlik metin çıktıyı ezmez; cli_metin_ayikla temiz yanıtı ayıklar
    uzun_metin = "Başlık\n\n" + ("Paragraf metni burada devam ediyor. " * 60)
    ev_test = olaylar([json.dumps({"type": "assistant", "timestamp": "2026-12-17T10:00:00Z", "message": {"content": [{"type": "text", "text": uzun_metin}]}})])
    assert len(ev_test) == 1 and "\n\n" in ev_test[0]["metin"] and len(ev_test[0]["metin"]) > 1500
    codex_ornek = "WARNING: header\nOpenAI Codex v0.1\ncodex\nexec\narama\ntokens used\n1,234\n## Sonuç\n\nTemiz yanıt.\n"
    assert cli_metin_ayikla("codex", codex_ornek) == "## Sonuç\n\nTemiz yanıt."
    for ayikla in (kos.son_yanit_ayikla, cli_metin_ayikla):
        assert ayikla("codex", "ilk\ntokens used\n13\nSon cevap") == "Son cevap"
        assert "tokens used" not in ayikla("codex", "tokens used\n13\nSon\ncevap\ntokens used\n13")
        assert ayikla("codex", "tokens used\n13") == ""
    assert cli_metin_ayikla("opencode", "\n> build · big-pickle\nMerhaba!\n") == "Merhaba!"
    assert cli_metin_ayikla("agy", "jetski: no output produced — hata", "hata") == ""
    # zincir: 3 halka sıra/tur/son; kopuk bağ zinciri başlatır; döngü sonsuz döngüye ve gizli kalmaya yol açmaz
    zk = [{"id": "a"}, {"id": "b", "onceki": "a"}, {"id": "c", "onceki": "b"}, {"id": "y", "onceki": "silinmis"}, {"id": "d1", "onceki": "d2"}, {"id": "d2", "onceki": "d1"}, {"id": "k", "onceki": "k"}]
    zincir_isle(zk)
    zm = {x["id"]: x for x in zk}
    assert [zm[i]["zincir"] for i in "abc"] == [["a"], ["a", "b"], ["a", "b", "c"]] and [zm[i]["tur"] for i in "abc"] == [1, 2, 3]
    assert [zm[i]["zincir_son"] for i in "abc"] == [False, False, True]
    assert zm["y"]["zincir"] == ["y"] and zm["y"]["tur"] == 1 and zm["y"]["zincir_son"]
    assert zm["d1"]["zincir"] == ["d2", "d1"] and zm["d1"]["zincir_son"] and zm["d2"]["zincir_son"] and zm["k"]["zincir"] == ["k"] and zm["k"]["zincir_son"]
    # alt işler: üst kart varsa katlanır; s: kökü, oturumsuz koşu, üstü olmayan alt iş kök kalır; zincir alt işin üstünü devralır
    ak = [{"id": "s:P", "oturum": "P", "durum": "bitti"}, {"id": "s:Q", "oturum": "Q", "durum": "bitti"},
          {"id": "c:1", "oturum": "P", "durum": "bitti"}, {"id": "c:2", "oturum": "P", "durum": "calisiyor"},
          {"id": "k:3", "oturum": "P", "durum": "bekliyor"}, {"id": "k:4", "oturum": "Z", "durum": "bitti"}, {"id": "k:5", "oturum": "", "durum": "bitti"},
          {"id": "k:6", "oturum": "P", "durum": "bitti"}, {"id": "k:8", "oturum": "P", "durum": "hata"}, {"id": "k:7", "oturum": "", "durum": "bitti", "onceki": "k:6"}, {"id": "s:R", "oturum": "R", "durum": "bitti", "onceki": "c:1"}]
    zincir_isle(ak)
    alt_isle(ak)
    am = {x["id"]: x for x in ak}
    assert am["c:1"]["ust"] == "s:P" and am["c:2"]["ust"] == "s:P" and am["k:3"]["ust"] == "s:P"
    assert not any(am[i].get("ust") for i in ("s:P", "s:Q", "s:R", "k:4", "k:5")) and "alt" not in am["s:Q"] and "alt" not in am["k:4"]
    assert am["k:7"]["ust"] == "s:P" and am["s:P"]["alt"] == ["c:2", "k:3", "k:8", "k:7"] and am["s:P"]["alt_aktif"] == 2 and am["s:P"]["alt_hata"] == 1  # c:1 ve k:6 zincirin eski halkası: sayılmaz
    # mesaj_gonder: CLI ve claude kayıtlarında yeni tur eski karta bağlanır; iç içe sohbet görevi yeniden gömülmez
    mg = RUNS / "selfcheck-mesaj"
    mg.mkdir(parents=True, exist_ok=True)
    yk_k, yk_c, gk, gc = [], [], globals()["_kos_baslat"], globals()["konsey_baslat"]
    try:
        yaz_atomik(mg / "meta.json", json.dumps({"id": "selfcheck-mesaj", "uye": "t", "rol": "yan", "arac": "codex", "model": "gpt-sol", "gorev": "ASIL ISTEK",
                                                 "cwd": str(Path.home()), "oturum": "", "basla": time.time(), "durum": "hata"}))
        globals()["_kos_baslat"] = lambda *a, **k: yk_k.append((a, k)) or {"id": "x", "oturum": ""}
        globals()["konsey_baslat"] = lambda *a, **k: yk_c.append((a, k)) or "sid"
        mesaj_gonder("selfcheck-mesaj", "ilk mesaj")
        assert yk_k[0][1]["onceki"] == "selfcheck-mesaj" and "ASIL ISTEK" in yk_k[0][0][1]
        ic = yk_k[0][0][1]  # ikinci tur: kartın görevi artık sarılı prompt; asıl görev bir kez, tek "ÖNCEKİ GÖREV" bölümüyle taşınmalı
        meta2 = json.loads(oku_atomik(mg / "meta.json"))
        meta2.update(gorev=ic, arac="claude", model="claude-sonnet-5-5")
        yaz_atomik(mg / "meta.json", json.dumps(meta2))
        mesaj_gonder("selfcheck-mesaj", "ikinci mesaj")
        p2 = yk_c[0][0][0]
        assert yk_c[0][1]["onceki"] == "selfcheck-mesaj" and p2.count("=== ÖNCEKİ GÖREV ===") == 1 and "ASIL ISTEK" in p2 and "ikinci mesaj" in p2
    finally:
        globals()["_kos_baslat"], globals()["konsey_baslat"] = gk, gc
        shutil.rmtree(mg, ignore_errors=True)
    # canlı Codex (codex app-server): sahte sunucuyla onay akışı, anahtar doğrulaması, otomatik ret, çok tur, durdurma, süreç ölümü, exec'e dönüş
    sahte = Path(__file__).with_name("sahte_appserver.py")
    if sahte.exists():
        flog = Path(tempfile.mkdtemp(prefix="canli-test-")) / "fake.log"
        eski_env = {k: os.environ.get(k) for k in ("KONSEY_CODEX_APPSERVER_CMD", "FAKE_LOG")}
        os.environ.update(KONSEY_CODEX_APPSERVER_CMD=json.dumps([sys.executable, "-I", str(sahte)]), FAKE_LOG=str(flog))
        adlar = []
        def ck(ad):
            d = RUNS / ("selfcheck-canli-" + ad); d.mkdir(parents=True, exist_ok=True); adlar.append(d)
            yaz_atomik(d / "meta.json", json.dumps({"id": d.name, "uye": "t", "rol": "ana", "arac": "codex", "model": "m", "gorev": "g", "cwd": str(Path.home()),
                                                     "basla": time.time(), "durum": "calisiyor", "canli": True, "sunucu_pid": os.getpid()}))
            return d.name
        def meta(i):
            for _ in range(40):
                try: return json.loads(oku_atomik(RUNS / i / "meta.json"))
                except (PermissionError, ValueError): time.sleep(0.02)  # Windows: yazar o an dosyayı değiştiriyor
            raise AssertionError("meta okunamadı")
        def logm(i): return (RUNS / i / "out.log").read_text(encoding="utf-8") if (RUNS / i / "out.log").exists() else ""
        def bekle(kosul, ne="koşul"):
            for _ in range(200):
                if kosul(): return
                time.sleep(0.05)
            raise AssertionError("zaman aşımı: " + ne)
        def gonderilen(): return [json.loads(l) for l in flog.read_text(encoding="utf-8").splitlines()]
        try:
            a = ck("kabul"); cw = str(Path.home())
            codex_canli.baslat_tur(a, "selam ver", "m", cw, "low")
            bekle(lambda: meta(a)["durum"] == "bekliyor", "bekliyor")
            b = meta(a)["onay_bekleyen"]
            assert len(b) == 1 and b[0]["tur"] == "mcp" and b[0]["arac"] == "sahte/selam_ver" and meta(a)["thread_id"], b
            assert [u["durum"] for u in cli_uyeler(1) if u["id"] == a] == ["bekliyor"]
            for kotu in (("999", "kabul"), (b[0]["anahtar"], "acceptForSession"), (b[0]["anahtar"], "always")):  # kötü anahtar / izin verilmeyen karar reddedilir
                try:
                    codex_canli.onay_ver(a, *kotu); raise SystemExit("kötü onay kabul edildi")
                except AssertionError:
                    pass
            assert meta(a)["durum"] == "bekliyor"
            codex_canli.onay_ver(a, b[0]["anahtar"], "kabul")
            try:
                codex_canli.onay_ver(a, b[0]["anahtar"], "kabul"); raise SystemExit("ikinci yanıt kabul edildi")
            except AssertionError:
                pass
            bekle(lambda: meta(a)["durum"] == "bitti", "bitti")
            assert "mcp: sahte/selam_ver completed" in logm(a) and "SAHTE-MCP-CEVAP-42" in logm(a)
            assert [u.get("cikti") for u in cli_uyeler(1) if u["id"] == a] == ["Arac dondu: SAHTE-MCP-CEVAP-42"]
            yanit = [m for m in gonderilen() if m.get("id") == 101]
            assert yanit == [{"id": 101, "result": {"action": "accept", "content": None}}], yanit
            # aynı kartta ikinci mesaj: yeni kart/dizin açılmaz, aynı thread'e yeni tur
            n0, th = len(list(RUNS.glob("selfcheck-canli-*"))), meta(a)["thread_id"]
            r = mesaj_gonder(a, "selam tekrar")
            assert r["id"] == a and len(list(RUNS.glob("selfcheck-canli-*"))) == n0 and meta(a)["thread_id"] == th
            bekle(lambda: meta(a)["durum"] == "bekliyor", "ikinci tur bekliyor")
            assert "kullanıcı: selam tekrar" in logm(a)
            codex_canli.onay_ver(a, meta(a)["onay_bekleyen"][0]["anahtar"], "ret")  # ret → araç failed
            bekle(lambda: meta(a)["durum"] == "bitti", "ikinci tur bitti")
            assert "mcp: sahte/selam_ver failed" in logm(a) and "user rejected" in logm(a)
            assert [m for m in gonderilen() if m.get("id") == 102] == [{"id": 102, "result": {"action": "decline", "content": None}}]
            # sohbet izni: okuma aracı bir kez onaylanır, aynı sohbette sorulmaz; okuma olmayan araç yine sorulur
            s = ck("sohbet"); codex_canli.baslat_tur(s, "selam ARA", "m", cw)
            bekle(lambda: meta(s)["durum"] == "bekliyor", "sohbet izni bekliyor")
            codex_canli.onay_ver(s, meta(s)["onay_bekleyen"][0]["anahtar"], "sohbet")
            bekle(lambda: meta(s)["durum"] == "bitti", "sohbet izni bitti")
            mesaj_gonder(s, "selam ARA yine")
            bekle(lambda: meta(s)["durum"] == "bitti" and logm(s).count("SAHTE-MCP-CEVAP-42") >= 2, "sohbet izni sormadan bitti")
            assert logm(s).count("onay istendi") == 1 and "onay verildi (sohbet izni): sahte/kayit_ara" in logm(s)
            mesaj_gonder(s, "selam ver")
            bekle(lambda: meta(s)["durum"] == "bekliyor", "okuma olmayan araç yine sorulur")
            try:
                codex_canli.onay_ver(s, meta(s)["onay_bekleyen"][0]["anahtar"], "sohbet"); raise SystemExit("okuma olmayan araca sohbet izni verildi")
            except AssertionError:
                pass
            codex_canli.durdur(s)
            assert s not in codex_canli._mcp_izin
            # bilinmeyen istek (item/tool/requestUserInput): otomatik reddedilir, asla kabul edilmez
            c = ck("bilinmeyen"); codex_canli.baslat_tur(c, "BILINMEYEN", "m", cw)
            bekle(lambda: meta(c)["durum"] == "bitti", "bilinmeyen bitti")
            assert "desteklenmeyen istek reddedildi: item/tool/requestUserInput" in logm(c) and "bilinmeyen istek yanitlandi: hata" in logm(c)
            # komut onayı: ret → decline; kalıcı onay alanı hiç gönderilmez
            d = ck("komut"); codex_canli.baslat_tur(d, "KOMUT", "m", cw)
            bekle(lambda: meta(d)["durum"] == "bekliyor", "komut bekliyor")
            assert meta(d)["onay_bekleyen"][0]["tur"] == "komut" and meta(d)["onay_bekleyen"][0]["komut"] == "echo merhaba"
            codex_canli.onay_ver(d, meta(d)["onay_bekleyen"][0]["anahtar"], "ret")
            bekle(lambda: meta(d)["durum"] == "bitti", "komut bitti")
            ham = flog.read_text(encoding="utf-8")
            assert '"decision": "decline"' in ham and "acceptForSession" not in ham and "always" not in ham.replace('"persist"', "") and "persist" not in "".join(json.dumps(m) for m in gonderilen() if "result" in m)
            # dosya onayı: değişen yollar özette gösterilir
            dd = ck("dosya"); codex_canli.baslat_tur(dd, "DOSYA", "m", cw)
            bekle(lambda: meta(dd)["durum"] == "bekliyor", "dosya bekliyor")
            assert meta(dd)["onay_bekleyen"][0]["tur"] == "dosya" and "a.txt" in meta(dd)["onay_bekleyen"][0]["dosya"]
            codex_canli.onay_ver(dd, meta(dd)["onay_bekleyen"][0]["anahtar"], "ret")
            bekle(lambda: meta(dd)["durum"] == "bitti", "dosya bitti")
            # durdur: bekleyen onay cancel, turn/interrupt, durum durduruldu
            e = ck("durdur"); codex_canli.baslat_tur(e, "UZUN", "m", cw)
            bekle(lambda: meta(e)["durum"] == "bekliyor", "uzun bekliyor")
            durdur(e)
            bekle(lambda: meta(e)["durum"] == "durduruldu" and not codex_canli.durum(e)["tur_acik"], "durduruldu")
            assert any(m.get("method") == "turn/interrupt" for m in gonderilen()) and (RUNS / e / "DUR").exists() and meta(e)["onay_bekleyen"] == []
            # süreç ölürse bekleyen kart hata olur; sonraki istekte app-server yeniden başlar
            f = ck("olu"); codex_canli.baslat_tur(f, "OLUR", "m", cw)
            bekle(lambda: meta(f)["durum"] == "hata", "süreç ölümü")
            assert "app-server süreci kapandı" in logm(f) and meta(f)["onay_bekleyen"] == []
            g = ck("yeniden"); codex_canli.baslat_tur(g, "merhaba", "m", cw)
            bekle(lambda: meta(g)["durum"] == "bitti", "yeniden başlatma")
            # sahibi olmayan (panel yeniden başlamış) canlı kart hata görünür
            h = ck("bayat")
            assert [u["durum"] for u in cli_uyeler(1) if u["id"] == h] == ["hata"]
            # Canlı çalışma istenmişse başlangıç hatası başsız bir koşu başlatmaz.
            codex_canli.kapat(); time.sleep(0.5)
            os.environ["KONSEY_CODEX_APPSERVER_CMD"] = json.dumps(["konsey-olmayan-komut-xyz"])
            from unittest.mock import patch
            onceki_dizinler = set(RUNS.iterdir())
            try:
                gercek_popen = subprocess.Popen
                def codex_popen(cmd, *a, **kw):
                    if cmd[0] == "konsey-olmayan-komut-xyz":
                        raise FileNotFoundError(cmd[0])
                    return gercek_popen(cmd, *a, **kw)
                with patch.object(subprocess, "Popen", side_effect=codex_popen) as popen:
                    try:
                        _kos_baslat("t", "g", "codex", "m", cw, canli=True)
                        raise SystemExit("canlı Codex başlatma hatası aktarılmadı")
                    except AssertionError as e:
                        assert "Codex canlı oturumu başlatılamadı" in str(e), e
                    komutlar = [c.args[0] for c in popen.call_args_list]
                    assert sum(c[0] == "konsey-olmayan-komut-xyz" for c in komutlar) == 1
                    assert not any("kos.py" in str(c) for c in komutlar)
                yeni, = set(RUNS.iterdir()) - onceki_dizinler
                assert meta(yeni.name)["durum"] == "hata" and not meta(yeni.name)["onay_bekleyen"]
            finally:
                adlar.extend(set(RUNS.iterdir()) - onceki_dizinler)
        finally:
            codex_canli.kapat()
            for k, v in eski_env.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
            time.sleep(0.3)
            for d in adlar:
                shutil.rmtree(d, ignore_errors=True)
            shutil.rmtree(flog.parent, ignore_errors=True)
    # canlı Claude (claude stream-json): sahte claude ile onay akışı, anahtar doğrulaması, kalıcı kural gönderilmemesi, otomatik ret, çok tur, durdurma, süreç ölümü, boşta kapanma, başlangıç hatası
    sahte_c = Path(__file__).with_name("sahte_claude.py")
    if sahte_c.exists():
        global BASLATILAN
        td_c = Path(tempfile.mkdtemp(prefix="claude-canli-test-"))
        flog_c = td_c / "fake.log"
        eski_c = (BASLATILAN, claude_canli.BASLATILAN, PROJ, claude_canli.BOSTA_SN, {k: os.environ.get(k) for k in ("KONSEY_CLAUDE_CMD", "FAKE_LOG", "FAKE_BASLAMA")})
        BASLATILAN = claude_canli.BASLATILAN = td_c / "baslatilan.json"
        PROJ = td_c / "projects"; (PROJ / "p").mkdir(parents=True)
        os.environ.update(KONSEY_CLAUDE_CMD=json.dumps([sys.executable, "-I", str(sahte_c)]), FAKE_LOG=str(flog_c))
        os.environ.pop("FAKE_BASLAMA", None)
        sidler = []
        cw = str(td_c)
        def baslat_c(gorev, **k):
            r = tek_baslat(gorev, "claude", "haiku", cw, canli=True, **k)
            sidler.append(r["oturum"]); (PROJ / "p" / (r["oturum"] + ".jsonl")).write_text("", encoding="utf-8")
            return r["oturum"]
        def kart_c(sid):
            return next(u for u in oturumlar([]) if u["oturum"] == sid)
        def bekle_c(kosul, ne="koşul", sn=12):
            for _ in range(int(sn * 20)):
                if kosul(): return
                time.sleep(0.05)
            raise AssertionError("zaman aşımı: " + ne)
        def gelen():
            return [json.loads(l) for l in flog_c.read_text(encoding="utf-8").splitlines()] if flog_c.exists() else []
        def yanitlar(): return [m["response"] for m in gelen() if m.get("type") == "control_response"]
        def logc(sid): return claude_canli.log_yolu(sid).read_text(encoding="utf-8") if claude_canli.log_yolu(sid).exists() else ""
        def hata_mi(f, *a):  # hata mesajı (boş değil) ya da None
            try: f(*a)
            except AssertionError as e_: return str(e_) or "?"
            return None
        try:
            a = baslat_c("selam ver")
            bekle_c(lambda: kart_c(a)["durum"] == "bekliyor", "bekliyor")
            k = kart_c(a); b = k["onay_bekleyen"]
            assert k["canli"] and len(b) == 1 and b[0]["tur"] == "mcp" and b[0]["arac"] == "sahte/selam_ver" and "Ayşe" in b[0]["girdi"], b
            assert hata_mi(claude_canli.onay_ver, a, "999", "kabul") and hata_mi(claude_canli.onay_ver, a, b[0]["anahtar"], "acceptForSession") and hata_mi(claude_canli.onay_ver, a, b[0]["anahtar"], "always")
            assert "Onay bekleniyor" in (hata_mi(mesaj_gonder, "s:" + a, "araya gir") or "") and kart_c(a)["durum"] == "bekliyor"  # onay beklerken mesaj reddedilir
            claude_canli.onay_ver(a, b[0]["anahtar"], "kabul")
            assert hata_mi(claude_canli.onay_ver, a, b[0]["anahtar"], "kabul")  # ikinci yanıt reddedilir
            bekle_c(lambda: kart_c(a)["durum"] == "bitti", "bitti")
            y = yanitlar()
            assert len(y) == 1 and y[0]["subtype"] == "success" and y[0]["response"] == {"behavior": "allow", "updatedInput": {"x": 1, "ad": "Ayşe"}} and len(y[0]["request_id"]) > 20, y
            assert "(allow)" in logc(a) and "onay istendi [mcp]" in logc(a)
            # aynı kartta ikinci mesaj: yeni süreç/kart açılmaz
            n0, pid0 = len(baslatilanlar()), claude_canli.durum(a)["pid"]
            assert mesaj_gonder("s:" + a, "selam tekrar")["id"] == "s:" + a and len(baslatilanlar()) == n0 and claude_canli.durum(a)["pid"] == pid0
            assert len([m for m in gelen() if "baslangic" in m]) == 1
            bekle_c(lambda: kart_c(a)["durum"] == "bekliyor", "ikinci tur bekliyor")
            claude_canli.onay_ver(a, kart_c(a)["onay_bekleyen"][0]["anahtar"], "ret")
            bekle_c(lambda: kart_c(a)["durum"] == "bitti", "ikinci tur bitti")
            y = yanitlar()[-1]
            assert y["response"]["behavior"] == "deny" and "reddetti" in y["response"]["message"] and "(deny)" in logc(a)
            # kalıcı kural/öneri/oturum izni HİÇ gönderilmez
            assert not any(x in json.dumps(yanitlar()) for x in ("updatedPermissions", "acceptForSession", "permission_suggestions", "addRules", "always"))
            # sohbet izni: aynı anda bekleyen iki okuma aracı tek kararla geçer, sonraki turda sorulmaz; okuma olmayan araç ve başka sohbet yine sorar
            s = baslat_c("selam ARA IKI")
            bekle_c(lambda: len(kart_c(s).get("onay_bekleyen") or []) == 2, "iki onay bekliyor")
            claude_canli.onay_ver(s, kart_c(s)["onay_bekleyen"][0]["anahtar"], "sohbet")
            bekle_c(lambda: kart_c(s)["durum"] == "bitti", "sohbet izni bitti")
            mesaj_gonder("s:" + s, "selam ARA yine")
            bekle_c(lambda: "onay verildi (sohbet izni): sahte/kayit_ara" in logc(s) and kart_c(s)["durum"] == "bitti", "sormadan bitti")
            assert logc(s).count("onay istendi") == 2
            assert yanitlar()[-1]["response"] == {"behavior": "allow", "updatedInput": {"x": 1, "ad": "Ayşe"}}
            mesaj_gonder("s:" + s, "selam ver")
            bekle_c(lambda: kart_c(s)["durum"] == "bekliyor", "okuma olmayan araç yine sorulur")
            assert "her seferinde" in (hata_mi(claude_canli.onay_ver, s, kart_c(s)["onay_bekleyen"][0]["anahtar"], "sohbet") or "")
            claude_canli.durdur(s)
            assert s not in claude_canli._sohbet_izin
            gk = Path(tempfile.gettempdir()).resolve() / "konsey-izin-deneme"  # dosya yazılmaz: sahte claude yalnız izin ister
            s = baslat_c(f"GECICI {gk / 'a.md'}")
            bekle_c(lambda: kart_c(s)["durum"] == "bekliyor", "geçici klasör bekliyor")
            assert kart_c(s)["onay_bekleyen"][0]["sohbetlik"] == str(gk)
            claude_canli.onay_ver(s, kart_c(s)["onay_bekleyen"][0]["anahtar"], "sohbet")
            bekle_c(lambda: kart_c(s)["durum"] == "bitti", "geçici klasör bitti")
            mesaj_gonder("s:" + s, f"GECICI {gk / 'alt' / 'b.md'}")
            bekle_c(lambda: "onay verildi (sohbet izni): Write" in logc(s) and kart_c(s)["durum"] == "bitti", "geçici klasör sormadan bitti")
            for yol_g in (gk.parent / "baska-is" / "c.md", Path.home() / "d" / "e.md"):  # başka klasör yine sorulur
                mesaj_gonder("s:" + s, f"GECICI {yol_g}")
                bekle_c(lambda: kart_c(s)["durum"] == "bekliyor", "başka klasör yine sorulur")
                claude_canli.onay_ver(s, kart_c(s)["onay_bekleyen"][0]["anahtar"], "ret")
                bekle_c(lambda: kart_c(s)["durum"] == "bitti", "başka klasör ret")
            claude_canli.durdur(s)
            s2 = baslat_c("selam ARA")
            bekle_c(lambda: kart_c(s2)["durum"] == "bekliyor", "başka sohbet yine sorar")
            claude_canli.durdur(s2)
            # tur sürerken gelen mesaj reddedilir (bekleyen onay yok)
            yv = baslat_c("YAVAS tur")
            assert "Tur sürüyor" in (hata_mi(mesaj_gonder, "s:" + yv, "çok erken") or "")
            bekle_c(lambda: kart_c(yv)["durum"] == "bitti", "yavas bitti")
            # bilinmeyen istek: otomatik error, asla allow
            c = baslat_c("BILINMEYEN")
            bekle_c(lambda: kart_c(c)["durum"] == "bitti", "bilinmeyen bitti")
            assert "desteklenmeyen istek reddedildi: elicitation" in logc(c)
            assert any(r["subtype"] == "error" and r["request_id"] == "bil-1" for r in yanitlar()) and not any(r["request_id"] == "bil-1" and r["subtype"] == "success" for r in yanitlar())
            # komut / dosya özeti
            d = baslat_c("KOMUT")
            bekle_c(lambda: kart_c(d)["durum"] == "bekliyor", "komut bekliyor")
            o = kart_c(d)["onay_bekleyen"][0]
            assert o["tur"] == "komut" and o["komut"] == "echo merhaba" and o["arac"] == "Bash"
            claude_canli.onay_ver(d, o["anahtar"], "ret"); bekle_c(lambda: kart_c(d)["durum"] == "bitti", "komut bitti")
            dd = baslat_c("DOSYA")
            bekle_c(lambda: kart_c(dd)["durum"] == "bekliyor", "dosya bekliyor")
            o = kart_c(dd)["onay_bekleyen"][0]
            assert o["tur"] == "dosya" and "a.txt" in o["dosya"] and "içerik" in o["girdi"]
            claude_canli.onay_ver(dd, o["anahtar"], "ret"); bekle_c(lambda: kart_c(dd)["durum"] == "bitti", "dosya bitti")
            # durdur: bekleyen onay iptal, süreç ölür, durum durduruldu; sonraki mesaj canlı --resume ile yeni süreç açar
            e = baslat_c("UZUN")
            bekle_c(lambda: kart_c(e)["durum"] == "bekliyor", "uzun bekliyor")
            pe = claude_canli.durum(e)["pid"]
            durdur("s:" + e)
            bekle_c(lambda: kart_c(e)["durum"] == "durduruldu", "durduruldu")
            assert kart_c(e)["onay_bekleyen"] == [] and not claude_canli.var_mi(e) and not claude_canli.durum(e)
            bekle_c(lambda: surec_baslangici(pe) is None, "süreç öldü") if os.name == "nt" else None
            n_bas = len([m for m in gelen() if "baslangic" in m])
            mesaj_gonder("s:" + e, "merhaba tekrar")
            bekle_c(lambda: kart_c(e)["durum"] == "bitti", "resume bitti")
            son_bas = [m for m in gelen() if "baslangic" in m][-1]["baslangic"]
            assert len([m for m in gelen() if "baslangic" in m]) == n_bas + 1 and "--resume" in son_bas and e in son_bas and "--session-id" not in son_bas and not baslatilanlar()[e].get("durduruldu")
            # döküm yazılmadan durdurulan kart: sonraki mesaj aynı kartta yeni oturum açar, ilk görev birlikte gider
            for ekip in (False, True):
                e2 = baslat_c("UZUN ilk görev"); (PROJ / "p" / (e2 + ".jsonl")).unlink()
                bekle_c(lambda: kart_c(e2)["durum"] == "bekliyor", "erken bekliyor")
                durdur("s:" + e2)
                bekle_c(lambda: kart_c(e2)["durum"] == "durduruldu", "erken durduruldu")
                if ekip: claude_canli.kayit_guncelle(e2, plan={"mod": "is"})
                assert mesaj_gonder("s:" + e2, "yeni mesaj")["id"] == "s:" + e2
                bekle_c(lambda: kart_c(e2)["durum"] == "bekliyor", "yeni oturum bekliyor")
                claude_canli.onay_ver(e2, kart_c(e2)["onay_bekleyen"][0]["anahtar"], "kabul")
                bekle_c(lambda: kart_c(e2)["durum"] == "bitti", "erken durdurulan bitti")
                son_bas = [m for m in gelen() if "baslangic" in m][-1]["baslangic"]
                assert "--session-id" in son_bas and e2 in son_bas and "--resume" not in son_bas, son_bas
                ist = [m for m in gelen() if m.get("type") == "user"][-1]["message"]["content"]
                assert ist.startswith("/konsey " if ekip else "Bu, süren bir sohbet") and ist.count("ilk görev") == 1 and _tur_mesaji(ist) == "yeni mesaj", ist
                assert _kullanici_olay({"message": {"content": ist}}, "")["metin"] == "kullanıcı: yeni mesaj"
                assert [t["kullanici"] for t in baslatilanlar()[e2]["turlar"]] == ["UZUN ilk görev", "yeni mesaj"]
            # süreç ölürse kart hata olur
            f = baslat_c("OLUR")
            bekle_c(lambda: kart_c(f)["durum"] == "hata", "süreç ölümü")
            assert "beklenmedik biçimde kapandı" in logc(f) and kart_c(f)["onay_bekleyen"] == []
            # boşta kapanma: süreç kapanır, durum 'bitti' kalır, sonraki mesaj --resume ile sürer
            claude_canli.BOSTA_SN = 1
            g = baslat_c("merhaba")
            bekle_c(lambda: kart_c(g)["durum"] == "bitti" and not claude_canli.var_mi(g), "boşta kapanma", 60)  # taskkill yavaş makinede oturum başına saniyeler sürer
            assert kart_c(g)["durum"] == "bitti" and "boşta" in logc(g)
            claude_canli.BOSTA_SN = 1800
            mesaj_gonder("s:" + g, "devam"); bekle_c(lambda: kart_c(g)["durum"] == "bitti" and claude_canli.var_mi(g), "boşta sonrası resume")
            # sahibi olmayan (panel yeniden başlamış) canlı kart hata görünür
            h = str(uuid.uuid4()); sidler.append(h)
            kayit_yaz(h, {"pid": 0, "gorev": "g", "mod": "is", "klasor": cw, "basla": time.time(), "canli": True, "durum": "bekliyor", "onay_bekleyen": [{"anahtar": "1"}], "sunucu_pid": 4_000_001, "sunucu_basla": 1})
            assert kart_c(h)["durum"] == "hata" and kart_c(h)["onay_bekleyen"] == []
            from unittest.mock import patch
            # canlı olmayan kartın sonraki turu: süreç kartın ilk turundan çok sonra başlar, DURDUR yine de kapatır
            if os.name == "nt":
                eski_kart = str(uuid.uuid4()); sidler.append(eski_kart)
                kayit_yaz(eski_kart, {"pid": 0, "gorev": "g", "mod": "is", "klasor": cw, "basla": time.time() - 600})
                dokum = PROJ / "p" / (eski_kart + ".jsonl"); dokum.write_text("", encoding="utf-8"); os.utime(dokum, (time.time() - 600,) * 2)
                asil_popen = subprocess.Popen
                with patch.object(subprocess, "Popen", side_effect=lambda cmd, *a, **kw: asil_popen([sys.executable, "-I", "-c", "import time; time.sleep(60)"] if "-p" in cmd else cmd, *a, **kw)), \
                        patch.dict(globals(), cli_bul=lambda ad: "claude"):
                    mesaj_gonder("s:" + eski_kart, "devam")
                    p_eski = _surecler.pop(eski_kart)
                    try:
                        assert p_eski.poll() is None
                        durdur("s:" + eski_kart)
                        assert p_eski.wait(5) is not None and baslatilanlar()[eski_kart]["durduruldu"] and time.time() - baslatilanlar()[eski_kart]["basla"] > 590
                    finally:
                        p_eski.poll() is None and p_eski.kill()
            # Reddedilen canlı başlatma, otomatik izin modunda ikinci bir süreç açmaz.
            gercek_popen = subprocess.Popen
            onceki_kayitlar = baslatilanlar()
            def yalniz_canli_popen(cmd, *a, **kw):
                if "-p" in cmd:
                    assert "--permission-prompt-tool" in cmd and "auto" not in cmd, cmd
                return gercek_popen(cmd, *a, **kw)
            with patch.object(subprocess, "Popen", side_effect=yalniz_canli_popen) as popen:
                os.environ["FAKE_BASLAMA"] = "1"
                assert "Claude canlı oturumu başlatılamadı" in (hata_mi(tek_baslat, "selam", "claude", "haiku", cw) or "")
                claude_komutlari = [c.args[0] for c in popen.call_args_list if "-p" in c.args[0]]
                assert len(claude_komutlari) == 1 and baslatilanlar() == onceki_kayitlar
        finally:
            claude_canli.kapat()
            BASLATILAN, claude_canli.BASLATILAN, PROJ, claude_canli.BOSTA_SN, env_c = eski_c
            for k_, v_ in env_c.items():
                os.environ.pop(k_, None) if v_ is None else os.environ.__setitem__(k_, v_)
            time.sleep(0.5)
            for s_ in sidler:
                claude_canli.log_yolu(s_).unlink(missing_ok=True)
            shutil.rmtree(td_c, ignore_errors=True)
    # Telegram görev kutusu: sahte Bot API + sahte claude (gerçek Telegram'a istek yok)
    if Path(__file__).with_name("sahte_telegram.py").exists() and Path(__file__).with_name("sahte_claude.py").exists():
        telegram_test()
    # kayitlari_sil: bitmiş CLI ve alt ajan kayıtlarını siler, aktif çalışanı atlar
    sil_adlar = ["selfcheck-sil-1", "selfcheck-sil-2", "selfcheck-sil-aktif"]
    ben_sil = surec_baslangici(os.getpid()) if os.name == "nt" else time.time()
    for ad, drm, pid_d in (("selfcheck-sil-1", "bitti", {}), ("selfcheck-sil-2", "hata", {}),
                           ("selfcheck-sil-aktif", "calisiyor", {"pid": os.getpid()})):
        d = RUNS / ad
        d.mkdir(parents=True, exist_ok=True)
        (d / "meta.json").write_text(json.dumps({"id": ad, "durum": drm, "basla": ben_sil or time.time(), **pid_d}), encoding="utf-8")
    with tempfile.TemporaryDirectory() as td_sil:
        eski_proj = PROJ
        PROJ = Path(td_sil)
        try:
            sub = PROJ / "p-proje" / "oturum1" / "subagents"
            sub.mkdir(parents=True)
            eski_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600))
            (sub / "agent-siltest.meta.json").write_text(json.dumps({"description": "sil", "finished": True}), encoding="utf-8")
            (sub / "agent-siltest.jsonl").write_text(json.dumps({"type": "user", "timestamp": eski_iso, "message": {"content": "x"}}) + "\n", encoding="utf-8")
            sonuc_sil = kayitlari_sil(["selfcheck-sil-1", "selfcheck-sil-2", "selfcheck-sil-aktif", "c:agent-siltest"])
            assert sonuc_sil["sayi"] == 3 and set(sonuc_sil["silinen"]) == {"selfcheck-sil-1", "selfcheck-sil-2", "c:agent-siltest"}, sonuc_sil
            assert [x["id"] for x in sonuc_sil["atlanan"]] == ["selfcheck-sil-aktif"], sonuc_sil
            assert not (RUNS / "selfcheck-sil-1").exists() and not (RUNS / "selfcheck-sil-2").exists()
            assert (RUNS / "selfcheck-sil-aktif").exists()
            assert not (sub / "agent-siltest.meta.json").exists() and not (sub / "agent-siltest.jsonl").exists()
        finally:
            PROJ = eski_proj
            for ad in sil_adlar:
                shutil.rmtree(RUNS / ad, ignore_errors=True)
    # metin_ai_calistir: dış markdown çitini soyar, kiplere göre istem kurar, geçersiz girişi reddeder
    cagrilar_ai, gercek_tek = [], globals()["_tek_model_cagir"]
    try:
        globals()["_tek_model_cagir"] = lambda istem, arac, model, efor="", zaman=None: (cagrilar_ai.append((istem, arac, model, efor)) or "```markdown\n## Dilekçe\n\nGüncel metin.\n```")
        r_ai = metin_ai_calistir("Resmileştir", "Eski metin", "claude", "sonnet", efor="high", kip="degistir")
        assert r_ai["metin"] == "## Dilekçe\n\nGüncel metin." and "MEVCUT BELGE" in cagrilar_ai[0][0]
        metin_ai_calistir("Kısalt", "Tam metin", "codex", "gpt-6.2-sol", kip="secim", secim="Parça")
        assert "SEÇİLİ BÖLÜM:\nParça" in cagrilar_ai[1][0] and "Tam metin" not in cagrilar_ai[1][0]
        for kotu_ai in (("", "m", "claude", "sonnet", "degistir"), ("talimat", "m", "yok_arac", "m", "degistir"), ("talimat", "m", "claude", "sonnet", "kotu_kip")):
            try:
                metin_ai_calistir(kotu_ai[0], kotu_ai[1], kotu_ai[2], kotu_ai[3], kip=kotu_ai[4])
                raise SystemExit(f"metin_ai_calistir {kotu_ai!r} reddetmedi")
            except AssertionError:
                pass
    finally:
        globals()["_tek_model_cagir"] = gercek_tek
    # Belge -> Markdown donusum, onbellek, bolum secimi ve guvenlik denetimleri
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        ob_p = td_p / "onbellek"
        # 1) Cok bolumlu TXT + cache hit/miss + anahtar kelimeyle bolum secimi
        uzun_txt = td_p / "uzun-belge.txt"
        uzun_govde = "\n".join(f"Satır {i}: genel kayıt açıklaması" for i in range(1, 260)) + "\nÖzel doğrulama anahtarı: BELGE-MD-7419 tutar 42.500 TL\n"
        uzun_txt.write_text(uzun_govde, encoding="utf-8")
        p1 = belge_md.belge_hazirla(uzun_txt, ob_p)
        assert p1["durum"] == "ready" and not p1["onbellek"] and p1["bolum_sayisi"] >= 2 and Path(p1["md_yol"]).is_file()
        p2 = belge_md.belge_hazirla(uzun_txt, ob_p)
        assert p2["onbellek"] is True
        sec = belge_md.bolum_sec(p2, "doğrulama anahtarı ve tutar", 6000)
        assert "BELGE-MD-7419" in sec["metin"] and len(sec["metin"]) <= 6000
        uzun_txt.write_text(uzun_govde + "\nEk satır\n", encoding="utf-8")
        p3 = belge_md.belge_hazirla(uzun_txt, ob_p)
        assert p3["onbellek"] is False
        # 2) CSV
        csv_p = td_p / "liste.csv"
        csv_p.write_text("Ad;Tutar\nAhmet Yılmaz;1500,50\n", encoding="utf-8")
        p_csv = belge_md.belge_hazirla(csv_p, ob_p)
        assert p_csv["durum"] == "ready" and "Ahmet Yılmaz" in Path(p_csv["md_yol"]).read_text(encoding="utf-8")
        # 3) Word .docx
        import zipfile as _zf
        docx_p = td_p / "dilekce.docx"
        with _zf.ZipFile(docx_p, "w") as z:
            z.writestr("word/document.xml", f'<w:document xmlns:w="{belge_md.W_NS}"><w:body><w:p><w:pPr><w:outlineLvl w:val="0"/></w:pPr><w:r><w:t>Dava Başlığı</w:t></w:r></w:p><w:tbl><w:tr><w:tc><w:p><w:r><w:t>Kalem</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>100 TL</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>')
        p_docx = belge_md.belge_hazirla(docx_p, ob_p)
        md_docx = Path(p_docx["md_yol"]).read_text(encoding="utf-8")
        assert p_docx["durum"] == "ready" and "# Dava Başlığı" in md_docx and "| Kalem | 100 TL |" in md_docx
        # 4) UYAP .udf (UTF-16 ofset + bold + tablo + .sgn uyarisi)
        udf_p = td_p / "uyap.udf"
        udf_metin = "Başlık Hücre1Hücre2"
        with _zf.ZipFile(udf_p, "w") as z:
            z.writestr("content.xml", f'<template><content>{udf_metin}</content><elements><paragraph><content startOffset="0" length="6" bold="true"/></paragraph><table><row><cell><paragraph><content startOffset="7" length="6"/></paragraph></cell><cell><paragraph><content startOffset="13" length="6"/></paragraph></cell></row></table></elements></template>')
            z.writestr("imza.sgn", b"sig")
        p_udf = belge_md.belge_hazirla(udf_p, ob_p)
        md_udf = Path(p_udf["md_yol"]).read_text(encoding="utf-8")
        assert p_udf["durum"] == "partial" and "**Başlık**" in md_udf and "| Hücre1 | Hücre2 |" in md_udf and any("imza" in u.lower() for u in p_udf["uyarilar"])
        # 5) Excel .xlsx (sharedStrings + formul + turkce bicim)
        xlsx_p = td_p / "hesap.xlsx"
        with _zf.ZipFile(xlsx_p, "w") as z:
            z.writestr("xl/workbook.xml", f'<workbook xmlns="{belge_md.S_NS}" xmlns:r="{belge_md.R_NS}"><sheets><sheet name="Gelir" sheetId="1" r:id="rId1"/></sheets></workbook>')
            z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
            z.writestr("xl/sharedStrings.xml", f'<sst xmlns="{belge_md.S_NS}"><si><t>Toplam</t></si></sst>')
            z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="{belge_md.S_NS}"><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1"><f>10+20</f><v>30</v></c></row></sheetData></worksheet>')
        p_xlsx = belge_md.belge_hazirla(xlsx_p, ob_p)
        md_xlsx = Path(p_xlsx["md_yol"]).read_text(encoding="utf-8")
        assert p_xlsx["durum"] == "ready" and "Toplam" in md_xlsx and "10+20" in md_xlsx
        # 6) PDF
        import fitz as _fitz
        pdf_p = td_p / "ornek.pdf"
        _doc = _fitz.open()
        _pg = _doc.new_page()
        _pg.insert_text((72, 72), "Konsey PDF test metni 2026.")
        _doc.save(str(pdf_p))
        _doc.close()
        p_pdf = belge_md.belge_hazirla(pdf_p, ob_p)
        assert p_pdf["durum"] == "ready" and "Konsey PDF test metni 2026" in Path(p_pdf["md_yol"]).read_text(encoding="utf-8")
        # 6b) Word-HTML UTF-16-LE .doc, yeniden adlandirilmis .docx (.doc), RTF ve cok paragrafli UDF paketleme
        doc_html_p = td_p / "dilekce_html.doc"
        doc_html = '<html xmlns:w="urn:schemas-microsoft-com:office:word"><head><style>body{font-family:Arial}</style></head><body><!--[if gte mso 9]><xml>gizli</xml><![endif]--><h1>SAVUNMA DİLEKÇESİ</h1><p>Müvekkil <b>şüpheli</b> hakkında beraat taleplidir.</p><table><tr><th>No</th><th>Delil</th></tr><tr><td>1</td><td>Bilirkişi</td></tr></table></body></html>'
        doc_html_p.write_bytes(doc_html.encode("utf-16"))
        p_doc_html = belge_md.belge_hazirla(doc_html_p, ob_p)
        md_doc_html = Path(p_doc_html["md_yol"]).read_text(encoding="utf-8")
        assert p_doc_html["durum"] == "ready" and "# SAVUNMA DİLEKÇESİ" in md_doc_html and "**şüpheli**" in md_doc_html and "| 1 | Bilirkişi |" in md_doc_html and "<style>" not in md_doc_html and "<html" not in md_doc_html
        doc_zip_p = td_p / "yeniden_ad.doc"
        shutil.copy(docx_p, doc_zip_p)
        p_doc_zip = belge_md.belge_hazirla(doc_zip_p, ob_p)
        assert p_doc_zip["durum"] == "ready" and "# Dava Başlığı" in Path(p_doc_zip["md_yol"]).read_text(encoding="utf-8")
        rtf_p = td_p / "not.rtf"
        rtf_p.write_bytes(b"{\\rtf1\\ansi\\ansicpg1254{\\fonttbl{\\f0 Times;}}\\pard\\'de\\'fc\\'fe\\'fcnceli savunma\\par}")
        p_rtf = belge_md.belge_hazirla(rtf_p, ob_p)
        assert p_rtf["durum"] in ("ready", "partial") and "savunma" in Path(p_rtf["md_yol"]).read_text(encoding="utf-8")
        udf_cok_p = td_p / "cok_paragraf.udf"
        paragraflar = [f"Paragraf {i}: kısa savunma cümlesi." for i in range(1, 21)]
        tam_udf_txt = "\n".join(paragraflar)
        ofset = 0
        el_xml = []
        for s in paragraflar:
            u16_len = len(s.encode("utf-16-le")) // 2
            el_xml.append(f'<paragraph><content startOffset="{ofset}" length="{u16_len}"/></paragraph>')
            ofset += u16_len + 1
        with _zf.ZipFile(udf_cok_p, "w") as z:
            z.writestr("content.xml", f"<template><content>{tam_udf_txt}</content><elements>{''.join(el_xml)}</elements></template>")
        p_udf_cok = belge_md.belge_hazirla(udf_cok_p, ob_p)
        assert p_udf_cok["durum"] == "ready" and p_udf_cok["bolum_sayisi"] == 1 and "Paragraf 20" in Path(p_udf_cok["md_yol"]).read_text(encoding="utf-8")
        # 7) Ikili dosya reddi + ekleri_md_birlestir md_cevir=True/False + belge_md_oku guvenligi
        bin_p = td_p / "bozuk.bin"
        bin_p.write_bytes(b"\x00\x01\x02\x03\xff\xfe")
        p_bin = belge_md.belge_hazirla(bin_p, ob_p)
        assert p_bin["durum"] == "unsupported"
        s_acik = belge_md.ekleri_md_birlestir("analiz", [{"yol": str(docx_p)}], ob_p, md_cevir=True)
        s_kapali = belge_md.ekleri_md_birlestir("analiz", [{"yol": str(docx_p)}], ob_p, md_cevir=False)
        assert "MD yolu:" in s_acik and "# Dava Başlığı" in s_acik and "MD yolu:" not in s_kapali
        gercek_onbellek = globals()["BELGE_ONBELLEK"]
        try:
            globals()["BELGE_ONBELLEK"] = ob_p
            okunan_md = belge_md_oku(p_docx["md_yol"])
            assert okunan_md["tamam"] and "# Dava Başlığı" in okunan_md["metin"]
            assert hata_mi(belge_md_oku, str(uzun_txt)) is not None
        finally:
            globals()["BELGE_ONBELLEK"] = gercek_onbellek
        # 8) Sohbet gorseli ayiklama (IMG PNG/JPEG, data URI, bozuk base64, Claude JSONL tool_result, - [GÖRSEL], yol guvenligi)
        import pymupdf as _fitz2
        _pix = _fitz2.Pixmap(_fitz2.csRGB, _fitz2.IRect(0, 0, 64, 64), 0)
        _pix.set_rect(_fitz2.IRect(0, 0, 64, 64), (20, 40, 60))
        _pix.set_rect(_fitz2.IRect(8, 8, 48, 48), (0, 220, 110))
        png_bytes = _pix.tobytes("png")
        jpg_bytes = _pix.tobytes("jpg")
        _pix = None
        png_b64 = base64.b64encode(png_bytes).decode()
        jpg_b64 = base64.b64encode(jpg_bytes).decode()
        gercek_gorsel_ob = globals()["GORSEL_ONBELLEK"]
        try:
            g_ob = td_p / "gorsel-onbellek"
            globals()["GORSEL_ONBELLEK"] = g_ob
            ev_png = _satir_olay_yap("IMG " + png_b64)
            assert ev_png["tur"] == "gorsel" and ev_png["url"].startswith("/api/gorsel?ad=")
            ad_png = ev_png["url"].split("ad=", 1)[1]
            assert (g_ob / ad_png).read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
            ev_jpg = _satir_olay_yap(jpg_b64)
            assert ev_jpg["tur"] == "gorsel" and ev_jpg["url"].endswith(".jpg")
            ev_data = _satir_olay_yap(f"data:image/png;base64,{png_b64}")
            assert ev_data["tur"] == "gorsel"
            ev_bozuk = _satir_olay_yap("IMG /9j/4AAQSkZJRg" + ("A" * 120))
            assert ev_bozuk["tur"] == "log" and "Görsel" in ev_bozuk["metin"] and "/9j/4AAQ" not in ev_bozuk["metin"]
            jsonl_satir = json.dumps({
                "type": "user", "timestamp": "2026-12-17T21:30:00Z",
                "message": {"content": [{"type": "tool_result", "content": [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": png_b64}}]}]}
            })
            ev_jsonl = olaylar([jsonl_satir], 10)
            assert any(x["tur"] == "gorsel" and x["url"].endswith(".png") for x in ev_jsonl)
            temp_png = td_p / "ornek_ek.png"
            temp_png.write_bytes(png_bytes)
            gs = _gorev_gorselleri(f"İncele\n\n=== EKLİ DOSYA VE KLASÖRLER ===\n- [GÖRSEL] {temp_png}")
            assert len(gs) == 1 and gs[0]["url"].startswith("/api/gorsel?ad=")
            assert not GORSEL_AD_RE.match("../secret.png") and not GORSEL_AD_RE.match("a/b.png") and not GORSEL_AD_RE.match("abcd1234abcd1234.txt")
        finally:
            globals()["GORSEL_ONBELLEK"] = gercek_gorsel_ob
    # panelden sunucu yeniden başlatma: test sunucusu 'sunucu' değil, bu yüzden gerçekten yeniden başlatılmaz; devam mantığı sahte mesaj_gonder ile
    assert hata_mi(yeniden_baslat) and "yeniden başlatılamaz" in (hata_mi(yeniden_baslat) or "")
    assert yeniden_yarim_kalanlar() == [] or isinstance(yeniden_yarim_kalanlar(), list)
    with tempfile.TemporaryDirectory() as td_y:
        yeniden_eski, mesaj_eski, env_eski = globals()["YENIDEN"], globals()["mesaj_gonder"], os.environ.get("KONSEY_ONCEKI_PID")
        cagrilar = []
        try:
            globals()["YENIDEN"] = Path(td_y) / "yeniden-baslat.json"
            globals()["mesaj_gonder"] = lambda i, m, *a, **k: cagrilar.append((i, m))
            iz_eski = globals()["sunucu_iz"]; globals()["sunucu_iz"] = lambda *_: None  # test, gerçek sunucu-iz.log'a yazmasın
            os.environ["KONSEY_ONCEKI_PID"] = "4242"
            time_eski = time.sleep; globals()["time"].sleep = lambda *_: None
            try:
                YENIDEN.write_text(json.dumps({"zaman": time.time(), "eski_pid": 9999, "oturumlar": ["a1"]}))
                yeniden_devam()  # başka sunucunun notu: uygulanmaz ama silinir
                assert cagrilar == [] and not YENIDEN.exists()
                YENIDEN.write_text(json.dumps({"zaman": time.time() - 3600, "eski_pid": 4242, "oturumlar": ["a1"]}))
                yeniden_devam()  # bayat not: uygulanmaz
                assert cagrilar == [] and not YENIDEN.exists()
                YENIDEN.write_text(json.dumps({"zaman": time.time(), "eski_pid": 4242, "oturumlar": ["a1", "b2"]}))
                yeniden_devam()
                assert [c[0] for c in cagrilar] == ["s:a1", "s:b2"] and YENIDEN_DEVAM_MESAJI in cagrilar[0][1] and not YENIDEN.exists()
                yeniden_devam()  # not yok: sessizce döner
            finally:
                globals()["time"].sleep = time_eski
        finally:
            globals()["YENIDEN"], globals()["mesaj_gonder"] = yeniden_eski, mesaj_eski
            globals()["sunucu_iz"] = iz_eski
            if env_eski is None:
                os.environ.pop("KONSEY_ONCEKI_PID", None)
            else:
                os.environ["KONSEY_ONCEKI_PID"] = env_eski
    # --- P0 regresyon: SKILL-01, MCP-01, TAKIM-05, İZİN-01/02/03 (geçici dizinler/monkeypatch; gerçek ~/.claude, ~/.gemini dokunulmaz) ---
    with tempfile.TemporaryDirectory() as td_s:
        ts = Path(td_s).resolve()
        eski_sk, eski_kok = globals()["SKILL_HEDEFLER"], globals()["KORUMALI_CANLI_SKILL_KOK"]
        try:
            globals()["SKILL_HEDEFLER"] = {"claude": ts / "c", "codex": ts / "x", "agy": ts / "a"}
            globals()["KORUMALI_CANLI_SKILL_KOK"] = ts / "c" / "konsey"
            for h, kk in SKILL_HEDEFLER.items():
                for sk in ("konsey", "foo"):
                    (kk / sk).mkdir(parents=True)
                    (kk / sk / "SKILL.md").write_text("---\nname: " + sk + "\ndescription: d\n---\ngovde", encoding="utf-8")
            assert _korumali_skill_yolu_mu(ts / "c" / "konsey") and _korumali_skill_yolu_mu(ts / "c" / "konsey" / "scripts") and _korumali_skill_yolu_mu(ts / "c")
            assert not _korumali_skill_yolu_mu(ts / "c" / "foo") and _korumali_skill_yolu_mu(Path(__file__).resolve().parent)
            if os.name == "nt":
                assert _korumali_skill_yolu_mu(str(ts / "c" / "konsey").upper())
            assert "korumalı" in (hata_mi(skill_sil, "konsey", ["claude"]) or "") and (ts / "c" / "konsey" / "SKILL.md").exists()
            assert "korumalı" in (hata_mi(skill_esitle, "konsey", "codex", ["claude"]) or "") and "govde" in (ts / "c" / "konsey" / "SKILL.md").read_text(encoding="utf-8")
            assert "korumalı" in (hata_mi(skill_kaydet, "konsey", "d", "yeni", ["claude"]) or "") and "yeni" not in (ts / "c" / "konsey" / "SKILL.md").read_text(encoding="utf-8")
            kayit = {s["ad"]: s for s in skiller_matris_getir()}
            assert kayit["konsey"]["korumali"] is True and kayit["foo"]["korumali"] is False
            skill_sil("foo", ["codex"])
            assert not (ts / "x" / "foo").exists() and (ts / "c" / "foo").exists()
        finally:
            globals()["SKILL_HEDEFLER"], globals()["KORUMALI_CANLI_SKILL_KOK"] = eski_sk, eski_kok
    # MCP-01: STARTTLS başarısızsa login ASLA çağrılmaz
    imap_cagri, imap_eski = [], imaplib.IMAP4

    class SahteIMAP(imaplib.IMAP4):
        sonuc = ("NO", [b"x"])

        def __init__(self, *a, **k):
            pass

        def starttls(self, **k):
            if isinstance(self.sonuc, Exception):
                raise self.sonuc
            return self.sonuc

        def login(self, *a):
            imap_cagri.append("login")

        def shutdown(self):
            imap_cagri.append("kapat")

        def logout(self):
            imap_cagri.append("logout")
    try:
        imaplib.IMAP4 = SahteIMAP
        imap_d = {"eposta": "a@b.c", "imap_host": "imap.invalid", "imap_port": 143, "imap_ssl": False, "parola": "x"}
        for sn in (("NO", [b"x"]), OSError("tls yok")):
            SahteIMAP.sonuc = sn
            assert "STARTTLS başarısız" in (hata_mi(imap_test_et, imap_d) or "") and "login" not in imap_cagri, imap_cagri
    finally:
        imaplib.IMAP4 = imap_eski
    # TAKIM-05: salt_oku meta'da kalıcı, devam_et'te korunur, --salt-oku ile başlar
    with tempfile.TemporaryDirectory() as td_t:
        popen_eski, kosular, popenler = subprocess.Popen, [], []
        kb_eski, ky_eski = globals()["konsey_baslat"], globals()["kayit_bul"]
        globals()["subprocess"].Popen = lambda cmd, **k: popenler.append(cmd) or type("P", (), {"pid": 1})()
        try:
            r1 = _kos_baslat("t", "g", "codex", "m", td_t, rol="ana", oturum="", salt_oku=True)
            kosular.append(r1["id"])
            assert json.loads(oku_atomik(RUNS / r1["id"] / "meta.json"))["salt_oku"] is True and "--salt-oku" in popenler[-1]
            assert kayit_bul(r1["id"])["salt_oku"] is True
            r2 = devam_et(r1["id"], "codex", "m")
            kosular.append(r2["id"])
            assert json.loads(oku_atomik(RUNS / r2["id"] / "meta.json"))["salt_oku"] is True and "--salt-oku" in popenler[-1]
            r3 = _kos_baslat("t", "g", "codex", "m", td_t, rol="ana")
            kosular.append(r3["id"])
            assert json.loads(oku_atomik(RUNS / r3["id"] / "meta.json"))["salt_oku"] is False and "--salt-oku" not in popenler[-1]
            # takip mesajı da salt okunur kalır; yazabilen kart yazabilir kalır
            for ilk, beklenen in ((r1["id"], True), (r3["id"], False)):
                r4 = mesaj_gonder(ilk, "bir de şuna bak")
                kosular.append(r4["id"])
                m4 = json.loads(oku_atomik(RUNS / r4["id"] / "meta.json"))
                assert m4["salt_oku"] is beklenen and ("--salt-oku" in popenler[-1]) is beklenen and ("SALT-OKUNUR" in m4["gorev"]) is beklenen, m4
                assert _asil_gorev(m4["gorev"]) == "g" and _tur_mesaji(m4["gorev"]) == "bir de şuna bak", m4["gorev"]
            # Claude yolu: tek_baslat(salt_oku) → mod=danisma + giris.salt_oku; devam_et korur
            cagri_k = []
            globals()["konsey_baslat"] = lambda g, mod, kl, **k: cagri_k.append((mod, k)) or "sid-t"
            tek_baslat("g", "claude", "sonnet", td_t, salt_oku=True)
            devam_et_k = {"salt_oku": True, "olaylar": [], "arac": "claude", "model": "x", "cwd": td_t, "gorev": "g", "uye": "k", "oturum": "o"}
            globals()["kayit_bul"] = lambda i: devam_et_k
            devam_et("s:a", "claude", "sonnet")
            assert [(m, k.get("salt_oku")) for m, k in cagri_k] == [("danisma", True), ("danisma", True)]
        finally:
            globals()["subprocess"].Popen = popen_eski
            globals()["konsey_baslat"], globals()["kayit_bul"] = kb_eski, ky_eski
            for rid in kosular:
                shutil.rmtree(RUNS / rid, ignore_errors=True)
    # İZİN-01 / İZİN-02
    sahte2 = RUNS / "selfcheck-izin2"
    sahte2.mkdir(parents=True, exist_ok=True)
    eski_ekle, eski_geri, eski_devam = globals()["agy_kalici_izin_ekle"], globals()["agy_kalici_izin_geri_al"], globals()["devam_et"]
    try:
        with tempfile.TemporaryDirectory() as td_i:
            ayar = Path(td_i) / "settings.json"
            meta_a = {"id": "selfcheck-izin2", "uye": "t", "rol": "yan", "arac": "agy", "model": "m", "efor": "", "gorev": "g", "cwd": td_i,
                      "oturum": "", "basla": time.time(), "durum": "hata", "izin_dogrulandi": False,
                      "izin_bekleyen": [{"kural": r"read_file(C:\baska)", "tur": "read_file", "hedef": r"C:\baska"}]}
            for ek in ({}, {"agy_konusma_id": "k"}, {"izin_dogrulandi": True}):
                yaz_atomik(sahte2 / "meta.json", json.dumps({**meta_a, **ek}))
                assert "doğrulanamadığı" in (hata_mi(izin_ver, "selfcheck-izin2", [0]) or ""), ek
            assert not json.loads(oku_atomik(sahte2 / "meta.json")).get("izin_verildi")
            # bozuk settings.json: hata, dosya aynen kalır
            ayar.write_text("{bozuk", encoding="utf-8")
            assert "bozuk JSON" in (hata_mi(agy_kalici_izin_ekle, [r"read_file(C:\baska)"], ayar) or "") and ayar.read_text(encoding="utf-8") == "{bozuk"
            ayar.write_text("[]", encoding="utf-8")
            assert hata_mi(agy_kalici_izin_ekle, ["command(git)"], ayar) and ayar.read_text(encoding="utf-8") == "[]"
            # geçerli dosya: yedek alınır
            eski_metin = json.dumps({"model": "M", "permissions": {"allow": ["command(git)"]}})
            ayar.write_text(eski_metin, encoding="utf-8")
            assert agy_kalici_izin_ekle([r"read_file(C:\baska)"], ayar) == [r"read_file(C:\baska)"]
            assert ayar.with_suffix(".json.bak").read_text(encoding="utf-8") == eski_metin
            agy_kalici_izin_geri_al([r"read_file(C:\baska)"], ayar)
            assert json.loads(ayar.read_text(encoding="utf-8")) == json.loads(eski_metin)
            # izin_ver: devam_et patlarsa eklenen kalıcı kural geri alınır
            globals()["agy_kalici_izin_ekle"] = lambda k, yol=None: eski_ekle(k, ayar)
            globals()["agy_kalici_izin_geri_al"] = lambda k, yol=None: eski_geri(k, ayar)

            def patlayan(*a, **k):
                raise RuntimeError("devam patladı")
            globals()["devam_et"] = patlayan
            yaz_atomik(sahte2 / "meta.json", json.dumps({**meta_a, "izin_dogrulandi": True, "agy_konusma_id": "k"}))
            try:
                izin_ver("selfcheck-izin2", [0], True)
                raise SystemExit("devam_et patlayınca izin_ver hata vermedi")
            except RuntimeError:
                pass
            assert json.loads(ayar.read_text(encoding="utf-8")) == json.loads(eski_metin)
            assert not json.loads(oku_atomik(sahte2 / "meta.json")).get("izin_verildi")
    finally:
        globals()["agy_kalici_izin_ekle"], globals()["agy_kalici_izin_geri_al"], globals()["devam_et"] = eski_ekle, eski_geri, eski_devam
        shutil.rmtree(sahte2, ignore_errors=True)
    # İZİN-03: hassas GET anahtarsız 403, anahtarlı 200; yanlış Origin'li POST 403
    srv3 = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv3.serve_forever, daemon=True).start()
    ac3 = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def kod3(yol, anahtar=True, govde=None, **ek):
        h = {"Content-Type": "application/json", **({"X-Konsey": token()} if anahtar else {}), **ek}
        try:
            with ac3.open(urllib.request.Request(f"http://127.0.0.1:{srv3.server_address[1]}{yol}", data=govde, headers=h), timeout=30) as y:
                return y.status
        except urllib.error.HTTPError as e3:
            return e3.code
    try:
        for yol_g in ("/api/durum", "/api/mcpler", "/api/skiller", "/api/anahtarlar", "/api/imap-ayar"):
            assert kod3(yol_g, False) == 403 and kod3(yol_g) == 200, yol_g
        with patch.dict(globals(), baslatilanlar=lambda: (_ for _ in ()).throw(PermissionError(13, "kilitli"))):
            assert kod3("/api/durum") == 503  # kart dosyası okunamıyor: servis kapalı sanılmasın
        assert kod3("/api/sunucu", False) == 200 and kod3("/", False) == 200
        assert kod3("/api/takim", True, b"{}", Origin="http://evil.example") == 403
    finally:
        srv3.shutdown()
    # --- Dalga 1 P1/P2 regresyon: MCP-03..08, SKILL-02..07, TERM-01/04/05/06/08 (geçici dizin + monkeypatch; gerçek ~/.claude, ~/.codex, ~/.konsey dokunulmaz) ---
    from unittest.mock import patch

    def hm(f, *a, **k):
        try:
            f(*a, **k)
        except (AssertionError, ValueError) as e_:
            return str(e_) or "?"
        return None

    with tempfile.TemporaryDirectory() as td_w:
        tw = Path(td_w).resolve()
        proje, diger = tw / "proje", tw / "diger"
        proje.mkdir()
        diger.mkdir()
        cj = tw / "claude.json"
        cj.write_text(json.dumps({
            "mcpServers": {"x": {"type": "http", "url": "https://u.example/mcp?token=abc123&q=1"}},
            "projects": {str(proje).replace("\\", "/"): {"mcpServers": {
                "x": {"type": "stdio", "command": "node", "args": ["s.js", "--password=hunter2"]},
                "py": {"type": "stdio", "command": "node", "args": ["p.js"]}}}}}), encoding="utf-8")
        cagri = []

        def sahte_cmd(cmd, sure=30, cwd=None):
            cagri.append((list(cmd), cwd))
            return True, "ok"

        def takim_sahte(klasor):
            return lambda: {"aktif": "t", "klasor": str(klasor), "takimlar": {"t": {"uyeler": [
                {"ad": "u", "rol": "yan", "arac": "claude", "model": "m"}]}}}
        # MCP-03 / MCP-06: aynı adlı kullanıcı+proje kaydı ayrışır; başka projenin MCP'si matrise sızmaz
        with patch.dict(globals(), {"_claude_json_yolu": lambda: cj, "_agy_mcpler": lambda yenile=False: [], "_komut_calistir": sahte_cmd,
                                    "cli_bul": lambda a: a, "takim_oku": takim_sahte(diger)}):
            mv = mcpler_getir()
            cx = [m for m in mv["mcpler"] if m["arac"] == "claude" and m["ad"] == "x"]
            assert sorted(m["kapsam_tur"] for m in cx) == ["kullanici", "proje"], cx
            pr, kl = next(m for m in cx if m["kapsam_tur"] == "proje"), next(m for m in cx if m["kapsam_tur"] == "kullanici")
            assert pr["proje_yolu"] and kl["proje_yolu"] == "" and kl["durum_kod"] == "etkin" and kl["proje_uyumlu"] is True
            assert pr["proje_uyumlu"] is False and "py" not in mv["motorlar"]["claude"] and "x" in mv["motorlar"]["claude"]
            assert "hunter2" not in pr["hedef"] and "--password=***" in pr["hedef"]  # MCP-08
            assert "abc123" not in kl["hedef"] and "token=***" in kl["hedef"] and "q=1" in kl["hedef"]
            with patch.dict(globals(), {"takim_oku": takim_sahte(proje)}):
                assert "py" in mcpler_getir()["motorlar"]["claude"]
            cagri.clear()
            mcp_sil("x", "claude", "proje", str(proje))
            assert cagri == [(["claude", "mcp", "remove", "-s", "local", "x"], str(proje))], cagri
            cagri.clear()
            mcp_sil("x", "claude", "kullanici")
            mcp_sil("x", "claude")
            assert cagri == [(["claude", "mcp", "remove", "-s", "user", "x"], None)] * 2, cagri
            cagri.clear()
            assert "proje klasörü" in (hm(mcp_sil, "x", "claude", "proje", str(tw / "yok")) or "") and cagri == []  # kullanıcı kapsamına ASLA düşmez
            assert "proje klasörü" in (hm(mcp_sil, "x", "claude", "proje", "") or "") and cagri == []

        # proje silme: CLI başarısız olursa yalnız .claude.json proje girişi temizlenir, kullanıcı kaydı kalır
        def cli_basarisiz(cmd, sure=30, cwd=None):
            cagri.append((list(cmd), cwd))
            return False, "olmadı"
        with patch.dict(globals(), {"_claude_json_yolu": lambda: cj, "_agy_mcpler": lambda yenile=False: [], "_komut_calistir": cli_basarisiz,
                                    "cli_bul": lambda a: a, "takim_oku": takim_sahte(diger)}):
            cagri.clear()
            mcp_sil("py", "claude", "proje", str(proje))
            kd_ = json.loads(cj.read_text(encoding="utf-8"))
            assert "py" not in next(iter(kd_["projects"].values()))["mcpServers"] and "x" in kd_["mcpServers"] and "x" in next(iter(kd_["projects"].values()))["mcpServers"]
            assert all("user" not in c[0] for c in cagri), cagri

        # aç/kapat: Claude kaydı kapanınca gizli değerleriyle saklanır, açılınca aynen döner; CLI başarısızsa hiçbir şey kaybolmaz
        cd2, mp = tw / "claude2.json", tw / "mcp-pasif.json"
        kayit = {"type": "stdio", "command": "node", "args": ["k.js"], "env": {"API_KEY": "gizli-deger"}}
        cd2.write_text(json.dumps({"mcpServers": {"k": kayit, "z": {"type": "http", "url": "https://z.example"}}}), encoding="utf-8")
        cli_calisir = [True]

        def claude_cmd(cmd, sure=30, cwd=None):
            if not cli_calisir[0]:
                return False, "olmadı gizli-deger"
            d_ = json.loads(cd2.read_text(encoding="utf-8"))
            if cmd[2] == "remove":
                d_["mcpServers"].pop(cmd[-1], None)
            else:
                d_["mcpServers"][cmd[-2]] = json.loads(cmd[-1])
            cd2.write_text(json.dumps(d_), encoding="utf-8")
            return True, "ok"
        acik = lambda: json.loads(cd2.read_text(encoding="utf-8"))["mcpServers"]
        with patch.dict(globals(), {"_claude_json_yolu": lambda: cd2, "_mcp_pasif_yolu": lambda: mp, "_agy_mcpler": lambda yenile=False: [],
                                    "_komut_calistir": claude_cmd, "cli_bul": lambda a: a, "takim_oku": takim_sahte(diger)}):
            cli_calisir[0] = False
            assert "hâlâ açık" in (hm(mcp_durum, "k", "claude", False) or "") and acik()["k"] == kayit and _mcp_pasif_oku() == {}
            cli_calisir[0] = True
            r_ = mcp_durum("k", "claude", False)
            satir_ = [m for m in r_["mcpler"] if m["ad"] == "k" and m["arac"] == "claude"]
            assert "k" not in acik() and _mcp_pasif_oku() == {"k": kayit} and [m["durum"] for m in satir_] == ["kapalı"] and "k" not in r_["motorlar"]["claude"]
            assert "gizli-deger" not in json.dumps(r_)
            cli_calisir[0] = False
            h_ = hm(mcp_durum, "k", "claude", True) or ""
            assert "kopya duruyor" in h_ and "gizli-deger" not in h_ and _mcp_pasif_oku() == {"k": kayit}
            cli_calisir[0] = True
            mcp_durum("k", "claude", True)
            assert acik()["k"] == kayit and _mcp_pasif_oku() == {}
            mcp_durum("z", "claude", False)
            mcp_sil("z", "claude", "pasif")
            assert _mcp_pasif_oku() == {} and "k" in acik() and hm(mcp_sil, "k", "claude", "pasif") and "k" in acik()  # etkin kayda dokunmaz
            mp.write_text("{bozuk", encoding="utf-8")
            assert hm(mcp_durum, "k", "claude", False) and "k" in acik() and mp.read_text(encoding="utf-8") == "{bozuk"  # bozuk dosyanın üstüne yazılmaz

        # MCP-05: CODEX_HOME + TOML başlık doğrulaması
        ch = tw / "codex_home"
        ch.mkdir()
        cfgx = ch / "config.toml"
        with patch.dict(os.environ, {"CODEX_HOME": str(ch)}):
            assert _codex_config_yolu() == cfgx
            assert "bulunamadı" in (hm(_codex_http_baslik_yaz, "a", {"X-K": "1"}) or "")  # dosya yok → sessiz dönüş yok
            cfgx.write_text('model = "m"\n', encoding="utf-8")
            assert "bölümü yok" in (hm(_codex_http_baslik_yaz, "a", {"X-K": "1"}) or "") and cfgx.read_text(encoding="utf-8") == 'model = "m"\n'
            orijinal = 'model = "m"\n\n[mcp_servers.a]\nurl = "https://old.example/mcp"\nhttp_headers = { "X-Old" = "eskisir" }\n'
            cfgx.write_text(orijinal, encoding="utf-8")
            _codex_http_baslik_yaz("a", {"X-K": "1"})
            _codex_http_baslik_yaz("a", {"X-K": "2", "X-Y": "z"})
            t_ = tomllib.loads(cfgx.read_text(encoding="utf-8"))["mcp_servers"]["a"]
            assert t_["http_headers"] == {"X-K": "2", "X-Y": "z"} and t_["url"] == "https://old.example/mcp" and cfgx.read_text(encoding="utf-8").count("http_headers") == 1
            _codex_http_baslik_yaz("a", {})  # başlık yoksa dokunmaz
            # aç/kapat: yalnız enabled satırı değişir, komşu bölüm ve alt tablo korunur
            ck_ = '# not\nmodel = "m"\n\n[mcp_servers.a]\ncommand = "x"\n\n[mcp_servers.a.env]\nK = "1"\n\n[mcp_servers."b"]\nenabled = true\ncommand = "y"\n'
            cfgx.write_text(ck_, encoding="utf-8")
            _codex_mcp_durum("a", False)
            _codex_mcp_durum("b", False)
            t_ = tomllib.loads(cfgx.read_text(encoding="utf-8"))["mcp_servers"]
            assert t_ == {"a": {"enabled": False, "command": "x", "env": {"K": "1"}}, "b": {"enabled": False, "command": "y"}} and "# not" in cfgx.read_text(encoding="utf-8")
            _codex_mcp_durum("a", True)
            assert tomllib.loads(cfgx.read_text(encoding="utf-8"))["mcp_servers"]["a"]["enabled"] is True and hm(_codex_mcp_durum, "yok", False)
            # MCP-04: codex güncellemesi başarısız olursa önceki yapılandırma geri yüklenir; claude başarılı → kısmi
            cfgx.write_text(orijinal, encoding="utf-8")

            def sahte_codex(cmd, sure=30, cwd=None):
                if cmd[0] == "codex" and cmd[1:3] == ["mcp", "remove"]:
                    cfgx.write_text('model = "m"\n', encoding="utf-8")  # CLI kaydı siler
                return True, "ok"  # codex add 'başarılı' ama [mcp_servers.a] oluşmaz → başlık yazımı hata verir
            with patch.dict(globals(), {"_claude_json_yolu": lambda: cj, "_agy_mcpler": lambda yenile=False: [], "_komut_calistir": sahte_codex,
                                        "cli_bul": lambda a: a, "takim_oku": takim_sahte(diger)}):
                r_ = mcp_ekle("a", ["claude", "codex"], "http", "https://new.example/mcp", headers={"X-K": "yeni"})
                assert r_["tamam"] is False and r_["kismi"] is True and r_["sonuclar"]["claude"]["tamam"] is True
                assert r_["sonuclar"]["codex"]["tamam"] is False and r_["sonuclar"]["codex"]["onceki_geri_yuklendi"] is True, r_["sonuclar"]
                assert cfgx.read_text(encoding="utf-8") == orijinal
                assert hm(mcp_ekle, "a", ["codex"], "http", "https://new.example/mcp", headers={"X-K": "yeni"})  # hiçbiri başarılı değil → hata
                assert cfgx.read_text(encoding="utf-8") == orijinal  # tek CLI de aynı davranış: önceki config geri geldi

        # MCP-08: URL/argüman maskeleme + DPAPI gidiş-dönüş + imap.json'da şifreli parola
        mh = _mcp_hedef({"url": "https://h.example/mcp?apikey=A1&consumer_key=B2&secret=C3&auth=D4&password=E5&key=F6&ok=7"})
        assert all(v not in mh for v in ("A1", "B2", "C3", "D4", "E5", "F6")) and "ok=7" in mh, mh
        sh = _mcp_hedef({"command": "node", "args": ["a.js", "--password=hunter2", "-H", "Authorization: Bearer abc.def.ghi", "--token", "tok123", "--api-key", "sk-ABCDEFGHIJKLMNOPQRSTUV"]})
        assert not any(v in sh for v in ("hunter2", "abc.def.ghi", "tok123", "sk-ABCDEFGH")) and "a.js" in sh, sh
        assert _dpapi_coz("eski-duz-parola") == "eski-duz-parola"
        imd = tw / "imap.json"
        with patch.dict(globals(), {"IMAP_DOSYA": imd}):
            imd.write_text(json.dumps({"aktif": "v", "hesaplar": {"v": {"eposta": "a@b.c", "parola": "eskiduz"}}}), encoding="utf-8")
            assert imap_oku()["hesaplar"]["v"]["parola"] == "eskiduz"  # eski düz metin okunur
            if os.name == "nt":
                sifreli = _dpapi_sifrele("p@rola ğüş 123")
                assert sifreli.startswith("dpapi:") and "p@rola" not in sifreli and _dpapi_coz(sifreli) == "p@rola ğüş 123"
                imap_yaz(imap_oku())  # yeniden yazınca şifrelenir
                ham = imd.read_text(encoding="utf-8")
                assert "eskiduz" not in ham and '"dpapi:' in ham and imap_oku()["hesaplar"]["v"]["parola"] == "eskiduz"
        # MCP-07: imap_kaldir kısmi başarısızlığı raporlar
        imap_kayit = {"ad": "imap-mail", "arac": "codex", "hedef": "python imap_mcp.py", "durum": "etkin", "kapsam": "kullanıcı", "kapsam_tur": "kullanici", "proje_yolu": "", "proje_uyumlu": True}

        def sil_hata(*a, **k):
            raise AssertionError("silinemedi!")
        with patch.dict(globals(), {"mcpler_getir": lambda yenile=False: {"mcpler": [imap_kayit]}, "mcp_sil": sil_hata}):
            ik = imap_kaldir()
            assert ik["tamam"] is False and ik["kalanlar"] == ["codex:imap-mail"] and "uyari" in ik and ik["cli_sonuclari"]["codex"]["tamam"] is False and ik["kimlik_silindi"] is False

    # SKILL-02/03/05/06/07
    with tempfile.TemporaryDirectory() as td_k:
        tk_ = Path(td_k).resolve()
        hed = {"claude": tk_ / "c", "codex": tk_ / "x", "agy": tk_ / "a"}
        png = b"\x89PNG\r\n\x1a\n\x00\x00\xff\xfe\x80"
        with patch.dict(globals(), {"SKILL_HEDEFLER": hed, "SKILL_YEDEK": tk_ / "yedek", "KORUMALI_CANLI_SKILL_KOK": tk_ / "c" / "konsey"}):
            assert SKILL_KAYNAKLAR["gemini_config"]["salt_oku"] is True and not SKILL_KAYNAKLAR["gemini_config"]["yazilabilir"]
            assert all(SKILL_KAYNAKLAR[k]["yazilabilir"] and not SKILL_KAYNAKLAR[k]["salt_oku"] for k in ("claude", "codex", "agy"))
            assert {s_["kaynak_id"] for s_ in skiller_getir()} <= {"claude", "codex", "agy", "gemini_config"}
            for h_, kk_ in hed.items():
                d_ = kk_ / "sk"
                for alt in ("assets", "scripts", "references"):
                    (d_ / alt).mkdir(parents=True)
                (d_ / "SKILL.md").write_bytes(b"---\nname: sk\ndescription: test\n---\ngovde\n")
                (d_ / "assets" / "logo.png").write_bytes(png)
                (d_ / "scripts" / "a.py").write_bytes(b"print(1)\n")
                (d_ / "references" / "bad.txt").write_bytes(b"\xff\xfe\x80abc")
            mt = {k_["ad"]: k_ for k_ in skiller_matris_getir()}["sk"]
            assert mt["senkron"] is True and mt["fark_ozeti"] == {"farkli": [], "eksik": [], "fazla": []}
            ek = {e_["yol"]: e_ for e_ in mt["ek_dosyalar"]}
            assert ek["assets/logo.png"]["ikili"] is True and "icerik" not in ek["assets/logo.png"] and ek["assets/logo.png"]["sha256"] == hashlib.sha256(png).hexdigest()
            assert ek["references/bad.txt"]["ikili"] is True and "icerik" not in ek["references/bad.txt"]  # geçersiz UTF-8: bozuk 'replace' metni üretilmez
            assert ek["scripts/a.py"]["ikili"] is False and ek["scripts/a.py"]["icerik"] == "print(1)\n"
            # SKILL-02: ikili ek metin olarak ezilmez; metin ek bayt düzeyinde yazılır
            skill_kaydet("sk", "Açıklama: gerektiğinde kullan, test amaçlı skill.", "# B\n\n- adım\n\nkurallar", ["claude"],
                         [{"yol": "assets/logo.png", "ikili": True, "icerik": "BOZUK"}, {"yol": "scripts/a.py", "ikili": False, "icerik": "print(2)\nçğ\n"}])
            assert (hed["claude"] / "sk" / "assets" / "logo.png").read_bytes() == png
            assert (hed["claude"] / "sk" / "scripts" / "a.py").read_bytes() == "print(2)\nçğ\n".encode("utf-8")
            mt = {k_["ad"]: k_ for k_ in skiller_matris_getir()}["sk"]
            assert mt["senkron"] is False and "codex:scripts/a.py" in mt["fark_ozeti"]["farkli"] and set(mt["kopyalar"]) == {"claude", "codex", "agy"}
            # SKILL-03: yalnız scripts/ farkı (SKILL.md aynı) senkron=False; birebir=False fazlayı bırakır, birebir=True yedekleyip siler
            skill_esitle("sk", "claude", ["codex", "agy"])
            assert {k_["ad"]: k_ for k_ in skiller_matris_getir()}["sk"]["senkron"] is True
            (hed["codex"] / "sk" / "scripts" / "run.py").write_bytes(b"x = 1\n")
            mt = {k_["ad"]: k_ for k_ in skiller_matris_getir()}["sk"]
            assert mt["senkron"] is False and mt["fark_ozeti"]["fazla"] == ["codex:scripts/run.py"] and mt["fark_ozeti"]["farkli"] == []
            skill_esitle("sk", "claude", ["codex"])
            assert (hed["codex"] / "sk" / "scripts" / "run.py").exists()
            r_ = skill_esitle("sk", "claude", ["codex"], birebir=True)
            assert not (hed["codex"] / "sk" / "scripts" / "run.py").exists() and r_["silinen"] == 1
            assert any(tk_.joinpath("yedek").rglob("run.py")) and {k_["ad"]: k_ for k_ in skiller_matris_getir()}["sk"]["senkron"] is True
            # SKILL-05: eksik skill hata; uzun skill kesildiği ve tam yolu belirtilir
            assert "Seçilen skill bulunamadı: yok-boyle" in (hm(skill_birlestir, "görev", "yok-boyle") or "")
            assert skill_birlestir("görev", "") == "görev"
            kisa = skill_birlestir("görev", "sk")
            assert "AKTİF SKILL: sk" in kisa and "kesildi" not in kisa
            (hed["claude"] / "sk" / "SKILL.md").write_bytes(b"---\nname: sk\ndescription: test\n---\n" + b"y" * 20000)
            uzun = skill_birlestir("görev", "sk")
            assert "kesildi: True" in uzun and str(hed["claude"] / "sk" / "SKILL.md") in uzun and len(uzun) < 14000
        # SKILL-06: konsey_baslat ve tek_baslat aynı 28K bütçeyi kullanır
        assert TOPLAM_ISTEM_SINIR == 28000
        with patch.dict(globals(), {"cli_bul": lambda a: None}):
            onek = len(_konsey_istem_oneki("is", str(tk_)))
            assert "claude komutu bulunamadı" in (hm(konsey_baslat, "a" * 25000, "is", str(tk_)) or "")  # eski 20000 sınırına takılmaz
            assert "claude komutu bulunamadı" in (hm(konsey_baslat, "a" * (TOPLAM_ISTEM_SINIR - onek), "is", str(tk_)) or "")
            assert "çok uzun" in (hm(konsey_baslat, "a" * (TOPLAM_ISTEM_SINIR - onek + 1), "is", str(tk_)) or "")
            assert "claude komutu bulunamadı" in (hm(konsey_baslat, "a" * TOPLAM_ISTEM_SINIR, "is", str(tk_), ham_istem=True) or "")
            assert "çok uzun" in (hm(konsey_baslat, "a" * (TOPLAM_ISTEM_SINIR + 1), "is", str(tk_), ham_istem=True) or "")
            assert "claude komutu bulunamadı" in (hm(tek_baslat, "a" * TOPLAM_ISTEM_SINIR, "claude", "sonnet", str(tk_)) or "")
            assert "çok uzun" in (hm(tek_baslat, "a" * (TOPLAM_ISTEM_SINIR + 1), "claude", "sonnet", str(tk_)) or "")

    # TERM-04/05/06/08/01
    with tempfile.TemporaryDirectory() as td_t2:
        tt = Path(td_t2).resolve()
        yok = str(tt / "olmayan-klasor")
        assert "Çalışma klasörü bulunamadı" in (hm(terminal_calistir, "echo x", yok) or "")  # sessizce başka klasörde çalışmaz
        assert "Çalışma klasörü bulunamadı" in (hm(gercek_terminal_ac, "powershell", yok) or "")
        assert os.path.isdir(_cwd_opsiyonel_veya_hata("")) and os.path.isdir(_cwd_opsiyonel_veya_hata(None)) and _cwd_opsiyonel_veya_hata(str(tt)) == str(tt)
        # TERM-05: varsayılan yalnız meta; tam komut yalnız KONSEY_TERMINAL_TAM_LOG=1 ve maskeli
        tlog = tt / "terminal.log"
        with patch.dict(globals(), {"TERMINAL_LOG": tlog}):
            with patch.dict(os.environ):
                os.environ.pop("KONSEY_TERMINAL_TAM_LOG", None)
                terminal_calistir("Write-Output merhaba-dunya --password=hunter2", str(tt))
                kayit_ = json.loads(tlog.read_text(encoding="utf-8").splitlines()[-1])
                assert set(kayit_) == {"ts", "cwd", "program", "sure", "kod"} and kayit_["program"] == "Write-Output" and kayit_["cwd"] == str(tt) and kayit_["kod"] == 0
                assert "hunter2" not in tlog.read_text(encoding="utf-8") and "merhaba" not in tlog.read_text(encoding="utf-8")
                os.environ["KONSEY_TERMINAL_TAM_LOG"] = "1"
                terminal_calistir("Write-Output merhaba-dunya --password=hunter2 -H 'Authorization: Bearer abc.def.ghi'", str(tt))
                kayit_ = json.loads(tlog.read_text(encoding="utf-8").splitlines()[-1])
                assert "komut" in kayit_ and "merhaba-dunya" in kayit_["komut"] and "hunter2" not in kayit_["komut"] and "abc.def.ghi" not in kayit_["komut"], kayit_
        # TERM-04: arka plan kayıtları en çok ARKAPLAN_SINIR; fazlalığın durdurma işareti set edilir
        class SahteOkuyucu:
            def is_alive(self):
                return True
        kayitlar = [{"p": None, "okuyucu": SahteOkuyucu(), "dur": threading.Event(), "zaman": time.time()} for _ in range(ARKAPLAN_SINIR + 3)]
        try:
            for k_ in kayitlar:
                _arkaplan_temizle(k_)
            assert len(_arkaplan) == ARKAPLAN_SINIR and all(k_["dur"].is_set() for k_ in kayitlar[:3]) and not any(k_["dur"].is_set() for k_ in kayitlar[3:])
            _arkaplan_temizle(hepsi=True)
            assert not _arkaplan and all(k_["dur"].is_set() for k_ in kayitlar)
        finally:
            _arkaplan[:] = []
        if os.name == "nt":  # gerçek arka plan: okuyucu thread boruyu kapatıp çıkar
            with patch.dict(globals(), {"TERMINAL_LOG": tlog}):
                rb = terminal_calistir('cmd /c "start /b ping -n 20 127.0.0.1 > nul"', str(Path(__file__).resolve().parent), 6)  # geçici dizin kilitlenmesin; 2 sn yavaş makinede ping başlamadan doluyordu
            assert rb["arkaplan"] is True and len(_arkaplan) >= 1
            oku_ = [k_["okuyucu"] for k_ in _arkaplan]
            _arkaplan_temizle(hepsi=True)
            for th_ in oku_:
                th_.join(3)
            assert not any(th_.is_alive() for th_ in oku_) and not _arkaplan

        # TERM-08 / TERM-06 / TERM-01: HTTP uçları
        def http4(srv, yol, govde, anahtar=True, origin=True):
            port = srv.server_address[1]
            h_ = {"Content-Type": "application/json", **({"X-Konsey": token()} if anahtar else {}), **({"Origin": f"http://127.0.0.1:{port}"} if origin else {})}
            ac4 = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                with ac4.open(urllib.request.Request(f"http://127.0.0.1:{port}{yol}", data=json.dumps(govde).encode(), headers=h_), timeout=30) as y_:
                    return y_.status, json.loads(y_.read() or b"{}")
            except urllib.error.HTTPError as e4:
                return e4.code, json.loads(e4.read() or b"{}")
        srv4 = ThreadingHTTPServer(("127.0.0.1", 0), H)
        th4 = threading.Thread(target=srv4.serve_forever, daemon=True)
        th4.start()
        try:
            kod_, g_ = http4(srv4, "/api/terminal-oturum", {"eylem": "ac", "cwd": yok})
            assert kod_ == 400 and "Çalışma klasörü bulunamadı" in g_["hata"], (kod_, g_)
            kod_, g_ = http4(srv4, "/api/terminal-oturum", {"eylem": "ac", "arac": "rm-rf", "cwd": str(tt)})
            assert kod_ == 400 and "geçersiz terminal programı" in g_["hata"], (kod_, g_)
            assert _pty_varsayilan_arac() in (getattr(terminal_oturum, "ARACLAR", None) or ("powershell",)) or _pty_varsayilan_arac() == "powershell"
        finally:
            srv4.shutdown()
        kapat_sayac = []
        srv5 = ThreadingHTTPServer(("127.0.0.1", 0), H)
        th5 = threading.Thread(target=srv5.serve_forever, daemon=True)
        th5.start()
        try:
            with patch.object(terminal_oturum, "kapat_hepsi", lambda: kapat_sayac.append("t")), patch.object(claude_canli, "kapat", lambda: kapat_sayac.append("c")), \
                    patch.object(codex_canli, "kapat", lambda: kapat_sayac.append("x")):
                assert http4(srv5, "/api/kapat", {}, anahtar=False)[0] == 403 and kapat_sayac == []  # yetkisiz: hiçbir şey kapanmaz
                kod_, g_ = http4(srv5, "/api/kapat", {})
                assert kod_ == 200 and g_["tamam"] is True and sorted(kapat_sayac) == ["c", "t", "x"], (kod_, g_, kapat_sayac)
                th5.join(8)
                assert not th5.is_alive(), "sunucu kontrollü kapanmadı"
        finally:
            if th5.is_alive():
                srv5.shutdown()
    # --- Dalga 2 regresyon: İZİN-05/10, TAKIM-01/02/03/06/07 (geçici KOK + monkeypatch; gerçek ~/.konsey, ~/.gemini dokunulmaz) ---
    try:
        dogrula(False, "x")
        raise SystemExit("dogrula(False) hata vermedi")
    except DogrulamaHatasi as e_d:
        assert isinstance(e_d, AssertionError) and str(e_d) == "x"
    dogrula(True)
    import copy as copy_w2
    with tempfile.TemporaryDirectory() as td_w2:
        tw2 = Path(td_w2).resolve()
        (tw2 / "is").mkdir()
        anahtarlar_w2 = ("KOK", "RUNS", "TAKIM", "BASLATILAN", "MUDAHALE_MD", "MUDAHALE_JSON", "_agy_ayar_yolu", "cli_bul")
        eski_w2 = {k_: globals()[k_] for k_ in anahtarlar_w2}
        popen_w2, popenler_w2, surecler_w2 = subprocess.Popen, [], set(_surecler)
        srv_w2 = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv_w2.serve_forever, daemon=True).start()
        try:
            ayar_w2 = tw2 / "settings.json"
            globals().update(KOK=tw2, RUNS=tw2 / "runs", TAKIM=tw2 / "takim.json", BASLATILAN=tw2 / "baslatilan.json",
                             MUDAHALE_MD=tw2 / "mudahale.md", MUDAHALE_JSON=tw2 / "mudahale.json", _agy_ayar_yolu=lambda: ayar_w2,
                             cli_bul=lambda ad: "claude-sahte")
            RUNS.mkdir()
            subprocess.Popen = lambda cmd, **k: popenler_w2.append(cmd) or type("P", (), {"pid": 1, "returncode": None, "poll": lambda self: None})()
            # TAKIM-02: benzersiz kalıcı id; aynı ad (büyük/küçük harf duyarsız) reddedilir
            tk_w2 = {"aktif": "x", "klasor": "", "takimlar": {"x": {"uyeler": [
                {"ad": "Ali", "rol": "ana", "arac": "codex", "model": "m"}, {"ad": "Veli", "rol": "denetci", "arac": "codex", "model": "m", "acik": True},
                {"ad": "Kapali", "rol": "yan", "arac": "codex", "model": "m", "acik": False}]}}}
            dogru_w2 = takim_dogrula(copy_w2.deepcopy(tk_w2))
            idler_w2 = [u["id"] for u in dogru_w2["takimlar"]["x"]["uyeler"]]
            assert len(set(idler_w2)) == 3 and all(i.startswith("u_") for i in idler_w2), idler_w2
            assert [u["id"] for u in takim_dogrula(copy_w2.deepcopy(dogru_w2))["takimlar"]["x"]["uyeler"]] == idler_w2  # id kalıcı
            cift_w2 = copy_w2.deepcopy(tk_w2)
            cift_w2["takimlar"]["x"]["uyeler"][1]["ad"] = "ALI"
            assert "aynı üye adı" in (hm(takim_dogrula, cift_w2) or "")
            TAKIM.write_text(json.dumps(tk_w2), encoding="utf-8")  # eski kayıt: id yok → okurken üretilir
            # TAKIM-01/03: plan + anlık görüntü; çalışabilir üye yoksa görev başlamaz
            sid_w2 = konsey_baslat("görev", "is", str(tw2 / "is"), canli=False)
            b_w2 = baslatilanlar()[sid_w2]
            assert [u["ad"] for u in b_w2["takim_anlik"]["uyeler"]] == ["Ali", "Veli"] and all(u["id"] for u in b_w2["takim_anlik"]["uyeler"])
            assert b_w2["plan"]["denetci_bekleniyor"] is True and [u["ad"] for u in b_w2["plan"]["planlanan"]] == ["Ali", "Veli"]
            assert b_w2["root_run_id"] == "s:" + sid_w2 and "tek" not in b_w2
            kart_w2 = [k_ for k_ in oturumlar([]) if k_["oturum"] == sid_w2][0]
            assert kart_w2["plan"] == b_w2["plan"] and kart_w2["plan_durumu"]["planlanan"] == 2 and kart_w2["plan_durumu"]["calisanlar"] == 0
            assert kart_w2["plan_durumu"]["eksik_kalanlar"] == ["Ali", "Veli"] and kart_w2["plan_durumu"]["denetci_calisti"] is False
            plan_k = {"id": "s:o", "oturum": "o", "plan": {"planlanan": [{"id": "u_ali", "ad": "Ali"}, {"id": "u_veli", "ad": "Veli"}], "denetci_bekleniyor": True}}
            plan_durumu_isle([plan_k], [{"id": "r1", "oturum": "o", "uye": "Ali", "durum": "calisiyor", "rol": "ana"}, {"id": "r2", "oturum": "o", "uye": "Veli", "durum": "bitti", "rol": "denetci"}])
            assert plan_k["plan_durumu"] == {"planlanan": 2, "calisanlar": 1, "bitenler": 1, "eksik_kalanlar": [], "denetci_bekleniyor": True, "denetci_calisti": True}, plan_k["plan_durumu"]
            kapali_w2 = copy_w2.deepcopy(tk_w2)
            for u in kapali_w2["takimlar"]["x"]["uyeler"]:
                u["acik"] = False
            TAKIM.write_text(json.dumps(kapali_w2), encoding="utf-8")
            assert "açık üye" in (hm(konsey_baslat, "görev", "is", str(tw2 / "is"), canli=False) or "")
            sadece_den = copy_w2.deepcopy(tk_w2)
            sadece_den["takimlar"]["x"]["uyeler"] = [dict(sadece_den["takimlar"]["x"]["uyeler"][1])]
            TAKIM.write_text(json.dumps(sadece_den), encoding="utf-8")
            assert "yazma yetkili" in (hm(konsey_baslat, "görev", "is", str(tw2 / "is"), canli=False) or "")
            konsey_baslat("görev", "danisma", str(tw2 / "is"), canli=False)  # danışmada denetçi tek başına yeter
            tek_w2 = tek_baslat("g", "claude", "sonnet", str(tw2 / "is"), canli=False)  # takıma bağlı değil → kapalı takımda da başlar
            assert baslatilanlar()[tek_w2["oturum"]]["tek"] is True and baslatilanlar()[tek_w2["oturum"]]["takim_anlik"]["uyeler"] == []
            TAKIM.write_text(json.dumps(tk_w2), encoding="utf-8")
            # TAKIM-03/06: koşu meta'sı anlık görüntü + kök; devam_et parent/root/previous'ı korur
            r1_w2 = _kos_baslat("Ali", "g", "codex", "m", str(tw2 / "is"), rol="ana", oturum=sid_w2, uye_id="u_ali")
            m1_w2 = json.loads(oku_atomik(RUNS / r1_w2["id"] / "meta.json"))
            assert m1_w2["root_run_id"] == r1_w2["id"] and m1_w2["uye_id"] == "u_ali" and [u["ad"] for u in m1_w2["takim_anlik"]["uyeler"]] == ["Ali", "Veli"]
            assert "--takim-anlik" in popenler_w2[-1] and popenler_w2[-1][popenler_w2[-1].index("--uye-id") + 1] == "u_ali"
            r2_w2 = devam_et(r1_w2["id"], "claude", "sonnet")  # Codex koşusundan Claude'a
            assert r2_w2["id"] == "s:" + r2_w2["oturum"]
            b2_w2 = baslatilanlar()[r2_w2["oturum"]]
            assert (b2_w2["previous_run_id"], b2_w2["parent_run_id"], b2_w2["root_run_id"], b2_w2["onceki"]) == (r1_w2["id"],) * 4
            r3_w2 = devam_et(r2_w2["id"], "claude", "opus")  # Claude'dan Claude'a: kök korunur
            b3_w2 = baslatilanlar()[r3_w2["oturum"]]
            assert (b3_w2["parent_run_id"], b3_w2["root_run_id"]) == (r2_w2["id"], r1_w2["id"])
            r4_w2 = devam_et(r1_w2["id"], "codex", "m")
            m4_w2 = json.loads(oku_atomik(RUNS / r4_w2["id"] / "meta.json"))
            assert (m4_w2["previous_run_id"], m4_w2["parent_run_id"], m4_w2["root_run_id"]) == (r1_w2["id"],) * 3
            ak_w2 = [{"id": "s:O", "oturum": "O", "durum": "bitti"}, {"id": "k1", "oturum": "O", "durum": "bitti"},
                     {"id": "s:N", "oturum": "N", "durum": "bitti", "parent_run_id": "k1", "root_run_id": "k1"},
                     {"id": "s:M", "oturum": "M", "durum": "bitti", "parent_run_id": "s:O"}, {"id": "s:L", "oturum": "L", "durum": "bitti", "onceki": "k1"}]
            zincir_isle(ak_w2)
            alt_isle(ak_w2)
            am_w2 = {x["id"]: x for x in ak_w2}
            assert am_w2["k1"]["ust"] == "s:O" and am_w2["s:N"]["ust"] == "s:O" and not am_w2["s:M"].get("ust") and not am_w2["s:L"].get("ust")
            assert am_w2["s:O"]["alt"] == ["s:N"]  # k1 zincirin eski halkası (s:L onu sürdürüyor): sayılmaz
            # HTTP: İZİN-04 tek katman, TAKIM-07, İZİN-10
            ac_w2 = urllib.request.build_opener(urllib.request.ProxyHandler({}))

            def http_w2(yol, govde=None, anahtar=True, **ek):
                h_ = {"Content-Type": "application/json", **({"X-Konsey": token()} if anahtar else {}), **ek}
                if govde is not None:
                    h_.setdefault("Origin", f"http://127.0.0.1:{srv_w2.server_address[1]}")
                try:
                    with ac_w2.open(urllib.request.Request(f"http://127.0.0.1:{srv_w2.server_address[1]}{yol}", data=None if govde is None else json.dumps(govde).encode(), headers=h_), timeout=30) as y_:
                        return y_.status, json.loads(y_.read() or b"{}")
                except urllib.error.HTTPError as e_h:
                    return e_h.code, json.loads(e_h.read() or b"{}")
            assert http_w2("/api/mudahale", {"metin": "x"}, anahtar=False)[0] == 403
            assert http_w2("/api/mudahale", {"metin": "x"}, Origin="http://evil.example")[0] == 403
            assert http_w2("/api/terminal-oturum", {"eylem": "x"}, Origin="")[0] == 403 and http_w2("/api/izinler-ozet", anahtar=False)[0] == 403
            kod_m, g_m = http_w2("/api/mudahale", {"hedef": "hepsi", "metin": "yön\ndeğiştir", "oturum": "abc-1", "uye_id": "u_ali"})
            assert kod_m == 200 and g_m["mudahale"]["oturum"] == "abc-1", (kod_m, g_m)
            kod_m, _ = http_w2("/api/mudahale", {"metin": "genel not"})
            liste_m = json.loads(MUDAHALE_JSON.read_text(encoding="utf-8"))
            assert kod_m == 200 and [(x["oturum"], x["hedef"], x["uye_id"], x["metin"]) for x in liste_m] == [("abc-1", "hepsi", "u_ali", "yön değiştir")]
            assert all(x["id"] and x["ts"] for x in liste_m)
            md_m = MUDAHALE_MD.read_text(encoding="utf-8")
            assert "yön değiştir" not in md_m and "→ hepsi: genel not" in md_m
            assert http_w2("/api/mudahale", {"metin": "x", "oturum": "../x"})[0] == 400 and http_w2("/api/mudahale", {"metin": ""})[0] == 400
            ayar_w2.write_text(json.dumps({"model": "M", "permissions": {"allow": ["command(git)", "read_file(C:\\x)"]}}), encoding="utf-8")
            (RUNS / "izinli").mkdir()
            yaz_atomik(RUNS / "izinli" / "meta.json", json.dumps({"id": "izinli", "uye": "agy", "arac": "agy", "durum": "hata", "basla": time.time(),
                                                              "izin_bekleyen": [{"kural": "command(ls)", "tur": "command", "hedef": "ls"}]}))
            kod_o, g_o = http_w2("/api/izinler-ozet")
            assert kod_o == 200 and set(g_o) == {"canli_onaylar", "yeniden_calistirma", "kalici_izinler", "gecmis", "telegram"}, g_o.keys()
            assert g_o["kalici_izinler"] == ["command(git)", "read_file(C:\\x)"] and [x["id"] for x in g_o["yeniden_calistirma"]] == ["izinli"]
            assert g_o["yeniden_calistirma"][0]["bekleyen"][0]["kural"] == "command(ls)" and g_o["gecmis"][0]["id"] == "izinli"
            kod_s, g_s = http_w2("/api/kalici-izin-sil", {"kural": "command(git)"})
            assert kod_s == 200 and g_s["kalici_izinler"] == ["read_file(C:\\x)"], g_s
            assert json.loads(ayar_w2.read_text(encoding="utf-8")) == {"model": "M", "permissions": {"allow": ["read_file(C:\\x)"]}}
            assert "command(git)" in json.loads(ayar_w2.with_suffix(".json.bak").read_text(encoding="utf-8"))["permissions"]["allow"]
            assert http_w2("/api/kalici-izin-sil", {"kural": "command(git)"})[0] == 400 and http_w2("/api/kalici-izin-sil", {"kural": "x"}, anahtar=False)[0] == 403
        finally:
            srv_w2.shutdown()
            subprocess.Popen = popen_w2
            globals().update(eski_w2)
            for k_ in set(_surecler) - surecler_w2:
                _surecler.pop(k_, None)
    # Agy izin döngüsü önleme: agy_ayar_yaz (yalnız işin kendi belgeleri), uzun komut + klasor_secenek, devam_et izin devri
    import kos as _kos_mod
    with tempfile.TemporaryDirectory() as td_agy:
        ta = Path(td_agy)
        belge_k = ta / "dava_klasoru"
        belge_k.mkdir()
        ek_pdf = belge_k / "mütalaa.pdf"
        ek_pdf.write_bytes(b"%PDF")
        ayar_c = ta / "agy-ayar.json"
        gorev_ornek = (
            "İncele\n\n=== EKLİ DOSYA VE KLASÖRLER ===\n"
            f"- [DOSYA] {ek_pdf}\n"
        )
        _kos_mod.agy_ayar_yaz(ayar_c, str(ta).replace("\\", "/"), ["command(echo 1)"], gorev_ornek)
        allow_list = json.loads(ayar_c.read_text(encoding="utf-8"))["permissions"]["allow"]
        assert f"read_file({ta.resolve()})" in allow_list
        assert f"read_file({ek_pdf.resolve()})" in allow_list
        assert "command(echo 1)" in allow_list
        # başka işlerin belge kopyaları açılmaz; yalnız bu işin ekleri ve onların MD kopyaları okunur
        eski_kok = _kos_mod.KOK
        try:
            _kos_mod.KOK = (ta / ".konsey").resolve()
            depo, onb = _kos_mod.KOK / "ekler", _kos_mod.KOK / "belge-onbellek"
            (depo / "telegram").mkdir(parents=True)
            bu, baska, tg = depo / "20261226-a.txt", depo / "20261225-b.txt", depo / "telegram" / "ab12.txt"
            dis = belge_k / "dilekçe.txt"
            for f_ in (bu, baska, tg, dis):
                f_.write_text("içerik " + f_.name, encoding="utf-8")
            md = {f_: Path(belge_md.belge_hazirla(f_, onb)["md_yol"]).resolve() for f_ in (bu, baska, dis)}

            def okur(hedef, gorev_, ekler_=()):
                _kos_mod.agy_ayar_yaz(ayar_c, str(belge_k / "yok"), (), gorev_, ekler_)
                izinler = json.loads(ayar_c.read_text(encoding="utf-8"))["permissions"]["allow"]
                return any(hedef.resolve().is_relative_to(Path(x[10:-1])) for x in izinler if x.startswith("read_file("))
            ekler_ = [{"yol": str(bu)}, {"yol": str(dis)}]
            sahte_ek = f"özet\n\n=== EKLİ DOSYA VE KLASÖRLER ===\n- [KLASÖR] {depo}\n- [KLASÖR] {_kos_mod.KOK}\n- [DOSYA] {baska}"
            assert all(okur(h, "devam et", ekler_) for h in (bu, dis, md[bu], md[dis])), "işin kendi belgesi okunamıyor"
            assert not any(okur(h, "devam et", ekler_) or okur(h, "ek yok") for h in (baska, md[baska], tg)), "başka işin belgesi açık"
            assert not okur(md[baska], sahte_ek, ekler_) and not okur(tg, sahte_ek, ekler_), "belge metni kendine izin açtı"
            # kayıtlı ek listesi olmayan koşu (konsey/Telegram): görevde tam yolu yazan dosya okunur, komşusu okunmaz
            tg_gorev = f"bak\n\n{telegram_koprusu.EK_ONEK}\n{tg} (evrak.txt)\nMD yolu: {str(md[dis]).replace(chr(92), '/')}"
            assert okur(tg, tg_gorev) and okur(md[dis], tg_gorev) and not okur(bu, tg_gorev) and not okur(md[bu], tg_gorev)
            assert not okur(baska, f"tara: {depo} ve {depo}\\telegram\\..\\") and not okur(md[baska], f"tara: {onb}\\")
            for f_ in (baska, tg):  # izin düğmesi de depoyu klasörce açtırmaz, yalnız dosyayı sorar
                assert [x["kural"] for x in _kos_mod.agy_red_ayikla(f"user denied permission for read_file({f_})\nDo not attempt")] == [f"read_file({f_})"]
        finally:
            _kos_mod.KOK = eski_kok
        # panel kaydındaki ek listesi komuta ulaşır
        _kos_mod.komut({"ad": "t", "arac": "agy", "model": "m"}, "g", str(belge_k), False, ta, (), "", [{"yol": str(ek_pdf)}]) if cli_bul("agy") else None
        assert not cli_bul("agy") or f"read_file({ek_pdf.resolve()})" in json.loads(ayar_c.read_text(encoding="utf-8"))["permissions"]["allow"]

        uzun_cmd = "python -c \"" + ("x" * 1300) + "\""
        red_log = (
            f"user denied permission for read_file({ek_pdf})\nDo not attempt\n"
            f"user denied permission to run command:\n{uzun_cmd}\nDo not attempt"
        )
        ayik = _kos_mod.agy_red_ayikla(red_log)
        assert any(x["kural"] == f"read_file({ek_pdf})" and not x.get("klasor_secenek") for x in ayik), ayik
        assert any(x["kural"] == f"read_file({belge_k.resolve()})" and x.get("klasor_secenek") is True for x in ayik), ayik
        assert any(x["tur"] == "command" and len(x["kural"]) > 1200 for x in ayik), ayik

    r_devir = RUNS / "selfcheck-agy-devir"
    r_devir.mkdir(parents=True, exist_ok=True)
    popen_d, d_kosular = subprocess.Popen, []
    try:
        yaz_atomik(r_devir / "meta.json", json.dumps({
            "id": "selfcheck-agy-devir", "uye": "AGY", "rol": "ana", "arac": "agy",
            "model": "gemini-pro-orchestrator-neon", "gorev": "g", "cwd": str(Path.home()),
            "oturum": "", "basla": time.time(), "durum": "hata",
            "izin_dogrulandi": True, "agy_konusma_id": "k-devir",
            "izin_bekleyen": [{"kural": "command(echo 2)", "tur": "command", "hedef": "echo 2"}],
        }))
        yaz_atomik(r_devir / "izin-ek.json", json.dumps([f"read_file({Path.home()})"]))
        globals()["subprocess"].Popen = lambda *a, **k: type("P", (), {"pid": 1})()
        rd = izin_ver("selfcheck-agy-devir", [0], kalici=False)
        d_kosular.append(rd["id"])
        devredilen = json.loads((RUNS / rd["id"] / "izin-ek.json").read_text(encoding="utf-8"))
        assert devredilen == [f"read_file({Path.home()})", "command(echo 2)"], devredilen
    finally:
        globals()["subprocess"].Popen = popen_d
        shutil.rmtree(r_devir, ignore_errors=True)
        for rid_ in d_kosular:
            shutil.rmtree(RUNS / rid_, ignore_errors=True)
    # Agy modelleri: ayıklama + timeout/hatada disk önbelleğini koruma
    eski_agy_ob, eski_mod_tab, eski_run = globals()["AGY_MODEL_ONBELLEK"], dict(_modeller), subprocess.run
    with tempfile.TemporaryDirectory() as td_m:
        try:
            globals()["AGY_MODEL_ONBELLEK"] = Path(td_m) / "agy-modeller.json"
            ay = _agy_modelleri_ayikla("\x1b[32mgemini-4-neon-high\x1b[0m\tGemini 4 Neon (High)\r\ngemini-4-carbon  Gemini 4 Carbon\nID\tAd\nbos\n")
            assert ay == [{"id": "gemini-4-neon-high", "ad": "Gemini 4 Neon (High)"}, {"id": "gemini-4-carbon", "ad": "Gemini 4 Carbon"}], ay
            _agy_onbellek_yaz(ay)
            _modeller.update(zaman=0, veri=None)
            globals()["subprocess"].run = lambda *a, **k: (_ for _ in ()).throw(subprocess.TimeoutExpired("agy", 90))
            assert _agy_modelleri_cek() == ay
            mf = modeller(yenile=True)
            assert mf["agy"] == ay and "agy_yukleniyor" not in mf, mf
        finally:
            globals()["subprocess"].run = eski_run
            globals()["AGY_MODEL_ONBELLEK"] = eski_agy_ob
            _modeller.clear(); _modeller.update(eski_mod_tab)
    with tempfile.TemporaryDirectory() as td_ob:  # kasa özeti dosya taramaz
        eski_ayar_oku = globals()["obsidian_ayar_oku"]
        globals()["obsidian_ayar_oku"] = lambda: {"vault": td_ob, "varsayilan_klasor": "knowledge/konsey"}
        try:
            (Path(td_ob) / "not.md").write_text("# Not", encoding="utf-8")
            tam, oz = obsidian_durum(), obsidian_durum(ozet=True)
            assert tam["sayilar"]["toplam"] == 1 and tam["notlar"] and not tam["ozet"], tam
            assert oz["bagli"] and oz["ozet"] and not oz["notlar"] and not oz["sayilar"]["toplam"], oz
        finally:
            globals()["obsidian_ayar_oku"] = eski_ayar_oku
    print("self-check tamam")


YENIDEN = KOK / "yeniden-baslat.json"   # eski sunucunun yeni sunucuya bıraktığı not: yarım kalan canlı Claude turları
YENIDEN_OMUR = 600
YENIDEN_DEVAM_MESAJI = ("Panel sunucusu yeniden başlatıldı; oturum kapandı ve MCP sunucuları yeniden açıldı. "
                        "Yarım kalan işe kaldığın yerden devam et. Bir MCP aracı görünmüyorsa bunu kullanıcıya söyle.")
_yeniden = {"bekliyor": False}


def yeniden_yarim_kalanlar():
    """Şu an canlı süreci olan ve turu açık (çalışıyor/onay bekliyor) Claude oturumları."""
    return [sid for sid, b in baslatilanlar().items()
            if b.get("canli") and b.get("durum") in AKTIF and claude_canli.var_mi(sid)]


def _yeniden_yurut(srv):
    """Yeni sunucuyu AYRI süreç olarak açar (eskisi kapanana kadar portu bekler), canlı CLI'ları (MCP alt süreçleriyle) kapatır, eski sunucuyu durdurur."""
    time.sleep(0.8)  # HTTP yanıtı tarayıcıya ulaşsın
    try:
        python = Path(sys.executable).with_name("python.exe") if os.name == "nt" else Path(sys.executable)
        if not python.exists():
            python = Path(sys.executable)
        bayrak = (subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == "nt" else 0
        with open(KOK / "sunucu.log", "ab") as log:
            subprocess.Popen([str(python), str(Path(__file__).resolve())], cwd=str(Path(__file__).resolve().parent),
                             env={**os.environ, "KONSEY_ONCEKI_PID": str(os.getpid())}, stdin=subprocess.DEVNULL,
                             stdout=log, stderr=subprocess.STDOUT, creationflags=bayrak)
    except OSError as e:  # yeni sunucu açılamadı: eskisine dokunma
        sunucu_iz(f"yeniden başlatma iptal: yeni sunucu açılamadı: {e}")
        _yeniden["bekliyor"] = False
        return
    sunucu_iz("yeniden başlatma: canlı oturumlar kapatılıyor")
    for modul in (claude_canli, codex_canli):
        try:
            modul.kapat()
        except Exception as e:
            sunucu_iz(f"{modul.__name__}.kapat hatası: {e!r}")

    def zorla_cik():  # TERM-01: os._exit atexit'i atlar; ConPTY terminal süreçleri yetim kalmasın diye önce açıkça kapatılır
        try:
            terminal_oturum.kapat_hepsi()
        except Exception as e:
            sunucu_iz(f"terminal_oturum.kapat_hepsi hatası: {e!r}")
        os._exit(0)
    try:
        terminal_oturum.kapat_hepsi()
    except Exception as e:
        sunucu_iz(f"terminal_oturum.kapat_hepsi hatası: {e!r}")
    zorla = threading.Timer(10, zorla_cik)  # temiz çıkış takılırsa (açık iş parçacığı vb.) zorla bırak
    zorla.daemon = True
    zorla.start()
    srv.shutdown()
    srv.server_close()


def yeniden_baslat(devam=True):
    srv = globals().get("sunucu")
    dogrula(srv is not None, "Bu sunucu panelden yeniden başlatılamaz (server.py doğrudan çalışmıyor)")
    dogrula(not _yeniden["bekliyor"], "Yeniden başlatma zaten sürüyor")
    sidler = yeniden_yarim_kalanlar() if devam else []
    yaz_atomik(YENIDEN, json.dumps({"zaman": time.time(), "eski_pid": os.getpid(), "oturumlar": sidler}))
    _yeniden["bekliyor"] = True
    threading.Thread(target=_yeniden_yurut, args=(srv,), daemon=True).start()
    return {"pid": os.getpid(), "devam_edecek": len(sidler)}


def yeniden_devam():
    """Yeniden başlatılmış sunucuda: eski sunucunun bıraktığı yarım turları --resume ile sürdürür (MCP sunucuları yeni süreçle açılır)."""
    try:
        d = json.loads(YENIDEN.read_text(encoding="utf-8"))
        YENIDEN.unlink()  # bir kez uygula
    except (OSError, ValueError):
        return
    if str(d.get("eski_pid")) != os.environ.get("KONSEY_ONCEKI_PID") or time.time() - d.get("zaman", 0) > YENIDEN_OMUR:
        return
    time.sleep(2)
    for sid in d.get("oturumlar") or []:
        try:
            mesaj_gonder("s:" + str(sid), YENIDEN_DEVAM_MESAJI)
            sunucu_iz(f"yeniden başlatma: oturum sürdürüldü {sid}")
        except Exception as e:
            sunucu_iz(f"yeniden başlatma: oturum sürdürülemedi {sid}: {e}")
        time.sleep(1)


SUNUCU_IZ = KOK / "sunucu-iz.log"      # başlangıç/kapanış olayları
SUNUCU_CANLI = KOK / "sunucu-canli.json"  # her NABIZ_SANIYE sn yazılır; temiz kapanışta "temiz": true olur
NABIZ_SANIYE = 15


def sunucu_iz(mesaj):
    KOK.mkdir(exist_ok=True)
    with open(SUNUCU_IZ, "a", encoding="utf-8") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} pid={os.getpid()} {mesaj}\n")


def sunucu_izle():
    """Önceki sunucu temiz kapanmadıysa (öldürüldü/çöktü) son nefesini kaydeder; bu sunucu için canlı dosyasını tutar ve kapanış nedenini yazar."""
    import atexit, signal
    KOK.mkdir(exist_ok=True)  # taze kurulumda klasör henüz yok; ilk yaz() ondan önce düşerdi
    try:
        onceki = json.loads(SUNUCU_CANLI.read_text(encoding="utf-8"))
        if not onceki.get("temiz"):
            sunucu_iz(f"önceki sunucu (pid {onceki['pid']}) temiz kapanmadı; son görüldüğü an {time.strftime('%H:%M:%S', time.localtime(onceki['zaman']))} (dıştan sonlandırılmış ya da çökmüş olabilir)")
    except (OSError, ValueError, KeyError):
        pass
    neden = {"m": "temiz çıkış"}

    kilit, kapandi = threading.Lock(), [False]

    def yaz(temiz):
        with kilit:
            if kapandi[0]:
                return  # temiz kapanış işaretlendi; nabız iş parçacığı üstüne "temiz: false" yazamaz
            SUNUCU_CANLI.write_text(json.dumps({"pid": os.getpid(), "zaman": time.time(), "temiz": temiz}), encoding="utf-8")
            kapandi[0] = temiz

    def kapan():
        sunucu_iz("kapandı: " + neden["m"])
        yaz(True)

    def sinyal(no, _kare):
        neden["m"] = f"sinyal {no}"
        sys.exit(0)

    for ad in ("SIGINT", "SIGTERM", "SIGBREAK"):
        if hasattr(signal, ad):
            signal.signal(getattr(signal, ad), sinyal)
    atexit.register(kapan)
    yaz(False)
    sunucu_iz("başladı")

    def nabiz():
        while True:
            time.sleep(NABIZ_SANIYE)
            yaz(False)
    threading.Thread(target=nabiz, daemon=True).start()


if __name__ == "__main__":
    if "--test" in sys.argv:
        test()
    else:
        # Windows'ta SO_REUSEADDR aynı porta ikinci sunucuyu sessizce açtırır; kapatınca çakışma hata verir.
        ThreadingHTTPServer.allow_reuse_address = os.name != "nt"
        onceki_pid = os.environ.get("KONSEY_ONCEKI_PID")  # panelden yeniden başlatma: eski sunucu portu bırakana kadar bekle
        for deneme in range(120 if onceki_pid else 1):
            try:
                sunucu = ThreadingHTTPServer(("127.0.0.1", PORT), H)
                break
            except OSError:
                if deneme >= (119 if onceki_pid else 0):
                    sys.exit(f"Panel zaten açık: http://127.0.0.1:{PORT} (ikinci kez başlatmaya gerek yok)")
                time.sleep(0.25)
        print(f"Konsey paneli: http://127.0.0.1:{PORT}")
        sunucu_izle()
        _modeller_arka_tazele()
        threading.Thread(target=bagimlilik_tara, kwargs={"oto_kur": True}, daemon=True).start()
        telegram_koprusu.kopru.baslat()  # telegram.json'da belirteç varsa dinleyici açılır (yoksa hiçbir şey olmaz); --test'te asla başlamaz
        if onceki_pid:
            threading.Thread(target=yeniden_devam, daemon=True).start()
        sunucu.serve_forever()
