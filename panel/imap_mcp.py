"""Konsey Yerel IMAP / SMTP MCP Sunucusu (sıfır dış bağımlılık, stdlib).

Kullanım:
  python imap_mcp.py          (MCP JSON-RPC 2.0 stdio sunucusu)
  python imap_mcp.py --test   (kendi kendini doğrular)

Kimlik bilgileri ~/.konsey/imap.json dosyasından (veya IMAP_* ortam değişkenlerinden) okunur.
Parolalar hiçbir zaman araç çıktısında döndürülmez veya günlüğe yazılmaz.
"""
import base64, email, email.header, email.message, email.policy, email.utils, html, imaplib, json, os, re, smtplib, ssl, sys
from pathlib import Path

IMAP_DOSYA = Path.home() / ".konsey" / "imap.json"
TIMEOUT = 20

# Yazma araçları varsayılan KAPALI: sunucu ortamında KONSEY_IMAP_YAZ=1 yoksa listelenmez ve çağrılamaz.
YAZMA_ARACLARI = {"mail_tasi", "mail_sil", "mail_bayrak", "mail_gonder"}
YAZMA_KAPALI_MESAJ = "Yazma araçları kapalı: yalnız okuma. Açmak için sunucu ortamında KONSEY_IMAP_YAZ=1 ayarla"


def _yazma_acik():
    return os.environ.get("KONSEY_IMAP_YAZ") == "1"

ARACLAR = [
    {
        "name": "mail_hesaplar",
        "description": "Kayıtlı IMAP/SMTP e-posta hesaplarını (parola olmadan) listeler.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "mail_klasorler",
        "description": "E-posta hesabındaki IMAP klasörlerini (INBOX, Sent, Trash, Çöp vb.) ve ileti sayılarını listeler.",
        "inputSchema": {"type": "object", "properties": {"hesap": {"type": "string", "description": "İsteğe bağlı hesap adı"}}},
    },
    {
        "name": "mail_listele",
        "description": "Belirtilen klasördeki en yeni e-postaları UID, gönderen, konu, tarih ve okunma durumuyla listeler.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "klasor": {"type": "string", "default": "INBOX"},
                "limit": {"type": "integer", "default": 30, "minimum": 1, "maximum": 100},
                "sadece_okunmamis": {"type": "boolean", "default": False},
                "sayfa": {"type": "integer", "default": 1, "minimum": 1},
                "hesap": {"type": "string"},
            },
        },
    },
    {
        "name": "mail_ara",
        "description": "E-postaları konu, gönderen veya genel metin (Türkçe UTF-8 dahil) ile arar ve eşleşen UID listesini döner.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "sorgu": {"type": "string", "description": "Konu, gönderen veya içerikte aranacak ifade"},
                "kimden": {"type": "string", "description": "Gönderen e-posta/ad filtresi"},
                "konu": {"type": "string", "description": "Konu filtresi"},
                "sadece_okunmamis": {"type": "boolean", "default": False},
                "klasor": {"type": "string", "default": "INBOX"},
                "limit": {"type": "integer", "default": 50, "minimum": 1, "maximum": 100},
                "hesap": {"type": "string"},
            },
        },
    },
    {
        "name": "mail_oku",
        "description": "UID'si verilen e-postanın başlıklarını, düz metin içeriğini ve ek listesini getirir.",
        "inputSchema": {
            "type": "object",
            "required": ["uid"],
            "properties": {
                "uid": {"type": "string", "description": "E-posta UID'si"},
                "klasor": {"type": "string", "default": "INBOX"},
                "max_karakter": {"type": "integer", "default": 12000, "minimum": 500, "maximum": 60000},
                "hesap": {"type": "string"},
            },
        },
    },
    {
        "name": "mail_tasi",
        "description": "Seçilen UID'lerdeki e-postaları bir klasörden diğerine taşır (yazma aracı; yalnız kullanıcı açıkça isterse kullanın).",
        "inputSchema": {
            "type": "object",
            "required": ["uids", "hedef_klasor"],
            "properties": {
                "uids": {"type": "array", "items": {"type": "string"}},
                "hedef_klasor": {"type": "string"},
                "kaynak_klasor": {"type": "string", "default": "INBOX"},
                "hesap": {"type": "string"},
            },
        },
    },
    {
        "name": "mail_sil",
        "description": "E-postaları Çöp Kutusu'na taşır (kalici=False) veya sunucudan kalıcı olarak silip EXPUNGE eder (kalici=True). Yazma aracı; yalnız kullanıcı açıkça isterse kullanın.",
        "inputSchema": {
            "type": "object",
            "required": ["uids"],
            "properties": {
                "uids": {"type": "array", "items": {"type": "string"}},
                "klasor": {"type": "string", "default": "INBOX"},
                "kalici": {"type": "boolean", "default": False},
                "hesap": {"type": "string"},
            },
        },
    },
    {
        "name": "mail_bayrak",
        "description": "E-postaların okundu (\\Seen) veya yıldızlı (\\Flagged) durumunu günceller (yazma aracı; yalnız kullanıcı açıkça isterse kullanın).",
        "inputSchema": {
            "type": "object",
            "required": ["uids"],
            "properties": {
                "uids": {"type": "array", "items": {"type": "string"}},
                "klasor": {"type": "string", "default": "INBOX"},
                "okundu": {"type": "boolean"},
                "yildizli": {"type": "boolean"},
                "hesap": {"type": "string"},
            },
        },
    },
    {
        "name": "mail_gonder",
        "description": "Kayıtlı SMTP sunucusu üzerinden yeni e-posta gönderir (yazma aracı; yalnız kullanıcı açıkça isterse ve onayından sonra kullanın).",
        "inputSchema": {
            "type": "object",
            "required": ["alici", "konu", "icerik"],
            "properties": {
                "alici": {"type": "string"},
                "konu": {"type": "string"},
                "icerik": {"type": "string"},
                "cc": {"type": "string"},
                "hesap": {"type": "string"},
            },
        },
    },
]


