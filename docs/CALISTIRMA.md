# Dron Erken Yangın Tespiti — Güncel Kod (V27)

Tüm dosyalar bu klasörde, ALNS dosyaları `alns/` altında. Çıktılar
`sonuclar/` altında otomatik oluşur.

## Kurulum

```
pip install gurobipy pandas numpy matplotlib
```

Çözücü Gurobi'dir (geçerli lisans gerekir). Sıcak başlangıç (`WARM_START = True`)
açıktır: her blokta basit kural olurlu bir plan üretir, Gurobi onu iyileştirir.
Gurobi parametreleri tezdeki gibi: MIPFocus 2, Heuristics 0,30.

### Gurobi ile çalıştırma

1. `pip install gurobipy` (zaten kuruluysa atlayın).
2. Lisans: Gurobi hesabından alınan `gurobi.lic` dosyası kullanıcı klasörüne
   (`C:\Users\<kullanıcı>\gurobi.lic`) konur ya da `grbgetkey` ile kurulur.
3. Lisans testi (tam lisans varsa "Restricted license" YAZMAMALI):
   ```
   py -3.12 -c "import gurobipy as gp; m = gp.Model(); print('Gurobi', gp.gurobi.version())"
   ```
4. Lisans bulunamazsa ya da yalnızca pip'in kısıtlı lisansı varsa koşum ilk
   blokta açık bir mesajla durur; 12 bloğu boşuna denemez.

## Ayarlar nerede?

| Ne | Dosya | Satır |
|---|---|---|
| Ölçek (44 / 110) | `ktsdp_v27.py` | `HEX_SCALE = "44"` |
| Ablasyon kolu | `ktsdp_v27.py` | `KOL = "A"` (`"B"`, `"C"`) |
| Gün (Kol B/C) | `ktsdp_v27.py` | `WEATHER_ARKETIP` / `WEATHER_MODE`, `WEATHER_DATE` |
| Süre, gap | `ktsdp_v27.py` | `_SCALE_SOLVER` |
| İstasyonlar, dron sayıları, veri yolları | `proje_ayarlari.py` | tek kaynak |

Her kol/gün kendi klasörüne yazılır (`kolA`, `kolB_normal_yaz`,
`kolC_2025-08-14`…), koşumlar birbirinin üstüne yazmaz.

## Çalıştırma sırası

**0. Hava verisi, FWI eşikleri ve gün seçimi (bir kez; Kol B/C için gerekli, Kol A için değil)**
```
python hava_hazirla.py                              -> 2015-2025, Haziran-Eylül (internet gerekir)
python hava_hazirla.py --yangin yanginlar.csv       -> + geçmiş yangınlarla eşik doğrulaması
python fwi.py                                       -> FWI denklem testi (Van Wagner & Pickett 1985)
python weather.py                                   -> internetsiz öz denetim + enerji tablosu
```
Üretilenler: `seferihisar_hava.csv`, `fwi_esikleri_seferihisar.csv` (yerel P50/P75/P90),
`secilen_gunler.csv` (düşük/normal/yüksek/kritik gün adayları), `gunluk_tehlike.csv`,
`blok_fwi_sezon.csv`, `yangin_dogrulama.csv`. Seçilen tarihi `ktsdp_v27.py`'de
`WEATHER_DATE`'e yazın (`WEATHER_MODE = "csv"`). Yangın CSV'sinde `tarih`
(YYYY-AA-GG) ya da NASA FIRMS'in `acq_date` sütunu olmalı; pilot alana göre
önceden filtrelenmiş olmalı.

**1. Tam MILP (44, sonra 110)**
```
python ktsdp_v27.py                 -> sonuclar/44hex/kolA/
```
110 için `HEX_SCALE = "110"` yapıp tekrar.

**1b. Kol B ve Kol C, 4 gün (44 hücre, tek komut, 8 koşum)**
```
python kol_bc_kosum.py --deneme     -> çözmeden kontrol (8 satır, HATA olmamalı)
python kol_bc_kosum.py              -> sonuclar/44hex/kolB_<tarih>, kolC_<tarih> + kosum_ozeti.csv
```
Günler betiğin başındaki `GUNLER` listesinde. Sıcak başlangıcı kendisi açar.
Yarıda kalırsa aynı komutla devam eder (biten koşumları atlar); bir koşumu yeniden
yapmak için o klasörü silin.

