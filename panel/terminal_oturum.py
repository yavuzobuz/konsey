"""Windows ConPTY sessions for the local Konsey panel."""

import atexit
import os
import platform
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from kos import cli_bul


ARACLAR = ("powershell", "cmd", "claude", "codex", "agy", "opencode")
GECMIS = 384_000
SAKLAMA_SURESI = 300
BITMIS_SAKLAMA = 60
_oturumlar = {}
_kilit = threading.Lock()
_temizlik_basladi = False


def ps_tirnak(metin) -> str:
    """PowerShell tek tırnaklı metni. PowerShell kıvrık tırnakları (‘ ’ ‚ ‛) da metin sonu sayar; hepsi ikilenir."""
    return "'" + re.sub("(['\u2018-\u201b])", r"\1\1", str(metin)) + "'"


def abi_kontrol() -> dict:
    sonuc = {"python_surum": platform.python_version(), "mimari": platform.machine(),
             "winpty_tamam": False, "hata": "", "desteklenen_araclar": list(ARACLAR)}
    runtimes = str(Path(__file__).with_name("pty-deps"))
    sys.path.insert(0, runtimes)
    try:
        if os.name != "nt":
            raise OSError("Etkileşimli terminal Windows ConPTY gerektiriyor.")
        from winpty import Backend, PTY
        sonuc["winpty_tamam"] = True
    except (ImportError, OSError, RuntimeError) as hata:
        sonuc["hata"] = str(hata)
    finally:
        sys.path.remove(runtimes)
    return sonuc


def _job_olustur(surec):
    """A restricted parent job may reject assignment; retain process fallback."""
    import ctypes
    from ctypes import wintypes

    class LIMIT(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong),
                    ("PerJobUserTimeLimit", ctypes.c_longlong), ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD), ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]

    class IO(ctypes.Structure):
        _fields_ = [(ad, ctypes.c_ulonglong) for ad in
                    ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                     "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

    class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", LIMIT), ("IoInfo", IO),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    api = ctypes.windll.kernel32
    api.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    api.CreateJobObjectW.restype = wintypes.HANDLE
    api.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    api.SetInformationJobObject.restype = wintypes.BOOL
    api.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    api.AssignProcessToJobObject.restype = wintypes.BOOL
    api.CloseHandle.argtypes = [wintypes.HANDLE]
    api.CloseHandle.restype = wintypes.BOOL
    job = api.CreateJobObjectW(None, None)
    if not job:
        return None
    bilgi = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    bilgi.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if (not api.SetInformationJobObject(job, 9, ctypes.byref(bilgi), ctypes.sizeof(bilgi))
            or not api.AssignProcessToJobObject(job, surec)):
        api.CloseHandle(job)
        return None
    return job


def _boyut(d):
    sutun, satir = d.get("sutun", 80), d.get("satir", 24)
    if type(sutun) is not int or type(satir) is not int or not (20 <= sutun <= 400 and 3 <= satir <= 160):
        raise ValueError("Geçersiz terminal boyutu.")
    return sutun, satir


def _pty_baslat(arac, cwd, env, boyut):
    if os.name != "nt":
        raise ValueError("Etkileşimli terminal Windows ConPTY gerektiriyor.")
    runtimes = str(Path(__file__).with_name("pty-deps"))
    sys.path.insert(0, runtimes)
    try:
        from winpty import Backend, PTY
    except (ImportError, OSError) as hata:
        raise ValueError("Windows terminal bileşeni yüklenemedi.") from hata
    finally:
        sys.path.remove(runtimes)

    ps = str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" /
             "WindowsPowerShell" / "v1.0" / "powershell.exe")
    cmd = str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "cmd.exe")
    exe = ps if arac == "powershell" else cmd if arac == "cmd" else cli_bul(arac)
    if not exe:
        raise ValueError(f"{arac} bulunamadı. Kurulum ekranını kontrol et.")
    args = (["/D", "/Q", "/K", "chcp 65001 >nul"] if arac == "cmd" else
            ["-NoLogo", "-NoProfile"] if arac == "powershell" else [])
    ortam = {**env, "TERM": "xterm-256color"}
    if arac == "powershell":
        ortam = {k: v for k, v in ortam.items() if k.upper() != "PSMODULEPATH"}
    satir = None
    uzanti = Path(exe).suffix.lower()
    if uzanti in (".cmd", ".bat"):
        ortam["KONSEY_TERMINAL_CLI"] = exe
        exe = cmd
        satir = ' /D /V:OFF /S /C ""%KONSEY_TERMINAL_CLI%""'
    elif uzanti == ".ps1":
        secili = ps_tirnak(exe)
        exe, args = ps, ["-NoLogo", "-NoProfile", "-Command", "& " + secili]
        ortam = {k: v for k, v in ortam.items() if k.upper() != "PSMODULEPATH"}
    if arac == "codex":
        ortam.setdefault("CODEX_HOME", str(Path.home() / ".codex"))
    try:
        pty = PTY(*boyut, backend=Backend.ConPTY)
        pty.spawn(exe, cmdline=satir or ((" " + subprocess.list2cmdline(args)) if args else None),
                  cwd=str(Path(cwd).resolve()), env="\0".join(f"{k}={v}" for k, v in ortam.items()) + "\0")
    except (OSError, RuntimeError, ValueError) as hata:
        raise ValueError(f"Etkileşimli terminal başlatılamadı: {hata}") from hata
    return pty