def _imap_utf7_coz(s):
    """IMAP modified UTF-7 (&...-) klasör adlarını Türkçe okunur metne çevirir."""
    out = []
    i = 0
    while i < len(s):
        if s[i] == "&":
            end = s.find("-", i + 1)
            if end == -1:
                out.append(s[i:])
                break
            if end == i + 1:
                out.append("&")
            else:
                b64 = s[i + 1 : end].replace(",", "/")
                pad = (-len(b64)) % 4
                try:
                    raw = base64.b64decode(b64 + "=" * pad)
                    out.append(raw.decode("utf-16-be"))
                except Exception:
                    out.append(s[i : end + 1])
            i = end + 1
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


def _imap_utf7_kodla(s):
    """Unicode klasör adını IMAP modified UTF-7 biçimine çevirir."""
    out, buf = [], []

    def bosalt():
        if buf:
            raw = "".join(buf).encode("utf-16-be")
            b64 = base64.b64encode(raw).decode("ascii").rstrip("=").replace("/", ",")
            out.append(f"&{b64}-")
            buf.clear()

    for ch in s:
        o = ord(ch)
        if 0x20 <= o <= 0x7E:
            bosalt()
            out.append("&-" if ch == "&" else ch)
        else:
            buf.append(ch)
    bosalt()
    return "".join(out)


def _mime_coz(deger):
    if not deger:
        return ""
    parcalar = []
    for metin, enc in email.header.decode_header(str(deger)):
        if isinstance(metin, bytes):
            parcalar.append(metin.decode(enc or "utf-8", "replace"))
        else:
            parcalar.append(str(metin))
    return " ".join("".join(parcalar).split())


def _html_duzelt(h):
    h = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", h)
    h = re.sub(r"(?i)<br\s*/?>", "\n", h)
    h = re.sub(r"(?i)</(p|div|li|tr|h[1-6])>", "\n", h)
    h = re.sub(r"<[^>]+>", "", h)
    h = html.unescape(h)
    satirlar = [" ".join(s.split()) for s in h.splitlines()]
    return "\n".join(s for s in satirlar if s).strip()


class _DpapiBlob:
    """CRYPT_INTEGER_BLOB (DATA_BLOB) ctypes sarmalayıcısı; yalnız Windows'ta oluşturulur."""

    @staticmethod
    def sinif():
        import ctypes
        from ctypes import wintypes

        class BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.c_void_p)]
        return BLOB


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



def _hesaplari_oku():
    hesaplar = {}
    aktif = "varsayilan"
    if IMAP_DOSYA.exists():
        try:
            d = json.loads(IMAP_DOSYA.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("hesaplar"), dict):
                hesaplar = d["hesaplar"]
                aktif = str(d.get("aktif") or "varsayilan")
        except (OSError, ValueError):
            pass
    if not hesaplar and os.environ.get("IMAP_HOST") and os.environ.get("IMAP_USER"):
        ep = os.environ.get("IMAP_EMAIL") or os.environ["IMAP_USER"]
        hesaplar["varsayilan"] = {
            "eposta": ep,
            "kullanici": os.environ["IMAP_USER"],
            "parola": os.environ.get("IMAP_PASSWORD", ""),
            "imap_host": os.environ["IMAP_HOST"],
            "imap_port": int(os.environ.get("IMAP_PORT", "993")),
            "imap_ssl": os.environ.get("IMAP_SSL", "1") != "0",
            "smtp_host": os.environ.get("SMTP_HOST") or os.environ["IMAP_HOST"],
            "smtp_port": int(os.environ.get("SMTP_PORT", "465")),
            "smtp_ssl": os.environ.get("SMTP_SSL", "1") != "0",
        }
    for h in hesaplar.values():
        if isinstance(h, dict) and "parola" in h:
            h["parola"] = _dpapi_coz(h["parola"])
    return aktif, hesaplar


