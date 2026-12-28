"""Sahte `claude -p --input-format stream-json ...` (test). stdin'den satır satır JSON okur; kullanıcı mesajındaki anahtar kelimeye göre davranır:
  selam      -> can_use_tool (mcp__sahte__selam_ver); allow -> tool_result + result, deny -> result (permission_denials)
  KOMUT/DOSYA-> can_use_tool (Bash / Write)
  BILINMEYEN -> bilinmeyen alt türde control_request (otomatik error beklenir), sonra result
  UZUN       -> can_use_tool, yanıt gelmezse sonsuza kadar bekler
  OLUR       -> can_use_tool gönderir, sonra süreç çöker
  YAVAS      -> 1.5 sn sonra result
  (diğer)    -> doğrudan result
FAKE_LOG: alınan her stdin satırı (ve 'baslangic' satırı: argv) bu dosyaya yazılır. FAKE_BASLAMA=1: bayrak reddi taklidi (stderr + çıkış 2).
"""
import json, os, sys, time

LOG = os.environ.get("FAKE_LOG")
sys.stdin.reconfigure(encoding="utf-8")  # gerçek claude da UTF-8 konuşur; Windows varsayılanı (cp125x) değil
if os.environ.get("FAKE_BASLAMA"):
    sys.stderr.write("error: unknown option '--permission-prompt-tool'\n"); sys.exit(2)


def kayit(o):
    if LOG:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(o) + "\n")


def yaz(o):
    sys.stdout.write(json.dumps(o) + "\n"); sys.stdout.flush()


kayit({"baslangic": sys.argv[1:], "pid": os.getpid()})
sid = (sys.argv[sys.argv.index("--session-id") + 1] if "--session-id" in sys.argv else sys.argv[sys.argv.index("--resume") + 1] if "--resume" in sys.argv else "x")
bekleyen = {}  # request_id -> (devam fonksiyonu)
sayac = 0
basladi = False


def result(metin, red=()):
    yaz({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": metin}]}})
    yaz({"type": "result", "subtype": "success", "is_error": False, "result": metin, "permission_denials": list(red), "total_cost_usd": 0})


def izin(tool, girdi, devam):
    global sayac
    sayac += 1
    rid = f"req-{sayac}-{'x' * 30}"  # uzun kimlik: panel kısa anahtar kullanmalı
    bekleyen[rid] = devam
    yaz({"type": "control_request", "request_id": rid, "request": {"subtype": "can_use_tool", "tool_name": tool, "input": girdi, "tool_use_id": f"tu{sayac}",
         "permission_suggestions": [{"type": "addRules", "rules": [{"toolName": tool}], "behavior": "allow", "destination": "localSettings"}]}})
    return rid


def tur(metin):
    if "selam" in metin or "UZUN" in metin or "OLUR" in metin:
        def devam(c):
            yan = c["response"]["response"]
            if yan.get("behavior") == "allow":
                yaz({"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tu", "content": "SAHTE-MCP-CEVAP-42"}]}})
                result("Arac dondu: SAHTE-MCP-CEVAP-42")
            else:
                result("Reddedildi: " + yan.get("message", ""), [{"tool_name": "mcp__sahte__selam_ver"}])
        if "IKI" in metin:
            izin("mcp__sahte__kayit_oku", {"y": 2}, lambda c: None)
        izin("mcp__sahte__kayit_ara" if "ARA" in metin else "mcp__sahte__selam_ver", {"x": 1, "ad": "Ayşe"}, devam)
        if "OLUR" in metin:
            time.sleep(0.3); os._exit(3)
    elif "KOMUT" in metin:
        izin("Bash", {"command": "echo merhaba", "description": "selam"}, lambda c: result("komut " + c["response"]["response"]["behavior"]))
    elif "GECICI" in metin:  # GECICI <yol>
        izin("Write", {"file_path": metin.split("GECICI ", 1)[1].strip(), "content": "içerik"}, lambda c: result("dosya " + c["response"]["response"]["behavior"]))
    elif "DOSYA" in metin:
        izin("Write", {"file_path": "C:/tmp/a.txt", "content": "içerik"}, lambda c: result("dosya " + c["response"]["response"]["behavior"]))
    elif "BILINMEYEN" in metin:
        yaz({"type": "control_request", "request_id": "bil-1", "request": {"subtype": "elicitation", "mcp_server_name": "x", "message": "form"}})
        bekleyen["bil-1"] = lambda c: result("bilinmeyen yanit: " + c["response"]["subtype"])
    elif "YAVAS" in metin:
        time.sleep(1.5); result("yavas bitti")
    else:
        result("tamam: " + metin[:40])


for satir in sys.stdin:
    try:
        m = json.loads(satir)
    except ValueError:
        continue
    kayit(m)
    if not basladi:
        basladi = True
        yaz({"type": "system", "subtype": "init", "session_id": sid})
    if m.get("type") == "user":
        tur(m["message"]["content"])
    elif m.get("type") == "control_response":
        f = bekleyen.pop(m["response"]["request_id"], None)
        if f:
            f(m)
