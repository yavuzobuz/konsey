# Excel giriş ve sonuç sözleşmesi

Zorunlu girdi: icra dairesi/birim ve dosya kimliği. Dosya kimliği ayrı `Yıl`
ve `Dosya No` sütunlarında ya da `İcra Dosya Numarası` sütununda `2026/16879`
biçiminde olabilir. `İcra Dairesi Tanımı`, `Muhatap tanımı` gibi Türkçe başlık
eş adlarını kabul et. Muhatap, yargı türü ve belge türü isteğe bağlıdır;
talep cinsini kaynak Excel'de yok diye uydurma. İki sütun aynı derecede
uygunsa tahmin yürütme. Boş satırları geç, bozuk yıl/numarayı hatalı say,
aynı normalize edilmiş birim+yıl+numara+belge türü/işlem satırını bir kez
işle (dosya sorgusu birim+yıl+numara ile, belge/işlem takibi satır anahtarıyla
yapılır; `İşlem` sütunu isteğe bağlıdır). Ayrı `Yıl`/`Dosya No` ile birleşik
`İcra Dosya Numarası` birlikte verilmişse çelişen satır hatalıdır. Muhatap adını
UYAP'taki taraf bilgisiyle karşılaştır; eşleşmezse dosyayı şüpheli işaretle.

Sonuç sütunları: kaynak satır, birim, yıl, numara, muhatap, UYAP eşleşmesi,
dosya durumu, son safahat, ilgili evrak/tarih, önerilen talep cinsi,
önerinin dayanağı, belirsizlik, sorgu zamanı ve açıklama. Belge indirme açıkça
istenmişse yerel yol ve SHA-256 sütunlarını da ekle. Kaynak dosyanın üzerine
yazma; yeni tarihli XLSX üret. Portalda doğrulanmayan satırda talep cinsini
boş bırak ve nedenini yaz.
