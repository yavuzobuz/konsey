"""Konsey kurulumu (Windows). Çift tıkla: Kur.bat

Ne yapar: konsey skill'ini ve izleme panelini ~/.claude/skills/konsey/ altına kopyalar (var olanın yedeğini alır),
aynı SKILL.md'yi Codex (~/.codex/skills) ile Antigravity/Gemini/OpenCode (~/.agents/skills) için de yazar,
~/.konsey/ veri klasörünü hazırlar, masaüstüne ikonlu "Konsey" kısayolu koyar, istersen müdahale hook'unu ekler.
Hiçbir API anahtarı, hesap bilgisi ya da dış bağlantı gerektirmez/göndermez.

CLI'lar (claude, codex, agy, opencode): eksik olanı kurmayı, kurulu olanı güncellemeyi her biri için sorar; kaynak adresini gösterir.
Seçenekler:  --evet (soru sorma; hook ve CLI kurulmaz)   --hook (hook'u da kur)   --kisayol-yok   --kaldir   --hukuk (hazır hukuk becerilerini de kur)
             --cli-kur (eksik claude/codex/agy/opencode'u sormadan kur)   --cli-guncelle (kurulu CLI'ları sormadan güncelle)
             --sadece-goster (CLI komutlarını yazdır, çalıştırma)
"""
import json, os, shutil, subprocess, sys, time
from pathlib import Path

PAKET = Path(__file__).resolve().parent / "dosyalar"
HOME = Path.home()
SKILL = HOME / ".claude" / "skills" / "konsey"
DIGER_SKILL = [HOME / ".codex" / "skills" / "konsey", HOME / ".agents" / "skills" / "konsey"]  # diğer CLI'lar yalnız SKILL.md ister; panel ortaktır
KOK = HOME / ".konsey"
AYAR = HOME / ".claude" / "settings.json"
ARGS = set(sys.argv[1:])
for _ak in (sys.stdout, sys.stderr):  # boru/eski kod sayfasında ✓ gibi karakterler çökmesin
    try:
        _ak.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc")


def sor(soru, varsayilan):
    if "--evet" in ARGS:
        return varsayilan
    try:
        c = input(f"{soru} [{'E/h' if varsayilan else 'e/H'}] ").strip().lower()
    except EOFError:
        return varsayilan
    return varsayilan if not c else c.startswith("e")


def python_exe():
    return Path(sys.executable).with_name("python.exe") if Path(sys.executable).name.lower().startswith("pythonw") else Path(sys.executable)


PS = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command"]
# CLI'ların kurulum yerleri (kurulumdan hemen sonra PATH'e henüz girmemiş olabilir)
EK_YOL = [HOME / ".local" / "bin", HOME / "AppData" / "Local" / "agy" / "bin",
          HOME / "AppData" / "Local" / "Programs" / "OpenAI" / "Codex" / "bin", Path(os.environ.get("APPDATA", "x")) / "npm"]


def yol_tazele():
    EK_YOL.extend(p for p in (HOME / "AppData" / "Local" / "Microsoft" / "WinGet").glob("Packages/*OpenCode*") if p not in EK_YOL)
    var = [str(p) for p in EK_YOL if p.is_dir() and str(p) not in os.environ.get("PATH", "")]
    if var:
        os.environ["PATH"] = os.pathsep.join(var + [os.environ.get("PATH", "")])


