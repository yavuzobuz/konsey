"""Claude Code PostToolUse hook'u: panelden bırakılan müdahale notlarını konsey oturumlarına iletir.

Yalnız konsey çağrılmış oturumlara (ve onların alt ajanlarına) iletir; her not her ajana bir kez gider.
Hedef 'hepsi' → herkes; Claude üyesi adı → o modeldeki alt ajanlar; Codex/Agy hedefli notlar
kontrolcü Opus'a gider, o iletir. Hata olursa sessizce çıkar: hiçbir oturumu bozmaz.
"""
import hashlib, json, os, sys, time, uuid
from contextlib import contextmanager
from pathlib import Path

KOK = Path(os.environ.get("KONSEY_KOK") or Path.home() / ".konsey")  # KONSEY_KOK: yalnız test için
NOT = KOK / "mudahale.md"
NOT_JSON = KOK / "mudahale.json"
DURUM = KOK / "iletim.json"
BASLATILAN = KOK / "baslatilan.json"
ISARET = ("<command-name>/konsey", "/konsey ")


def _oku(yol, varsayilan):
    for _ in range(25):  # kos.oku_atomik ile aynı bekleme; kos'u yüklemek ~2 sn sürüyor, bu hook her araç çağrısında çalışır
        try:
            return json.loads(yol.read_text(encoding="utf-8"))
        except PermissionError:  # Windows: panel dosyayı o an yer değiştiriyor
            time.sleep(0.02)
        except (OSError, ValueError):
            break
    return varsayilan


def notlar():
    out = {}
    for n in _oku(NOT_JSON, []):
        if isinstance(n, dict) and n.get("id") and n.get("metin"):
            out.setdefault(str(n["id"]), dict(n, id=str(n["id"])))
    try:
        satirlar = NOT.read_text(encoding="utf-8").splitlines()
    except OSError:
        satirlar = []
    for s in satirlar:
        if s.startswith("- [") and "\u2192" in s and ":" in s.split("\u2192", 1)[1]:
            hedef, metin = s.split("\u2192", 1)[1].split(":", 1)
            nid = hashlib.sha1(s.encode("utf-8")).hexdigest()[:12]
            out.setdefault(nid, {"id": nid, "hedef": hedef.strip(), "metin": metin.strip()})
    return list(out.values())


