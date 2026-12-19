"""Konsey belge -> Markdown donusturme ve bolumleme motoru.

Office Agent'in DocumentPackageService / DocumentPackageStore / DocumentChunkSelector
mimarisini stdlib + mevcut Python paketleriyle (fitz/pypdf, zipfile, ElementTree) uygular.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

DONUSTURUCU_SURUM = "konsey-md-3"
KAYNAK_BAYT_SINIR = 25_000_000
ZIP_ACIK_BAYT_SINIR = 100_000_000
ZIP_PARCA_SINIR = 10_000
METIN_KARAKTER_SINIR = 2_000_000
PDF_SAYFA_SINIR = 500
BOLUM_KARAKTER = 6_000
VARSAYILAN_DOSYA_BUTCE = 6_000
VARSAYILAN_TOPLAM_BUTCE = 12_000
OCR_SAYFA_SINIR = 20

GORSEL_UZANTI = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg", ".ico"}

_KILIT_SOZLUK_KILIDI = threading.Lock()
_BELGE_KILITLERI: dict[str, threading.Lock] = {}

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
S_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


class BelgeSinirHatasi(Exception):
    """Dosya veya acilmis arsiv boyut/parca sinirini asti."""


def _belge_kilidi(anahtar: str) -> threading.Lock:
    with _KILIT_SOZLUK_KILIDI:
        kilit = _BELGE_KILITLERI.get(anahtar)
        if kilit is None:
            kilit = threading.Lock()
            _BELGE_KILITLERI[anahtar] = kilit
        return kilit


def _tr_kucuk(s: str) -> str:
    return (s or "").replace("I", "ı").replace("İ", "i").lower().replace("\u0307", "")


def _tr_sayi_bicim(deger: float, ondalik: int = 2, binlik: bool = False) -> str:
    if ondalik <= 0:
        s = f"{deger:,.0f}" if binlik else f"{deger:.0f}"
        return s.replace(",", ".")
    s = f"{deger:,.{ondalik}f}" if binlik else f"{deger:.{ondalik}f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


def _sha256_metin(metin: str) -> str:
    return hashlib.sha256((metin or "").encode("utf-8")).hexdigest().upper()


def _sha256_dosya(yol: Path) -> str:
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        while True:
            parca = f.read(81_920)
            if not parca:
                break
            h.update(parca)
    return h.hexdigest().upper()


def _ek_tur(p: Path) -> str:
    if p.is_dir():
        return "klasor"
    return "gorsel" if p.suffix.lower() in GORSEL_UZANTI else "dosya"


def _local(tag: str) -> str:
    if not tag:
        return ""
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _zip_ac(yol: Path) -> zipfile.ZipFile:
    zf = zipfile.ZipFile(yol, "r")
    bilgiler = zf.infolist()
    if len(bilgiler) > ZIP_PARCA_SINIR:
        zf.close()
        raise BelgeSinirHatasi(f"Arşiv {ZIP_PARCA_SINIR} parça sınırını aşıyor; tam okunmadı.")
    toplam = sum(max(0, info.file_size) for info in bilgiler)
    if toplam > ZIP_ACIK_BAYT_SINIR:
        zf.close()
        raise BelgeSinirHatasi("Açılmış belge boyutu 100 MB sınırını aşıyor; tam okunmadı.")
    return zf


def _zip_xml(zf: zipfile.ZipFile, ad: str, zorunlu: bool = False) -> ET.Element | None:
    try:
        info = zf.getinfo(ad)
    except KeyError:
        for ad2 in zf.namelist():
            if ad2.lower() == ad.lower():
                info = zf.getinfo(ad2)
                break
        else:
            if zorunlu:
                raise ValueError(f"Arşiv içinde '{ad}' bulunamadı.")
            return None
    if info.file_size > ZIP_ACIK_BAYT_SINIR:
        raise BelgeSinirHatasi(f"'{ad}' bölümü 100 MB sınırını aşıyor.")
    veri = zf.read(info)
    return ET.fromstring(veri)


def _metin_coz(ham: bytes, kesin_metin: bool = False) -> tuple[str | None, str]:
    if ham.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            metin = ham.decode("utf-16").lstrip("\ufeff")
            if not kesin_metin and metin:
                ornekle = metin[:8192]
                kontrol = sum(1 for c in ornekle if ord(c) < 32 and c not in "\r\n\t\f")
                if kontrol > max(4, len(ornekle) * 0.05):
                    return None, "binary"
            return metin, "utf-16"
        except UnicodeDecodeError:
            pass
    if not kesin_metin and b"\x00" in ham[:65_536]:
        return None, "binary"
    for kodlama in ("utf-8-sig", "utf-8", "cp1254"):
        try:
            metin = ham.decode(kodlama)
            if not kesin_metin and metin:
                ornekle = metin[:8192]
                kontrol = sum(1 for c in ornekle if ord(c) < 32 and c not in "\r\n\t\f")
                if kontrol > max(4, len(ornekle) * 0.05):
                    return None, "binary"
            return metin.lstrip("\ufeff"), kodlama
        except UnicodeDecodeError:
            continue
    if kesin_metin:
        return ham.decode("utf-8", "replace").lstrip("\ufeff"), "utf-8-replace"
    return None, "binary"


def _metin_birimler(metin: str, on_id: str = "text", konum_onek: str = "Satır") -> list[dict]:
    birimler = []
    satirlar = (metin or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for bas in range(0, len(satirlar), 100):
        son = min(len(satirlar), bas + 100)
        parca = "\n".join(satirlar[bas:son])
        birimler.append({
            "id": f"{on_id}-{len(birimler) + 1}",
            "konum": f"{konum_onek} {bas + 1}–{son}",
            "md": parca,
            "yontem": "text",
        })
    return birimler


def _oku_metin(yol: Path) -> dict:
    uz = yol.suffix.lower()
    ham = yol.read_bytes()
    kesin = uz in {".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".html", ".htm", ".py", ".js", ".ts", ".css", ".yml", ".yaml", ".log", ".ini"}
    if not ham:
        durum = "failed" if uz in {".txt", ".md"} else "unsupported"
        uyari = [] if uz in {".txt", ".md"} else ["Dosya boş; okunabilir içerik bulunamadı."]
        return {"birimler": [], "uyarilar": uyari, "durum": durum}
    metin, _ = _metin_coz(ham, kesin_metin=kesin)
    if metin is None:
        return {
            "birimler": [],
            "uyarilar": ["Bu dosya ikili (metin dışı) veya doğrudan çözümlenemeyen bir biçimde; içeriği okunmadı ve uydurulmamalıdır."],
            "durum": "unsupported",
        }
    if not metin.strip():
        return {
            "birimler": [],
            "uyarilar": [] if uz in {".txt", ".md"} else ["Dosyada okunabilir metin içeriği bulunamadı."],
            "durum": "failed" if uz in {".txt", ".md"} else "unsupported",
        }
    return {"birimler": _metin_birimler(metin), "uyarilar": [], "durum": "ready"}


def _oku_udf(yol: Path) -> dict:
    """UYAP .udf/.udef dosyasini UTF-16 ofsetleriyle Markdown'a cevirir."""
    with _zip_ac(yol) as zf:
        root = _zip_xml(zf, "content.xml", zorunlu=True)
        if root is None or _local(root.tag) != "template":
            raise ValueError("UYAP UDF belge yapısı bulunamadı.")
        icerik_el = next((c for c in root if _local(c.tag) == "content"), None)
        metin = (icerik_el.text or "") if icerik_el is not None else ""
        if len(metin) > METIN_KARAKTER_SINIR:
            return {"birimler": [], "uyarilar": ["UDF metni 2.000.000 karakter sınırını aşıyor."], "durum": "too_large"}
        if not metin.strip():
            return {"birimler": [], "uyarilar": ["UDF içinde okunabilir metin bulunamadı."], "durum": "failed"}

        uyarilar: list[str] = []
        uyari_set: set[str] = set()

        def uyari_ekle(msg: str) -> None:
            if msg not in uyari_set:
                uyari_set.add(msg)
                uyarilar.append(msg)

        if any(ad.lower().endswith(".sgn") for ad in zf.namelist()):
            uyari_ekle("UDF elektronik imza içeriyor; MD kopyası imzayı taşımaz ve imza geçerliliği bu işlemde doğrulanmaz.")

        utf16_bytes = metin.encode("utf-16-le")
        utf16_len = len(utf16_bytes) // 2
        kaplanan = bytearray(utf16_len)
        duzen_bozuk = [False]

        def dilim_utf16(bas: int, uzunluk: int) -> str:
            return utf16_bytes[bas * 2:(bas + uzunluk) * 2].decode("utf-16-le", "replace")

        def ciz(el: ET.Element, derinlik: int = 0) -> str:
            if derinlik > 64:
                raise ValueError("UDF iç içe bölüm sınırı aşıldı.")
            ad = _local(el.tag)
            if ad in {"content", "space", "tab"}:
                try:
                    bas = int(el.attrib.get("startOffset", ""))
                    uzunluk = int(el.attrib.get("length", ""))
                except ValueError:
                    duzen_bozuk[0] = True
                    return ""
                if bas < 0 or uzunluk < 0 or bas > utf16_len or uzunluk > utf16_len - bas:
                    duzen_bozuk[0] = True
                    return ""
                kaplanan[bas:bas + uzunluk] = b"\x01" * uzunluk
                deger = dilim_utf16(bas, uzunluk)
                if el.attrib.get("bold") == "true" and deger.strip():
                    sag = deger.rstrip("\r\n")
                    son = deger[len(sag):]
                    return f"**{sag}**{son}"
                return deger
            if ad == "image":
                uyari_ekle("UDF görüntü içeriyor; görüntüdeki bilgi kaynak belgede incelenmelidir.")
                return ""
            if ad == "table":
                if any(_local(d.tag) == "table" and d is not el for d in el.iter()):
                    uyari_ekle("UDF iç içe tablo içeriyor; hücre metinleri çıkarıldı, tablo düzeni kaynakta kontrol edilmelidir.")
                satirlar = []
                for tr in el:
                    if _local(tr.tag) != "row":
                        continue
                    hucreler = []
                    for tc in tr:
                        if _local(tc.tag) != "cell":
                            continue
                        ic = "".join(ciz(c, derinlik + 1) for c in tc)
                        ic = ic.strip().replace("|", "\\|").replace("\r", "").replace("\n", "<br>")
                        hucreler.append(ic)
                    satirlar.append(hucreler)
                if not satirlar:
                    duzen_bozuk[0] = True
                    return ""
                sutun = max((len(s) for s in satirlar), default=0)
                if sutun == 0:
                    duzen_bozuk[0] = True
                    return ""

                def satir_yaz(h: list[str]) -> str:
                    dolu = list(h) + [""] * (sutun - len(h))
                    return "| " + " | ".join(dolu) + " |"

                tablo_satir = []
                for idx, h in enumerate(satirlar):
                    tablo_satir.append(satir_yaz(h))
                    if idx == 0:
                        tablo_satir.append(satir_yaz(["---"] * sutun))
                for d in el.iter():
                    if any(_local(k) in {"colspan", "rowspan", "colSpan", "rowSpan"} for k in d.attrib):
                        uyari_ekle("UDF birleşik hücre düzeni MD kopyasında sadeleştirildi.")
                        break
                return "\n".join(tablo_satir) + "\n"

            if ad not in {"paragraph", "cell", "header", "footer", "page-break", "elements"}:
                uyari_ekle("UDF özel düzen öğeleri içeriyor; görünüm kaynak belgede kontrol edilmelidir.")
            icerik = "".join(ciz(c, derinlik + 1) for c in el)
            return icerik.rstrip("\r\n") + "\n" if ad == "paragraph" else icerik

        ogeler = next((c for c in root if _local(c.tag) == "elements"), None)
        birimler: list[dict] = []
        p_no = 0
        t_no = 0
        if ogeler is not None:
            for el in ogeler:
                md = ciz(el)
                if not md.strip():
                    continue
                ad = _local(el.tag)
                if ad == "table":
                    t_no += 1
                    konum = f"UDF tablo {t_no}"
                elif ad == "header":
                    konum = "UDF üst bilgi"
                elif ad == "footer":
                    konum = "UDF alt bilgi"
                else:
                    p_no += 1
                    konum = f"UDF paragraf {p_no}"
                birimler.append({
                    "id": f"udf-{len(birimler) + 1}",
                    "konum": konum,
                    "md": md.rstrip(),
                    "yontem": "text",
                })

        acikta_karakter = False
        if not duzen_bozuk[0]:
            for idx in range(utf16_len):
                if not kaplanan[idx]:
                    ch = dilim_utf16(idx, 1)
                    if not ch.isspace() and ch != "\ufffc":
                        acikta_karakter = True
                        break
        if duzen_bozuk[0] or acikta_karakter or not birimler:
            uyari_ekle("UDF düzen bilgisi eksik veya uyumsuz; metnin tamamı düz metin olarak korundu. Paragraf ve tablo düzenini kaynakta kontrol edin.")
            birimler = _metin_birimler(metin, on_id="udf-text", konum_onek="UDF metin satır")

        return {
            "birimler": birimler,
            "uyarilar": uyarilar,
            "durum": "partial" if uyarilar else "ready",
        }