def cli_tablosu():
    """Resmî kaynaklardan doğrulanan kurulum/güncelleme komutları (Aralık 2026). kaynak: kullanıcıya gösterilir."""
    ps = lambda url: PS + [f"irm {url} | iex"]
    npm, winget = shutil.which("npm"), shutil.which("winget")
    return {
        "claude": dict(zor=True, onay=True, kaynak="claude.ai/install.ps1 (Anthropic)", kur=ps("https://claude.ai/install.ps1"),
                       guncelle=["claude", "update"], giris="terminalde `claude` yaz, açılan tarayıcıdan giriş yap"),
        # npm paketi kayıt defterinde doğrulandı; Node yoksa OpenAI'nin PowerShell kurucusu
        "codex": dict(zor=False, onay=True, kaynak="npm: @openai/codex" if npm else "chatgpt.com/codex/install.ps1 (OpenAI)",
                      kur=[npm, "install", "-g", "@openai/codex"] if npm else ps("https://chatgpt.com/codex/install.ps1"),
                      guncelle=["codex", "update"], giris="terminalde `codex login` yaz"),
        "agy": dict(zor=False, onay=True, kaynak="antigravity.google/cli/install.ps1 (Google)", kur=ps("https://antigravity.google/cli/install.ps1"),
                    guncelle=["agy", "update"], giris="terminalde `agy` yaz, ilk açılışta giriş yap"),
        # güncel OpenCode (v2): winget'te Anomaly.OpenCode, npm'de @opencode/cli. winget kendi lisans/kaynak sorusunu kullanıcıya sorar.
        "opencode": dict(zor=False, onay=True,
                         kaynak="winget: Anomaly.OpenCode (OpenCode)" if winget else "npm: @opencode/cli",
                         kur=[winget, "install", "-e", "--id", "Anomaly.OpenCode"] if winget else ([npm, "install", "-g", "@opencode/cli"] if npm else None),
                         guncelle=[winget, "upgrade", "-e", "--id", "Anomaly.OpenCode"] if winget else ([npm, "install", "-g", "@opencode/cli@latest"] if npm else None),
                         giris="terminalde `opencode` yaz; ücretsiz modeller giriş istemeyebilir, diğerleri için `opencode auth login`"),
    }


def calistir(komut):
    print("   > " + (komut[-1] if komut[:1] == ["powershell"] else " ".join(komut)))
    if "--sadece-goster" in ARGS:
        print("   (deneme modu: çalıştırılmadı)")
        return True
    try:
        return subprocess.run(komut, timeout=900).returncode == 0
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"   ! başarısız: {e}")
        return False


def cli_adimi():
    """Eksik CLI'ları kurmayı, kurulu olanları güncellemeyi sorar. --evet tek başına hiçbir şey kurmaz/güncellemez."""
    yol_tazele()
    soru_var = "--evet" not in ARGS
    for ad, c in cli_tablosu().items():
        yol = shutil.which(ad)
        if not yol:
            print(f"   ✗ {ad}  (kurulu değil{'; Konsey kontrolcüsü, mutlaka gerekli' if c['zor'] else '; isteğe bağlı'})")
            if not c["kur"]:
                print("     otomatik kurulum yok (winget ve Node.js/npm bulunamadı); opencode.ai/download adresinden elle kur.")
                continue
            if ("--cli-kur" in ARGS and c["onay"]) or (soru_var and sor(f"     {ad} kurulsun mu? Kaynak: {c['kaynak']}", c["onay"])):
                if calistir(c["kur"]):
                    yol_tazele()
                    if "--sadece-goster" in ARGS:
                        continue
                    print(f"     {'✓ kuruldu' if shutil.which(ad) else '! kuruldu ama bu pencerede görünmüyor: yeni bir terminal aç'}; giriş: {c['giris']}")
                else:
                    print(f"     ! kurulamadı; elle kur (rehber, bölüm 1) ve sonra Kur.bat'ı tekrar çalıştır.")
        else:
            print(f"   ✓ {ad}  {yol}")
            if c["guncelle"] and (("--cli-guncelle" in ARGS) or (soru_var and sor(f"     {ad} en son sürüme güncellensin mi?", True))):
                if not calistir(c["guncelle"]):
                    print("     ! güncellenemedi (kurulum yöntemine göre elle güncelle: rehber, bölüm 7).")


