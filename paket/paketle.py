"""Kurulum paketini derler:  py -3 paketle.py [hedef-klasor]
Kaynak: bir üst klasördeki SKILL.md + panel/ ; yanına kur.py, Kur.bat, rehber. Çıktı: <hedef>/Konsey-Kurulum/ ve .zip
Kişisel veri (anahtar, takım ayarı, kayıtlar) ~/.konsey altında durduğu için pakete hiç girmez.
"""
import shutil, sys, zipfile
from pathlib import Path

PAKET = Path(__file__).resolve().parent
KAYNAK = PAKET.parent
HEDEF = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "Desktop"
CIKTI = HEDEF / "Konsey-Kurulum"
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "*.bak*")

if CIKTI.exists():
    shutil.rmtree(CIKTI)
(CIKTI / "dosyalar").mkdir(parents=True)
shutil.copy2(KAYNAK / "SKILL.md", CIKTI / "dosyalar" / "SKILL.md")
shutil.copytree(KAYNAK / "panel", CIKTI / "dosyalar" / "panel", ignore=IGNORE)
shutil.copytree(PAKET / "hukuk-becerileri", CIKTI / "dosyalar" / "hukuk-becerileri", ignore=IGNORE)  # isteğe bağlı paket
for ad in ("kur.py", "Kur.bat", "KURULUM-REHBERI.md"):
    shutil.copy2(PAKET / ad, CIKTI / ad)

zip_yol = HEDEF / "Konsey-Kurulum.zip"
with zipfile.ZipFile(zip_yol, "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted(CIKTI.rglob("*")):
        if f.is_file():
            z.write(f, Path("Konsey-Kurulum") / f.relative_to(CIKTI))
print(f"{CIKTI}\n{zip_yol}  ({zip_yol.stat().st_size // 1024} KB)")
