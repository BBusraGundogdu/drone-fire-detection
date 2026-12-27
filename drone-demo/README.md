# Dronla orman yangını devriye planlayıcısı – demo

TÜBİTAK 2209-A projesinin (1919B012523616) etkileşimli demosu. Ana depo: https://github.com/BBusraGundogdu/drone-fire-detection

Çalıştırma: `pip install -r requirements.txt` ve `streamlit run app.py`. Gurobi gerekmez.

- `app.py`: arayüz, `metin.py`: Türkçe/İngilizce metinler, `harita.html`: animasyonlu harita
- `planlayici.py`: proje kodunu çağırır
- `model/`: ana depodan değiştirilmeden alınan kod ve risk verisi
- `data/`: rapordaki özet sonuç tabloları ve Leaflet (BSD-2, `LEAFLET_LICENSE`)