def tercih_yaz(istenen):
    """Uygulama açılışında arka planda taranıp otomatik kurulacak bağımlılık tercihlerini kaydeder."""
    KOK.mkdir(exist_ok=True)
    hedef = KOK / "kurulum-tercih.json"
    tam = ["node", "hook", "claude", "codex", "agy", "opencode"]
    atlanan = [x for x in tam if x not in istenen]
    hedef.write_text(json.dumps({"otomatik_kur": True, "istenen": istenen, "atlanan": atlanan},
                                ensure_ascii=False, indent=1), encoding="utf-8")


def cli_secim_adimi():
    """Kurulumda kullanıcıya hangi CLI'ların arka planda otomatik indirilip kurulacağını seçtirir."""
    yol_tazele()
    print("   En az BİR yapay zekâ asistanı yeter; hepsini kurmak zorunda değilsin:")
    print("     claude   = ekip (konsey) kontrolcüsü; tek asistan olarak da çalışır   (Anthropic hesabı)")
    print("     codex    = kod/teknik yardımcı                                         (OpenAI hesabı)")
    print("     agy      = araştırma/taslak yardımcısı                                 (Google hesabı)")
    print("     opencode = ek ve ücretsiz modeller                                     (girişsiz de olur)")
    istenen = []
    for ad in ("claude", "codex", "agy", "opencode"):
        yol = shutil.which(ad)
        print(f"   {'✓' if yol else '•'} {ad:8s}  {yol or 'kurulu değil'}")
    for ad in ("claude", "codex", "agy", "opencode"):
        if shutil.which(ad) or sor(f"   {ad} kullanılsın / eksikse uygulama açılınca kurulsun mu?", ad == "claude"):
            istenen.append(ad)
    if not istenen:
        print("   ! Hiç asistan seçmedin; uygulamayı açınca kurulum sayfasından sonra da seçebilirsin.")
    if "claude" in istenen:
        istenen = ["node", "hook", *istenen]
    elif {"codex", "opencode"} & set(istenen):
        istenen = ["node", *istenen]
    tercih_yaz(istenen)
    print("   Tercihler kaydedildi (~/.konsey/kurulum-tercih.json).")
    print("   Not: Uygulama açıldığında eksikler arka planda kurulur; her yeni CLI için giriş terminali açılır.")
    return istenen


def hukuk_adimi(secilen):
    """İsteğe bağlı hukuk becerilerini ~/.claude/skills/ altına kopyalar; aynı adlı beceriye dokunmaz."""
    kaynak = PAKET / "hukuk-becerileri"
    if not kaynak.is_dir() or ("--hukuk" not in ARGS and not ("claude" in secilen and sor(
            "   Hazır hukuk becerileri (dilekçe, HMK analizi, emsal doğrulama, şablon, UYAP toplu işlemler) kurulsun mu?", False))):
        return
    hedef_kok = HOME / ".claude" / "skills"
    for d in sorted(kaynak.iterdir()):
        if not d.is_dir():
            continue
        if (hedef_kok / d.name).exists():
            print(f"   • {d.name}: zaten var, dokunulmadı.")
            continue
        shutil.copytree(d, hedef_kok / d.name, ignore=IGNORE)
        print(f"   ✓ {d.name}")
    print("   Not: bunlar yapay zekâ talimatlarıdır, hukuki danışmanlık değildir; çıktıyı göndermeden önce kontrol edin.")
    print("   UYAP becerisi girişi sizin yerinize yapmaz; oturumu siz açarsınız (hukuk-becerileri/README.md).")


