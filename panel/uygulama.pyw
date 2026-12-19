"""Konsey masaüstü uygulaması: paneli tam ekran, adres çubuksuz ayrı bir tarayıcı penceresinde açar.

- Sunucu kapalıysa arka planda (pencere açmadan) başlatır; pencere kapanınca yalnız kendi başlattığını durdurur.
- Edge (yoksa Chrome) "--app" kipinde, kendine ait profille çalışır: kullanıcının normal tarayıcısına karışmaz.
- Tam ekrandan çıkmak için F11.
Başlatıcı: masaüstündeki "Konsey.lnk" (pythonw ile, konsol penceresi açmaz).
"""
import os, socket, subprocess, sys, time
from pathlib import Path
import urllib.request

PORT = int(os.environ.get("KONSEY_PORT", 7777))
PANEL = Path(__file__).resolve().parent
KOK = Path.home() / ".konsey"
TARAYICILAR = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
               r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
               r"C:\Program Files\Google\Chrome\Application\chrome.exe",
               r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"]


def acik():
    try:
        socket.create_connection(("127.0.0.1", PORT), 0.5).close()
        return True
    except OSError:
        return False


def profil_kullanimda():  # Chromium çalışırken lockfile'ı özel kilitler; Windows'ta açmak PermissionError verir
    try:
        open(KOK / "tarayici" / "lockfile", "rb").close()
    except PermissionError:
        return True
    except OSError:
        pass
    return False


def hata_goster(metin):  # pythonw'de konsol yok: hatayı kutuyla göster
    import ctypes
    ctypes.windll.user32.MessageBoxW(0, metin, "Konsey", 0x10)


def main():
    KOK.mkdir(exist_ok=True)
    sunucu = None
    if not acik():
        python = Path(sys.executable).with_name("python.exe")  # pythonw değil: print/log çalışsın
        log = open(KOK / "sunucu.log", "ab")
        sunucu = subprocess.Popen([str(python), str(PANEL / "server.py")], cwd=PANEL, stdin=subprocess.DEVNULL,
                                  stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
        for _ in range(60):
            if acik() or sunucu.poll() is not None:
                break
            time.sleep(0.25)
        if not acik():
            return hata_goster(f"Panel sunucusu başlamadı. Ayrıntı: {KOK / 'sunucu.log'}")
    tarayici = next((t for t in TARAYICILAR if os.path.exists(t)), None)
    if not tarayici:
        return hata_goster("Edge ya da Chrome bulunamadı.")
    ilk = "" if (KOK / "onboarding.json").exists() else "kurulum"  # ilk açılışta sistem kontrolü sayfası
    devir = profil_kullanimda()  # Popen'den önce: açık eski pencere varsa yeni süreç işi ona devredip çıkar
    pencere = subprocess.Popen([tarayici, f"--app=http://127.0.0.1:{PORT}/{ilk}", "--start-fullscreen",
                                f"--user-data-dir={KOK / 'tarayici'}", "--no-first-run", "--no-default-browser-check",
                                "--disable-sync", "--disable-features=msEdgeSyncConsent"])  # Edge'in eşitleme/oturum bildirimini kapat
    pencere.wait()
    if devir:  # shortcut: devirde sunucuyu kimse sahiplenmez, panelden/elle kapatılır; lockfile Chromium'a özgü
        return
    if sunucu is not None and sunucu.poll() is None:
        try:
            anahtar = (KOK / "token").read_text(encoding="utf-8").strip()
            istek = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/kapat",
                                           data=b"", headers={"X-Konsey": anahtar}, method="POST")
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(istek, timeout=2):
                pass
        except (OSError, ValueError):
            pass
        try:
            sunucu.wait(timeout=3)
        except subprocess.TimeoutExpired:
            sunucu.terminate()


if __name__ == "__main__":
    main()