def _hesap_sec(ad=None):
    aktif, hesaplar = _hesaplari_oku()
    if not hesaplar:
        raise ValueError("Kayıtlı IMAP hesabı yok. Konsey paneli > MCP & SKILL sekmesinden IMAP hesabını bağlayın.")
    secili = str(ad or aktif or next(iter(hesaplar)))
    if secili not in hesaplar:
        secili = next(iter(hesaplar))
    h = hesaplar[secili]
    if not h.get("imap_host") or not h.get("parola"):
        raise ValueError(f"'{secili}' hesabının sunucu veya parola bilgisi eksik.")
    return secili, h


def _imap_baglan(h, timeout=TIMEOUT):
    host = h["imap_host"]
    port = int(h.get("imap_port") or (993 if h.get("imap_ssl", True) else 143))
    ctx = ssl.create_default_context()
    if h.get("imap_ssl", True):
        m = imaplib.IMAP4_SSL(host, port, timeout=timeout, ssl_context=ctx)
    else:
        m = imaplib.IMAP4(host, port, timeout=timeout)
        try:
            tip, _ = m.starttls(ssl_context=ctx)
            if tip != "OK":
                raise ValueError("IMAP STARTTLS kurulamadı")
        except Exception:
            for ad in ("shutdown", "logout"):
                try:
                    getattr(m, ad)()
                    break
                except Exception:
                    continue
            raise
    m.login(h.get("kullanici") or h["eposta"], h["parola"])
    return m