class Oturum:
    def __init__(self, pty):
        import _winapi

        self.pty = pty
        self.winapi = _winapi
        try:
            self.surec = _winapi.OpenProcess(0x00100101, False, pty.pid)  # SYNCHRONIZE | PROCESS_TERMINATE
        except OSError:
            if pty.isalive():
                raise
            self.surec = None
        self.job_kilidi = threading.Lock()
        self.job = _job_olustur(self.surec) if self.surec is not None else None
        self.arac = ""
        self.cwd = ""
        self.bitis_zamani = None
        self.tuketildi = False
        self.son_erisim = time.monotonic()
        self.cikti = ""
        self.baslangic = 0
        self.bitti = False
        self.degisti = threading.Condition()
        self.girdi_kilidi = threading.Lock()
        self.dur = threading.Event()
        self.okuyucu = threading.Thread(target=self._oku, daemon=True)
        self.okuyucu.start()

    def _oku(self):
        try:
            while not self.dur.is_set():
                metin = self.pty.read(blocking=False)
                if metin:
                    with self.degisti:
                        self.cikti += metin
                        atla = max(0, len(self.cikti) - GECMIS)
                        if atla:
                            self.cikti = self.cikti[atla:]
                            self.baslangic += atla
                        self.degisti.notify_all()
                elif self.pty.iseof() or not self.pty.isalive():
                    break
                else:
                    self.dur.wait(0.035)
        except (EOFError, OSError, RuntimeError):
            pass
        finally:
            with self.degisti:
                self.bitis_zamani = time.monotonic()
                self.bitti = True
                self.degisti.notify_all()
            self._job_kapat()
            with self.girdi_kilidi:
                p, self.pty = self.pty, None
                handle, self.surec = self.surec, None
            if handle is not None:
                try:
                    if self.winapi.WaitForSingleObject(handle, 0) == self.winapi.WAIT_TIMEOUT:
                        self.winapi.TerminateProcess(handle, 1)
                        self.winapi.WaitForSingleObject(handle, 750)
                except OSError:
                    pass  # Süreç bu sırada doğal olarak kapanmış olabilir.
                finally:
                    self.winapi.CloseHandle(handle)
            del p

    def oku(self, konum):
        with self.degisti:
            self.degisti.wait_for(
                lambda: self.bitti or konum < self.baslangic + len(self.cikti), timeout=1.5)
            i = max(0, min(len(self.cikti), konum - self.baslangic))
            metin = self.cikti[i:i + 65_536]
            son = i + len(metin)
            bitti = self.bitti and son == len(self.cikti)
            if bitti:
                self.tuketildi = True
            return {"cikti": metin, "konum": self.baslangic + son,
                    "bitti": bitti, "atlandi": konum < self.baslangic}

    def gonder(self, eylem, veri):
        with self.girdi_kilidi:
            if self.pty is None or self.dur.is_set() or self.bitti:
                raise ValueError("Terminal oturumu sona erdi.")
            try:
                if eylem == "yaz":
                    self.pty.write(veri)
                else:
                    self.pty.set_size(*veri)
            except (EOFError, OSError, RuntimeError) as hata:
                raise ValueError("Terminal girdiyi alamadı.") from hata

    def _job_kapat(self):
        import ctypes
        with self.job_kilidi:
            job, self.job = self.job, None
            if job is not None:
                ctypes.windll.kernel32.CloseHandle(job)

    def kapat(self):
        self.dur.set()
        self.okuyucu.join(timeout=3)
        self._job_kapat()
        if self.okuyucu.is_alive():
            with self.girdi_kilidi:
                if self.surec is not None:
                    try:
                        self.winapi.TerminateProcess(self.surec, 1)
                    except OSError:
                        pass