def kisayol_yolu_ve_olustur(olustur):
    """Masaüstü yolunu (OneDrive'a taşınmış olabilir) PowerShell'den al; olustur=True ise kısayolu yazar."""
    pw = python_exe().with_name("pythonw.exe")
    ps = ("$d=[Environment]::GetFolderPath('Desktop'); $l=Join-Path $d 'Konsey.lnk'; "
          "if($env:KON_YAZ -eq '1'){$s=(New-Object -ComObject WScript.Shell).CreateShortcut($l);"
          "$s.TargetPath=$env:KON_PW;$s.Arguments='\"'+$env:KON_PYW+'\"';$s.WorkingDirectory=$env:KON_PANEL;"
          "$s.IconLocation=$env:KON_ICO+',0';$s.Description='Konsey izleme paneli';$s.Save()}; $l")
    env = {**os.environ, "KON_YAZ": "1" if olustur else "0", "KON_PW": str(pw), "KON_PYW": str(SKILL / "panel" / "uygulama.pyw"),
           "KON_PANEL": str(SKILL / "panel"), "KON_ICO": str(SKILL / "panel" / "ikon.ico")}
    o = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, env=env, timeout=60)
    return Path(o.stdout.decode("utf-8", "replace").strip().splitlines()[-1]) if o.stdout.strip() else None


def ayar_oku():
    return json.loads(AYAR.read_text(encoding="utf-8")) if AYAR.exists() else {}


def ayar_yaz(d):
    if AYAR.exists():
        yedek = KOK / "yedek" / f"settings-{time.strftime('%Y%m%d-%H%M%S')}.json"
        yedek.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(AYAR, yedek)
        print(f"   settings.json yedeği: {yedek}")
    AYAR.parent.mkdir(parents=True, exist_ok=True)
    AYAR.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")


def hook_gruplari(d):
    return d.setdefault("hooks", {}).setdefault("PostToolUse", [])


def hook_kur():
    try:
        d = ayar_oku()
    except ValueError:
        return print("   ! settings.json okunamadı (bozuk JSON), hook eklenmedi.")
    g = hook_gruplari(d)
    if any("mudahale_hook" in h.get("command", "") for x in g for h in x.get("hooks", [])):
        return print("   hook zaten kurulu.")
    cmd = f'"{python_exe()}" "{SKILL / "panel" / "mudahale_hook.py"}"'
    g.append({"matcher": "*", "hooks": [{"type": "command", "command": cmd, "timeout": 30}]})
    ayar_yaz(d)
    print("   hook eklendi (Claude Code'u yeniden başlatınca devreye girer).")


def kaldir():
    print("Konsey kaldırılıyor…")
    if SKILL.exists() and sor(f"{SKILL} silinsin mi?", True):
        shutil.rmtree(SKILL); print("   skill ve panel silindi.")
    for s in DIGER_SKILL:
        if (s / "SKILL.md").exists() and sor(f"{s} silinsin mi?", True):
            shutil.rmtree(s); print(f"   {s} silindi.")
    try:
        d = ayar_oku()
        g = hook_gruplari(d)
        yeni = [x for x in g if not any("mudahale_hook" in h.get("command", "") for h in x.get("hooks", []))]
        if len(yeni) != len(g):
            d["hooks"]["PostToolUse"] = yeni
            ayar_yaz(d); print("   hook kaldırıldı.")
    except (ValueError, OSError):
        print("   ! settings.json'a dokunulamadı.")
    k = kisayol_yolu_ve_olustur(False)
    if k and k.exists():
        k.unlink(); print("   masaüstü kısayolu silindi.")
    print(f"Veri klasörü silinmedi: {KOK} (API anahtarların ve takım ayarların burada). İstersen elle sil.")


