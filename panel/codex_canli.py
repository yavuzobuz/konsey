"""Konsey: Codex canlı oturumu. Tek bir `codex app-server` alt süreci (stdio, satır satır JSON-RPC); her kart bir thread.
Onay istekleri (MCP aracı, komut, dosya, izin) panelde kullanıcıya gösterilir; yanıt YALNIZ accept/decline (kalıcı onay: acceptForSession, always, persist HİÇ gönderilmez).
"Bu sohbette bu MCP'ye izin ver" yalnız panelin belleğindedir (_mcp_izin): aynı sohbette aynı MCP'nin okuma araçlarını panel kendisi kabul eder.
Bilinmeyen istek türleri otomatik reddedilir, asla kabul edilmez. Kart dosya sözleşmesi kos.py ile aynı: ~/.konsey/runs/<id>/{meta.json,out.log}.
Test için: KONSEY_CODEX_APPSERVER_CMD (JSON dizi) app-server komutunu, KONSEY_CODEX_THREAD_CONFIG (JSON nesne) thread/start `config` alanını değiştirir.
shortcut: thread/resume yok; app-server ya da panel yeniden başlarsa canlı kart yarıda kalır (hata), devam yeni thread + bağlam özetiyle olur.
"""
import secrets, atexit, json, os, subprocess, threading, time
from kos import KOK, RUNS, cli_bul, mcp_okuma_mi, oku_atomik, yaz_atomik

AKTIF = ("calisiyor", "bekliyor")


class CanliHata(Exception):
    pass


_kilit = threading.RLock()  # kosu durumu + meta.json + out.log; ASLA bu kilit altında _istek() bekleme (okuyucu iş parçacığı kilide muhtaç)
_yaz_kilit = threading.Lock()  # stdin'e yazım
_hazir_kilit = threading.Lock()
_surec = None
_istek_no = 0
_yanit_bekleyen = {}  # istek no -> [Event, sonuc, hata]
_kosular = {}  # run_id -> kosu durumu (aşağıda baslat_tur)
_thread_kosu = {}  # thread_id -> run_id
_mcp_izin = {}  # run_id -> izin verilen MCP sunucuları; panel kapanınca ya da sohbet durdurulunca düşer