def _temizle():
    while True:
        time.sleep(30)
        with _kilit:
            sinir = time.monotonic() - SAKLAMA_SURESI
            eski = [_oturumlar.pop(k) for k, o in list(_oturumlar.items()) if o.son_erisim < sinir]
        for oturum in eski:
            oturum.kapat()


def ac(d, cwd, env):
    global _temizlik_basladi
    arac = d.get("arac", "cmd")
    if arac not in ARACLAR:
        raise ValueError("Geçersiz terminal programı.")
    boyut = _boyut(d)
    with _kilit:
        for kimlik in [k for k, o in _oturumlar.items() if o.bitti and (o.tuketildi or (
                o.bitis_zamani is not None and time.monotonic() - o.bitis_zamani > BITMIS_SAKLAMA))]:
            del _oturumlar[kimlik]
        if sum(not o.bitti for o in _oturumlar.values()) >= 4:
            raise ValueError("Yeni terminal açmak için açık bir oturumu kapat.")
        kimlik = uuid.uuid4().hex
        _oturumlar[kimlik] = Oturum(_pty_baslat(arac, cwd, env, boyut))
        _oturumlar[kimlik].arac = arac
        _oturumlar[kimlik].cwd = str(Path(cwd).resolve())
        if not _temizlik_basladi:
            threading.Thread(target=_temizle, daemon=True).start()
            _temizlik_basladi = True
    return {"id": kimlik, "arac": arac, "cwd": str(Path(cwd).resolve())}


def listele():
    with _kilit:
        return [{"id": k, "arac": o.arac, "cwd": o.cwd, "bitti": o.bitti,
                 "tuketildi": o.tuketildi, "yas_sn": round(time.monotonic() - o.son_erisim, 1)}
                for k, o in _oturumlar.items()]


def isle(d):
    eylem, kimlik = d.get("eylem"), d.get("id", "")
    if eylem == "liste":
        return {"oturumlar": listele()}
    if not isinstance(kimlik, str) or not re.fullmatch(r"[a-f0-9]{32}", kimlik):
        raise ValueError("Geçersiz terminal oturumu.")
    with _kilit:
        oturum = _oturumlar.get(kimlik)
        if not oturum:
            if eylem == "kapat":
                return {"tamam": True}
            raise ValueError("Terminal oturumu bulunamadı.")
        oturum.son_erisim = time.monotonic()
        if eylem == "kapat":
            del _oturumlar[kimlik]
    if eylem == "kapat":
        oturum.kapat()
    elif eylem == "oku":
        konum = d.get("konum", 0)
        if type(konum) is not int or konum < 0:
            raise ValueError("Geçersiz terminal çıktı konumu.")
        return oturum.oku(konum)
    elif eylem == "yaz":
        girdi = d.get("girdi")
        if not isinstance(girdi, str) or not 0 < len(girdi) <= 65_536:
            raise ValueError("Geçersiz terminal girdisi.")
        oturum.gonder(eylem, girdi)
    elif eylem == "boyut":
        oturum.gonder(eylem, _boyut(d))
    else:
        raise ValueError("Geçersiz terminal isteği.")
    return {"tamam": True}


@atexit.register
def kapat_hepsi():
    with _kilit:
        acik = list(_oturumlar.values())
        _oturumlar.clear()
    for oturum in acik:
        oturum.kapat()