**1c. Rüzgâr eşiği duyarlılığı (Kol B, 9.25 / 10 / 12 m/s)**
```
python ruzgar_duyarlilik.py --deneme
python ruzgar_duyarlilik.py         -> sonuclar/44hex/kolB_<tarih>_w9.25, _w12 + ruzgar_ozeti.csv
```
Eşik tek koşum için `ktsdp_v27.py`'de `W_NOFLY` ile de değiştirilebilir (None = 10 m/s).

**1d. [V28] Uç maliyetli model (danışman onaylı)**
Blok sonunda hücrenin ziyaretsiz kalma süresi, sonraki uçuşa açık bloğun sınırını
aşarsa ceza yazılır (`UC_MALIYET`, `UC_AGIRLIK`; varsayılan kapalı = temel model).
```
python uc_kosum.py --deneme
python uc_kosum.py secim            -> ağırlık 2/6/12, Kol B normal+yüksek gün (6 koşum) + uc_secim_ozeti.csv
python uc_kosum.py tam 6            -> seçilen ağırlıkla Kol A + 8 Kol B/C + uc_tam_ozeti.csv
```
Sonuç: ağırlık 6 seçildi; uç maliyet bundan sonraki ölçeklerde açık kullanılır.

**2. 110 hücre / 9 dron (uç maliyet açık, ağırlık 6)**
`ktsdp_v27.py`'yi düzenlemeye gerek yok; ölçeği betik seçer (KTSDP_OLCEK).
```
python olcek_kosum.py 110 --deneme
python olcek_kosum.py 110 A        -> sonuclar/110hex/kolA_uc6        (~2 saat)
python olcek_kosum.py 110 B        -> kolB_<tarih>_uc6, 4 gün         (~7 saat)
python olcek_kosum.py 110 C        -> kolC_<tarih>_uc6, 4 gün         (~7 saat)
```
**[V29] İlk ziyaret ödülü (varsayılan):** ödül her hücrenin blok içindeki ilk
ziyaretine verilir (`ZIYARET_ODULU = "ilk"`; eski davranış için `"her"`). Sonuç
klasörlerine `_ilk` eklenir. Test: `python odul_test.py 44` ve `python odul_test.py 110`.

Filo büyüklüğü: `python olcek_kosum.py 110 filo` (Kol A, 12 ve 15 dron) ya da
`python olcek_kosum.py 110 B --dron 12`. Sonuç klasörüne `_d<n>` eklenir.

**2. 340 — Voronoi + bölge MILP'leri + birleştirme**
```
python partition_zones.py           -> sonuclar/340hex_zones/ (bir kez yeter)
python v25_zone_runner.py hepsi     -> sonuclar/340hex_zones/kolA/zone_S*_results
python aggregate_zones.py           -> sonuclar/340hex_zones/kolA/aggregate
```

**3. UGKA / ALNS**
```
cd alns
python alns_main.py                          -> sonuclar/alns_340/kolA
python convert_110hex_to_aggregate.py        (110 MILP çıktısı gerekir)
python alns_main_110hex.py                   -> sonuclar/alns_110/kolA
```
Kol A dışındaki bir sonucu kullanmak için etiketi verin:
`python aggregate_zones.py kolB_normal_yaz`,
`python alns_main.py --etiket kolB_normal_yaz`,
`python convert_110hex_to_aggregate.py kolB_normal_yaz` vb.

## V26 / eski sezgisel paketten farklar

- **Hava modülü FWI tabanlı (devir özeti Bölüm 6.3):** `fwi.py` (denklemler),
  `weather.py` v2.1 (rejim, uçuş yasağı, enerji), `hava_hazirla.py` (veri,
  eşik, gün seçimi). Yangın tehlikesi FWI'dan (DMC/DC günlük, FFMC saatlik),
  uçuş yasağı 100 m rüzgârdan ayrı ayrı belirleniyor; V26'daki "kritik rejime
  rüzgârla girilemiyor" hatası bu ayrımla giderildi. Eşikler Seferihisar'ın
  sezon blok-FWI dağılımından (P50/P75/P90); EFFIS karşılaştırma için.
  Kol C enerjisi Zeng vd. (2019) güç modeli, DJI M30T'ye kalibre (KAPPA modeli
  duyarlılık için duruyor). `REJIM_ENABLED = False` → Kol D (yalnız enerji).
  v2.1 düzeltmeleri: saatlik FFMC yağış koşulu; eşik dosyası yoksa EFFIS'e
  sessizce geçmek yerine durma; veri boşluklarının 0 ile doldurulmaması;
  geçmiş yangınlarla doğrulama (`--yangin`). Günlük FWI bileşenleri xclim
  referans uygulamasıyla doğrulandı.