@contextmanager
def _iletim_kilidi():
    yol = DURUM.with_name("iletim.lock")
    son = time.monotonic() + 5
    while True:
        try:
            fd = os.open(yol, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
            break
        except FileExistsError:
            try:
                if time.time() - yol.stat().st_mtime > 30:
                    yol.unlink()
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() >= son:
                raise TimeoutError("iletim.lock")
            time.sleep(0.01)
    try:
        yield
    finally:
        yol.unlink(missing_ok=True)


def _durum_yaz(durum):
    gecici = DURUM.with_name(f"iletim.{uuid.uuid4().hex}.tmp")
    try:
        gecici.write_text(json.dumps(durum, ensure_ascii=False), encoding="utf-8")
        os.replace(gecici, DURUM)
    finally:
        gecici.unlink(missing_ok=True)


def konsey_mu(durum, oturum, transcript):
    """Ana oturum dökümünde konsey çağrısı var mı; yalnız yeni eklenen baytları tarar."""
    k = durum.setdefault("oturumlar", {}).setdefault(oturum, {"konsey": False, "bayt": 0})
    if not k.get("jsonl"):
        k.update(konsey=False, bayt=0, jsonl=True)
    kart = _oku(BASLATILAN, {}).get(oturum)  # tek okuma: iki kontrol aynı içeriğe baksın
    if kart is not None and kart.get("tek") is True:
        k["konsey"] = False
        return False
    if k["konsey"]:
        return True
    if kart is not None:
        k["konsey"] = True
        return True
    if not transcript.exists():
        return False
    with open(transcript, "rb") as f:
        f.seek(k["bayt"])
        while satir := f.readline():
            try:
                kayit = json.loads(satir)
            except (ValueError, UnicodeError):
                if not satir.endswith(b"\n"):
                    break  # Henüz tamamlanmamış satırı sonraki çağrıda tekrar oku.
                k["bayt"] = f.tell()
                continue
            k["bayt"] = f.tell()
            if not isinstance(kayit, dict):
                continue
            mesaj = kayit.get("message")
            if not isinstance(mesaj, dict):
                continue
            icerik = mesaj.get("content")
            bloklar = [{"type": "text", "text": icerik}] if isinstance(icerik, str) else icerik
            if not isinstance(bloklar, list):
                continue
            for blok in bloklar:
                if not isinstance(blok, dict):
                    continue
                if kayit.get("type") == mesaj.get("role") == "user" and blok.get("type") == "text":
                    metin = blok.get("text")
                    if isinstance(metin, str) and (metin.strip() == "/konsey" or any(i in metin for i in ISARET)):
                        k["konsey"] = True
                elif kayit.get("type") == mesaj.get("role") == "assistant" and blok.get("type") == "tool_use" and blok.get("name") == "Skill":
                    girdi = blok.get("input")
                    if isinstance(girdi, dict) and girdi.get("skill") == "konsey":
                        k["konsey"] = True
            if k["konsey"]:
                break
    return k["konsey"]


def calistir(girdi, ilet):
    oturum = girdi.get("session_id", "")
    liste = [n for n in notlar() if n.get("oturum") in (None, "", oturum)]
    if not oturum or not liste:  # bu oturuma not yok: kilit alınmaz, döküm taranmaz
        return
    with _iletim_kilidi():
        durum = _oku(DURUM, {})
        metin = _calistir(girdi, oturum, liste, durum)
        if metin:
            ilet(metin)  # işaretten önce: süre dolup hook kesilirse not iletilmiş sayılmaz, sonraki çağrıda yeniden gider
        _durum_yaz(durum)


def _calistir(girdi, oturum, liste, durum):
    tp = Path(girdi.get("transcript_path") or "")
    alt = tp.parent.name == "subagents"  # .../<oturum>/subagents/agent-<id>.jsonl
    ana = tp.parents[2] / (tp.parents[1].name + ".jsonl") if alt else tp
    konsey = konsey_mu(durum, oturum, ana)

    ajan = girdi.get("agent_id") or (tp.stem[len("agent-"):] if alt else None)  # ana oturumda boş
    model = None
    if ajan:
        meta = Path(ana.with_suffix("")) / "subagents" / f"agent-{ajan}.meta.json"
        try:
            model = json.loads(meta.read_text(encoding="utf-8")).get("model")
        except (OSError, ValueError):
            pass
    claude_uyeler = {}
    try:
        t = _oku(BASLATILAN, {}).get(oturum, {}).get("takim_anlik")
        if t is None:
            t = _oku(KOK / "takim.json", {})
        if isinstance(t, list):
            uyeler = t
        elif "takimlar" in t:
            uyeler = t["takimlar"][t["aktif"]]["uyeler"]
        else:
            uyeler = t.get("uyeler", [])
        for u in uyeler:
            if u.get("arac") == "claude":
                claude_uyeler[u["ad"]] = u["model"]
                if u.get("id"):
                    claude_uyeler[u["id"]] = u["model"]
    except (OSError, ValueError, KeyError):
        pass

    alici = f"{oturum}:{ajan or 'ana'}"
    iletilen = durum.setdefault("iletilen", {})
    yeni = []
    for not_ in liste:
        nid, hedef, metin = not_["id"], not_.get("uye_id") or not_.get("hedef") or "hepsi", not_["metin"]
        if not konsey and not not_.get("oturum"):
            continue
        if alici in iletilen.get(nid, []):
            continue
        hedef_model = claude_uyeler.get(hedef)
        if ajan and hedef != "hepsi" and not (hedef_model and model and (hedef_model == model or hedef_model.lower() in model.lower())):
            continue  # bu alt ajana yönelik değil
        yeni.append(f"- hedef {hedef}: {metin}")
        iletilen.setdefault(nid, []).append(alici)
    if not yeni:
        return None
    ek = ("Codex/Agy hedefli notları onlara ilet (çalışıyorsa durdurup notla yeniden başlat); "
          "mudahale.md'deki notları uygulayınca mudahale-arsiv.md'ye taşı." if not ajan else "İşine bu doğrultuda devam et.")
    return ("[KONSEY MÜDAHALE] Kullanıcı konsey panelinden (yerel, 127.0.0.1) şu notları bıraktı:\n"
            + "\n".join(yeni) + "\n" + ek)


def main():
    try:
        girdi = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")

        def ilet(metin):
            sys.stdout.buffer.write(json.dumps({"hookSpecificOutput": {
                "hookEventName": girdi.get("hook_event_name", "PostToolUse"), "additionalContext": metin}},
                ensure_ascii=False).encode("utf-8"))
            sys.stdout.buffer.flush()
        calistir(girdi, ilet)
    except Exception:
        return  # hook asla oturumu bozmaz


if __name__ == "__main__":
    main()