def _oku_docx(yol: Path) -> dict:
    """Word (.docx) belgesini basliklar, listeler, tablolar, dipnotlar ve degisikliklerle Markdown'a cevirir."""
    W = f"{{{W_NS}}}"
    with _zip_ac(yol) as zf:
        doc = _zip_xml(zf, "word/document.xml", zorunlu=True)
        assert doc is not None
        uyarilar: list[str] = []
        uyari_set: set[str] = set()

        def uyari_ekle(msg: str) -> None:
            if msg not in uyari_set:
                uyari_set.add(msg)
                uyarilar.append(msg)

        if any(e.tag in {W + "ins", W + "del"} for e in doc.iter()):
            uyari_ekle("İzlenen değişiklik var; eklenen ve silinen metinler ayrı işaretlenmiştir. Nihai metni kaynakla doğrulayın.")
        if any(e.tag in {W + "drawing", W + "pict"} for e in doc.iter()):
            uyari_ekle("Belgede görüntü/çizim var; MD bunların görsel içeriğini doğrulamaz.")

        stiller: dict[str, str | None] = {}
        styles_xml = _zip_xml(zf, "word/styles.xml", zorunlu=False)
        if styles_xml is not None:
            for st in styles_xml.iter(W + "style"):
                sid = st.attrib.get(W + "styleId")
                if not sid:
                    continue
                ol = next(st.iter(W + "outlineLvl"), None)
                stiller[sid] = ol.attrib.get(W + "val") if ol is not None else None

        def inline(el: ET.Element) -> str:
            t = el.tag
            if t == W + "del":
                return "[Silinmiş: " + "".join((x.text or "") for x in el.iter(W + "delText")) + "]"
            if t == W + "ins":
                return "[Eklenmiş: " + "".join((x.text or "") for x in el.iter(W + "t")) + "]"
            if t in {W + "t", W + "delText"}:
                return el.text or ""
            if t == W + "tab":
                return "\t"
            if t == W + "br":
                return "\n"
            if t == W + "footnoteReference":
                return f"[Dipnot {el.attrib.get(W + 'id', '?')}]"
            return "".join(inline(c) for c in el)

        birimler: list[dict] = []

        def ekle(el: ET.Element) -> None:
            t = el.tag
            if t == W + "p":
                metin = inline(el)
                ppr = el.find(W + "pPr")
                seviye = None
                if ppr is not None:
                    ol = ppr.find(W + "outlineLvl")
                    if ol is not None:
                        seviye = ol.attrib.get(W + "val")
                    if seviye is None:
                        ps = ppr.find(W + "pStyle")
                        if ps is not None:
                            seviye = stiller.get(ps.attrib.get(W + "val", ""))
                if seviye is not None:
                    try:
                        num = int(seviye)
                        metin = ("#" * max(1, min(6, num + 1))) + " " + metin
                    except ValueError:
                        pass
                elif ppr is not None and ppr.find(W + "numPr") is not None:
                    metin = "- " + metin
                konum = f"Word paragraf {len(birimler) + 1}"
            elif t == W + "tbl":
                satirlar = []
                for tr in el.findall(W + "tr"):
                    hucreler = []
                    for tc in tr.findall(W + "tc"):
                        parca = " / ".join(inline(p) for p in tc.iter(W + "p"))
                        hucreler.append(parca.replace("|", "\\|").replace("\n", " "))
                    satirlar.append(hucreler)
                sutun = max((len(r) for r in satirlar), default=0)
                if sutun == 0:
                    return
                tablo_satir = [
                    "| " + " | ".join(r + [""] * max(0, sutun - len(r))) + " |"
                    for r in satirlar
                ]
                if tablo_satir:
                    tablo_satir.insert(1, "| " + " | ".join(["---"] * sutun) + " |")
                metin = "\n".join(tablo_satir)
                konum = f"Word tablo {len(birimler) + 1}"
                if any(d.tag in {W + "gridSpan", W + "vMerge"} for d in el.iter()):
                    uyari_ekle("Birleşik Word tablo hücreleri var; düzeni kaynakta doğrulayın.")
                if any(d.tag == W + "tbl" and d is not el for d in el.iter()):
                    uyari_ekle("İç içe Word tabloları düzleştirildi; hücre ilişkilerini kaynakta doğrulayın.")
            else:
                if t == W + "altChunk":
                    uyari_ekle("Harici Word içeriği otomatik okunmadı.")
                for c in el:
                    ekle(c)
                return

            if metin.strip():
                birimler.append({"id": f"word-{len(birimler) + 1}", "konum": konum, "md": metin, "yontem": "text"})

        body = doc.find(W + "body")
        if body is not None:
            for c in body:
                ekle(c)

        for parca_ad in sorted(zf.namelist()):
            if re.match(r"^word/(header|footer)\d+\.xml$", parca_ad, re.I):
                ek_xml = _zip_xml(zf, parca_ad, zorunlu=False)
                if ek_xml is None:
                    continue
                metin = "\n".join(inline(p) for p in ek_xml.iter(W + "p"))
                etiket = "Üst bilgi" if "header" in parca_ad.lower() else "Alt bilgi"
                if metin.strip():
                    birimler.append({
                        "id": f"word-{len(birimler) + 1}",
                        "konum": f"{etiket} {Path(parca_ad).name}",
                        "md": metin,
                        "yontem": "text",
                    })
                if any(e.tag in {W + "drawing", W + "pict"} for e in ek_xml.iter()):
                    uyari_ekle(f"{etiket} görüntü/çizim içeriyor; kaynakta incelenmelidir.")

        for yol_ic, ad in (("word/footnotes.xml", "Dipnot"), ("word/endnotes.xml", "Sonnot"), ("word/comments.xml", "Yorum")):
            ek_xml = _zip_xml(zf, yol_ic, zorunlu=False)
            if ek_xml is None:
                continue
            for not_el in ek_xml:
                nid = not_el.attrib.get(W + "id", "?")
                if nid.startswith("-") or (W + "type") in not_el.attrib:
                    continue
                icerik = "\n".join(inline(p) for p in not_el.iter(W + "p"))
                if icerik.strip():
                    birimler.append({"id": f"word-{len(birimler) + 1}", "konum": f"{ad} {nid}", "md": icerik, "yontem": "text"})
            if ad == "Yorum":
                uyari_ekle("Word yorumları okuma paketine ayrı eklenmiştir.")

        kismi = any(("otomatik okunmadı" in u or "görüntü" in u.lower() or "İç içe" in u) for u in uyarilar)
        durum = "failed" if not birimler else ("partial" if kismi else "ready")
        return {"birimler": birimler, "uyarilar": uyarilar, "durum": durum}


