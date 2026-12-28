"""Sahte `codex app-server` (test). stdin/stdout satir satir JSON-RPC. Davranis, turn/start metnindeki anahtar kelimeye gore:
  selam   -> mcpServer/elicitation/request (arac selam_ver); yanita gore mcpToolCall completed/failed
  KOMUT   -> item/commandExecution/requestApproval
  DOSYA   -> item/fileChange/requestApproval
  BILINMEYEN -> item/tool/requestUserInput (otomatik reddedilmeli)
  OLUR    -> elicitation gonderir, sonra surec cokar
  (baska) -> tek agentMessage ile biter
FAKE_LOG ortam degiskeni: alinan her mesaj bu dosyaya yazilir.
"""
import json, os, sys, time

LOG = os.environ.get("FAKE_LOG")
sayac = {"thread": 0, "tur": 0, "rid": 100}
bekle = {}  # istek id -> devam fonksiyonu
guncel = {}  # thread -> tur id


def yaz(o):
    sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()


def tur_bitir(th, tur, durum="completed"):
    yaz({"method": "turn/completed", "params": {"threadId": th, "turn": {"id": tur, "status": durum, "error": None}}})


def mesaj(th, tur, metin, i="msg1"):
    yaz({"method": "item/started", "params": {"threadId": th, "turnId": tur, "item": {"type": "agentMessage", "id": i, "text": ""}}})
    yaz({"method": "item/completed", "params": {"threadId": th, "turnId": tur, "item": {"type": "agentMessage", "id": i, "text": metin}}})


def istek(yontem, params, devam):
    sayac["rid"] += 1
    bekle[sayac["rid"]] = devam
    yaz({"id": sayac["rid"], "method": yontem, "params": params})


def tur_basla(th, metin):
    sayac["tur"] += 1
    tur = f"tur-{sayac['tur']}"
    guncel[th] = tur
    yaz({"method": "turn/started", "params": {"threadId": th, "turn": {"id": tur, "status": "inProgress"}}})
    if "selam" in metin:
        arac = "kayit_ara" if "ARA" in metin else "selam_ver"
        def devam(m):
            kabul = (m.get("result") or {}).get("action") == "accept"
            it = {"type": "mcpToolCall", "id": "m1", "server": "sahte", "tool": arac, "status": "inProgress", "arguments": {}}
            yaz({"method": "item/started", "params": {"threadId": th, "turnId": tur, "item": it}})
            if kabul:
                yaz({"method": "item/completed", "params": {"threadId": th, "turnId": tur, "item": {**it, "status": "completed", "result": {"content": [{"type": "text", "text": "SAHTE-MCP-CEVAP-42"}]}}}})
                mesaj(th, tur, "Arac dondu: SAHTE-MCP-CEVAP-42")
            else:
                yaz({"method": "item/completed", "params": {"threadId": th, "turnId": tur, "item": {**it, "status": "failed", "error": {"message": "user rejected MCP tool call"}}}})
                mesaj(th, tur, "Arac reddedildi.")
            tur_bitir(th, tur)
        istek("mcpServer/elicitation/request", {"threadId": th, "turnId": tur, "serverName": "sahte", "mode": "form",
              "_meta": {"codex_approval_kind": "mcp_tool_call", "persist": ["session", "always"], "tool_name": arac, "tool_params": {}},
              "message": "Allow the sahte MCP server to run tool \"selam_ver\"?", "requestedSchema": {"type": "object", "properties": {}}}, devam)
    elif "KOMUT" in metin:
        def devam(m):
            d = (m.get("result") or {}).get("decision")
            yaz({"method": "item/completed", "params": {"threadId": th, "turnId": tur, "item": {"type": "commandExecution", "id": "c1", "command": "echo merhaba", "status": "completed" if d == "accept" else "declined"}}})
            tur_bitir(th, tur)
        istek("item/commandExecution/requestApproval", {"threadId": th, "turnId": tur, "itemId": "c1", "command": "echo merhaba", "cwd": os.getcwd(), "reason": "komut calistirmak istiyor", "startedAtMs": 1}, devam)
    elif "DOSYA" in metin:
        yaz({"method": "item/started", "params": {"threadId": th, "turnId": tur, "item": {"type": "fileChange", "id": "f1", "changes": [{"path": "a.txt", "kind": "add", "diff": "x"}], "status": "inProgress"}}})
        def devam(m):
            d = (m.get("result") or {}).get("decision")
            tur_bitir(th, tur)
        istek("item/fileChange/requestApproval", {"threadId": th, "turnId": tur, "itemId": "f1", "reason": "yazma izni", "startedAtMs": 1}, devam)
    elif "BILINMEYEN" in metin:
        def devam(m):
            mesaj(th, tur, "bilinmeyen istek yanitlandi: " + ("hata" if "error" in m else "sonuc"))
            tur_bitir(th, tur)
        istek("item/tool/requestUserInput", {"threadId": th, "turnId": tur, "itemId": "u1", "questions": []}, devam)
    elif "OLUR" in metin:
        istek("mcpServer/elicitation/request", {"threadId": th, "turnId": tur, "serverName": "sahte", "mode": "form",
              "_meta": {"codex_approval_kind": "mcp_tool_call", "tool_name": "selam_ver", "tool_params": {}}, "message": "x"}, lambda m: None)
        time.sleep(0.5); os._exit(3)
    elif "UZUN" in metin:
        istek("mcpServer/elicitation/request", {"threadId": th, "turnId": tur, "serverName": "sahte", "mode": "form",
              "_meta": {"codex_approval_kind": "mcp_tool_call", "tool_name": "selam_ver", "tool_params": {}}, "message": "x"}, lambda m: None)
    else:
        mesaj(th, tur, "Tamam: " + metin[:40])
        tur_bitir(th, tur)


for satir in sys.stdin:
    if LOG:
        open(LOG, "a", encoding="utf-8").write(satir if satir.endswith("\n") else satir + "\n")
    m = json.loads(satir)
    y, i = m.get("method"), m.get("id")
    if y == "initialize":
        yaz({"id": i, "result": {"userAgent": "sahte/0", "codexHome": "x", "platformFamily": "windows", "platformOs": "windows"}})
    elif y == "thread/start":
        sayac["thread"] += 1
        yaz({"id": i, "result": {"thread": {"id": f"th-{sayac['thread']}"}}})
    elif y == "turn/start":
        th = m["params"]["threadId"]
        yaz({"id": i, "result": {"turn": {"id": f"tur-{sayac['tur'] + 1}", "status": "inProgress"}}})
        tur_basla(th, m["params"]["input"][0]["text"])
    elif y == "turn/interrupt":
        yaz({"id": i, "result": {}})
        tur_bitir(m["params"]["threadId"], m["params"]["turnId"], "interrupted")
    elif y is None and i in bekle:
        bekle.pop(i)(m)
