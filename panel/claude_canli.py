"""Konsey: Claude canlı oturumu. Kart başına BİR uzun ömürlü `claude -p --input-format stream-json --output-format stream-json
--permission-prompt-tool stdio` süreci (süreç = oturum). İzin istekleri (control_request/can_use_tool) panelde kullanıcıya gösterilir;
yanıt YALNIZ allow (updatedInput = orijinal girdi, değiştirilmez) ya da deny: permission_suggestions/updatedPermissions HİÇ gönderilmez (kalıcı kural yok).
"Bu sohbette ... izin ver" yalnız panelin belleğindedir (_sohbet_izin): aynı sohbette aynı MCP'nin okuma araçlarını ya da aynı geçici klasördeki dosya işlerini panel kendisi kabul eder.
Bilinmeyen control_request alt türleri otomatik error ile reddedilir, asla kabul edilmez. Durum ~/.konsey/baslatilan.json girdisine (canli, durum, onay_bekleyen, pid) yazılır;
olay günlüğü ~/.konsey/baslatilan-<sid>.log. Oturum diske kaydedilir (~/.claude/projects/*/<sid>.jsonl): kartlar oradan okunur, süreç ölürse `--resume <sid>` ile sürer.
Test için: KONSEY_CLAUDE_CMD (JSON dizi) claude komutunu, KONSEY_CLAUDE_EKARG (JSON dizi, üretimde tanımsız) ek bayrakları değiştirir.
shortcut: 'stdio' izin yolu Claude Code'un BELGESİZ SDK iç protokolüdür (2.1.345'te doğrulandı); sürüm değişirse bozulabilir, o zaman başlatma/ilk istek hata verir ve panel eski -p yoluna düşer.
shortcut: durdur süreci sonlandırır (interrupt control_request kullanılmaz); oturum diskte kalır, sonraki mesaj --resume ile yeni canlı süreç açar.
"""
import atexit, json, os, secrets, subprocess, threading, time
from kos import KOK, cli_bul, gecici_klasor, mcp_okuma_mi, oku_atomik, yaz_atomik

AKTIF = ("calisiyor", "bekliyor")
BOSTA_SN = 1800  # tur bittikten sonra bu kadar süre mesaj gelmezse süreç kapatılır (durum 'bitti' kalır)
BASLA_SN = 15  # süreç ilk olayı bu sürede vermezse canlı başlatma başarısız sayılır
BASLATILAN = KOK / "baslatilan.json"
TEKRAR_SN = 3  # biten turun kaydı yazılamazsa ikinci denemeye kadar beklenen süre
KAYIT_KILIT = threading.Lock()  # baslatilan.json oku-değiştir-yaz (server.py da aynı kilidi kullanır)


class CanliHata(Exception):
    pass


_kilit = threading.RLock()  # _kosular + K alanları; ASLA bu kilit altında süreç başlamasını bekleme
_yaz_kilit = threading.Lock()  # stdin'e yazım
_kosular = {}  # sid -> K
_bekci = []
_sohbet_izin = {}  # sid -> izin verilen kapsamlar (MCP sunucusu ya da geçici klasör yolu); panel kapanınca ya da sohbet durdurulunca düşer


