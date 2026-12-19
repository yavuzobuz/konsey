# Emsal kaydı sözleşmesi (betiklerin beklediği biçim)

Bir emsal kaydı `scripts/validate_legal_record.py` içindeki `validate_record` ile denetlenir. Alanlar:

| Alan | Biçim |
|---|---|
| `court` | Mahkeme adı (boş olamaz) |
| `chamber` | Daire (boş olamaz) |
| `decision_date` | `YYYY-MM-DD` (ISO) veya `GG.AA.YYYY`; gerçek bir tarih olmalı |
| `merits_no` | Esas No, `YYYY/N` (ör. `2023/1234`) |
| `decision_no` | Karar No, `YYYY/N` (ör. `2024/567`) |
| `source_urls` | Liste; yalnız `https://` ve geçerli sunucu adı. İkincil doğrulamada en az 2 farklı alan adı |
| `accessed_at` | Saat dilimli ISO 8601 (ör. `2026-12-16T10:30:00+03:00` veya `...Z`) |
| `exact_quote` | Kaynak metinden birebir alıntı (boş olamaz) |
| `verification_state` | `official`, `secondary_two_source` veya `unverified` |

Kurallar:
- `unverified` kayıt dilekçeye eklenemez (`validate_record` bunu `precedent_not_verified` olarak döndürür).
- `official`: kaynakta `official` değeri tam olarak `True` olmalı VE URL, `verify_precedent_record.OFFICIAL_DOMAINS` listesindeki bir alan adında (alt alan adı dahil) `https` olmalı. Liste: yargitay.gov.tr, danistay.gov.tr, anayasa.gov.tr, kararlarbilgibankasi.anayasa.gov.tr, emsal.uyap.gov.tr, bam.gov.tr.
- `secondary_two_source`: resmi doğrulama yoksa, künyesi ve alıntısı tam metinde eşleşen en az iki farklı alan adlı HTTPS kaynak. Tek ikincil kaynak `unverified` kalır.
- Kullanıcı, doğrulanmış kararın dilekçeye alınmasını ayrıca onaylar.