def _klasor_quot(klasor):
    ham = str(klasor or "INBOX").strip() or "INBOX"
    # Kullanıcı UTF-8 klasör adı verdiyse IMAP UTF-7'ye çevir (ASCII ise değişmez)
    if not ham.startswith("&") and any(ord(c) > 127 for c in ham):
        ham = _imap_utf7_kodla(ham)
    return '"' + ham.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _klasor_listesi_raw(m):
    tip, satirlar = m.list()
    if tip != "OK":
        return []
    sonuc = []
    for raw in satirlar or []:
        if not isinstance(raw, bytes):
            continue
        s = raw.decode("utf-8", "replace")
        es = re.match(r'^\(([^)]*)\)\s+"?([^"\s]+)"?\s+(.+)$', s)
        if not es:
            continue
        flags = [f.strip() for f in es.group(1).split() if f.strip()]
        ad_ham = es.group(3).strip()
        if ad_ham.startswith('"') and ad_ham.endswith('"'):
            ad_ham = ad_ham[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        sonuc.append({"ham": ad_ham, "ad": _imap_utf7_coz(ad_ham), "bayraklar": flags})
    return sonuc


def _klasor_sec(m, klasor, salt_oku=False):
    tip, veri = m.select(_klasor_quot(klasor), readonly=salt_oku)
    if tip != "OK":
        # Görünür isimle eşleşen ham adı ara
        for k in _klasor_listesi_raw(m):
            if k["ad"].lower() == str(klasor or "").strip().lower():
                tip, veri = m.select(_klasor_quot(k["ham"]), readonly=salt_oku)
                break
    if tip != "OK":
        raise ValueError(f"Klasör açılamadı: {klasor}")
    return int((veri[0] or b"0").decode("ascii", "replace") or 0)


def _uid_ozet(m, uid_list):
    if not uid_list:
        return []
    kume = ",".join(uid_list)
    tip, yanit = m.uid("fetch", kume, "(FLAGS RFC822.SIZE BODY.PEEK[HEADER.FIELDS (FROM TO SUBJECT DATE MESSAGE-ID)])")
    if tip != "OK":
        raise ValueError("E-posta üstbilgileri alınamadı")
    kayitlar = []
    for parca in yanit:
        if not isinstance(parca, tuple) or len(parca) < 2:
            continue
        meta_b = parca[0].decode("latin-1", "replace")
        uid_m = re.search(r"UID\s+(\d+)", meta_b)
        boy_m = re.search(r"RFC822\.SIZE\s+(\d+)", meta_b)
        flags_m = re.search(r"FLAGS\s+\(([^)]*)\)", meta_b)
        uid = uid_m.group(1) if uid_m else ""
        msg = email.message_from_bytes(parca[1], policy=email.policy.compat32)
        flags = flags_m.group(1) if flags_m else ""
        kayitlar.append({
            "uid": uid,
            "konu": _mime_coz(msg.get("Subject")) or "(konusuz)",
            "kimden": _mime_coz(msg.get("From")),
            "kime": _mime_coz(msg.get("To")),
            "tarih": str(msg.get("Date") or ""),
            "okundu": "\\Seen" in flags,
            "yildizli": "\\Flagged" in flags,
            "boyut": int(boy_m.group(1)) if boy_m else 0,
        })
    sira = {u: idx for idx, u in enumerate(uid_list)}
    kayitlar.sort(key=lambda x: sira.get(x["uid"], 999999))
    return kayitlar


def _uids_temiz(uids):
    temiz = [str(u).strip() for u in (uids or []) if re.match(r"^\d+$", str(u).strip())]
    if not temiz:
        raise ValueError("En az bir geçerli sayısal UID gerekli")
    return temiz


def arac_mail_hesaplar(_args):
    aktif, hesaplar = _hesaplari_oku()
    return {
        "aktif": aktif,
        "hesaplar": [
            {
                "ad": k,
                "aktif": k == aktif,
                "eposta": v.get("eposta", ""),
                "kullanici": v.get("kullanici", ""),
                "imap_host": f"{v.get('imap_host', '')}:{v.get('imap_port', 993)}",
                "smtp_host": f"{v.get('smtp_host', '')}:{v.get('smtp_port', 465)}",
            }
            for k, v in hesaplar.items()
        ],
    }


def arac_mail_klasorler(args):
    _, h = _hesap_sec(args.get("hesap"))
    m = _imap_baglan(h)
    try:
        liste = _klasor_listesi_raw(m)
        for k in liste:
            try:
                tip, st = m.status(_klasor_quot(k["ham"]), "(MESSAGES UNSEEN)")
                if tip == "OK" and st and st[0]:
                    metin = st[0].decode("utf-8", "replace")
                    mm = re.search(r"MESSAGES\s+(\d+)", metin)
                    uu = re.search(r"UNSEEN\s+(\d+)", metin)
                    k["toplam"] = int(mm.group(1)) if mm else 0
                    k["okunmamis"] = int(uu.group(1)) if uu else 0
            except Exception:
                pass
        return {"hesap": h["eposta"], "klasorler": liste}
    finally:
        try:
            m.logout()
        except Exception:
            pass


def arac_mail_listele(args):
    klasor = str(args.get("klasor") or "INBOX")
    limit = max(1, min(int(args.get("limit") or 30), 100))
    sayfa = max(1, int(args.get("sayfa") or 1))
    sadece_okunmamis = bool(args.get("sadece_okunmamis"))
    _, h = _hesap_sec(args.get("hesap"))
    m = _imap_baglan(h)
    try:
        _klasor_sec(m, klasor, salt_oku=True)
        kriter = "UNSEEN" if sadece_okunmamis else "ALL"
        tip, data = m.uid("search", None, kriter)
        if tip != "OK":
            raise ValueError("E-posta UID araması başarısız")
        tum = [u for u in (data[0] or b"").decode("ascii", "replace").split() if u]
        tum.reverse()  # en yeniden eskiye
        bas = (sayfa - 1) * limit
        dilim = tum[bas : bas + limit]
        return {
            "klasor": klasor,
            "toplam": len(tum),
            "sayfa": sayfa,
            "ileti_listesi": _uid_ozet(m, dilim),
        }
    finally:
        try:
            m.logout()
        except Exception:
            pass


def arac_mail_ara(args):
    klasor = str(args.get("klasor") or "INBOX")
    limit = max(1, min(int(args.get("limit") or 50), 100))
    sorgu = str(args.get("sorgu") or "").strip()
    kimden = str(args.get("kimden") or "").strip()
    konu = str(args.get("konu") or "").strip()
    sadece_okunmamis = bool(args.get("sadece_okunmamis"))
    _, h = _hesap_sec(args.get("hesap"))
    m = _imap_baglan(h)
    try:
        _klasor_sec(m, klasor, salt_oku=True)
        parcalar = []
        if sadece_okunmamis:
            parcalar.append("UNSEEN")
        ascii_hepsi = all(ord(c) < 128 for c in (sorgu + kimden + konu))
        if ascii_hepsi:
            if kimden:
                parcalar.extend(["FROM", f'"{kimden}"'])
            if konu:
                parcalar.extend(["SUBJECT", f'"{konu}"'])
            if sorgu:
                parcalar.extend(["TEXT", f'"{sorgu}"'])
        if not parcalar:
            parcalar = ["ALL"]
        tip, data = m.uid("search", None, *parcalar)
        if tip != "OK":
            tip, data = m.uid("search", None, "UNSEEN" if sadece_okunmamis else "ALL")
            ascii_hepsi = False
        tum = [u for u in (data[0] or b"").decode("ascii", "replace").split() if u]
        tum.reverse()
        if not ascii_hepsi and (sorgu or kimden or konu):
            # Türkçe/UTF-8 aramaları için son 400 üstbilgi üzerinde yerel filtreleme yap
            ozetler = _uid_ozet(m, tum[:400])
            qs, qf, qc = sorgu.lower(), kimden.lower(), konu.lower()
            eslesen = [
                o for o in ozetler
                if (not qf or qf in o["kimden"].lower())
                and (not qc or qc in o["konu"].lower())
                and (not qs or qs in o["konu"].lower() or qs in o["kimden"].lower() or qs in o["kime"].lower())
            ][:limit]
            return {"klasor": klasor, "eslesen": len(eslesen), "ileti_listesi": eslesen}
        return {"klasor": klasor, "eslesen": len(tum), "ileti_listesi": _uid_ozet(m, tum[:limit])}
    finally:
        try:
            m.logout()
        except Exception:
            pass


def arac_mail_oku(args):
    uid = str(args.get("uid") or "").strip()
    if not re.match(r"^\d+$", uid):
        raise ValueError("Geçerli bir sayısal UID verin")
    klasor = str(args.get("klasor") or "INBOX")
    max_kr = max(500, min(int(args.get("max_karakter") or 12000), 60000))
    _, h = _hesap_sec(args.get("hesap"))
    m = _imap_baglan(h)
    try:
        _klasor_sec(m, klasor, salt_oku=True)
        tip, data = m.uid("fetch", uid, "(FLAGS BODY.PEEK[])")
        if tip != "OK" or not data or not isinstance(data[0], tuple):
            raise ValueError(f"UID {uid} bulunamadı")
        msg = email.message_from_bytes(data[0][1], policy=email.policy.default)
        duz, html_parca, ekler = [], [], []
        if msg.is_multipart():
            for p in msg.walk():
                if p.is_multipart():
                    continue
                disp = str(p.get_content_disposition() or "")
                fname = p.get_filename()
                payload = p.get_payload(decode=True) or b""
                if disp == "attachment" or fname:
                    ekler.append({"ad": _mime_coz(fname) or "ek", "tur": p.get_content_type(), "boyut": len(payload)})
                    continue
                cs = p.get_content_charset() or "utf-8"
                metin = payload.decode(cs, "replace")
                ct = p.get_content_type()
                if ct == "text/plain":
                    duz.append(metin)
                elif ct == "text/html":
                    html_parca.append(metin)
        else:
            payload = msg.get_payload(decode=True) or b""
            metin = payload.decode(msg.get_content_charset() or "utf-8", "replace")
            if msg.get_content_type() == "text/html":
                html_parca.append(metin)
            else:
                duz.append(metin)
        icerik = "\n\n".join(duz).strip() or (_html_duzelt("\n".join(html_parca)) if html_parca else "")
        return {
            "uid": uid,
            "klasor": klasor,
            "konu": _mime_coz(msg.get("Subject")) or "(konusuz)",
            "kimden": _mime_coz(msg.get("From")),
            "kime": _mime_coz(msg.get("To")),
            "cc": _mime_coz(msg.get("Cc")),
            "tarih": str(msg.get("Date") or ""),
            "ekler": ekler,
            "icerik": icerik[:max_kr],
            "kisaltildi": len(icerik) > max_kr,
        }
    finally:
        try:
            m.logout()
        except Exception:
            pass


def _kalici_sil_ic(m, uid_list):
    kume = ",".join(uid_list)
    tip, _ = m.uid("store", kume, "+FLAGS", r"(\Deleted)")
    if tip != "OK":
        raise ValueError("Silme bayrağı yazılamadı")
    caps = {c.decode().upper() if isinstance(c, bytes) else str(c).upper()
            for c in getattr(m, "capabilities", ())}
    try:
        tip, _ = m.uid("EXPUNGE", kume)
    except (imaplib.IMAP4.error, AttributeError):
        tip = "BAD"
    if tip == "OK":
        return
    if "UIDPLUS" in caps:
        raise ValueError("UID EXPUNGE başarısız")
    tip, veri = m.uid("search", None, "DELETED")
    if tip != "OK" or not veri or not isinstance(veri[0], (bytes, str)):
        raise ValueError("Silinmiş iletiler doğrulanamadı")
    ham = veri[0].decode("ascii") if isinstance(veri[0], bytes) else veri[0]
    if set(ham.split()) - set(uid_list):
        raise ValueError("Başka silinmiş iletiler var; genel EXPUNGE engellendi")
    tip, _ = m.expunge()
    if tip != "OK":
        raise ValueError("EXPUNGE başarısız")


def _tasi_ic(m, uid_list, hedef):
    kume = ",".join(uid_list)
    hq = _klasor_quot(hedef)
    try:
        tip, _ = m.uid("move", kume, hq)
        if tip == "OK":
            return
    except Exception:
        pass
    tip, _ = m.uid("copy", kume, hq)
    if tip != "OK":
        raise ValueError(f"'{hedef}' klasörüne kopyalanamadı")
    _kalici_sil_ic(m, uid_list)


def arac_mail_tasi(args):
    uids = _uids_temiz(args.get("uids"))
    hedef = str(args.get("hedef_klasor") or "").strip()
    kaynak = str(args.get("kaynak_klasor") or "INBOX")
    if not hedef:
        raise ValueError("hedef_klasor gerekli")
    _, h = _hesap_sec(args.get("hesap"))
    m = _imap_baglan(h)
    try:
        _klasor_sec(m, kaynak, salt_oku=False)
        _tasi_ic(m, uids, hedef)
        return {"tamam": True, "tasinan_sayi": len(uids), "kaynak": kaynak, "hedef": hedef}
    finally:
        try:
            m.logout()
        except Exception:
            pass


def _cop_klasoru_bul(m):
    liste = _klasor_listesi_raw(m)
    for k in liste:
        if any(b.lower() == "\\trash" for b in k["bayraklar"]):
            return k["ham"]
    adaylar = ("trash", "inbox.trash", "deleted items", "deleted messages", "çöp", "çöp kutusu", "cop")
    for a in adaylar:
        for k in liste:
            if k["ad"].lower() == a or k["ham"].lower() == a:
                return k["ham"]
    return None


def arac_mail_sil(args):
    uids = _uids_temiz(args.get("uids"))
    klasor = str(args.get("klasor") or "INBOX")
    kalici = bool(args.get("kalici"))
    _, h = _hesap_sec(args.get("hesap"))
    m = _imap_baglan(h)
    try:
        _klasor_sec(m, klasor, salt_oku=False)
        kume = ",".join(uids)
        if not kalici:
            cop = _cop_klasoru_bul(m)
            if not cop or _imap_utf7_coz(cop).casefold() == _imap_utf7_coz(klasor).casefold():
                raise ValueError("Çöp klasörü bulunamadığı veya kaynak klasör zaten çöp klasörü olduğu için kalıcı olmayan silme yapılamadı.")
            if cop:
                _tasi_ic(m, uids, cop)
                return {"tamam": True, "silinen_sayi": len(uids), "yontem": f"Çöp klasörüne taşındı ({_imap_utf7_coz(cop)})"}
        _kalici_sil_ic(m, uids)
        return {"tamam": True, "silinen_sayi": len(uids), "yontem": "Kalıcı olarak silindi (EXPUNGE)"}
    finally:
        try:
            m.logout()
        except Exception:
            pass


def arac_mail_bayrak(args):
    uids = _uids_temiz(args.get("uids"))
    klasor = str(args.get("klasor") or "INBOX")
    okundu = args.get("okundu")
    yildizli = args.get("yildizli")
    if okundu is None and yildizli is None:
        raise ValueError("okundu veya yildizli alanlarından en az biri verilmeli")
    _, h = _hesap_sec(args.get("hesap"))
    m = _imap_baglan(h)
    try:
        _klasor_sec(m, klasor, salt_oku=False)
        kume = ",".join(uids)
        if okundu is not None:
            m.uid("store", kume, "+FLAGS" if okundu else "-FLAGS", r"(\Seen)")
        if yildizli is not None:
            m.uid("store", kume, "+FLAGS" if yildizli else "-FLAGS", r"(\Flagged)")
        return {"tamam": True, "guncellenen": len(uids)}
    finally:
        try:
            m.logout()
        except Exception:
            pass


def arac_mail_gonder(args):
    alici = str(args.get("alici") or "").strip()
    konu = str(args.get("konu") or "").strip()
    icerik = str(args.get("icerik") or "")
    cc = str(args.get("cc") or "").strip()
    if not alici or not konu:
        raise ValueError("alici ve konu zorunlu")
    _, h = _hesap_sec(args.get("hesap"))
    msg = email.message.EmailMessage()
    msg["From"] = h["eposta"]
    msg["To"] = alici
    if cc:
        msg["Cc"] = cc
    msg["Subject"] = konu
    msg.set_content(icerik)
    host = h.get("smtp_host") or h["imap_host"]
    port = int(h.get("smtp_port") or (465 if h.get("smtp_ssl", True) else 587))
    if h.get("smtp_ssl", True) or port == 465:
        with smtplib.SMTP_SSL(host, port, timeout=TIMEOUT, context=ssl.create_default_context()) as s:
            s.login(h.get("kullanici") or h["eposta"], h["parola"])
            s.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=TIMEOUT) as s:
            s.ehlo()
            s.starttls(context=ssl.create_default_context())
            s.ehlo()
            s.login(h.get("kullanici") or h["eposta"], h["parola"])
            s.send_message(msg)
    return {"tamam": True, "kimden": h["eposta"], "alici": alici, "konu": konu}


