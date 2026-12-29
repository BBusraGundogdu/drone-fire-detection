# Dinamik Çevresel Kısıtlar Altında Çoklu-Dron Rotalama: Önleyici Orman Yangını Tespiti

> Bu çalışma **TÜBİTAK 2209-A Üniversite Öğrencileri Araştırma Projeleri Destekleme Programı** kapsamında desteklenmiştir (proje no: 1919B012523616).

**English summary.** This repository contains the code and data for a multi-drone patrol routing and charging-scheduling model for early wildfire detection in the Seferihisar–Teos wildland–urban interface (İzmir, Türkiye). Hexagonal cells are visited according to a risk-based revisit interval that changes with the hourly Fire Weather Index (FWI, from ERA5 via Open-Meteo); wind above a threshold forbids flight and increases energy use. The problem is solved with a rolling-horizon MILP (Gurobi), a greedy priority rule, Voronoi decomposition for large areas, and a full-day adaptive large neighbourhood search (ALNS). Code comments and documentation are in Turkish.

## Proje

| | |
|---|---|
| Proje yürütücüsü | Büşra GÜNDOĞDU |
| Araştırmacı öğrenci | Firdevs KUTLU |
| Danışman | Prof. Dr. Şener AKPINAR (Dokuz Eylül Üniversitesi, Endüstri Mühendisliği) |
| Destek | TÜBİTAK 2209-A, 1919B012523616 (17.06.2026 – 17.06.2027) |
| Pilot bölge | Seferihisar–Teos orman–kentsel ara yüzü; 44, 110 ve 340 altıgen hücre |

Çalışma aynı zamanda ekibin Dokuz Eylül Üniversitesi Endüstri Mühendisliği bitirme projesi olarak yürütülmüştür (Gündoğdu ve Kutlu, 2026). Bu depo, bitirme projesi sürümünün yerine geçen güncel sürümdür.

![Risk haritası ve istasyonlar](sekiller/risk_haritasi_istasyonlar.png)

## Neler var?

- **Risk haritası verisi** (`risk_44_yeni.csv`, `risk_110_yeni.csv`, `risk_340_yeni.csv`): beş bileşenli ağırlıklı risk puanı (bitki örtüsü, bina yoğunluğu, eğim, yola yakınlık, tarihi/koruma alanı).
- **Hava ve yangın tehlikesi modülü** (`hava_hazirla.py`, `fwi.py`, `weather.py`): 2015–2025 Haziran–Eylül saatlik ERA5 verisi, Kanada FWI sistemi, yerel yüzdelik eşikler, rüzgâra bağlı uçuş yasağı ve enerji modeli.
- **Kayan ufuklu MILP** (`ktsdp_v27.py`): 12 blok × 2 saat, 10 dakikalık dilimler; uç maliyet (V28) ve ilk ziyaret ödülü (V29) dahil.
- **Büyük ölçek** (`partition_zones.py`, `v25_zone_runner.py`, `aggregate_zones.py`): 340 hücrenin istasyon bölgelerine ayrılması ve birleştirilmesi.
- **Tam gün ALNS** (`alns_v29.py`): basit kuralın öncelik katsayıları üzerinde arama; her çözüm modelin tüm kısıtlarına uyar.
- **Deney betikleri** (`kol_bc_kosum.py`, `olcek_kosum.py`, `ruzgar_duyarlilik.py`, `rejim_duyarlilik.py`, `alns_tohum.py`, `uc_kosum.py`, `odul_test.py`).
- `alns/`: bitirme projesi dönemindeki UGKA kodu (karşılaştırma için korunmuştur).
- `sonuclar_ozet/`: raporda kullanılan özet sonuç tabloları.
- `docs/CALISTIRMA.md`: tüm adımların ayrıntılı çalıştırma kılavuzu.

## Kurulum

```bash
pip install -r requirements.txt
```

Çözücü **Gurobi**'dir; geçerli bir Gurobi lisansı gerekir (akademik lisans ücretsizdir). Lisans dosyası (`gurobi.lic`) depoya eklenmemelidir.

## Hızlı başlangıç

```bash
python hava_hazirla.py          # hava verisi + FWI eşikleri (bir kez, internet gerekir)
python ktsdp_v27.py             # 44 hücre, Kol A
python kol_bc_kosum.py          # 44 hücre, Kol B/C, dört temsili gün
python alns_v29.py 44 hepsi     # tam gün ALNS
python sekil_ciz.py             # risk haritası şekli
```

Ayrıntılar ve 110/340 hücre adımları için: [`docs/CALISTIRMA.md`](docs/CALISTIRMA.md).