- **Varsayılan hava kaynağı gerçek tarih** (`WEATHER_MODE = "csv"`);
  sentetik günler yalnızca kod testi için.

- **Eski veri ve istasyonlar temizlendi.** Sezgisel paket hâlâ düzeltme öncesi
  `Altigen_Verileri_Duzenli.csv` ve eski istasyon koordinatlarını
  kullanıyordu (eski zone CSV'lerinde risk = `RISK_ESKI`). Artık her şey
  `risk_*_yeni.csv` ve `proje_ayarlari.py`'den okunuyor.
- **V25 tek model.** Eski V25'in `solve_block`'u V26'nın hava kapalı hâliyle
  birebir aynıydı; kopya kaldırıldı, `ktsdp_v27` modeli kullanılıyor. Böylece
  340 ölçek de Kol A/B/C ile çalışıyor. SyntaxError giderildi.
  Dört runner kopyası yerine tek dosya (en güncel `tekrar.py` ayarlarıyla).
- **Sıcak başlangıç.** Her blokta açgözlü bir devriye sezgiseli (basit kural)
  olurlu plan üretip çözücüye başlangıç çözümü olarak veriyor
  (`WARM_START = True`); model değişmiyor. 44 hücre Kol A: başlangıç planı
  olmadan 9.925, planla 2.100 dk·dilim.
- **İhlal metriği** `aggregate_zones.py`'de V26'nın gerçek-slack tanımına
  (`ihlal`) geçirildi; eski "ortalama aralık" tahmini (`ihlal_riski`) kaldırıldı.
- **Elle yazılı eski 110 referans sayıları** (`slack=635.904`, `ihlal=80`…)
  kaldırıldı; karşılaştırmalar yeni 110 koşumunun çıktısından okunuyor.
- `alns_main_110hex.py`'de ALNS süresinin hep 0 hesaplanması düzeltildi.
- Boş çıktı (hiç hareket olmayan bölge/gün) artık birleştiriciyi çökertmiyor.

## Değişmeyenler (bilinçli)

- **Matematik:** KTSDP kısıtları ve amaç fonksiyonu V26 ile aynı.
- **ALNS amaç fonksiyonu ve operatörleri** (`solution.py` içindeki
  `BETA=100`, `DELTA=1000`, kullanılmayan `Config.ALPHA/DELTA` dâhil).
- **UGKA bloğa bağlı `max_interval`** henüz yok: ALNS statik aralıkla
  çalışır (Kol B/C sonuçlarını ALNS'e verirken buna dikkat).

## Açık maddeler

- **Dron dağılımı:** Yeni istasyonlarla bölgeler 106 / 128 / 106 hücre
  (eskiden 103 / 130 / 107). V25 dron sayıları (10 / 12 / 9) ve ALNS sayıları
  (10 / 12 / 10) eski bölgelere göreydi → `proje_ayarlari.py`.
- **110 ölçek dron sayısı** 9 (3-3-3) yapıldı (tezdeki Pareto-optimal, ALNS
  110 karşılaştırması bunu bekliyor). V26'da 7'ydi.


**3. 340 hücre (bölgelere ayırma, V29 model)**
```
python partition_zones.py                          -> 3 bölge (S1 106, S2 128, S3 106 hücre)
python v25_zone_runner.py hepsi A                  -> sonuclar/340hex_zones/kolA_uc6_ilk/zone_S*_results
python aggregate_zones.py kolA_uc6_ilk kolA_uc6_ilk_d15   -> birleşik sonuç + 110 karşılaştırması
python v25_zone_runner.py hepsi B 2017-09-02       -> Kol B, normal gün
```
Dron sayıları %60 doluluk hedefiyle: S1 16, S2 20, S3 15 (toplam 51). Ziyaret aralıkları
340'ın ortak risk aralığından hesaplanır (`RISK_ARALIGI`).


**4. ALNS (tam gün, V29 kurallarıyla)** -- `alns_v29.py`
Basit kuralın öncelik çarpanlarını tüm gün için arar; her çözüm MILP kurallarına uyar.
Eski `alns/` klasörü eski veriye göre yazılmıştı, kullanılmıyor.
```
python alns_v29.py 44 hepsi                 -> sonuclar/44hex/*_alns          (~2.5 saat)
python alns_v29.py bolge hepsi              -> sonuclar/340hex_zones/*_alns   (~3 saat)
python alns_v29.py 110 hepsi --dron 15      -> sonuclar/110hex/*_alns_d15     (~5 saat)
```
Not (V29): kenar listesi artık sıralı; basit kural ve sıcak başlangıç her koşumda aynı sonucu verir.