ISLEYICILER = {
    "mail_hesaplar": arac_mail_hesaplar,
    "mail_klasorler": arac_mail_klasorler,
    "mail_listele": arac_mail_listele,
    "mail_ara": arac_mail_ara,
    "mail_oku": arac_mail_oku,
    "mail_tasi": arac_mail_tasi,
    "mail_sil": arac_mail_sil,
    "mail_bayrak": arac_mail_bayrak,
    "mail_gonder": arac_mail_gonder,
}


def _mesaj_oku():
    inp = sys.stdin.buffer
    while True:
        ilk = inp.readline()
        if not ilk:
            return None, "ndjson"
        if ilk in (b"\r\n", b"\n"):
            continue
        if ilk.lower().startswith(b"content-length:"):
            uzunluk = int(ilk.split(b":", 1)[1].strip())
            while True:
                h = inp.readline()
                if not h or h in (b"\r\n", b"\n"):
                    break
            govde = inp.read(uzunluk)
            return json.loads(govde.decode("utf-8")), "lsp"
        return json.loads(ilk.decode("utf-8")), "ndjson"


def _mesaj_yaz(obj, bicim):
    veri = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    out = sys.stdout.buffer
    if bicim == "lsp":
        out.write(f"Content-Length: {len(veri)}\r\n\r\n".encode("ascii") + veri)
    else:
        out.write(veri + b"\n")
    out.flush()


