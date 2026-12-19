"""Read account metadata from Composio through the installed Codex MCP client."""

import json
import os
import re
import subprocess
import threading
from contextlib import suppress
from pathlib import Path


CONNECT_URL = "https://connect.composio.dev/mcp"
UYGULAMALAR = {
    "gmail": "Gmail", "outlook": "Outlook", "googlecalendar": "Google Calendar",
    "googledrive": "Google Drive", "googledocs": "Google Docs", "googlesheets": "Google Sheets",
    "slack": "Slack", "github": "GitHub", "notion": "Notion", "linear": "Linear",
    "microsoft_teams": "Microsoft Teams", "onedrive": "OneDrive", "dropbox": "Dropbox",
    "jira": "Jira", "trello": "Trello", "asana": "Asana",
}
EPOSTA = re.compile(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+")


def codex_home_bul() -> Path:
    konum = os.environ.get("CODEX_HOME")
    return Path(konum).expanduser() if konum is not None else Path.home() / ".codex"


def codex_config_yolu() -> Path:
    return codex_home_bul() / "config.toml"


def uygulama_adlari(ek):
    if not isinstance(ek, list) or len(ek) > 16 or any(
        not isinstance(ad, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,59}", ad) for ad in ek
    ):
        raise ValueError("Ek uygulamalar Composio’daki kısa adlarıyla girilmeli (ör. airtable).")
    return list(dict.fromkeys([*UYGULAMALAR, *ek]))


def _metin(deger):
    return " ".join(deger.split())[:254] if isinstance(deger, str) else ""


def hesap_ozetle(sonuc, uygulamalar):
    """Send only display fields to the browser, not raw MCP results."""
    if sonuc.get("isError"):
        raise ValueError("Composio hesap listesini alamadı. Oturumu denetleyip yeniden dene.")
    d = sonuc.get("structuredContent")
    if not isinstance(d, dict):
        try:
            alan = next(x["text"] for x in sonuc.get("content", []) if x.get("type") == "text")
            d = json.loads(alan)
        except (StopIteration, ValueError, KeyError) as hata:
            raise ValueError("Composio hesap listesi okunamadı.") from hata
    sonuclar = (d.get("data") or {}).get("results") if isinstance(d, dict) else None
    if not isinstance(sonuclar, dict) or d.get("successful") is False:
        raise ValueError("Composio hesap listesi alınamadı. Oturumu denetleyip yeniden dene.")
    hesaplar, hatali = [], []
    for ad in uygulamalar:
        sonuc = sonuclar.get(ad, {})
        if "accounts" not in sonuc:
            hatali.append(ad)
        for kayit in sonuc.get("accounts") or []:
            kimlik = kayit.get("user_info") or {}
            eposta = _metin(kimlik.get("email"))
            gorunen = _metin(kayit.get("display_name") or kayit.get("displayName"))
            eposta = next((a for a in (eposta, gorunen) if EPOSTA.fullmatch(a)), "")
            kisi = eposta or gorunen or _metin(kimlik.get("username") or kimlik.get("name") or kayit.get("alias"))
            hesaplar.append({
                "uygulama": UYGULAMALAR.get(ad, ad), "kimlik": kisi, "durum": _metin(kayit.get("status")).lower(),
                "eposta": eposta if ad in ("gmail", "outlook") else "",
            })
    return hesaplar, hatali


def codex_hesaplari(exe, codex_home, sunucular, ad, uygulamalar, *, anahtar=""):
    codex_home = codex_home or codex_home_bul()
    env = {**os.environ, "CODEX_HOME": str(codex_home)}
    cmd = [exe, "app-server"]
    for diger in sunucular:
        if diger != ad and re.fullmatch(r"[\w-]+", diger):
            cmd += ["-c", f"mcp_servers.{diger}.enabled=false"]
    if anahtar:
        env["KONSEY_COMPOSIO_HESAP_ANAHTARI"] = anahtar
        cmd += ["-c", f'mcp_servers.{ad}.url="{CONNECT_URL}"', "-c",
                f'mcp_servers.{ad}.env_http_headers={{"x-consumer-api-key"="KONSEY_COMPOSIO_HESAP_ANAHTARI"}}']
    ev = str(Path.home())
    p = subprocess.Popen(cmd, cwd=ev, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    zaman = threading.Timer(55, p.kill)
    zaman.start()
    sira = 0

    def gonder(veri):
        p.stdin.write((json.dumps(veri) + "\n").encode("utf-8"))
        p.stdin.flush()

    def iste(method, params):
        nonlocal sira
        sira += 1
        gonder({"id": sira, "method": method, "params": params})
        for satir in p.stdout:
            try:
                yanit = json.loads(satir)
            except ValueError:
                continue
            if "method" in yanit and "id" in yanit:
                gonder({"id": yanit["id"], "error": {"code": -32601, "message": "Bu istek desteklenmiyor."}})
            elif yanit.get("id") == sira:
                if "error" in yanit:
                    raise ValueError("Codex üzerindeki Composio hesapları okunamadı. Oturumu denetleyip yeniden dene.")
                return yanit["result"]
        raise ValueError("Composio sorgusu tamamlanamadı. Biraz sonra yeniden dene.")

    try:
        iste("initialize", {"clientInfo": {"name": "konsey", "version": "1"},
                            "capabilities": {"experimentalApi": True}})
        gonder({"method": "initialized"})
        t = iste("thread/start", {"cwd": ev, "ephemeral": True, "sandbox": "read-only", "approvalPolicy": "never"})
        r = iste("mcpServer/tool/call", {
            "threadId": t["thread"]["id"], "server": ad, "tool": "COMPOSIO_MANAGE_CONNECTIONS",
            "arguments": {"toolkits": [{"name": u, "action": "list"} for u in uygulamalar]},
        })
        return hesap_ozetle(r, uygulamalar)
    finally:
        zaman.cancel()
        with suppress(OSError):
            p.stdin.close()
        try:
            p.wait(timeout=1)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
        p.stdout.close()