def kisalt(s, n=400):
    s = s if isinstance(s, str) else json.dumps(s, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + "…"


def log_yolu(sid):
    return KOK / f"baslatilan-{sid}.log"


def kayit_guncelle(sid, sil=(), **alan):
    with KAYIT_KILIT:
        try:
            d = json.loads(oku_atomik(BASLATILAN))
        except (FileNotFoundError, ValueError):  # okunamıyorsa hata çağırana gider: durum yazımı sessizce kaybolmasın
            return
        if not isinstance(d, dict) or sid not in d or not isinstance(d[sid], dict):
            return
        for a in sil:
            d[sid].pop(a, None)
        d[sid].update(alan)
        yaz_atomik(BASLATILAN, json.dumps(d, ensure_ascii=False, indent=1))


def _komut(sid, model, efor, ad, resume):
    ham = os.environ.get("KONSEY_CLAUDE_CMD")
    if ham:
        c = json.loads(ham)
        assert isinstance(c, list) and c and all(isinstance(x, str) for x in c), "KONSEY_CLAUDE_CMD JSON dizi olmalı"
    else:
        exe = cli_bul("claude")
        if not exe:
            raise CanliHata("claude komutu bulunamadı")
        c = [exe]
    c += ["-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--replay-user-messages",
          "--permission-mode", "default", "--permission-prompt-tool", "stdio", "--resume" if resume else "--session-id", sid]
    if ad and not resume:
        c += ["--name", ad]
    if model:
        c += ["--model", model]
    if efor:
        c += ["--effort", efor]
    ek = os.environ.get("KONSEY_CLAUDE_EKARG")
    if ek:
        e = json.loads(ek)
        assert isinstance(e, list) and all(isinstance(x, str) for x in e), "KONSEY_CLAUDE_EKARG JSON dizi olmalı"
        c += e
    return c


def _oldur(p):
    try:
        if os.name == "nt":  # /T: claude'un başlattığı MCP alt süreçleri de kapansın
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        else:
            p.kill()
    except OSError:
        pass
    try:
        p.kill()
    except OSError:
        pass


def kapat():
    for K in list(_kosular.values()):
        K["kapatildi"] = True
        _oldur(K["p"])


atexit.register(kapat)


def _gunluk(sid, metin):
    try:
        KOK.mkdir(exist_ok=True)
        with open(log_yolu(sid), "ab") as f:
            f.write((metin.rstrip("\n") + "\n").encode("utf-8"))
    except OSError:
        pass


def _kaydet(K, **ek):
    try:
        kayit_guncelle(K["sid"], durum=K["durum"], onay_bekleyen=[dict(x) for x in K["liste"]], pid=K["p"].pid, **ek)
        return True
    except OSError as e:  # disk dolu vb.: bellekteki durum doğru kalsın, okuyucu iş parçacığı olayı yarıda bırakıp onayı panelden saklamasın
        _gunluk(K["sid"], f"durum diske yazılamadı: {e!r}")
        return False


def _sonuc_yaz(K, yanit, zaman=None):
    """Biten turun durumunu ve cevabını karta yazar. Kayıt o an okunamıyor/yazılamıyorsa TEKRAR_SN sonra bir kez daha dener (zaman: ilk denemenin anı)."""
    with _kilit:
        if zaman and _kosular.get(K["sid"], K) is not K:
            return  # bu arada kart yeni süreçle açıldı: durumu artık o yazar
        alanlar = {} if K["tur_acik"] else {"bitis": zaman or time.time()}
        try:
            with KAYIT_KILIT:
                try:
                    d = json.loads(oku_atomik(BASLATILAN))
                except (FileNotFoundError, ValueError):
                    d = {}
                b = d.get(K["sid"]) if isinstance(d, dict) else None
                turlar = _turlar(b) if isinstance(b, dict) else None
                if isinstance(turlar, list) and turlar and isinstance(turlar[-1], dict):
                    # ikinci denemeye kadar kullanıcı yeni mesaj yazdıysa cevap yeni tura değil, bittiği tura yazılır
                    tur = next((t for t in reversed(turlar) if not zaman or t.get("ts", 0) <= zaman), turlar[0])
                    # aynı turda ikinci sonuç gelebilir (izin bekleyen alt ajan ana cevaptan sonra biter): ilk cevap silinmez
                    tur["yanit"] = "\n\n".join(filter(None, [tur.get("yanit"), yanit]))[:24000]
                    alanlar.update(turlar=turlar, son_yanit=turlar[-1].get("yanit", ""))
                else:
                    alanlar["son_yanit"] = yanit
            tamam = _kaydet(K, **alanlar)
        except OSError as e:
            _gunluk(K["sid"], f"cevap karta yazılamadı: {e!r}")
            tamam = False
        if not tamam and not zaman:
            t = threading.Timer(TEKRAR_SN, _sonuc_yaz, (K, yanit, time.time()))
            t.daemon = True
            t.start()


def _gonder(K, o):
    p = K["p"]
    if p.poll() is not None:
        raise CanliHata("claude süreci çalışmıyor")
    with _yaz_kilit:
        try:
            p.stdin.write((json.dumps(o, ensure_ascii=False) + "\n").encode("utf-8"))
            p.stdin.flush()
        except (OSError, ValueError) as e:
            raise CanliHata(f"claude'a yazılamadı: {e}")


def _kullanici(K, metin):
    _gonder(K, {"type": "user", "message": {"role": "user", "content": metin}})


def _kisa_ozet(req):
    """Panelde gösterilecek izin özeti (araç adı + kısaltılmış girdi)."""
    ad, g = str(req.get("tool_name")), req["input"]
    if ad.startswith("mcp__") and ad.count("__") >= 2:
        _, sunucu, arac = ad.split("__", 2)
        return {"tur": "mcp", "baslik": f"MCP aracı: {sunucu}/{arac}", "arac": f"{sunucu}/{arac}", "girdi": kisalt(g, 600), "sohbetlik": sunucu if mcp_okuma_mi(arac) else ""}
    if ad in ("Bash", "PowerShell"):
        return {"tur": "komut", "baslik": str(g.get("description") or f"{ad} komutu çalıştırma izni")[:200], "arac": ad, "komut": kisalt(str(g.get("command", "")), 600)}
    if ad in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        yol = str(g.get("file_path") or g.get("notebook_path") or "?")
        if ad == "Write":
            ek = f"{len(str(g.get('content', '')))} karakter yazılacak: " + kisalt(str(g.get("content", "")), 300)
        elif ad == "Edit":
            ek = "eski: " + kisalt(str(g.get("old_string", "")), 200) + " → yeni: " + kisalt(str(g.get("new_string", "")), 200)
        else:
            ek = kisalt(g, 400)
        return {"tur": "dosya", "baslik": f"{ad}: dosya değişikliği izni", "arac": ad, "dosya": kisalt(yol, 600), "girdi": ek, "sohbetlik": gecici_klasor(yol)}
    if ad in ("Read", "Grep", "Glob"):
        yol = str(g.get("file_path") or g.get("path") or "")
        return {"tur": "arac", "baslik": f"Araç izni: {ad}", "arac": ad, "girdi": kisalt(g, 600), "sohbetlik": gecici_klasor(yol, ad != "Read")}
    return {"tur": "arac", "baslik": f"Araç izni: {ad}", "arac": ad, "girdi": kisalt(g, 600)}


def _ozet(req):
    o = _kisa_ozet(req)
    ad, g = req.get("tool_name"), req["input"]
    if ad in ("Bash", "PowerShell"):
        tam = str(g.get("command", ""))
    elif ad == "Write":
        tam = str(g.get("content", ""))
    elif ad == "Edit":
        tam = str(g.get("old_string", "")) + " \u2192 " + str(g.get("new_string", ""))
    else:
        tam = json.dumps(g, ensure_ascii=False)
    onizleme = str(o.get("komut") or o.get("girdi") or "")
    if ad == "Write":
        kesildi = len(tam) > 300
    elif ad == "Edit":
        kesildi = len(str(g.get("old_string", ""))) > 200 or len(str(g.get("new_string", ""))) > 200
    else:
        kesildi = len(tam) > len(onizleme)
    o.update(tam_girdi=tam[:16000], kisaltildi=len(tam) > 16000 or kesildi)
    return o


def _hata_yanit(K, rid, mesaj):
    if rid:
        _gonder(K, {"type": "control_response", "response": {"subtype": "error", "request_id": rid, "error": mesaj}})


def _istek(K, m):
    rid, req = m.get("request_id"), m.get("request") if isinstance(m.get("request"), dict) else {}
    alt = req.get("subtype")
    gecerli = alt == "can_use_tool" and isinstance(rid, str) and rid and isinstance(req.get("tool_name"), str) and isinstance(req.get("input"), dict)
    if not gecerli:  # bilinmeyen/denenmemiş istek: ASLA kabul etme
        _gunluk(K["sid"], f"desteklenmeyen istek reddedildi: {alt}")
        try:
            _hata_yanit(K, rid, "Konsey bu isteği desteklemiyor (otomatik reddedildi)")
        except CanliHata:
            pass
        return
    with _kilit:
        anahtar = secrets.token_hex(10)  # istemciye kısa anahtar; request_id yalnız sunucuda
        o = _ozet(req)
        if o.get("sohbetlik") and o["sohbetlik"] in _sohbet_izin.get(K["sid"], ()):
            try:
                _gonder(K, {"type": "control_response", "response": {"subtype": "success", "request_id": rid, "response": {"behavior": "allow", "updatedInput": req["input"]}}})
                _gunluk(K["sid"], f"onay verildi (sohbet izni): {o['arac']}{' ' + o['dosya'] if o.get('dosya') else ''}")
            except CanliHata:
                pass  # süreç kapanmış; durumu okuyucu yazar
            return
        K["bekleyen"][anahtar] = {"rid": rid, "input": req["input"], "tool": req["tool_name"]}
        K["liste"].append({**o, "anahtar": anahtar, "ts": time.time()})
        if not K["tur_acik"]:  # kullanıcı mesajı olmadan süren tur (arka plan görevi/alt ajan sonrası): tur açık sayılmazsa onaydan sonra durum 'bekliyor'da takılır
            K["tur_acik"] = True
            K["tur_bitti"].clear()
        K["durum"] = "bekliyor"
        _gunluk(K["sid"], f"onay istendi [{o['tur']}]: {o.get('komut') or o.get('dosya') or o.get('arac')}")
        _kaydet(K, sil=("bitis",))


def _turlar(b):
    if not isinstance(b.get("turlar"), list) or not b["turlar"] or not isinstance(b["turlar"][-1], dict):
        yollar = []
        for e in b.get("ekler", []) if isinstance(b.get("ekler"), list) else []:
            yol = e.get("yol") if isinstance(e, dict) else e
            if isinstance(yol, str) and yol:
                yollar.append(yol)
        b["turlar"] = [{"kullanici": b.get("ozgun_gorev") or b.get("gorev", ""), "ekler": yollar, "yanit": b.get("son_yanit", ""), "arac": "claude", "model": b.get("model", ""), "ts": b.get("basla", time.time())}]
    return b["turlar"]


def tur_ekle(sid, metin, ekler_yol=None):
    with KAYIT_KILIT:
        try:
            d = json.loads(oku_atomik(BASLATILAN))
        except (FileNotFoundError, ValueError):
            return
        if not isinstance(d, dict) or sid not in d or not isinstance(d[sid], dict):
            return
        b = d[sid]
        turlar = _turlar(b)
        onceki_sayi, onceki_son_yanit, onceki_ekler = len(turlar), b.get("son_yanit", ""), b.get("ekler", [])
        turlar.append({"kullanici": metin.partition("\n=== KORUNAN EKLER ===\n")[0], "ekler": list(ekler_yol or []), "yanit": "", "arac": "claude", "model": b.get("model", ""), "ts": time.time()})
        ekler = onceki_ekler if isinstance(onceki_ekler, list) else []
        yollar = set()
        tekil = []
        for e in ekler:
            yol = e.get("yol") if isinstance(e, dict) else e
            if isinstance(yol, str) and yol and yol not in yollar:
                tekil.append(e)
                yollar.add(yol)
        for yol in ekler_yol or []:
            if isinstance(yol, str) and yol and yol not in yollar:
                tekil.append({"yol": yol})
                yollar.add(yol)
        b.update(turlar=turlar, ekler=tekil, son_yanit="")
        yaz_atomik(BASLATILAN, json.dumps(d, ensure_ascii=False, indent=1))
        return onceki_sayi, onceki_son_yanit, onceki_ekler, turlar[-1]["ts"]


def tur_geri_al(sid, geri_alma):
    if geri_alma is None:
        return
    onceki_sayi, onceki_son_yanit, onceki_ekler, ts = geri_alma
    with KAYIT_KILIT:
        try:
            d = json.loads(oku_atomik(BASLATILAN))
        except (OSError, ValueError):
            return
        b = d.get(sid) if isinstance(d, dict) else None
        if not isinstance(b, dict):
            return
        turlar = b.get("turlar")
        if isinstance(turlar, list) and len(turlar) == onceki_sayi + 1 and isinstance(turlar[-1], dict) and turlar[-1].get("ts") == ts:
            turlar.pop()
            b.update(son_yanit=onceki_son_yanit, ekler=onceki_ekler)
            yaz_atomik(BASLATILAN, json.dumps(d, ensure_ascii=False, indent=1))


def _olay(K, m):
    t = m.get("type")
    K["init"].set()  # ilk olay (genelde system/init): süreç ayakta
    if t == "control_request":
        _istek(K, m)
    elif t == "control_cancel_request":
        with _kilit:
            K["bekleyen"].pop(next((a for a, b in K["bekleyen"].items() if b["rid"] == m.get("request_id")), None), None)
            K["liste"] = [x for x in K["liste"] if x["anahtar"] in K["bekleyen"]]
            ek = {}
            if not K["bekleyen"] and K["tur_acik"]:
                if K.get("ana_bitti"):  # ana tur zaten bitmişti, yalnız bu izin bekleniyordu: başka sonuç gelmeyebilir, kart 'calisiyor'da kilitlenmesin
                    K.update(tur_acik=False, durum="bitti", son_islem=time.time())
                    K["tur_bitti"].set()
                    ek["bitis"] = time.time()
                else:
                    K["durum"] = "calisiyor"
            _kaydet(K, **ek)
    elif t == "assistant":
        if not m.get("parent_tool_use_id"):  # alt ajanın değil, ana ajanın mesajı: yeni bir ana tur sürüyor
            K["ana_bitti"] = False
        msg = m.get("message")
        content = msg.get("content") if isinstance(msg, dict) else []
        if isinstance(content, list):
            K.setdefault("yanitlar", []).extend(str(b.get("text") or "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    elif t == "result":
        with _kilit:
            K["ana_bitti"] = True  # ana sonuç geldi; ana ajan yeniden konuşana ya da kullanıcı yazana dek geçerli
            if not K["tur_acik"]:
                return
            K["son_islem"] = time.time()
            hata = bool(m.get("is_error")) or str(m.get("subtype", "")).startswith("error")
            # ana tur biterken yanıtsız istek arka plandaki alt ajanındır: silinirse panelde izin alanı kaybolur, ajan sonsuza dek bekler
            izin_suruyor = bool(K["bekleyen"]) and not hata
            if not izin_suruyor:
                for b in K["bekleyen"].values():  # yalnız hatada dolu olur: yanıtsız silinen istek alt ajanı asılı bırakır
                    try:
                        _gonder(K, {"type": "control_response", "response": {"subtype": "success", "request_id": b["rid"], "response": {"behavior": "deny", "message": "Ana tur hata ile bitti; istek panel tarafından reddedildi."}}})
                    except CanliHata:
                        break  # süreç kapanmış: yanıt bekleyen de yok
                K["bekleyen"].clear(); K["liste"] = []; K["tur_acik"] = False
            K["durum"] = "hata" if hata else "bekliyor" if izin_suruyor else "bitti"
            if hata:
                _gunluk(K["sid"], "tur hata ile bitti: " + kisalt(str(m.get("subtype") or m.get("result") or ""), 300))
            try:
                yanit = (str(m.get("result") or "") or "\n".join(K.get("yanitlar", [])))[:24000]
                K["yanitlar"] = []
                _sonuc_yaz(K, yanit)
            finally:
                if not izin_suruyor:
                    K["tur_bitti"].set()


def _oku(K):
    p = K["p"]
    for satir in p.stdout:
        try:
            m = json.loads(satir.decode("utf-8", "replace"))
            if isinstance(m, dict):
                _olay(K, m)
        except Exception as e:  # tek bozuk mesaj okuyucuyu öldürmesin
            _gunluk(K["sid"], f"okuyucu hatası: {e!r}")
    kod = p.wait()
    with _kilit:
        if _kosular.get(K["sid"]) is K:
            _kosular.pop(K["sid"])
        K["init"].set()
        if K["kapatildi"] or K["basliyor"]:
            return  # durdur/boşta kapatma/başlatma hatası: durumu çağıran yazdı
        if K["tur_acik"]:
            K["bekleyen"].clear(); K["liste"] = []; K["tur_acik"] = False
            K["durum"] = "hata"
            _gunluk(K["sid"], f"claude süreci beklenmedik biçimde kapandı (çıkış kodu {kod}); bekleyen onaylar iptal oldu. Kartın sohbet kutusundan yazarsan --resume ile yeni süreç açılır.")
            _kaydet(K, bitis=time.time())
            K["tur_bitti"].set()
        else:
            _gunluk(K["sid"], f"claude süreci tur arasında kapandı (çıkış kodu {kod}); sonraki mesaj --resume ile yeni süreç açar.")


def _bekci_dongusu():
    while True:
        time.sleep(1)
        simdi = time.time()
        for K in list(_kosular.values()):
            with _kilit:
                if K["tur_acik"] or K["kapatildi"] or simdi - K["son_islem"] < BOSTA_SN:
                    continue
                K["kapatildi"] = True
                _gunluk(K["sid"], f"boşta {BOSTA_SN // 60} dk geçti: süreç kapatıldı (durum 'bitti' kalır; yeni mesaj --resume ile sürdürür)")
            _oldur(K["p"])


def baslat(sid, mesaj, model, cwd, efor="", ad="", resume=False, cli_sid=""):
    """sid için canlı claude süreci açar, ilk mesajı gönderir, süreç ilk olayı verene kadar (BASLA_SN) bekler.
    cli_sid verilirse (aynı işin sonraki turu) yeni Claude oturumu açılmaz: kartın kendi sid'i (kayıt/süreç/günlük anahtarı) kalır, CLI `--resume <cli_sid>` ile ilk turun oturumunu sürdürür.
    Başarısızsa CanliHata. baslatilan.json girdisi çağıran tarafından önceden yazılmış olmalı."""
    if not os.path.isdir(cwd):
        raise CanliHata("çalışma klasörü yok")
    with _kilit:
        if sid in _kosular:
            raise CanliHata("bu oturumun canlı süreci zaten var")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE_CODE", "CLAUDECODE"))}
    env["KONSEY_OTURUM"] = sid
    try:
        KOK.mkdir(exist_ok=True)
        cmd = _komut(cli_sid or sid, model, efor, ad, resume or bool(cli_sid))
        with open(log_yolu(sid), "ab") as log:
            p = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
                                 creationflags=(subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP) if os.name == "nt" else 0)
    except (OSError, ValueError, AssertionError) as e:
        raise CanliHata(f"claude başlatılamadı: {e}")
    K = {"sid": sid, "p": p, "bekleyen": {}, "liste": [], "tur_acik": True, "durum": "calisiyor", "kapatildi": False, "basliyor": True,
         "son_islem": time.time(), "init": threading.Event(), "tur_bitti": threading.Event()}
    with _kilit:
        _kosular[sid] = K
    threading.Thread(target=_oku, args=(K,), daemon=True).start()
    if not _bekci:
        _bekci.append(threading.Thread(target=_bekci_dongusu, daemon=True)); _bekci[0].start()
    try:
        _kullanici(K, mesaj)
        for _ in range(BASLA_SN * 10):
            if K["init"].wait(0.1) or p.poll() is not None:
                break
        if p.poll() is not None or not K["init"].is_set():
            try:
                son = log_yolu(sid).read_bytes()[-300:].decode("utf-8", "replace").strip()
            except OSError:
                son = ""
            raise CanliHata("claude süreci başlamadı" + (f" (çıkış {p.poll()}): {son}" if p.poll() is not None else f" ({BASLA_SN} sn içinde yanıt yok)"))
    except CanliHata:
        with _kilit:
            K["kapatildi"] = True
            if _kosular.get(sid) is K:
                _kosular.pop(sid)
        _oldur(p)
        raise
    with _kilit:
        K["basliyor"] = False
        _kaydet(K)
    return p.pid


def mesaj(sid, metin, ekler_yol=None):
    """Canlı süreç varsa aynı oturuma yeni kullanıcı mesajı (True); yoksa False (çağıran --resume ile yeniden açar). Tur sürüyorsa/onay bekliyorsa AssertionError."""
    with _kilit:
        K = _kosular.get(sid)
        if not K or K["p"].poll() is not None:
            return False
        assert not K["bekleyen"], "Onay bekleniyor: önce Kabul/Reddet ya da DURDUR'a bas"
        assert not K["tur_acik"], "Tur sürüyor: bitmesini bekle ya da DURDUR'a bas"
        geri_alma = tur_ekle(sid, metin, ekler_yol)
        try:
            _kullanici(K, metin)  # yazılamazsa CanliHata (çağıran --resume yoluna geçer)
        except CanliHata:
            tur_geri_al(sid, geri_alma)
            raise
        K["yanitlar"] = []
        K.update(tur_acik=True, ana_bitti=False, durum="calisiyor", son_islem=time.time())
        K["tur_bitti"].clear()
        _gunluk(sid, "kullanıcı: " + kisalt(metin, 500))
        _kaydet(K, sil=("bitis",), durduruldu=False)
    return True


def onay_ver(sid, anahtar, karar):
    """Kullanıcının kararı. Anahtar yalnız sunucunun sakladığı bekleyen listesinden doğrulanır; istemciden komut/kural alınmaz."""
    assert karar in ("kabul", "ret", "sohbet"), "geçersiz karar"
    with _kilit:
        K = _kosular.get(sid)
        assert K, "Bu oturum için canlı süreç yok (panel yeniden başlamış ya da süreç kapanmış olabilir)"
        if karar == "sohbet":
            o = next((x for x in K["liste"] if x["anahtar"] == str(anahtar)), None)
            assert o and o.get("sohbetlik"), "Bu istek için sohbet izni verilemez; her seferinde sorulur"
            ayni = [x["anahtar"] for x in K["liste"] if x.get("sohbetlik") == o["sohbetlik"]]
            for a in [str(anahtar)] + [a for a in ayni if a != str(anahtar)]:  # aynı anda bekleyenler de kabul edilir
                onay_ver(sid, a, "kabul")
            _sohbet_izin.setdefault(sid, set()).add(o["sohbetlik"])
            return _gunluk(sid, f"sohbet izni verildi: {o['sohbetlik']}" + (" (yalnız okuma araçları)" if o["tur"] == "mcp" else ""))
        b = K["bekleyen"].pop(str(anahtar), None)
        assert b, "Bekleyen onay bulunamadı (zaten yanıtlanmış olabilir)"
        if karar == "kabul":
            yanit = {"behavior": "allow", "updatedInput": b["input"]}  # orijinal girdi AYNEN; kalıcı kural/öneri yok
        else:
            yanit = {"behavior": "deny", "message": "Kullanıcı bu isteği panelden reddetti."}
        try:
            _gonder(K, {"type": "control_response", "response": {"subtype": "success", "request_id": b["rid"], "response": yanit}})
        except CanliHata as e:
            K["bekleyen"][str(anahtar)] = b
            raise AssertionError(f"Yanıt iletilemedi: {e}")
        K["liste"] = [x for x in K["liste"] if x["anahtar"] != str(anahtar)]
        if not K["bekleyen"] and K["tur_acik"]:
            K["durum"] = "calisiyor"
        _gunluk(sid, f"onay {'verildi (allow)' if karar == 'kabul' else 'reddedildi (deny)'}: {b['tool']} anahtar {anahtar}")
        _kaydet(K)


def durdur(sid):
    """Canlı süreci sonlandırır. Süreç yoksa False. Tur sürüyorsa durum 'durduruldu'; boştaysa süreç sessizce kapanır."""
    with _kilit:
        _sohbet_izin.pop(sid, None)
        K = _kosular.get(sid)
        if not K:
            return False
        K["kapatildi"] = True
        if K["tur_acik"]:
            K.update(tur_acik=False, durum="durduruldu", bekleyen={}, liste=[])
            _gunluk(sid, "durduruldu (süreç sonlandırıldı; bekleyen onaylar iptal)")
            _kaydet(K, durduruldu=True, bitis=time.time())
            K["tur_bitti"].set()
        _kosular.pop(sid, None)
    _oldur(K["p"])
    return True


def var_mi(sid):
    K = _kosular.get(sid)
    return bool(K and K["p"].poll() is None)


def durum(sid):
    with _kilit:
        K = _kosular.get(sid)
        return None if not K else {"durum": K["durum"], "tur_acik": K["tur_acik"], "bekleyen": [dict(x) for x in K["liste"]], "pid": K["p"].pid}