def kur():
    print("=== KONSEY KURULUMU ===\n")
    if sys.version_info < (3, 11):
        sys.exit(f"Python 3.11 veya üstü gerekli (şu an {sys.version.split()[0]}). python.org'dan kur, kurarken 'Add to PATH'i işaretle.")
    if not (PAKET / "SKILL.md").exists() or not (PAKET / "panel" / "server.py").exists():
        sys.exit("Paket eksik: 'dosyalar' klasörü bulunamadı. Zip'i tamamen çıkardığından emin ol.")
    print(f"1/5 Python {sys.version.split()[0]} ✓")
    print("2/5 Araçlar & Bağımlılıklar:")
    if ARGS & {"--cli-kur", "--cli-guncelle", "--sadece-goster"}:
        cli_adimi()
        tercih_yaz(["node", "hook", "claude", "codex", "agy", "opencode"])
        secilen = ["claude"]
    else:
        secilen = cli_secim_adimi()
    if SKILL.exists() and not sor("\nMevcut konsey kurulumu bulundu. Üzerine yazılsın mı? (yedeği alınır)", True):
        sys.exit("İptal edildi.")
    print("3/5 Dosyalar kopyalanıyor…")
    if SKILL.exists():
        yedek = KOK / "yedek" / f"konsey-{time.strftime('%Y%m%d-%H%M%S')}"
        shutil.copytree(SKILL, yedek, ignore=IGNORE)
        print(f"   eski kurulumun yedeği: {yedek}")
    SKILL.mkdir(parents=True, exist_ok=True)
    shutil.copy2(PAKET / "SKILL.md", SKILL / "SKILL.md")
    shutil.copytree(PAKET / "panel", SKILL / "panel", ignore=IGNORE, dirs_exist_ok=True)
    for d in DIGER_SKILL:  # tek kaynak: kopyalar birbirinden ayrışmasın
        if (d / "SKILL.md").exists():
            yedek = KOK / "yedek" / f"konsey-{d.parent.parent.name.strip('.')}-{time.strftime('%Y%m%d-%H%M%S')}"
            shutil.copytree(d, yedek, ignore=IGNORE)
        d.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PAKET / "SKILL.md", d / "SKILL.md")
        print(f"   {d}")
    KOK.mkdir(exist_ok=True)
    if not (KOK / "takim.json").exists():
        shutil.copy2(PAKET / "panel" / "takim.varsayilan.json", KOK / "takim.json")
    print(f"   {SKILL}")
    hukuk_adimi(secilen)
    print("4/5 Masaüstü kısayolu…")
    if "--kisayol-yok" in ARGS:
        print("   atlandı (--kisayol-yok).")
    else:
        k = kisayol_yolu_ve_olustur(True)
        print(f"   {k}" if k and k.exists() else "   ! kısayol oluşturulamadı; paneli elle açmak için: pythonw \"" + str(SKILL / "panel" / "uygulama.pyw") + "\"")
    print("5/5 Müdahale hook'u (isteğe bağlı, yalnız Claude kullanıyorsan):")
    print("   Panelden bıraktığın notların çalışan konseye kendiliğinden ulaşmasını sağlar.")
    print("   Claude Code ayar dosyana (~/.claude/settings.json) bir satır ekler; öncesinde yedeği alınır.")
    if "claude" not in secilen and "--hook" not in ARGS:
        print("   atlandı (Claude seçilmedi; hook yalnız Claude Code içindir).")
    elif "--hook" in ARGS or ("--evet" not in ARGS and sor("   Hook kurulsun mu?", True)):
        hook_kur()
    else:
        print("   atlandı (uygulama açılınca eksikse otomatik kurabilir veya sonra Kur.bat çalıştırabilirsin).")
    print("\n=== KURULUM TAMAM ===")
    print("Başlatmak için masaüstündeki 'Konsey' kısayoluna çift tıkla. İlk açılışta sistem kontrolü sayfası gelir.")
    if "claude" in secilen:
        print("Claude Code'da /konsey komutu bir sonraki oturumda hazır olur.")
    if "--evet" not in ARGS and "--kisayol-yok" not in ARGS and sor("\nŞimdi açılsın mı?", True):
        subprocess.Popen([str(python_exe().with_name("pythonw.exe")), str(SKILL / "panel" / "uygulama.pyw")], cwd=SKILL / "panel")


if __name__ == "__main__":
    try:
        kaldir() if "--kaldir" in ARGS else kur()
    except KeyboardInterrupt:
        sys.exit("\nİptal edildi.")