def _istek_isle(req):
    rid = req.get("id")
    metot = req.get("method", "")
    params = req.get("params") or {}
    if metot == "initialize":
        proto = params.get("protocolVersion") or "2024-11-05"
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": proto,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "konsey-imap-mcp", "version": "1.0.0"},
        }}
    if metot == "notifications/initialized":
        return None
    if metot == "ping":
        return {"jsonrpc": "2.0", "id": rid, "result": {}}
    if metot == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": [t for t in ARACLAR if _yazma_acik() or t["name"] not in YAZMA_ARACLARI]}}
    if metot == "tools/call":
        ad = params.get("name", "")
        args = params.get("arguments") or {}
        if ad in YAZMA_ARACLARI and not _yazma_acik():
            return {"jsonrpc": "2.0", "id": rid, "result": {"isError": True, "content": [{"type": "text", "text": YAZMA_KAPALI_MESAJ}]}}
        fn = ISLEYICILER.get(ad)
        if not fn:
            return {"jsonrpc": "2.0", "id": rid, "result": {"isError": True, "content": [{"type": "text", "text": f"Bilinmeyen araç: {ad}"}]}}
        try:
            sonuc = fn(args)
            return {"jsonrpc": "2.0", "id": rid, "result": {"content": [{"type": "text", "text": json.dumps(sonuc, ensure_ascii=False, indent=2)}]}}
        except Exception as e:
            return {"jsonrpc": "2.0", "id": rid, "result": {"isError": True, "content": [{"type": "text", "text": f"HATA: {e}"}]}}
    if rid is None:
        return None
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"Method not found: {metot}"}}