def _excel_sutun_adi(sayi: int) -> str:
    ad = ""
    while sayi > 0:
        sayi -= 1
        ad = chr(65 + sayi % 26) + ad
        sayi //= 26
    return ad


def _excel_kacis(deger: str) -> str:
    return (deger or "").replace("|", "\\|").replace("\r\n", " / ").replace("\n", " / ").replace("\r", " / ")


def _excel_bicimle(sayi: float, fid: str, bicimler: dict[str, str], date1904: bool, uyarilar: set[str]) -> str:
    kod = bicimler.get(fid, "")
    if kod and re.fullmatch(r"0+", kod):
        try:
            return str(int(round(sayi))).zfill(len(kod))
        except (ValueError, OverflowError):
            pass
    try:
        zaman_id = int(fid)
    except ValueError:
        zaman_id = -1
    if 18 <= zaman_id <= 21 or 45 <= zaman_id <= 47:
        try:
            sure = _dt.timedelta(days=float(sayi))
            if zaman_id == 46:
                toplam_sa = int(sure.total_seconds() // 3600)
                dak = int((sure.total_seconds() % 3600) // 60)
                sn = int(sure.total_seconds() % 60)
                return f"{toplam_sa}:{dak:02d}:{sn:02d}"
            if zaman_id == 45:
                dak = int(sure.total_seconds() // 60) % 60
                sn = int(sure.total_seconds() % 60)
                return f"{dak:02d}:{sn:02d}"
            if zaman_id == 47:
                dak = int(sure.total_seconds() // 60) % 60
                sn = int(sure.total_seconds() % 60)
                onda = int(sure.microseconds // 100_000)
                return f"{dak:02d}{sn:02d}.{onda}"
            baz = _dt.datetime(2000, 1, 1) + _dt.timedelta(seconds=sure.seconds, microseconds=sure.microseconds)
            if zaman_id == 18:
                sa = baz.hour % 12 or 12
                return f"{sa}:{baz.minute:02d} {'ÖÖ' if baz.hour < 12 else 'ÖS'}"
            if zaman_id == 19:
                sa = baz.hour % 12 or 12
                return f"{sa}:{baz.minute:02d}:{baz.second:02d} {'ÖÖ' if baz.hour < 12 else 'ÖS'}"
            return baz.strftime("%H:%M" if zaman_id == 20 else "%H:%M:%S")
        except (OverflowError, ValueError):
            uyarilar.add("Excel saat/süre aralığı çözülemedi; ham değer korunmuştur.")
            return str(sayi)

    tarih_mi = (14 <= zaman_id <= 17 or zaman_id == 22) or (
        bool(kod) and bool(re.search(r"[dy]", kod, re.I)) and "[" not in kod
    )
    if tarih_mi:
        try:
            if not date1904 and 60 <= sayi < 61:
                uyarilar.add("Excel'in 1900 artık gün değeri gerçek takvim tarihi değildir; ham değer korunmuştur.")
                return str(sayi)
            if date1904:
                tarih = _dt.datetime(1904, 1, 1) + _dt.timedelta(days=float(sayi))
            else:
                # Excel 1900 seri numarasi: 1900-02-29 hayali artik gunu duzeltmesi
                duzeltilmis = sayi + 1 if sayi < 60 else sayi
                tarih = _dt.datetime(1899, 12, 30) + _dt.timedelta(days=float(duzeltilmis))
            if sayi % 1 != 0:
                return tarih.strftime("%d.%m.%Y %H:%M:%S")
            return tarih.strftime("%d.%m.%Y")
        except (OverflowError, ValueError):
            uyarilar.add("Excel tarih değeri takvim aralığı dışında; ham değer korundu.")

    if kod == "#,##0.00" or fid == "4":
        return _tr_sayi_bicim(sayi, 2, binlik=True)
    if fid == "2" or kod == "0.00":
        return _tr_sayi_bicim(sayi, 2, binlik=False)
    if fid in {"9", "10"}:
        return _tr_sayi_bicim(sayi * 100.0, 0 if fid == "9" else 2, binlik=False) + "%"
    if fid != "0" and not tarih_mi:
        uyarilar.add("Bazı Excel özel biçimleri birebir çözülemedi; kayıtlı ham değerler ayrıca korunmuştur.")
    if float(sayi).is_integer():
        return str(int(sayi))
    return str(sayi).replace(".", ",")


def _oku_xlsx(yol: Path) -> dict:
    """Excel (.xlsx) calisma kitabini satir bazli Markdown tablolarina cevirir."""
    S = f"{{{S_NS}}}"
    R_ID = f"{{{R_NS}}}id"
    with _zip_ac(yol) as zf:
        wb = _zip_xml(zf, "xl/workbook.xml", zorunlu=True)
        rels = _zip_xml(zf, "xl/_rels/workbook.xml.rels", zorunlu=True)
        assert wb is not None and rels is not None

        paylasilan: list[str] = []
        sst = _zip_xml(zf, "xl/sharedStrings.xml", zorunlu=False)
        if sst is not None:
            for si in sst.iter(S + "si"):
                paylasilan.append("".join((t.text or "") for t in si.iter(S + "t")))

        stiller = _zip_xml(zf, "xl/styles.xml", zorunlu=False)
        bicimler: dict[str, str] = {}
        xfs: list[str] = []
        if stiller is not None:
            for nf in stiller.iter(S + "numFmt"):
                nid = nf.attrib.get("numFmtId")
                if nid is not None:
                    bicimler[nid] = nf.attrib.get("formatCode", "")
            cxfs = stiller.find(S + "cellXfs")
            if cxfs is not None:
                for xf in cxfs.findall(S + "xf"):
                    xfs.append(xf.attrib.get("numFmtId", "0"))

        wb_pr = wb.find(S + "workbookPr")
        date1904 = (wb_pr is not None and wb_pr.attrib.get("date1904") in {"1", "true"})

        rel_map: dict[str, tuple[str, str]] = {}
        for rel in rels:
            rid = rel.attrib.get("Id", "")
            target = rel.attrib.get("Target", "")
            tmode = rel.attrib.get("TargetMode", "")
            if rid:
                rel_map[rid] = (target, tmode)

        birimler: list[dict] = []
        uyarilar: set[str] = set()
        kismi = False
        toplam_karakter = 0

        for sheet in wb.iter(S + "sheet"):
            ad = sheet.attrib.get("name") or "Adsız çalışma sayfası"
            if sheet.attrib.get("state") in {"hidden", "veryHidden"}:
                uyarilar.add(f"Gizli çalışma sayfası '{ad}' verileri de okunmuştur.")
            rid = sheet.attrib.get(R_ID, "")
            hedef, mod = rel_map.get(rid, ("", ""))
            if not hedef or mod == "External":
                uyarilar.add(f"Harici veya eksik çalışma sayfası '{ad}' okunmadı.")
                kismi = True
                continue
            parca = hedef.lstrip("/") if hedef.startswith("/") else "xl/" + hedef
            if any(p in {"..", "."} for p in parca.split("/")) or ":" in parca or "\\" in parca:
                raise ValueError("Geçersiz çalışma sayfası yolu.")
            sheet_xml = _zip_xml(zf, parca, zorunlu=True)
            assert sheet_xml is not None
            if any(sheet_xml.iter(S + "mergeCell")):
                uyarilar.add(f"'{ad}' birleşik hücreleri var; adresler korunur, görsel düzen kaynakta doğrulanmalıdır.")
            if any(sheet_xml.iter(S + "autoFilter")):
                uyarilar.add(f"'{ad}' filtre tanımı var; okuma tüm kaynak satırlarını içerir.")

            for row in sheet_xml.iter(S + "row"):
                if row.attrib.get("hidden") in {"1", "true"}:
                    uyarilar.add(f"'{ad}' gizli satırlar da okunmuştur.")
                satir_no = row.attrib.get("r", "?")
                satir_hucreler = []
                sutun_idx = 0
                for cell in row.findall(S + "c"):
                    sutun_idx += 1
                    adres = cell.attrib.get("r") or (_excel_sutun_adi(sutun_idx) + satir_no)
                    v_el = cell.find(S + "v")
                    f_el = cell.find(S + "f")
                    ham = v_el.text if v_el is not None else None
                    formul = f_el.text if f_el is not None else None
                    if f_el is not None and not formul:
                        formul = f"[Paylaşılan/dizi formülü: {f_el.attrib.get('si', 'kaynakta doğrulayın')}]"
                    tip = cell.attrib.get("t")
                    if tip == "inlineStr":
                        deger = "".join((t.text or "") for t in cell.iter(S + "t"))
                    else:
                        deger = ham or ""
                    if tip == "s":
                        try:
                            idx = int(ham or "")
                            if 0 <= idx < len(paylasilan):
                                deger = paylasilan[idx]
                            else:
                                uyarilar.add(f"'{ad}' {adres}: paylaşılan metin çözülemedi.")
                                kismi = True
                        except ValueError:
                            uyarilar.add(f"'{ad}' {adres}: paylaşılan metin çözülemedi.")
                            kismi = True

                    gosterim = deger
                    if tip in {None, "n"} and deger:
                        try:
                            sayisal = float(deger)
                            s_idx = int(cell.attrib.get("s", "0"))
                            stil_id = xfs[s_idx] if 0 <= s_idx < len(xfs) else "0"
                            gosterim = _excel_bicimle(sayisal, stil_id, bicimler, date1904, uyarilar)
                        except ValueError:
                            pass
                    if formul is not None:
                        uyarilar.add("Formül hesaplanmadı; dosyadaki kayıtlı sonucun güncelliği doğrulanmadı. Hesaplama için asıl Excel'i kullanın.")
                        if ham is None:
                            gosterim = "[Kayıtlı sonuç yok]"
                    if not deger and formul is None:
                        continue
                    satir_hucreler.append((adres, gosterim, formul or "", ham or ""))

                if not satir_hucreler:
                    continue
                tablo = "| Hücre | Değer (Türkçe gösterim) | Formül | Kayıtlı ham değer |\n| --- | --- | --- | --- |\n" + "\n".join(
                    f"| {adr} | {_excel_kacis(gos)} | {_excel_kacis(frm)} | {_excel_kacis(hm)} |"
                    for adr, gos, frm, hm in satir_hucreler
                )
                birimler.append({
                    "id": f"excel-{len(birimler) + 1}",
                    "konum": f"Excel '{ad}' {satir_hucreler[0][0]}:{satir_hucreler[-1][0]}",
                    "md": tablo,
                    "yontem": "text",
                })
                toplam_karakter += len(tablo)
                if toplam_karakter > METIN_KARAKTER_SINIR:
                    return {"birimler": [], "uyarilar": ["Excel metin sınırını aşıyor; tam okunmadı."], "durum": "too_large"}

            if any(c.attrib.get("hidden") in {"1", "true"} for c in sheet_xml.iter(S + "col")):
                uyarilar.add(f"'{ad}' gizli sütunlar da okunmuştur.")

        durum = "partial" if kismi else ("failed" if not birimler else "ready")
        return {"birimler": birimler, "uyarilar": sorted(uyarilar), "durum": durum}


def _oku_csv(yol: Path) -> dict:
    metin, _ = _metin_coz(yol.read_bytes(), kesin_metin=True)
    metin = metin or ""
    sayim = {",": 0, ";": 0, "\t": 0}
    tirnak_ic = False
    i = 0
    n = len(metin)
    while i < n:
        c = metin[i]
        if c == '"':
            if tirnak_ic and i + 1 < n and metin[i + 1] == '"':
                i += 2
                continue
            tirnak_ic = not tirnak_ic
        elif not tirnak_ic:
            if c in "\r\n":
                break
            if c in sayim:
                sayim[c] += 1
        i += 1
    ayrac = max(sayim.items(), key=lambda kv: kv[1])[0]

    satirlar: list[dict] = []
    degerler: list[str] = []
    tampon: list[str] = []
    tirnak = False

    def satir_bitir() -> None:
        degerler.append("".join(tampon))
        tampon.clear()
        if any(v for v in degerler):
            tablo = "| Sütun | Değer |\n| --- | --- |\n" + "\n".join(
                f"| {_excel_sutun_adi(idx + 1)} | {_excel_kacis(val)} |"
                for idx, val in enumerate(degerler)
            )
            satirlar.append({
                "id": f"csv-{len(satirlar) + 1}",
                "konum": f"CSV kayıt {len(satirlar) + 1}",
                "md": tablo,
                "yontem": "text",
            })
        degerler.clear()

    i = 0
    while i < n:
        c = metin[i]
        if c == '"':
            if tirnak and i + 1 < n and metin[i + 1] == '"':
                tampon.append('"')
                i += 2
                continue
            tirnak = not tirnak
        elif not tirnak and c == ayrac:
            degerler.append("".join(tampon))
            tampon.clear()
        elif not tirnak and c in "\r\n":
            satir_bitir()
            if c == "\r" and i + 1 < n and metin[i + 1] == "\n":
                i += 2
                continue
        else:
            tampon.append(c)
        i += 1
    if tirnak:
        raise ValueError("CSV tırnaklı alan kapanmamış; kayıtlar doğrulanamadı.")
    if tampon or degerler:
        satir_bitir()
    return {"birimler": satirlar, "uyarilar": [], "durum": "ready" if satirlar else "failed"}


_OCR_PS_KOD = r"""
param([Parameter(Mandatory=$true)][string]$PdfPath, [int]$PageNumber = 1)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$result = @{ pageNumber=$PageNumber; text=''; language=''; status='failed'; error='' }
$stream = $null; $page = $null; $bitmap = $null
try {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
    $null = [Windows.Data.Pdf.PdfDocument, Windows.Data.Pdf, ContentType=WindowsRuntime]
    $null = [Windows.Data.Pdf.PdfPageRenderOptions, Windows.Data.Pdf, ContentType=WindowsRuntime]
    $null = [Windows.Storage.Streams.InMemoryRandomAccessStream, Windows.Storage.Streams, ContentType=WindowsRuntime]
    $null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
    $null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
    $null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
    $null = [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime]
    $asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 } | Select-Object -First 1
    function Await-Result($operation, [Type]$type) { $task=$asTask.MakeGenericMethod($type).Invoke($null,@($operation)); $task.Wait(); $task.Result }
    $language = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | Where-Object { $_.LanguageTag -like 'tr*' } | Select-Object -First 1
    if (-not $language) { throw 'Windows Türkçe görüntüden okuma dili yüklü değil.' }
    $result.language=$language.LanguageTag
    $engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
    if (-not $engine) { throw 'Türkçe OCR motoru açılamadı.' }
    $file=Await-Result ([Windows.Storage.StorageFile]::GetFileFromPathAsync([IO.Path]::GetFullPath($PdfPath))) ([Windows.Storage.StorageFile])
    $pdf=Await-Result ([Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($file)) ([Windows.Data.Pdf.PdfDocument])
    if ($PageNumber -lt 1 -or $PageNumber -gt $pdf.PageCount) { throw 'PDF sayfa numarası geçersiz.' }
    $page=$pdf.GetPage([uint32]($PageNumber-1))
    $options=New-Object Windows.Data.Pdf.PdfPageRenderOptions
    $scale=[Math]::Min(2000/[Math]::Max($page.Size.Width,$page.Size.Height),3)
    $options.DestinationWidth=[uint32][Math]::Max(1,[Math]::Round($page.Size.Width*$scale))
    $options.DestinationHeight=[uint32][Math]::Max(1,[Math]::Round($page.Size.Height*$scale))
    $stream=New-Object Windows.Storage.Streams.InMemoryRandomAccessStream
    $actionMethod=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and -not $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 } | Select-Object -First 1
    $actionTask=$actionMethod.Invoke($null,@($page.RenderToStreamAsync($stream,$options))); $actionTask.Wait()
    $stream.Seek(0)
    $decoder=Await-Result ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap=Await-Result ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $ocr=Await-Result ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    $result.text=$ocr.Text
    if ([string]::IsNullOrWhiteSpace($ocr.Text)) { throw 'Bu sayfadan okunabilir metin çıkarılamadı.' }
    $result.status='ready'
} catch { $result.error=$_.Exception.Message }
finally { if ($bitmap) {$bitmap.Dispose()}; if ($stream) {$stream.Dispose()}; if ($page) {$page.Dispose()} }
$result | ConvertTo-Json -Compress -Depth 4
"""


def _pdf_ocr_sayfa(yol: Path, sayfa_no: int) -> dict | None:
    if os.name != "nt":
        return None
    ps = shutil.which("powershell.exe") or shutil.which("powershell")
    if not ps:
        return None
    try:
        r = subprocess.run(
            [ps, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", f"& {{\n{_OCR_PS_KOD}\n}} -PdfPath $env:KONSEY_OCR_PDF -PageNumber ([int]$env:KONSEY_OCR_SAYFA)"],
            capture_output=True,
            env={**os.environ, "KONSEY_OCR_PDF": str(yol), "KONSEY_OCR_SAYFA": str(sayfa_no)},  # -Command'da $args boş kalır; yol ortam değişkeniyle geçer
            timeout=60,  # makine meşgulken PowerShell/WinRT soğuk açılışı 25 sn'yi aşabiliyor
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        out = r.stdout.decode("utf-8", "replace").strip()
        if not out:
            return None
        veri = json.loads(out.splitlines()[-1])
        if veri.get("status") == "ready" and (veri.get("text") or "").strip():
            return veri
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    return None


def _oku_pdf(yol: Path) -> dict:
    """PDF belgesini sayfa bazinda Markdown'a cevirir; tarali sayfalarda Windows Turkce OCR dener."""
    sayfalar: list[tuple[int, str, bool]] = []
    try:
        try:
            import pymupdf as fitz
        except ImportError:
            import fitz  # PyMuPDF
        with fitz.open(str(yol)) as doc:
            if len(doc) > PDF_SAYFA_SINIR:
                return {"birimler": [], "uyarilar": [f"PDF {PDF_SAYFA_SINIR} sayfa sınırını aşıyor; tam okunmadı."], "durum": "too_large"}
            for i, page in enumerate(doc, 1):
                metin = page.get_text("text") or ""
                gorsel_var = bool(page.get_images(full=False))
                if not gorsel_var and len(metin.strip()) < 20:  # yazısı eğriye çevrilmiş/vektör çizim sayfa: OCR yine okuyabilir
                    gorsel_var = bool(page.get_drawings())
                sayfalar.append((i, metin, gorsel_var))
    except ImportError:
        import pypdf
        reader = pypdf.PdfReader(str(yol))
        if len(reader.pages) > PDF_SAYFA_SINIR:
            return {"birimler": [], "uyarilar": [f"PDF {PDF_SAYFA_SINIR} sayfa sınırını aşıyor; tam okunmadı."], "durum": "too_large"}
        for i, page in enumerate(reader.pages, 1):
            metin = page.extract_text() or ""
            gorsel_var = False
            try:
                gorsel_var = bool(page.images)
            except Exception:
                pass
            sayfalar.append((i, metin, gorsel_var))

    birimler: list[dict] = []
    uyarilar: list[str] = []
    eksik = False
    ocr_deneme = 0
    for sayfa_no, metin, gorsel_var in sayfalar:
        temiz = metin.strip()
        if not temiz or (len(temiz) < 20 and gorsel_var):
            ocr_ok = False
            if gorsel_var and ocr_deneme < OCR_SAYFA_SINIR:
                ocr_deneme += 1
                ocr = _pdf_ocr_sayfa(yol, sayfa_no)
                if ocr is not None:
                    ocr_metin = (ocr.get("text") or "").strip()
                    md = ocr_metin if not temiz else f"Metin katmanı:\n{metin}\n\nGörüntüden okunan:\n{ocr_metin}"
                    birimler.append({"id": f"pdf-{sayfa_no}", "konum": f"PDF sayfa {sayfa_no}", "md": md, "yontem": "ocr"})
                    uyarilar.append(f"PDF sayfa {sayfa_no}: görüntüden okundu; tarih, tutar ve dosya numaralarını kaynak sayfada doğrulayın.")
                    ocr_ok = True
            if not ocr_ok:
                eksik = True
                uyarilar.append(f"PDF sayfa {sayfa_no}: yeterli metin çıkarılamadı; boş sayfa, çizim veya tarama olabilir. Görüntü incelemesi/OCR gerekli.")
                icerik = metin if temiz else f"[PDF sayfa {sayfa_no}: metin okunamadı; kaynak sayfa incelemesi gerekli.]"
                birimler.append({"id": f"pdf-{sayfa_no}", "konum": f"PDF sayfa {sayfa_no}", "md": icerik, "yontem": "text"})
        else:
            if gorsel_var:
                uyarilar.append(f"PDF sayfa {sayfa_no}: metne ek görüntü içeriyor; görüntüdeki bilgi kaynakta incelenmelidir.")
            birimler.append({"id": f"pdf-{sayfa_no}", "konum": f"PDF sayfa {sayfa_no}", "md": metin, "yontem": "text"})

    durum = "ocr_needed" if eksik else ("partial" if uyarilar else ("ready" if birimler else "failed"))
    return {"birimler": birimler, "uyarilar": uyarilar, "durum": durum}


_HTML_BLOK_ADLAR = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "table", "ul", "ol", "blockquote", "pre", "div", "section", "article"}


def _html_satir_ici(el) -> str:
    from bs4 import NavigableString, Tag

    if isinstance(el, NavigableString):
        return str(el).replace("\xa0", " ")
    if not isinstance(el, Tag):
        return ""
    ad = (el.name or "").lower()
    if ad == "br":
        return "\n"
    icerik = "".join(_html_satir_ici(c) for c in el.children)
    temiz = icerik.strip()
    if not temiz:
        return " " if (" " in icerik or "\t" in icerik) else ""
    if ad in {"b", "strong"}:
        sag = icerik.rstrip()
        sol = icerik[:len(icerik) - len(icerik.lstrip())]
        son = icerik[len(sag):]
        return f"{sol}**{temiz}**{son}"
    if ad in {"i", "em"}:
        sag = icerik.rstrip()
        sol = icerik[:len(icerik) - len(icerik.lstrip())]
        son = icerik[len(sag):]
        return f"{sol}*{temiz}*{son}"
    return icerik


def _html_temiz_metin(s: str) -> str:
    satirlar = [re.sub(r"[ \t]+", " ", x).strip() for x in (s or "").replace("\xa0", " ").replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    return "\n".join(x for x in satirlar if x).strip()


def _html_to_birimler(html_str: str, kaynak_etiket: str = "Belge") -> dict:
    from bs4 import BeautifulSoup, Comment, Tag

    soup = BeautifulSoup(html_str or "", "html.parser")
    for yorum in soup.find_all(string=lambda x: isinstance(x, Comment)):
        yorum.extract()
    for tag in soup.find_all(["style", "script", "head", "xml", "title", "meta", "link", "noscript"]):
        tag.decompose()

    birimler: list[dict] = []
    kok = soup.body or soup

    def ekle(konum: str, md: str) -> None:
        temiz = md.strip()
        if temiz:
            birimler.append({
                "id": f"html-{len(birimler) + 1}",
                "konum": konum,
                "md": temiz,
                "yontem": "text",
            })

    def gez(dugum) -> None:
        if not isinstance(dugum, Tag):
            return
        ad = (dugum.name or "").lower()
        if ad in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            metin = _html_temiz_metin(_html_satir_ici(dugum))
            if metin:
                ekle(f"{kaynak_etiket} başlık {len(birimler) + 1}", ("#" * int(ad[1])) + " " + metin)
            return
        if ad == "table":
            # Ic ice tablolar yerine en icteki satirlari degil, dogrudan satirları isle
            satirlar = []
            for tr in dugum.find_all("tr"):
                if tr.find_parent("table") is not dugum:
                    continue
                hucreler = []
                for tc in tr.find_all(["td", "th"], recursive=False):
                    ic = _html_temiz_metin(_html_satir_ici(tc)).replace("|", "\\|").replace("\n", " / ")
                    hucreler.append(ic)
                if hucreler:
                    satirlar.append(hucreler)
            if satirlar:
                sutun = max(len(r) for r in satirlar)
                tablo = ["| " + " | ".join(r + [""] * (sutun - len(r))) + " |" for r in satirlar]
                tablo.insert(1, "| " + " | ".join(["---"] * sutun) + " |")
                ekle(f"{kaynak_etiket} tablo {len(birimler) + 1}", "\n".join(tablo))
            return
        if ad in {"ul", "ol"}:
            maddeler = []
            for idx, li in enumerate(dugum.find_all("li", recursive=False), 1):
                ic = _html_temiz_metin(_html_satir_ici(li)).replace("\n", " ")
                if ic:
                    maddeler.append(f"{idx}. {ic}" if ad == "ol" else f"- {ic}")
            if maddeler:
                ekle(f"{kaynak_etiket} liste {len(birimler) + 1}", "\n".join(maddeler))
            return
        if ad == "blockquote":
            ic = _html_temiz_metin(_html_satir_ici(dugum))
            if ic:
                ekle(f"{kaynak_etiket} alıntı {len(birimler) + 1}", "\n".join(f"> {s}" for s in ic.split("\n")))
            return
        if ad == "pre":
            ic = (dugum.get_text() or "").strip("\r\n")
            if ic.strip():
                ekle(f"{kaynak_etiket} blok {len(birimler) + 1}", f"```\n{ic}\n```")
            return
        if ad == "p":
            ic = _html_temiz_metin(_html_satir_ici(dugum))
            if ic:
                ekle(f"{kaynak_etiket} paragraf {len(birimler) + 1}", ic)
            return

        ic_blok_var = any(
            isinstance(d, Tag) and d is not dugum and (d.name or "").lower() in _HTML_BLOK_ADLAR
            for d in dugum.descendants
        )
        if not ic_blok_var and ad in {"div", "section", "article"}:
            ic = _html_temiz_metin(_html_satir_ici(dugum))
            if ic:
                ekle(f"{kaynak_etiket} paragraf {len(birimler) + 1}", ic)
            return
        for c in dugum.children:
            gez(c)

    gez(kok)
    if not birimler:
        duz = _html_temiz_metin(kok.get_text("\n"))
        if not duz:
            return {"birimler": [], "uyarilar": ["Belgede okunabilir metin bulunamadı."], "durum": "failed"}
        birimler = _metin_birimler(duz, on_id="html-text", konum_onek=f"{kaynak_etiket} satır")
    return {"birimler": birimler, "uyarilar": [], "durum": "ready"}


def _word_com_doc_to_docx(kaynak: Path, hedef: Path) -> bool:
    """Eski ikili .doc / .rtf dosyasini izole Word COM (veya LibreOffice) ile gecici .docx'e cevirir."""
    if os.name == "nt":
        kod = (
            "import gc, sys, pythoncom, win32com.client as wc\n"
            "pythoncom.CoInitialize()\n"
            "w = None; doc = None\n"
            "try:\n"
            "    w = wc.DispatchEx('Word.Application')\n"
            "    w.Visible = False\n"
            "    w.DisplayAlerts = 0\n"
            "    doc = w.Documents.Open(sys.argv[1], ConfirmConversions=False, ReadOnly=True, AddToRecentFiles=False, PasswordDocument='', Visible=False)\n"
            "    doc.SaveAs2(sys.argv[2], FileFormat=16)\n"
            "finally:\n"
            "    if doc is not None:\n"
            "        try: doc.Close(False)\n"
            "        except Exception: pass\n"
            "    doc = None\n"
            "    if w is not None:\n"
            "        try: w.Quit(False)\n"
            "        except Exception: pass\n"
            "    w = None\n"
            "    gc.collect()\n"
            "    pythoncom.CoUninitialize()\n"
        )
        try:
            r = subprocess.run(
                [sys.executable, "-c", kod, str(kaynak), str(hedef)],
                capture_output=True,
                timeout=90,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if r.returncode == 0 and hedef.is_file() and hedef.stat().st_size > 0:
                return True
        except (OSError, subprocess.TimeoutExpired):
            pass

    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        try:
            r = subprocess.run(
                [soffice, "--headless", "--convert-to", "docx", "--outdir", str(hedef.parent), str(kaynak)],
                capture_output=True,
                timeout=45,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            uretilen = hedef.parent / (kaynak.stem + ".docx")
            if r.returncode == 0 and uretilen.is_file():
                if uretilen != hedef:
                    uretilen.replace(hedef)
                return True
        except (OSError, subprocess.TimeoutExpired):
            pass
    return False


def _excel_com_xls_to_xlsx(kaynak: Path, hedef: Path) -> bool:
    """Eski ikili .xls dosyasini izole Excel COM (veya LibreOffice) ile gecici .xlsx'e cevirir."""
    if os.name == "nt":
        kod = (
            "import sys, pythoncom, win32com.client as wc\n"
            "pythoncom.CoInitialize()\n"
            "xl = None; wb = None\n"
            "try:\n"
            "    xl = wc.DispatchEx('Excel.Application')\n"
            "    xl.Visible = False\n"
            "    xl.DisplayAlerts = False\n"
            "    wb = xl.Workbooks.Open(sys.argv[1], ReadOnly=True, IgnoreReadOnlyRecommended=True)\n"
            "    wb.SaveAs(sys.argv[2], FileFormat=51)\n"
            "finally:\n"
            "    if wb is not None:\n"
            "        try: wb.Close(False)\n"
            "        except Exception: pass\n"
            "    if xl is not None:\n"
            "        try: xl.Quit()\n"
            "        except Exception: pass\n"
            "    pythoncom.CoUninitialize()\n"
        )
        try:
            r = subprocess.run(
                [sys.executable, "-c", kod, str(kaynak), str(hedef)],
                capture_output=True,
                timeout=90,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if r.returncode == 0 and hedef.is_file() and hedef.stat().st_size > 0:
                return True
        except (OSError, subprocess.TimeoutExpired):
            pass

    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice:
        try:
            r = subprocess.run(
                [soffice, "--headless", "--convert-to", "xlsx", "--outdir", str(hedef.parent), str(kaynak)],
                capture_output=True,
                timeout=90,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            uretilen = hedef.parent / (kaynak.stem + ".xlsx")
            if r.returncode == 0 and uretilen.is_file():
                if uretilen != hedef:
                    uretilen.replace(hedef)
                return True
        except (OSError, subprocess.TimeoutExpired):
            pass
    return False


_RTF_ATLA_GRUP = {
    "fonttbl", "colortbl", "stylesheet", "info", "pict", "object", "fldinst",
    "header", "footer", "headerl", "headerr", "headerf", "footerl", "footerr", "footerf",
    "listtable", "listoverridetable", "revtbl", "rsidtbl", "generator", "themedata",
    "colorschememapping", "latentstyles", "datastore", "xmlnstbl",
}


def _rtf_duz_metin(ham: bytes) -> str:
    """Word COM olmadiginda RTF iceriginden cp1254/Unicode metni cikarir."""
    s = ham.decode("latin1", "replace")
    cikti: list[str] = []
    yigin: list[tuple[int, bool]] = []
    uc_say = 1
    atla = False
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c == "{":
            yigin.append((uc_say, atla))
            i += 1
        elif c == "}":
            if yigin:
                uc_say, atla = yigin.pop()
            i += 1
        elif c == "\\" and i + 1 < n:
            sonraki = s[i + 1]
            if sonraki in "\\{}":
                if not atla:
                    cikti.append(sonraki)
                i += 2
            elif sonraki == "'":
                hx = s[i + 2:i + 4]
                if len(hx) == 2 and all(k in "0123456789abcdefABCDEF" for k in hx):
                    if not atla:
                        cikti.append(bytes([int(hx, 16)]).decode("cp1254", "replace"))
                    i += 4
                else:
                    i += 2
            elif sonraki == "*":
                atla = True
                i += 2
            elif sonraki in "~\n\r":
                if not atla:
                    cikti.append(" " if sonraki == "~" else "\n")
                i += 2
            else:
                m = re.match(r"([a-zA-Z]+)(-?\d+)? ?", s[i + 1:])
                if m:
                    komut, param = m.group(1), m.group(2)
                    i += 1 + len(m.group(0))
                    if komut in _RTF_ATLA_GRUP:
                        atla = True
                    elif komut == "uc" and param is not None:
                        uc_say = max(0, int(param))
                    elif komut == "u" and param is not None:
                        if not atla:
                            kod = int(param)
                            if kod < 0:
                                kod += 65536
                            cikti.append(chr(kod))
                        # uc kadar yedek karakteri atla
                        atla_k = uc_say
                        while atla_k > 0 and i < n:
                            if s[i:i + 2] == "\\'":
                                i += 4
                            elif s[i] in "{}":
                                break
                            else:
                                i += 1
                            atla_k -= 1
                    elif not atla:
                        if komut in {"par", "line"}:
                            cikti.append("\n")
                        elif komut in {"tab", "cell"}:
                            cikti.append("\t" if komut == "tab" else " | ")
                        elif komut == "row":
                            cikti.append("\n")
                else:
                    i += 2
        elif c in "\r\n":
            i += 1
        else:
            if not atla:
                cikti.append(c)
            i += 1
    satirlar = [re.sub(r"[ \t]+", " ", x).strip() for x in "".join(cikti).split("\n")]
    return "\n".join(x for x in satirlar if x).strip()


def _oku_html(yol: Path) -> dict:
    ham = yol.read_bytes()
    if not ham:
        return {"birimler": [], "uyarilar": ["HTML dosyası boş."], "durum": "failed"}
    metin, _ = _metin_coz(ham, kesin_metin=True)
    return _html_to_birimler(metin or "", kaynak_etiket="HTML")


def _oku_doc(yol: Path) -> dict:
    """Word .doc ve .rtf dosyalarini (ZIP/DOCX, Word-HTML, OLE2 ikili .doc, RTF) Markdown'a cevirir."""
    ham = yol.read_bytes()
    if not ham:
        return {"birimler": [], "uyarilar": ["Dosya boş; okunabilir içerik bulunamadı."], "durum": "failed"}
    if ham.startswith(b"PK\x03\x04"):
        return _oku_docx(yol)
    metin, _ = _metin_coz(ham, kesin_metin=True)
    bas = (metin or "")[:4000].lstrip().lower()
    if any(x in bas for x in ("<html", "<!doctype", "<body", "xmlns:w=", "<w:worddocument")):
        return _html_to_birimler(metin or "", kaynak_etiket="Word")
    if ham.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1") or ham.lstrip().startswith(b"{\\rtf"):
        with tempfile.TemporaryDirectory() as td:
            hedef = Path(td) / "donusturulen.docx"
            if _word_com_doc_to_docx(yol, hedef):
                return _oku_docx(hedef)
        if ham.lstrip().startswith(b"{\\rtf"):
            duz = _rtf_duz_metin(ham)
            if duz:
                return {
                    "birimler": _metin_birimler(duz, on_id="rtf", konum_onek="RTF satır"),
                    "uyarilar": ["RTF dosyası düz metin çözücü ile okundu; tablo ve görsel düzeni kaynakta doğrulayın."],
                    "durum": "partial",
                }
        return {
            "birimler": [],
            "uyarilar": ["Eski ikili .doc dosyası Word/LibreOffice ile dönüştürülemedi; parola korumalı veya bozuk olabilir."],
            "durum": "failed",
        }
    return _oku_metin(yol)


def _oku_xls(yol: Path) -> dict:
    """Eski .xls dosyalarini (ZIP/XLSX, HTML tablosu veya OLE2 ikili .xls) Markdown'a cevirir."""
    ham = yol.read_bytes()
    if not ham:
        return {"birimler": [], "uyarilar": ["Excel dosyası boş."], "durum": "failed"}
    if ham.startswith(b"PK\x03\x04"):
        return _oku_xlsx(yol)
    metin, _ = _metin_coz(ham, kesin_metin=True)
    bas = (metin or "")[:4000].lstrip().lower()
    if any(x in bas for x in ("<html", "<!doctype", "<table", "<workbook")):
        return _html_to_birimler(metin or "", kaynak_etiket="Excel")
    if ham.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"):
        with tempfile.TemporaryDirectory() as td:
            hedef = Path(td) / "donusturulen.xlsx"
            if _excel_com_xls_to_xlsx(yol, hedef):
                return _oku_xlsx(hedef)
        return {
            "birimler": [],
            "uyarilar": ["Eski ikili .xls dosyası Excel/LibreOffice ile dönüştürülemedi."],
            "durum": "failed",
        }
    return _oku_csv(yol)


def _belge_oku(yol: Path) -> dict:
    uz = yol.suffix.lower()
    if uz in {".udf", ".udef"}:
        return _oku_udf(yol)
    if uz == ".docx":
        return _oku_docx(yol)
    if uz in {".doc", ".rtf"}:
        return _oku_doc(yol)
    if uz == ".pdf":
        return _oku_pdf(yol)
    if uz == ".xlsx":
        return _oku_xlsx(yol)
    if uz == ".xls":
        return _oku_xls(yol)
    if uz == ".csv":
        return _oku_csv(yol)
    if uz in {".html", ".htm"}:
        return _oku_html(yol)
    return _oku_metin(yol)


def _onbellek_yukle(dizin: Path, kaynak_yol: str, kaynak_hash: str) -> dict | None:
    manifest = dizin / "manifest.json"
    if not manifest.is_file():
        return None
    try:
        paket = json.loads(manifest.read_text(encoding="utf-8"))
        if (
            not isinstance(paket, dict)
            or paket.get("kaynak_hash") != kaynak_hash
            or paket.get("yol") != kaynak_yol
            or paket.get("surum") != DONUSTURUCU_SURUM
            or paket.get("durum") == "ocr_needed"  # eksik/zaman aşımına uğramış OCR önbellekte kalmasın: yeniden denensin
            or paket.get("manifest_yol") != str(manifest)
        ):
            return None
        dizin_res = dizin.resolve()
        md_yol = Path(paket.get("md_yol", "")).resolve()
        if not md_yol.is_relative_to(dizin_res) or not md_yol.is_file():
            return None
        if _sha256_dosya(md_yol) != paket.get("md_hash"):
            return None
        for b in paket.get("bolumler") or []:
            bp = Path(b.get("md_yol", "")).resolve()
            if not bp.is_relative_to(dizin_res) or not bp.is_file():
                return None
            if _sha256_dosya(bp) != b.get("icerik_hash"):
                return None
        paket["onbellek"] = True
        return paket
    except (OSError, ValueError, TypeError):
        return None


def _onbellek_kaydet(dizin: Path, paket: dict, birimler: list[dict]) -> dict:
    stage = dizin.parent / f"{dizin.name}.{uuid.uuid4().hex}.pending"
    stage.mkdir(parents=True, exist_ok=True)
    try:
        bolumler = []

        def bolum_ekle(konum: str, icerik: str, yontem: str) -> None:
            bid = f"chunk-{len(bolumler) + 1:05d}"
            ad = bid + ".md"
            (stage / ad).write_text(icerik, encoding="utf-8", newline="\n")
            bolumler.append({
                "bolum_id": bid,
                "konum": konum,
                "md_yol": str(dizin / ad),
                "karakter": len(icerik),
                "yontem": yontem,
                "icerik_hash": _sha256_metin(icerik),
            })

        tampon_parcalar: list[str] = []
        tampon_ilk = ""
        tampon_son = ""
        tampon_yontem = ""
        tampon_len = 0

        def tampon_bosalt() -> None:
            nonlocal tampon_parcalar, tampon_ilk, tampon_son, tampon_yontem, tampon_len
            if not tampon_parcalar:
                return
            konum = tampon_ilk if tampon_ilk == tampon_son else f"{tampon_ilk} … {tampon_son}"
            bolum_ekle(konum, "\n\n".join(tampon_parcalar), tampon_yontem)
            tampon_parcalar = []
            tampon_ilk = ""
            tampon_son = ""
            tampon_yontem = ""
            tampon_len = 0

        for birim in birimler:
            md = birim.get("md") or ""
            konum = birim.get("konum") or "Bölüm"
            yontem = birim.get("yontem", "text")
            if len(md) > BOLUM_KARAKTER:
                tampon_bosalt()
                bas, parca = 0, 0
                while bas < len(md):
                    uzunluk = min(BOLUM_KARAKTER, len(md) - bas)
                    if bas + uzunluk < len(md):
                        yenisatir = md.rfind("\n", bas + uzunluk // 2, bas + uzunluk)
                        if yenisatir >= bas + uzunluk // 2:
                            uzunluk = yenisatir - bas + 1
                    bolum_ekle(konum + (f" (devam {parca + 1})" if parca > 0 else ""), md[bas:bas + uzunluk], yontem)
                    bas += uzunluk
                    parca += 1
                continue
            ek_len = len(md) + (2 if tampon_parcalar else 0)
            if tampon_parcalar and (tampon_yontem != yontem or tampon_len + ek_len > BOLUM_KARAKTER):
                tampon_bosalt()
            if not tampon_parcalar:
                tampon_ilk = konum
                tampon_yontem = yontem
            tampon_parcalar.append(md)
            tampon_son = konum
            tampon_len += len(md) + (2 if len(tampon_parcalar) > 1 else 0)
        tampon_bosalt()

        birlesik_md = "\n\n".join(f"## {b['konum']}\n\n{b['md']}" for b in birimler)
        (stage / "document.md").write_text(birlesik_md, encoding="utf-8", newline="\n")
        paket = {
            **paket,
            "bolumler": bolumler,
            "bolum_sayisi": len(bolumler),
            "karakter": len(birlesik_md),
            "md_hash": _sha256_metin(birlesik_md),
        }
        (stage / "manifest.json").write_text(json.dumps(paket, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
        if dizin.exists():
            shutil.rmtree(dizin)
        dizin.parent.mkdir(parents=True, exist_ok=True)
        stage.rename(dizin)
        return paket
    finally:
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)


def belge_hazirla(yol: str | Path, onbellek_kok: str | Path, zorla: bool = False) -> dict:
    """Belgeyi icerik adresli .md paketine donusturur ve metadata sozlugu doner."""
    t0 = time.perf_counter()
    kaynak = Path(str(yol or "").strip()).resolve()
    kaynak_str = str(kaynak)
    belge_id = _sha256_metin(kaynak_str.upper())

    def basarisiz(durum: str, mesaj: str, boyut: int = 0) -> dict:
        return {
            "yol": kaynak_str,
            "ad": kaynak.name or kaynak_str,
            "tur": "dosya",
            "boyut": boyut,
            "durum": durum,
            "belge_id": belge_id,
            "kaynak_hash": "",
            "surum": DONUSTURUCU_SURUM,
            "md_yol": "",
            "manifest_yol": "",
            "bolum_sayisi": 0,
            "karakter": 0,
            "bolumler": [],
            "uyarilar": [mesaj] if mesaj else [],
            "onbellek": False,
            "sure_ms": int((time.perf_counter() - t0) * 1000),
        }

    if not kaynak.exists() or not kaynak.is_file():
        return basarisiz("failed", "Kaynak dosya bulunamadı.")
    boyut = kaynak.stat().st_size
    if _ek_tur(kaynak) == "gorsel":
        return {**basarisiz("ready", "", boyut), "tur": "gorsel"}
    if boyut > KAYNAK_BAYT_SINIR:
        if kaynak.suffix.lower() == ".xlsx":
            pass
        return basarisiz("too_large", "Dosya 25 MB okuma sınırını aşıyor; tam okunmadı.", boyut)

    try:
        kaynak_hash = _sha256_dosya(kaynak)
    except PermissionError:
        return basarisiz("locked", "Dosyaya okuma izni yok.", boyut)
    except OSError:
        return basarisiz("locked", "Dosya okunamadı veya başka işlem tarafından kullanılıyor.", boyut)

    kok = Path(onbellek_kok).resolve()
    dizin = kok / belge_id[:32] / kaynak_hash[:32] / DONUSTURUCU_SURUM
    kilit = _belge_kilidi(str(kok / belge_id[:32]))

    with kilit:
        try:
            if not zorla:
                onbellekten = _onbellek_yukle(dizin, kaynak_str, kaynak_hash)
                if onbellekten is not None and _sha256_dosya(kaynak) == kaynak_hash:
                    onbellekten["sure_ms"] = int((time.perf_counter() - t0) * 1000)
                    return onbellekten

            okunan = _belge_oku(kaynak)
            if _sha256_dosya(kaynak) != kaynak_hash:
                return basarisiz("failed", "Dosya hazırlanırken kaynak değişti; yeniden hazırlayın.", boyut)

            birimler = okunan.get("birimler") or []
            uyarilar = okunan.get("uyarilar") or []
            durum = okunan.get("durum") or "failed"
            toplam_metin = sum(len(u.get("md") or "") for u in birimler)

            if durum == "too_large" or toplam_metin > METIN_KARAKTER_SINIR:
                if kaynak.suffix.lower() == ".xlsx" and boyut <= KAYNAK_BAYT_SINIR:
                    return {
                        **basarisiz(
                            "source_ready",
                            "MD ön izlemesi yok; büyük Excel dosyası asıl biçimiyle hazır. Excel MCP ile önce sayfaları ve gerekli hücre aralığını okuyun; yalnız ilgili satır ve sütunları alın. Formül hesaplamasını Excel ile yapın.",
                            boyut,
                        ),
                        "kaynak_hash": kaynak_hash,
                    }
                msg = uyarilar[0] if uyarilar else "Metin 2.000.000 karakter sınırını aşıyor; tam okunmadı."
                return basarisiz("too_large", msg, boyut)

            if not birimler or all(not (u.get("md") or "").strip() for u in birimler):
                msg = " ".join(uyarilar) if uyarilar else "Dosyadan okunabilir içerik çıkarılamadı."
                return basarisiz("failed" if durum == "ready" else durum, msg, boyut)

            paket = {
                "yol": kaynak_str,
                "ad": kaynak.name or kaynak_str,
                "tur": "dosya",
                "boyut": boyut,
                "durum": durum,
                "belge_id": belge_id,
                "kaynak_hash": kaynak_hash,
                "surum": DONUSTURUCU_SURUM,
                "md_yol": str(dizin / "document.md"),
                "manifest_yol": str(dizin / "manifest.json"),
                "uyarilar": uyarilar,
                "onbellek": False,
                "sure_ms": 0,
            }
            kaydedilen = _onbellek_kaydet(dizin, paket, birimler)
            kaydedilen["sure_ms"] = int((time.perf_counter() - t0) * 1000)
            return kaydedilen
        except BelgeSinirHatasi as e:
            if kaynak.suffix.lower() == ".xlsx" and boyut <= KAYNAK_BAYT_SINIR:
                return {
                    **basarisiz(
                        "source_ready",
                        "MD ön izlemesi yok; büyük Excel dosyası asıl biçimiyle hazır. Excel MCP ile önce sayfaları ve gerekli hücre aralığını okuyun.",
                        boyut,
                    ),
                    "kaynak_hash": kaynak_hash,
                }
            return basarisiz("too_large", str(e), boyut)
        except PermissionError:
            return basarisiz("locked", "Dosyaya okuma izni yok.", boyut)
        except OSError:
            return basarisiz("locked", "Dosya okunamadı veya başka işlem tarafından kullanılıyor.", boyut)
        except (zipfile.BadZipFile, ET.ParseError, ValueError) as e:
            return basarisiz("failed", f"Belge okunamadı: {e}", boyut)
        except Exception as e:
            return basarisiz("failed", f"Belge okunamadı: {e}", boyut)


def bolum_sec(paket: dict, istek: str, karakter_butcesi: int) -> dict:
    """Istekteki anahtar kelimelere gore belge bolumlerini puanlar ve butce icinde secer."""
    bolumler = paket.get("bolumler") or []
    kelimeler = list(dict.fromkeys(re.findall(r"[^\W_]{3,}", _tr_kucuk(istek or ""))))
    adaylar = []
    for idx, bolum in enumerate(bolumler):
        bp = Path(bolum["md_yol"])
        icerik = bp.read_text(encoding="utf-8")
        if _sha256_metin(icerik) != bolum.get("icerik_hash"):
            raise ValueError("Hazırlanan belge bölümü değişti; yeniden hazırlayın.")
        aranabilir = _tr_kucuk(f"{bolum.get('konum', '')} {icerik}")
        puan = sum(1 for k in kelimeler if k in aranabilir)
        adaylar.append((bolum, icerik, idx, puan))

    adaylar.sort(key=lambda item: (-item[3], item[2]))
    secilen = []
    metin_parcalar = []
    uzunluk = 0
    butce = max(0, int(karakter_butcesi))
    for bolum, icerik, _idx, _puan in adaylar:
        blok = f"\n### {bolum['konum']} [{bolum['bolum_id']}; {bolum.get('yontem', 'text')}]\n{icerik}\n"
        if uzunluk + len(blok) > butce:
            continue
        secilen.append(bolum)
        metin_parcalar.append(blok)
        uzunluk += len(blok)

    secilen_id = {b["bolum_id"] for b in secilen}
    okunmamis = [b["bolum_id"] for b in bolumler if b["bolum_id"] not in secilen_id]
    uyarilar = list(paket.get("uyarilar") or [])
    if okunmamis:
        uyarilar.append(
            "Bu ön izleme belgenin tamamı değildir. Tüm dosya özeti, sayımı veya kontrolü için manifestteki okunmamış bölümlerin hepsini araçla okuyun; eksik okuma varsa tamamlandı demeyin."
        )
    return {
        "secilen": secilen,
        "toplam_bolum": len(bolumler),
        "okunmamis": okunmamis,
        "uyarilar": uyarilar,
        "metin": "".join(metin_parcalar),
    }


def ekleri_md_birlestir(
    gorev: str,
    ekler,
    onbellek_kok: str | Path,
    md_cevir: bool = True,
    dosya_butce: int = VARSAYILAN_DOSYA_BUTCE,
    toplam_butce: int = VARSAYILAN_TOPLAM_BUTCE,
) -> str:
    """Gorev metnine ekli klasor/gorselleri ve (md_cevir aciksa) donusturulmus MD on izlemelerini ekler."""
    gorev = str(gorev or "").strip()
    if not ekler or not isinstance(ekler, list):
        return gorev

    etiket = {"klasor": "KLASÖR", "gorsel": "GÖRSEL", "dosya": "DOSYA"}
    satirlar: list[str] = []
    kalan = max(0, int(toplam_butce))

    for e in ekler[:30]:
        y = str((e or {}).get("yol") or "").strip()
        if not y:
            continue
        p = Path(y)
        if not p.exists():
            continue
        tur = _ek_tur(p)
        if tur in {"klasor", "gorsel"} or not md_cevir or (e or {}).get("md_cevir") is False:
            satirlar.append(f"- [{etiket[tur]}] {p}")
            continue

        paket = belge_hazirla(p, onbellek_kok)
        boyut = paket.get("boyut") or (p.stat().st_size if p.is_file() else 0)
        durum = paket.get("durum", "failed")
        blok = [
            f"- [DOSYA] {paket.get('ad', p.name)} ({boyut:,} bayt, durum: {durum})".replace(",", "."),
            f"Yerel dosya yolu: {paket.get('yol', p)}",
        ]
        secim = bolum_sec(paket, gorev, min(int(dosya_butce), kalan)) if paket.get("md_yol") else None
        # Taranmış belgede OCR da metin çıkaramadıysa md yalnız yer tutucu satırlardan ibarettir; gürültü olarak gönderme.
        if secim and durum == "ocr_needed" and len(re.sub(r"(?m)^(###.*|\[PDF sayfa \d+: metin okunamadı.*\])$", "", secim["metin"]).strip()) < 20:
            blok.append("Taranmış belge: metin çıkarılamadı (OCR da okuyamadı). MD dönüşümü kullanılmadı; orijinal dosyayı doğrudan (PDF/görüntü olarak) incele.")
        elif secim:
            kalan = max(0, kalan - len(secim["metin"]))
            okunmamis = secim["okunmamis"]
            if any("görüntüden okundu" in u for u in paket.get("uyarilar") or []):
                blok.append("Not: metin tarama/OCR ile okundu ve hata içerebilir; orijinal dosya esastır, tarih/tutar/numaraları orada doğrula.")
            blok.append(f"MD yolu: {paket['md_yol']}")
            blok.append(f"Manifest yolu: {paket['manifest_yol']}")
            blok.append(
                f"Toplam bölüm: {secim['toplam_bolum']}; ön izlemede okunmamış bölüm sayısı: {len(okunmamis)}"
                + (f"; ilk bölüm kimlikleri: {', '.join(okunmamis[:20])}. Tam liste manifestte." if okunmamis else ".")
            )
            if secim["uyarilar"]:
                blok.append("Uyarılar: " + " ".join(secim["uyarilar"][:10]))
            if p.suffix.lower() in {".xlsx", ".xls", ".csv"}:
                blok.append("Excel sorgularında asıl dosyayı Excel/python ile aralık odaklı incele; MD ön izlemesinden tüm dosya sayımı çıkarma.")
            if secim["metin"].strip():
                blok.append("Ön izleme:" + secim["metin"].rstrip())
            elif paket.get("bolumler"):
                blok.append("Ön izleme: (karakter bütçesi doldu; tam içerik için yukarıdaki MD yolunu oku.)")
        else:
            if paket.get("uyarilar"):
                blok.append("Uyarılar: " + " ".join(paket["uyarilar"][:10]))

        satirlar.append("\n".join(blok))

    if not satirlar:
        return gorev
    if not gorev:
        gorev = "Ekli dosya/klasörleri incele."
    return (gorev + "\n\n=== EKLİ DOSYA VE KLASÖRLER ===\n"
            "(Kullanıcı bunları göreve özellikle ekledi; 'bu proje/belge/dosya' ifadesi çoğunlukla bunları kasteder. "
            "Ekleri yanıtlamadan önce aç ve incele. Metin çıkarılamazsa sayfaları görüntü olarak incele veya OCR dene. Okuyamazsan açıkça bildir. Çalışma klasörünü onun yerine inceleme.)\n"
            + "\n\n".join(satirlar))
