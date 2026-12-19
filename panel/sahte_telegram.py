"""Sahte Telegram Bot API (test): getMe, getUpdates (kuyruk + offset), sendMessage; yalnız 127.0.0.1.
Gerçek api.telegram.org'a HİÇ bağlanmaz. sendMessage reply_markup'ı saklar; answerCallbackQuery/editMessageText kaydedilir (cevaplar, duzenlemeler). Test uçları:
  POST /test/ekle      {"from_id":1,"chat_type":"private","text":"..."}  ya da {"mesaj": {...tam message...}} -> gelen güncelleme kuyruğuna ekler
  GET  /test/gonderilenler  -> sendMessage ile gönderilen metinler [{chat_id,text}]
  POST /test/cb        {"from_id":1,"data":"k:KIMLIK","message_id":1}  -> düğme basışı (callback_query)
  POST /test/sifirla   -> kuyruk + gönderilenleri sıfırlar
  POST /test/dosya     {"file_id":"F1","path":"photos/f1.jpg","b64":"..."}  -> getFile/indirme için dosya kaydeder (testte FakeTelegram.dosya_ekle)
  GET  /file/bot<token>/<path>  -> dosya baytları (indirmeler listesine yazılır)
  POST /test/hata      {"sayi":N} -> sonraki N getUpdates çağrısı HTTP 500 döner (gövdede istek URL'si: maskeleme testi)
Kullanım: python sahte_telegram.py --port 7791 [--token 123456789:AAA...]   (testte server.py içinden FakeTelegram sınıfı doğrudan kullanılır)
"""
import json, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SAHTE_TOKEN = "123456789:AAFakeTokenFakeTokenFakeToken_abc12"