def kisalt(s, n=400):
    s = s if isinstance(s, str) else json.dumps(s, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + "…"


def _komut():
    ham = os.environ.get("KONSEY_CODEX_APPSERVER_CMD")
    if ham:
        c = json.loads(ham)
        assert isinstance(c, list) and c and all(isinstance(x, str) for x in c), "KONSEY_CODEX_APPSERVER_CMD JSON dizi olmalı"
        return c
    exe = cli_bul("codex")
    if not exe:
        raise CanliHata("codex komutu bulunamadı")
    return [exe, "app-server"]


def _gonder(o):
    p = _surec
    if p is None or p.poll() is not None:
        raise CanliHata("app-server çalışmıyor")
    with _yaz_kilit:
        try:
            p.stdin.write((json.dumps(o) + "\n").encode("utf-8"))
            p.stdin.flush()
        except (OSError, ValueError) as e:
            raise CanliHata(f"app-server'a yazılamadı: {e}")


def _istek(yontem, params, zaman=60):
    global _istek_no
    with _yaz_kilit:
        _istek_no += 1
        no = _istek_no
    w = [threading.Event(), None, None]
    _yanit_bekleyen[no] = w
    _gonder({"id": no, "method": yontem, "params": params})
    if not w[0].wait(zaman):
        _yanit_bekleyen.pop(no, None)
        raise CanliHata(f"{yontem} zaman aşımı")
    if w[2] is not None:
        raise CanliHata(f"{yontem}: {w[2].get('message', w[2]) if isinstance(w[2], dict) else w[2]}")
    return w[1] if isinstance(w[1], dict) else {}


def _hazir():
    """App-server yoksa/öldüyse başlatır ve initialize eder; başarısızsa CanliHata (çağıran exec yoluna düşer)."""
    global _surec
    with _hazir_kilit:
        if _surec is not None and _surec.poll() is None:
            return
        try:
            KOK.mkdir(exist_ok=True)
            hata_log = open(KOK / "codex-appserver.log", "wb")  # her başlatmada sıfırlanır
            env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE_CODE", "CLAUDECODE"))}
            env["NO_COLOR"] = "1"
            p = subprocess.Popen(_komut(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=hata_log, env=env,
                                 creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            hata_log.close()
        except (OSError, ValueError, AssertionError) as e:
            raise CanliHata(f"app-server başlatılamadı: {e}")
        _surec = p
        threading.Thread(target=_oku, args=(p,), daemon=True).start()
        try:
            _istek("initialize", {"clientInfo": {"name": "konsey-panel", "version": "1"}, "capabilities": {"experimentalApi": True}}, 30)
            _gonder({"method": "initialized"})
        except CanliHata:
            _oldur(p)
            raise


def _oldur(p):
    try:
        p.kill()
    except OSError:
        pass


def kapat():
    if _surec is not None:
        _oldur(_surec)


atexit.register(kapat)


def _oku(p):
    for satir in p.stdout:
        try:
            m = json.loads(satir.decode("utf-8", "replace"))
            if not isinstance(m, dict):
                continue
            if "method" in m and "id" in m:
                _sunucu_istegi(m)
            elif "method" in m:
                _bildirim(m)
            elif "id" in m:
                w = _yanit_bekleyen.pop(m["id"], None)
                if w:
                    w[1], w[2] = m.get("result"), m.get("error")
                    w[0].set()
        except Exception as e:  # tek bozuk mesaj okuyucuyu öldürmesin
            with open(KOK / "codex-appserver.log", "ab") as f:
                f.write(f"okuyucu hatası: {e!r}\n".encode("utf-8", "replace"))
    _surec_kapandi(p)


def _surec_kapandi(p):
    global _surec
    kod = p.wait()
    with _kilit:
        if _surec is p:
            _surec = None
        for w in list(_yanit_bekleyen.values()):
            w[2] = {"message": "app-server kapandı"}
            w[0].set()
        _yanit_bekleyen.clear()
        for rid, K in list(_kosular.items()):
            if K["p"] is not p:
                continue
            if K["tur_acik"]:
                K["bekleyen"].clear()
                K["meta"]["onay_bekleyen"] = []
                _bitir(K, "hata", 1, f"Codex app-server süreci kapandı (çıkış kodu {kod}); bekleyen onaylar iptal oldu. "
                                      "Kartın sohbet kutusundan yazarsan yeni oturum açılır (sonraki istekte app-server yeniden başlatılır; thread/resume yok).")
            _kosular.pop(rid, None)
            _thread_kosu.pop(K["thread_id"], None)


def _gunluk(K, metin):
    with _kilit, open(RUNS / K["id"] / "out.log", "ab") as f:
        f.write((metin.rstrip("\n") + "\n").encode("utf-8"))


def _meta_yaz(K):
    yaz_atomik(RUNS / K["id"] / "meta.json", json.dumps(K["meta"], ensure_ascii=False, indent=1))


def _bitir(K, durum, kod, not_=""):
    """Turu bitirir (kilit altında çağrılır)."""
    K["tur_acik"] = False
    yanit = K.get("son_yanit", "")[:24000]
    K["meta"].update(durum=durum, kod=kod, bitis=time.time(), son_yanit=yanit)
    turlar = _turlar(K["meta"])
    turlar[-1]["yanit"] = yanit
    if not_:
        _gunluk(K, not_)
    _meta_yaz(K)
    K["tur_bitti"].set()


def _yanit(rid, sonuc):
    _gonder({"id": rid, "result": sonuc})


def _karar_sonucu(yontem, karar, p):
    """karar: kabul | ret | iptal. Yalnız accept/decline/cancel gönderilir; session/always/persist hiçbir yolla gönderilmez."""
    ad = {"kabul": "accept", "ret": "decline", "iptal": "cancel"}[karar]
    if yontem == "mcpServer/elicitation/request":
        return {"action": ad, "content": None}
    if yontem in ("item/commandExecution/requestApproval", "item/fileChange/requestApproval"):
        return {"decision": ad}
    if yontem == "item/permissions/requestApproval":  # yalnız bu tur için (scope turn); reddedince boş izin
        return {"permissions": (p.get("permissions") or {}) if karar == "kabul" else {}, "scope": "turn"}
    raise AssertionError("desteklenmeyen yöntem")


def _kisa_ozet(yontem, p, K):
    """Panelde gösterilecek onay özeti; desteklenmeyen/denenmemiş istek için None (otomatik reddedilir)."""
    if yontem == "mcpServer/elicitation/request":
        mt = p.get("_meta") or {}
        if mt.get("codex_approval_kind") != "mcp_tool_call":  # form/URL türü elicitation: kullanıcıdan veri ister, desteklenmez
            return None
        arac = f"{p.get('serverName', '?')}/{mt.get('tool_name', '?')}"
        return {"tur": "mcp", "baslik": f"MCP aracı: {arac}", "arac": arac, "girdi": kisalt(mt.get("tool_params")), "sohbetlik": mcp_okuma_mi(str(mt.get("tool_name", "")))}
    if yontem == "item/commandExecution/requestApproval":
        return {"tur": "komut", "baslik": p.get("reason") or "Komut çalıştırma izni", "komut": kisalt(p.get("command") or "", 600), "girdi": kisalt(p.get("cwd") or "", 200)}
    if yontem == "item/fileChange/requestApproval":
        dosyalar = [c.get("path", "") if isinstance(c, dict) else str(c) for c in _degisiklikler(p, K)] or ([p["grantRoot"]] if p.get("grantRoot") else [])
        return {"tur": "dosya", "baslik": p.get("reason") or "Dosya değişikliği izni", "dosya": kisalt(", ".join(dosyalar), 600)}
    if yontem == "item/permissions/requestApproval":
        return {"tur": "izin", "baslik": p.get("reason") or "Ek izin isteği (yalnız bu tur için verilir)", "girdi": kisalt(p.get("permissions"), 600)}
    return None


def _degisiklikler(p, K):
    item = p.get("item") or {}
    return item.get("changes") or p.get("changes") or K.get("maddeler", {}).get(p.get("itemId")) or []


def _ozet(yontem, p, K):
    o = _kisa_ozet(yontem, p, K)
    if o is None:
        return None
    if o["tur"] == "komut":
        tam = str(p.get("command") or "") + "\ncwd: " + str(p.get("cwd") or "")
    elif o["tur"] == "dosya":
        tam = "\n\n".join(str(c.get("path", "")) + "\n" + str(c.get("diff") or "") if isinstance(c, dict) else str(c) for c in _degisiklikler(p, K)) or str(p.get("grantRoot") or "")
    elif o["tur"] == "mcp":
        tam = json.dumps((p.get("_meta") or {}).get("tool_params"), ensure_ascii=False)
    else:
        tam = json.dumps(p.get("permissions"), ensure_ascii=False)
    onizleme = "\n".join(str(o[k]) for k in ("komut", "dosya", "girdi") if k in o)
    o.update(tam_girdi=tam[:16000], kisaltildi=len(tam) > 16000 or len(tam) > len(onizleme))
    return o


def _sunucu_istegi(m):
    yontem, rid = m["method"], m["id"]
    p = m["params"] if isinstance(m.get("params"), dict) else {}
    with _kilit:
        K = _kosular.get(_thread_kosu.get(p.get("threadId")))
        o = _ozet(yontem, p, K) if K else None
        if o is None:  # bilinmeyen/denenmemiş: ASLA kabul etme
            if yontem in ("applyPatchApproval", "execCommandApproval"):
                _yanit(rid, {"decision": "denied"})
            else:
                _gonder({"id": rid, "error": {"code": -32601, "message": "Konsey bu isteği desteklemiyor (otomatik reddedildi)"}})
            if K:
                _gunluk(K, f"desteklenmeyen istek reddedildi: {yontem}")
            return
        if o.get("sohbetlik") and o["arac"].split("/")[0] in _mcp_izin.get(K["id"], ()):
            _yanit(rid, _karar_sonucu(yontem, "kabul", p))
            _gunluk(K, f"onay verildi (sohbet izni): {o['arac']}")
            return
        anahtar = secrets.token_hex(10)
        K["bekleyen"][anahtar] = {"rid": rid, "yontem": yontem, "p": p}
        K["meta"].setdefault("onay_bekleyen", []).append({**o, "anahtar": anahtar, "ts": time.time()})
        K["meta"]["durum"] = "bekliyor"
        _gunluk(K, f"onay istendi [{o['tur']}]: {o.get('arac') or o.get('komut') or o.get('dosya') or o['baslik']}")
        _meta_yaz(K)


def _bildirim(m):
    yontem, p = m["method"], m["params"] if isinstance(m.get("params"), dict) else {}
    with _kilit:
        K = _kosular.get(_thread_kosu.get(p.get("threadId")))
        if not K:
            return
        it = p.get("item") if isinstance(p.get("item"), dict) else {}
        tip, bitti = it.get("type"), yontem == "item/completed"
        if yontem == "turn/started":
            K["tur_id"] = (p.get("turn") or {}).get("id") or K["tur_id"]
        elif yontem in ("item/started", "item/completed"):
            if tip == "mcpToolCall":
                durum = it.get("status", "completed") if bitti else "started"
                _gunluk(K, f"mcp: {it.get('server')}/{it.get('tool')} {durum}" + (f"\n  {kisalt((it.get('error') or {}).get('message', ''), 300)}" if durum == "failed" else ""))
            elif tip == "agentMessage" and bitti and it.get("text"):
                K["son_yanit"] = it["text"]
                _gunluk(K, it["text"])
            elif tip == "commandExecution":
                _gunluk(K, f"komut: {kisalt(it.get('command') or '', 200)} ({it.get('status') if bitti else 'başladı'})")
            elif tip == "fileChange":
                yollar = [c.get("path", "") for c in it.get("changes") or [] if isinstance(c, dict)]
                K["maddeler"][it.get("id")] = it.get("changes") or []
                _gunluk(K, f"dosya: {kisalt(', '.join(yollar), 300)} ({it.get('status') if bitti else 'başladı'})")
        elif yontem == "error":
            _gunluk(K, "hata: " + kisalt((p.get("error") or {}).get("message", p), 400))
        elif yontem == "turn/completed":
            t = p.get("turn") or {}
            if K["tur_id"] and t.get("id") and t["id"] != K["tur_id"]:
                return  # durdurulmuş eski turun gecikmiş bildirimi
            durum = t.get("status")
            K["bekleyen"].clear()
            K["meta"]["onay_bekleyen"] = []
            if K["durduruldu"] or durum == "interrupted":
                _bitir(K, "durduruldu", 1)
            elif durum == "completed":
                _bitir(K, "bitti", 0)
            else:
                _bitir(K, "hata", 1, "hata: " + kisalt((t.get("error") or {}).get("message", durum), 400))


def _turlar(meta):
    if not isinstance(meta.get("turlar"), list) or not meta["turlar"] or not isinstance(meta["turlar"][-1], dict):
        yollar = []
        for e in meta.get("ekler", []) if isinstance(meta.get("ekler"), list) else []:
            yol = e.get("yol") if isinstance(e, dict) else e
            if isinstance(yol, str) and yol:
                yollar.append(yol)
        meta["turlar"] = [{"kullanici": meta.get("ozgun_gorev") or meta.get("gorev", ""), "ekler": yollar, "yanit": meta.get("son_yanit", ""), "arac": "codex", "model": meta.get("model", ""), "ts": meta.get("basla", time.time())}]
    return meta["turlar"]


def baslat_tur(run_id, gorev, model, cwd, efor="", salt_oku=False, thread_id=None, devral=None, ekler_yol=None):
    """run_id için (kos.py gibi meta.json'u önceden yazılmış koşu) yeni thread açıp turu başlatır; thread_id verilirse aynı thread'e yeni tur ekler.
    App-server başlatılamazsa/yanıtlamazsa CanliHata (çağıran exec yoluna düşer).
    devral: aynı işin önceki turunun thread'i (başka kartın koşusu). Yeni thread açılmaz: o thread bu koşuya devredilir (bellekteyse doğrudan, değilse thread/resume ile);
    önceki tur sürüyorsa ya da thread alınamazsa CanliHata (çağıran yeni thread'e düşer)."""
    _hazir()
    yeni = False
    with _kilit:
        K = _kosular.get(run_id)
        if thread_id and not (K and K["thread_id"] == thread_id):
            raise CanliHata("thread bu app-server oturumunda yok (thread/resume uygulanmadı)")
        if K is None:
            meta = json.loads(oku_atomik(RUNS / run_id / "meta.json"))
            K = {"id": run_id, "p": _surec, "meta": meta, "bekleyen": {}, "maddeler": {}, "thread_id": None, "tur_id": None, "tur_acik": False,
                 "durduruldu": False, "son_yanit": "", "tur_bitti": threading.Event()}
            yeni = True
            if devral:
                onceki = _kosular.get(_thread_kosu.get(devral))
                if onceki is not None:
                    m = onceki["meta"]
                    norm = lambda y: os.path.normcase(os.path.abspath(y or ""))
                    if m.get("model") != model or norm(m.get("cwd")) != norm(cwd) or bool(m.get("salt_oku")) != bool(salt_oku):
                        raise CanliHata("model veya oturum ayarları değişti; yeni thread gerekli")
                if onceki is not None and (onceki["tur_acik"] or onceki["bekleyen"]):
                    raise CanliHata("thread'in önceki turu sürüyor")
    if K["tur_acik"]:  # önceki tur sürüyorsa önce durdurulur (yarım tur sohbeti bozar)
        durdur(run_id)
        if not K["tur_bitti"].wait(20):
            raise CanliHata("önceki tur durmadı")
    try:
        if K["thread_id"] is None:
            params = {"cwd": cwd, "model": model, "approvalPolicy": "on-request", "sandbox": "read-only" if salt_oku else "workspace-write", "serviceName": "konsey"}
            if os.environ.get("KONSEY_CODEX_THREAD_CONFIG"):
                params["config"] = json.loads(os.environ["KONSEY_CODEX_THREAD_CONFIG"])
            if devral:
                with _kilit:
                    bellekte = _thread_kosu.get(devral) is not None
                if bellekte:  # bu app-server'da yüklü: aynı thread'e yeni tur (kart değişir, thread değişmez)
                    tid = devral
                else:  # app-server yeniden başlamış: thread diskten sürdürülür; olmazsa CanliHata → çağıran yeni thread açar
                    tid = (_istek("thread/resume", {**params, "threadId": devral}, 60).get("thread") or {}).get("id")
                    if tid != devral:
                        raise CanliHata("thread/resume aynı thread'i döndürmedi")
            else:
                tid = (_istek("thread/start", params, 60).get("thread") or {}).get("id")
            if not tid:
                raise CanliHata("thread/start thread kimliği vermedi")
            with _kilit:
                K["thread_id"] = tid
                _thread_kosu[tid] = run_id
                _kosular[run_id] = K
        with _kilit:
            K.update(tur_acik=True, durduruldu=False, tur_id=None, son_yanit="")
            K["tur_bitti"].clear()
            for a in ("bitis", "kod"):
                K["meta"].pop(a, None)
            K["meta"].update(durum="calisiyor", canli=True, thread_id=K["thread_id"], onay_bekleyen=[])
            (RUNS / run_id / "DUR").unlink(missing_ok=True)
            if thread_id:
                meta = K["meta"]
                _turlar(meta).append({"kullanici": gorev.partition("\n=== KORUNAN EKLER ===\n")[0], "ekler": list(ekler_yol or []), "yanit": "", "arac": "codex", "model": model, "ts": time.time()})
                yollar = set()
                tekil = []
                for e in meta.get("ekler", []) if isinstance(meta.get("ekler"), list) else []:
                    yol = e.get("yol") if isinstance(e, dict) else e
                    if isinstance(yol, str) and yol and yol not in yollar:
                        tekil.append(e)
                        yollar.add(yol)
                for yol in ekler_yol or []:
                    if isinstance(yol, str) and yol and yol not in yollar:
                        tekil.append({"yol": yol})
                        yollar.add(yol)
                meta["ekler"] = tekil
                meta.pop("son_yanit", None)
                _gunluk(K, "kullanıcı: " + kisalt(gorev, 500))
            _meta_yaz(K)
        tp = {"threadId": K["thread_id"], "input": [{"type": "text", "text": gorev}]}
        if model:
            tp["model"] = model
        if efor:
            tp["effort"] = efor
        r = _istek("turn/start", tp, 60)
        with _kilit:
            K["tur_id"] = K["tur_id"] or (r.get("turn") or {}).get("id")
    except CanliHata as e:
        with _kilit:
            K["tur_acik"] = False
            if yeni:
                _kosular.pop(run_id, None)
                _thread_kosu.pop(K["thread_id"], None)
            else:
                K["meta"].update(durum="hata", bitis=time.time(), kod=1)
                _gunluk(K, f"hata: {e}")
                _meta_yaz(K)
        raise
    return K["thread_id"]


def onay_ver(run_id, anahtar, karar):
    """Kullanıcının kararı. Anahtar yalnız sunucunun sakladığı bekleyen listesinden doğrulanır; istemciden komut/kural alınmaz."""
    assert karar in ("kabul", "ret", "sohbet"), "geçersiz karar"
    with _kilit:
        K = _kosular.get(run_id)
        assert K, "Bu koşu için canlı oturum yok (panel/app-server yeniden başlamış olabilir)"
        if karar == "sohbet":
            liste = K["meta"].get("onay_bekleyen", [])
            o = next((x for x in liste if x["anahtar"] == str(anahtar)), None)
            assert o and o.get("sohbetlik"), "Bu araç için sohbet izni verilemez; her seferinde sorulur"
            sunucu = o["arac"].split("/")[0]
            ayni = [x["anahtar"] for x in liste if x.get("sohbetlik") and x["arac"].split("/")[0] == sunucu]
            for a in [str(anahtar)] + [a for a in ayni if a != str(anahtar)]:  # aynı anda bekleyenler de kabul edilir
                onay_ver(run_id, a, "kabul")
            _mcp_izin.setdefault(run_id, set()).add(sunucu)
            return _gunluk(K, f"sohbet izni verildi: {sunucu} (yalnız okuma araçları)")
        b = K["bekleyen"].pop(str(anahtar), None)
        assert b, "Bekleyen onay bulunamadı (zaten yanıtlanmış olabilir)"
        try:
            _yanit(b["rid"], _karar_sonucu(b["yontem"], karar, b["p"]))
        except CanliHata as e:
            K["bekleyen"][str(anahtar)] = b
            raise AssertionError(f"Yanıt iletilemedi: {e}")
        K["meta"]["onay_bekleyen"] = [x for x in K["meta"].get("onay_bekleyen", []) if x["anahtar"] != str(anahtar)]
        if not K["bekleyen"] and K["tur_acik"]:
            K["meta"]["durum"] = "calisiyor"
        _gunluk(K, f"onay {'verildi' if karar == 'kabul' else 'reddedildi'}: anahtar {anahtar}")
        _meta_yaz(K)


def durdur(run_id):
    """Canlı koşuyu durdurur (bekleyen onaylar iptal, turn/interrupt). Canlı oturum yoksa False (çağıran eski yola düşer)."""
    with _kilit:
        _mcp_izin.pop(run_id, None)
        K = _kosular.get(run_id)
        if not K or not K["tur_acik"]:
            return False
        K["durduruldu"] = True
        bek = list(K["bekleyen"].values())
        K["bekleyen"].clear()
        for b in bek:
            try:
                _yanit(b["rid"], _karar_sonucu(b["yontem"], "iptal", b["p"]))
            except (CanliHata, AssertionError):
                pass
        K["meta"].update(durum="durduruldu", bitis=time.time(), kod=1, onay_bekleyen=[])
        (RUNS / run_id / "DUR").touch()
        _gunluk(K, "durduruldu (turn/interrupt gönderildi)")
        _meta_yaz(K)
        tid, turn = K["thread_id"], K["tur_id"]
    try:
        _istek("turn/interrupt", {"threadId": tid, "turnId": turn}, 10)
    except CanliHata:
        pass
    return True


def var_mi(run_id):
    return run_id in _kosular


def durum(run_id):
    with _kilit:
        K = _kosular.get(run_id)
        return None if not K else {"durum": K["meta"].get("durum"), "tur_acik": K["tur_acik"], "thread_id": K["thread_id"],
                                   "bekleyen": [dict(x) for x in K["meta"].get("onay_bekleyen", [])]}
