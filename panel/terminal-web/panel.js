(() => {
  const ekran = $("#ptyEkran"), secim = $("#ptyArac"), durum = $("#ptyDurum");
  const baslat = $("#ptyAc"), kapat = $("#ptyKapat");
  const oturumListe = $("#ptyOturumlar");
  const depo = "konseyTerminalOturum";
  let terminal, fit, oturum = null, aciliyor = false;

  if (!Array.from(secim.options).some(o => o.value === "powershell")) {
    const secenek = document.createElement("option");
    secenek.value = "powershell";
    secenek.textContent = "PowerShell";
    secim.prepend(secenek);
  }

  function dugmeleriGuncelle() {
    baslat.disabled = secim.disabled = aciliyor || Boolean(oturum);
    kapat.disabled = !oturum || aciliyor;
  }

  function boyutlandir() {
    if (!terminal || !ekran.clientWidth || !ekran.clientHeight) return;
    const boyut = fit.proposeDimensions();
    if (boyut) terminal.resize(Math.max(20, Math.min(400, boyut.cols)),
                               Math.max(3, Math.min(160, boyut.rows)));
  }

  function boyutuIlet(o, cols, rows) {
    if (o) post("/api/terminal-oturum", {eylem: "boyut", id: o.id, sutun: cols, satir: rows})
      .catch(hata => { if (oturum === o) durum.textContent = hata.message; });
  }

  function terminaliHazirla() {
    if (terminal) return;
    if (!window.Terminal || !window.FitAddon) {
      throw new Error("Terminal bileşenleri yüklenemedi. Paneli yenileyip tekrar dene.");
    }
    terminal = new window.Terminal({
      fontFamily: '"Cascadia Mono", Consolas, monospace',
      fontSize: 14, cursorBlink: true, scrollback: 2500,
      theme: {background: "#07100a", foreground: "#ddf7e4", cursor: "#aaffc5", selectionBackground: "#2b5940"},
    });
    fit = new window.FitAddon.FitAddon();
    terminal.loadAddon(fit);
    terminal.open(ekran);
    terminal.onData(girdiyiIlet);
    terminal.onResize(({cols, rows}) => boyutuIlet(oturum, cols, rows));
    new ResizeObserver(boyutlandir).observe(ekran);
    boyutlandir();
  }

  async function girdiyiIlet(girdi) {
    const o = oturum;
    if (!o) return;
    o.girdi += girdi;
    if (o.yaziyor) return;
    o.yaziyor = true;
    try {
      while (oturum === o && o.girdi) {
        let n = Math.min(o.girdi.length, 16_000);
        if (n < o.girdi.length && /[\uD800-\uDBFF]/.test(o.girdi[n - 1])) n--;
        const parca = o.girdi.slice(0, n);
        o.girdi = o.girdi.slice(n);
        await post("/api/terminal-oturum", {eylem: "yaz", id: o.id, girdi: parca});
      }
    } catch (hata) {
      o.girdi = "";
      if (oturum === o) durum.textContent = hata.message;
    } finally {
      o.yaziyor = false;
    }
  }

  function hafiza(kayit) {
    try {
      if (kayit) sessionStorage.setItem(depo, JSON.stringify(kayit));
      else sessionStorage.removeItem(depo);
    } catch {}
  }

  function bitir(o, mesaj) {
    if (oturum !== o) return;
    oturum = null;
    hafiza(null);
    durum.textContent = mesaj;
    dugmeleriGuncelle();
    oturumlariYenile();
  }

  async function akisiOku(o) {
    let konum = 0, hataSayisi = 0;
    while (oturum === o) {
      try {
        const r = await post("/api/terminal-oturum", {eylem: "oku", id: o.id, konum});
        if (oturum !== o) return;
        if (hataSayisi) durum.textContent = `${o.arac} açık`;
        hataSayisi = 0;
        konum = r.konum;
        if (r.atlandi) terminal.writeln("\r\n[Eski terminal satırları geçmiş sınırını aştı.]");
        if (r.cikti) await new Promise(tamam => terminal.write(r.cikti, tamam));
        if (r.bitti) {
          if (!o.kapatiliyor) bitir(o, "Terminal oturumu sona erdi.");
          return;
        }
      } catch (hata) {
        if (oturum !== o) return;
        if (o.kapatiliyor && hata.message === "Terminal oturumu bulunamadı.") return;
        if (hata.message === "Terminal oturumu bulunamadı.") {
          return bitir(o, hata.message || "Terminal bağlantısı kesildi.");
        }
        hataSayisi++;
        durum.textContent = "Ba\u011flant\u0131 koptu, yeniden deneniyor (#" + hataSayisi + ")\u2026";
        const bekleme = [500, 1000, 2000, 4000, 8000];
        await new Promise(tamam => setTimeout(tamam, bekleme[Math.min(hataSayisi - 1, 4)]));
      }
    }
  }

  async function oturumlariYenile() {
    if (!oturumListe) return;
    try {
      const r = await post("/api/terminal-oturum", {eylem: "liste"});
      oturumListe.replaceChildren();
      for (const kayit of r.oturumlar) {
        const satir = document.createElement("div");
        const bilgi = document.createElement("span");
        bilgi.textContent = `${kayit.arac} \u2014 ${kayit.cwd} (${kayit.bitti ? "bitti" : "a\u00e7\u0131k"})`;
        const bag = document.createElement("button");
        bag.textContent = "Yeniden ba\u011flan";
        bag.disabled = Boolean(oturum) || aciliyor;
        bag.onclick = () => {
          if (oturum || aciliyor) return;
          try { terminaliHazirla(); baglan(kayit); }
          catch (hata) { durum.textContent = hata.message; }
        };
        const sil = document.createElement("button");
        sil.textContent = "Kapat";
        sil.onclick = async () => {
          sil.disabled = true;
          try {
            await post("/api/terminal-oturum", {eylem: "kapat", id: kayit.id});
            if (oturum && oturum.id === kayit.id) bitir(oturum, "Terminal oturumu kapat\u0131ld\u0131.");
            await oturumlariYenile();
          } catch (hata) { durum.textContent = hata.message; }
          finally { sil.disabled = false; }
        };
        satir.append(bilgi, bag, sil);
        oturumListe.append(satir);
      }
    } catch (hata) { oturumListe.textContent = hata.message; }
  }

  function baglan(kayit) {
    terminal.reset();
    oturum = {...kayit, girdi: "", yaziyor: false};
    secim.value = kayit.arac;
    hafiza(kayit);
    durum.textContent = `${kayit.arac} a\u00e7\u0131k${kayit.cwd ? " \u2014 " + kayit.cwd : ""}`;
    dugmeleriGuncelle();
    terminal.focus();
    akisiOku(oturum);
    oturumlariYenile();
  }

  baslat.onclick = async () => {
    if (oturum || aciliyor) return;
    aciliyor = true;
    dugmeleriGuncelle();
    durum.textContent = "Terminal açılıyor…";
    try {
      terminaliHazirla();
      boyutlandir();
      const kayit = await post("/api/terminal-oturum", {
        eylem: "ac", arac: secim.value, cwd: $("#klasor").value.trim(),
        sutun: terminal.cols, satir: terminal.rows,
      });
      baglan(kayit);
    } catch (hata) {
      durum.textContent = hata.message === "yok" ? "Yeni terminal için Konsey sunucusunu yeniden başlat." : hata.message;
    } finally {
      aciliyor = false;
      dugmeleriGuncelle();
      oturumlariYenile();
    }
  };

  kapat.onclick = async () => {
    const o = oturum;
    if (!o || aciliyor) return;
    o.kapatiliyor = true;
    aciliyor = true;
    dugmeleriGuncelle();
    try {
      await post("/api/terminal-oturum", {eylem: "kapat", id: o.id});
      bitir(o, "Terminal oturumu kapatıldı.");
    } catch (hata) {
      o.kapatiliyor = false;
      durum.textContent = hata.message;
    } finally {
      aciliyor = false;
      dugmeleriGuncelle();
      oturumlariYenile();
    }
  };

  window.konseyTerminalOdakla = () => {
    if ($("#terminalSayfa").hidden) return;
    oturumlariYenile();
    if (oturum) {
      boyutlandir();
      terminal.focus();
      return;
    }
    let kayit;
    try { kayit = JSON.parse(sessionStorage.getItem(depo) || "null"); } catch {}
    if (kayit && /^[a-f0-9]{32}$/.test(kayit.id) && Array.from(secim.options).some(o => o.value === kayit.arac)) {
      try {
        terminaliHazirla();
        baglan(kayit);
        boyutuIlet(oturum, terminal.cols, terminal.rows);
      } catch (hata) {
        hafiza(null);
        durum.textContent = hata.message;
      }
    }
  };
  window.konseyTerminalOdakla();
})();