def mcp_sunucu():
    while True:
        try:
            req, bicim = _mesaj_oku()
        except Exception:
            break
        if req is None:
            break
        yanit = _istek_isle(req)
        if yanit is not None:
            _mesaj_yaz(yanit, bicim)


def test():
    import subprocess
    from unittest.mock import Mock, patch

    assert _dpapi_coz("eski-duz-parola") == "eski-duz-parola"
    import ctypes
    from types import SimpleNamespace
    tamponlar = []
    def sahte_coz(girdi, desc, entropy, reserved, prompt, flags, cikti):
        ham = "p@rola \u011f\u00fc\u015f".encode("utf-8")
        tampon = ctypes.create_string_buffer(ham)
        tamponlar.append(tampon)
        cikti._obj.cbData = len(ham)
        cikti._obj.pbData = ctypes.addressof(tampon)
        return 1
    crypt = Mock(side_effect=sahte_coz)
    windll = SimpleNamespace(crypt32=SimpleNamespace(CryptUnprotectData=crypt), kernel32=SimpleNamespace(LocalFree=Mock()))
    with patch.object(os, "name", "nt"), patch.object(ctypes, "windll", windll, create=True):
        assert _dpapi_coz("dpapi:" + base64.b64encode(b"encrypted").decode("ascii")) == "p@rola \u011f\u00fc\u015f"
    crypt.assert_called_once()

    def hata_bekle(fn):
        try:
            fn()
        except ValueError:
            return
        raise AssertionError("ValueError bekleniyordu")

    for sonuc in (("NO", []), ValueError("TLS failed")):
        m = Mock()
        if isinstance(sonuc, Exception):
            m.starttls.side_effect = sonuc
        else:
            m.starttls.return_value = sonuc
        with patch.object(imaplib, "IMAP4", return_value=m):
            hata_bekle(lambda: _imap_baglan({"imap_host": "test", "imap_ssl": False}))
        m.login.assert_not_called()
        m.shutdown.assert_called_once()

    for cop, kaynak in ((None, "INBOX"), ("INBOX.&AMcA9g-p", "INBOX.Çöp")):
        m = Mock()
        with patch.dict(globals(), _hesap_sec=lambda _: (None, {}), _imap_baglan=lambda _: m,
                        _klasor_sec=lambda *a, **k: None, _cop_klasoru_bul=lambda _: cop):
            hata_bekle(lambda: arac_mail_sil({"uids": ["1"], "klasor": kaynak}))
        m.uid.assert_not_called()
        m.expunge.assert_not_called()

    for caps, deleted, store_ok in (((b"UIDPLUS",), b"1 2", True), ((), b"1 2", True), ((), b"1", True), ((), b"1", False)):
        m = Mock(capabilities=caps)
        m.uid.side_effect = lambda cmd, *a: (("OK" if store_ok else "NO", []) if cmd == "store" else
                                           ("OK" if caps else "BAD", []) if cmd == "EXPUNGE" else ("OK", [deleted]))
        m.expunge.return_value = ("OK", [])
        if not store_ok or (not caps and deleted == b"1 2"):
            hata_bekle(lambda: _kalici_sil_ic(m, ["1"]))
            m.expunge.assert_not_called()
        else:
            _kalici_sil_ic(m, ["1"])
            if caps:
                m.uid.assert_any_call("EXPUNGE", "1")
                m.expunge.assert_not_called()
            else:
                m.expunge.assert_called_once()
        if not store_ok:
            assert m.uid.call_count == 1
    assert _imap_utf7_coz("INBOX.&AMcA9g-p") == "INBOX.Çöp"
    assert _imap_utf7_kodla("INBOX.Çöp") == "INBOX.&AMcA9g-p"

    # NDJSON testi (yazma kapısı kapalı: yalnız okuma araçları)
    env0 = {k: v for k, v in os.environ.items() if k != "KONSEY_IMAP_YAZ"}
    p = subprocess.Popen([sys.executable, __file__], env=env0, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "mail_hesaplar", "arguments": {}}},
    ]
    girdi = "\n".join(json.dumps(m) for m in msgs) + "\n"
    out, err = p.communicate(girdi.encode("utf-8"), timeout=10)
    assert p.returncode == 0, err.decode("utf-8", "replace")
    satirlar = [json.loads(s) for s in out.decode("utf-8").splitlines() if s.strip()]
    assert len(satirlar) == 3
    assert satirlar[0]["result"]["serverInfo"]["name"] == "konsey-imap-mcp"
    arac_adlari = {t["name"] for t in satirlar[1]["result"]["tools"]}
    assert arac_adlari == set(ISLEYICILER) - YAZMA_ARACLARI, arac_adlari
    assert "aktif" in satirlar[2]["result"]["content"][0]["text"]

    # Content-Length (LSP) testi
    p2 = subprocess.Popen([sys.executable, __file__], env=env0, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    lsp_girdi = b"".join(
        (lambda b: f"Content-Length: {len(b)}\r\n\r\n".encode("ascii") + b)(json.dumps(m).encode("utf-8"))
        for m in msgs[:3]
    )
    out2, _ = p2.communicate(lsp_girdi, timeout=10)
    assert p2.returncode == 0 and b"Content-Length:" in out2 and b"konsey-imap-mcp" in out2
    print("imap_mcp self-check tamam")


if __name__ == "__main__":
    if "--test" in sys.argv:
        test()
    else:
        mcp_sunucu()