## Ana sonuçlar

Toplam gecikme (izin verilen ziyaret aralığının aşıldığı dakikaların toplamı, dk·dilim; düşük daha iyi), V29 modeli:

| Ölçek | Senaryo | Basit kural | Gurobi (kayan ufuk) | ALNS (tam gün) |
|---|---|---:|---:|---:|
| 44 | Normal gün | 5.501 | 4.400 | 2.256 |
| 44 | Yüksek gün | 24.530 | 22.242 | 16.470 |
| 110 | Normal gün | 34.579 | 44.977 | 18.927 |
| 110 | Yüksek gün | 92.174 | 116.653 | 72.664 |
| 340 | Havasız (Kol A) | 7.035 | 13.283 | 107 |
| 340 | Normal gün | 127.853 | 191.727 | 70.771 |

Tam gün ALNS her ölçekte en düşük gecikmeyi vermiştir ve fark alan büyüdükçe artmaktadır. Tüm sonuçlar: `sonuclar_ozet/kural_gurobi_alns_tum.csv`.

Filo büyüklüğü (110 hücre, Kol A, basit kural): 9 dron %102 doluluk / 88.221; 12 dron %77 / 17.097; 15 dron %61 / 1.763 dk·dilim. Dosya: `sonuclar_ozet/filo_110_kolA_kural.csv`.

Duyarlılık ve tekrar analizleri (44 hücre):
- Rüzgâr yasağı sınırı 9,25 / 10 / 12 m/s, basit kural: `sonuclar_ozet/ruzgar_ozeti_kural.csv` (`python ruzgar_duyarlilik.py --kural`)
- Tehlike rejimi çarpanları, gevşek / mevcut / sıkı set, basit kural: `sonuclar_ozet/rejim_ozeti_kural.csv` (`python rejim_duyarlilik.py`)
- ALNS'in farklı rastgele sayı tohumlarıyla tekrarı (42, 1, 7): `sonuclar_ozet/alns_tohum_ozeti.csv` (`python alns_tohum.py`). Tüm tohumlarda ALNS Gurobi'den daha düşük gecikme vermiştir.

## Bilinen sınırlılıklar

- Enerji modeli bir dilimdeki uçuş enerjisini ve 1 dakikalık taramayı hesaplar; dilimin geri kalanında havada beklemenin tüketimi dahil değildir. Ayrıca uçuşta dakikada %2 tüketim, 50 dakika uçuşa karşılık gelir (DJI M30T: en fazla 41 dakika). Bu nedenle filo büyüklüğü olduğundan az tahmin edilir. Yöntem karşılaştırmasının bu varsayımdan büyük olasılıkla az etkilendiği düşünülmektedir (test edilmemiştir).
- Tehlike rejimi çarpanları (1,6 / 1,0 / 0,7 / 0,5), ziyaret aralığı sınırları (180–360 dk) ve risk ağırlıkları tasarım varsayımlarıdır.
- Tehlike sınıfları gerçek yangın kayıtlarıyla doğrulanmamıştır. Gurobi ve basit kural her senaryoda tek koşumla çalıştırılmıştır; ALNS 44 hücrede üç tohumla, 110 ve 340 hücrede tek tohumla çalıştırılmıştır.

## Veri kaynakları

- Hava verisi: ERA5 yeniden analizi (Hersbach vd., 2020), Open-Meteo arayüzüyle (Zippenfenig, 2023). Open-Meteo verisi CC BY 4.0 lisanslıdır.
- Risk haritası: CORINE Arazi Örtüsü, OpenStreetMap, SRTM.
- Dron ve istasyon parametreleri: DJI Matrice 30T ve DJI Dock teknik özellikleri.

## Kaynak gösterme

Bu depoyu kullanırsanız lütfen şu şekilde kaynak gösterin:

> Gündoğdu, B. ve Kutlu, F. (2026). *Dinamik Çevresel Kısıtlar Altında Çoklu-Drone İşbirlikçi Rotalama Modeli Geliştirilmesi: Önleyici Orman Yangını Tespiti Uygulaması* (TÜBİTAK 2209-A, 1919B012523616). https://github.com/BBusraGundogdu/drone-fire-detection

## Üretken yapay zekâ kullanımı

TÜBİTAK ÜYZ rehberi uyarınca belirtilir: kodun yazılması, hata ayıklama ve sonuç analizinde Anthropic'in Claude aracından yararlanılmıştır. Modelleme kararları proje ekibi ve danışman tarafından verilmiş, tüm koşumlar ekip tarafından yapılmıştır.