class FakeTelegram:
    def __init__(self, token=SAHTE_TOKEN, port=0):
        self.token = token
        self.kuyruk, self.gonderilenler, self.sayac, self.hata = [], [], 0, 0
        self.istekler = []  # (yöntem, offset) kayıtları
        self.cevaplar, self.duzenlemeler, self.izinli = [], [], []  # answerCallbackQuery, editMessageText, getUpdates allowed_updates
        self.dosyalar, self.indirmeler = {}, []  # file_id -> {yol, veri, boyut}; indirilen yollar
        self.cv = threading.Condition()
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _yaz(self, kod, nesne):
                b = json.dumps(nesne, ensure_ascii=False).encode("utf-8")
                self.send_response(kod); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers()
                self.wfile.write(b)

            def _govde(self):
                n = int(self.headers.get("Content-Length") or 0)
                try:
                    return json.loads(self.rfile.read(n) or b"{}")
                except ValueError:
                    return {}

            def do_GET(self):
                if self.path.startswith("/file/bot"):
                    p = self.path.split("/", 3)
                    if len(p) != 4 or p[2] != "bot" + outer.token:
                        return self._yaz(401, {"ok": False, "error_code": 401, "description": f"Unauthorized {self.path}"})
                    outer.indirmeler.append(p[3])
                    for f in outer.dosyalar.values():
                        if f["yol"] == p[3]:
                            self.send_response(200); self.send_header("Content-Length", str(len(f["veri"]))); self.end_headers()
                            try:
                                self.wfile.write(f["veri"])
                            except OSError:
                                pass
                            return
                    return self._yaz(404, {"ok": False, "error_code": 404, "description": f"Not Found {self.path}"})
                if self.path == "/test/gonderilenler":
                    return self._yaz(200, outer.gonderilenler)
                self._yaz(404, {"ok": False})

            def do_POST(self):
                d = self._govde()
                if self.path == "/test/ekle":
                    outer.ekle(d.get("mesaj") or d)
                    return self._yaz(200, {"ok": True})
                if self.path == "/test/dosya":
                    import base64
                    outer.dosya_ekle(d["file_id"], base64.b64decode(d.get("b64", "")), d.get("path"))
                    return self._yaz(200, {"ok": True})
                if self.path == "/test/cb":  # {"from_id":1,"data":"k:KIMLIK","message_id":1,"text":"..."}
                    outer.ekle_cb(**d)
                    return self._yaz(200, {"ok": True})
                if self.path == "/test/sifirla":
                    with outer.cv:
                        outer.kuyruk.clear(); outer.gonderilenler.clear()
                    return self._yaz(200, {"ok": True})
                if self.path == "/test/hata":
                    outer.hata = int(d.get("sayi", 1))
                    return self._yaz(200, {"ok": True})
                p = self.path.split("/")
                if len(p) != 3 or p[1] != "bot" + outer.token:
                    return self._yaz(401, {"ok": False, "error_code": 401, "description": "Unauthorized"})
                yontem = p[2]
                outer.istekler.append((yontem, d.get("offset")))
                if yontem == "getMe":
                    return self._yaz(200, {"ok": True, "result": {"id": 987654321, "is_bot": True, "first_name": "Konsey Test", "username": "konsey_test_bot"}})
                if yontem == "getUpdates":
                    if outer.hata > 0:
                        outer.hata -= 1
                        return self._yaz(500, {"ok": False, "error_code": 500, "description": f"sahte sunucu hatası {self.path}"})
                    outer.izinli.append(d.get("allowed_updates"))
                    off = d.get("offset")
                    bitis = time.time() + min(float(d.get("timeout") or 0), 1.0)  # uzun yoklama taklidi (en çok 1 sn)
                    with outer.cv:
                        if off is not None:
                            outer.kuyruk[:] = [u for u in outer.kuyruk if u["update_id"] >= off]  # gerçek Telegram gibi: offset öncesi onaylanır/silinir
                        while not outer.kuyruk and time.time() < bitis:
                            outer.cv.wait(0.1)
                        return self._yaz(200, {"ok": True, "result": list(outer.kuyruk)})
                if yontem == "getFile":
                    f = outer.dosyalar.get(d.get("file_id"))
                    if not f:
                        return self._yaz(400, {"ok": False, "error_code": 400, "description": "Bad Request: wrong file_id"})
                    return self._yaz(200, {"ok": True, "result": {"file_id": d["file_id"], "file_size": f["boyut"], "file_path": f["yol"]}})
                if yontem == "sendMessage":
                    outer.gonderilenler.append({"chat_id": d.get("chat_id"), "text": d.get("text"), "parse_mode": d.get("parse_mode"), "reply_markup": d.get("reply_markup")})
                    return self._yaz(200, {"ok": True, "result": {"message_id": len(outer.gonderilenler)}})
                if yontem == "answerCallbackQuery":
                    outer.cevaplar.append(d)
                    return self._yaz(200, {"ok": True, "result": True})
                if yontem == "editMessageText":
                    outer.duzenlemeler.append(d)
                    return self._yaz(200, {"ok": True, "result": True})
                self._yaz(404, {"ok": False, "error_code": 404, "description": "Not Found"})

        self.sunucu = ThreadingHTTPServer(("127.0.0.1", port), H)
        self.sunucu.daemon_threads = True
        self.port = self.sunucu.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        threading.Thread(target=self.sunucu.serve_forever, daemon=True).start()

    def ekle(self, mesaj, **alan):
        """mesaj: tam message sözlüğü ya da {from_id, chat_type, text}. update_id otomatik artar."""
        if "from_id" in mesaj or "chat_type" in mesaj:
            uid = mesaj.get("from_id", 1)
            mesaj = {"message_id": self.sayac + 1, "from": {"id": uid, "is_bot": False, "first_name": "K"},
                     "chat": {"id": mesaj.get("chat_id", uid), "type": mesaj.get("chat_type", "private")},
                     **{k: v for k, v in mesaj.items() if k not in ("from_id", "chat_type", "chat_id")}}
        with self.cv:
            self.sayac += 1
            self.kuyruk.append({"update_id": 1000 + self.sayac, "message": {**mesaj, **alan}})
            self.cv.notify_all()

    def dosya_ekle(self, file_id, veri, yol=None, boyut=None):
        """getFile/indirme için dosya: boyut=None -> gerçek uzunluk; sayı verilirse getFile o boyutu bildirir (yalan boyut testi)."""
        self.dosyalar[file_id] = {"yol": yol or f"files/{file_id}.bin", "veri": veri, "boyut": len(veri) if boyut is None else boyut}

    def ekle_foto(self, file_id, veri, from_id=777, caption=None, media_group_id=None, **alan):
        self.dosya_ekle(file_id, veri, f"photos/{file_id}.jpg")
        m = {"from_id": from_id, "text": None, "photo": [{"file_id": file_id + "_k", "file_size": 1, "width": 90, "height": 90}, {"file_id": file_id, "file_size": len(veri), "width": 800, "height": 600}]}
        m.pop("text")
        if caption is not None:
            m["caption"] = caption
        if media_group_id:
            m["media_group_id"] = media_group_id
        self.ekle(m, **alan)

    def ekle_belge(self, file_id, veri, ad, from_id=777, caption=None, media_group_id=None, boyut=None, **alan):
        self.dosya_ekle(file_id, veri, f"documents/{file_id}.dat", boyut)
        m = {"from_id": from_id, "document": {"file_id": file_id, "file_name": ad, "file_size": len(veri) if boyut is None else boyut}}
        if caption is not None:
            m["caption"] = caption
        if media_group_id:
            m["media_group_id"] = media_group_id
        self.ekle(m, **alan)

    def ekle_cb(self, from_id, data, chat_type="private", chat_id=None, message_id=1, text="", **alan):
        """Satır içi düğme basışı (callback_query) enjekte eder."""
        with self.cv:
            self.sayac += 1
            self.kuyruk.append({"update_id": 1000 + self.sayac, "callback_query": {"id": f"cq{self.sayac}", "from": {"id": from_id, "is_bot": False, "first_name": "K"},
                                "message": {"message_id": message_id, "chat": {"id": chat_id if chat_id is not None else from_id, "type": chat_type}, "text": text}, "data": data, **alan}})
            self.cv.notify_all()

    def metinler(self):
        return [g["text"] for g in self.gonderilenler]

    def kapat(self):
        self.sunucu.shutdown(); self.sunucu.server_close()


if __name__ == "__main__":
    port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 7791
    token = sys.argv[sys.argv.index("--token") + 1] if "--token" in sys.argv else SAHTE_TOKEN
    f = FakeTelegram(token, port)
    print(f"sahte Telegram: {f.url} (belirteç {token.split(':')[0]}:***)", flush=True)
    threading.Event().wait()
