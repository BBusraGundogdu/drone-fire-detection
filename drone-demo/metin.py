# -*- coding: utf-8 -*-
TR = dict(
 baslik="Dronla orman yangını devriye planlayıcısı",
 alt="Seferihisar–Teos pilot bölgesinde, riskli alanların zamanında ziyaret edilmesi için dronların 24 saatlik uçuş ve şarj planını hesaplar.",
 dil="Dil / Language", s1="Canlı plan", s2="Risk haritası", s3="Yöntem karşılaştırması", s4="Hakkında",
 olcek="Alan", hucre="hücre", dron="Dron sayısı", yontem="Yöntem", kural="Basit kural (anında)", alns="ALNS (arama yapar)",
 sure="Arama süresi (saniye)", hesapla="ALNS ile hesapla", calisiyor="ALNS daha iyi plan arıyor",
 alns_bekle="Şu an basit kuralın planı gösteriliyor. Aramayı başlatmak için “ALNS ile hesapla” düğmesine bas.",
 alns_ok="ALNS toplam gecikmeyi {a} değerinden {b} değerine indirdi (dk·dilim).",
 alns_0="Basit kural bu ayarda zaten hiç gecikme bırakmıyor, aranacak bir şey yok.",
 k_gec="Toplam gecikme", k_gec_y="dk·dilim, düşük daha iyi", k_hex="Geciken hücre", k_hex_y="gün içinde en az bir kez",
 k_maks="En uzun gecikme", k_maks_y="izin verilen süreyi aşma", k_dol="Filo doluluğu", k_dol_y="gereken ziyaret / kapasite", k_ziy="Ziyaret", k_ziy_y="24 saatte",
 dk="dk",
 y_yok="Bu filo bütün hücreleri zamanında ziyaret edebiliyor.",
 y_az="Filonun kapasitesi yetmiyor: gereken ziyaret sayısı yapılabilecek olandan fazla. Dron sayısını artır.",
 y_orta="Kapasite kâğıt üzerinde yetiyor ama bazı hücreler gecikiyor. Birkaç dron eklemek ya da ALNS denemek gecikmeyi azaltabilir.",
 y_alns="ALNS planında az sayıda gecikme kalmış olabilir. Daha uzun arama ya da birkaç dron daha bunu azaltabilir.",
 not_plan="Plan sakin hava içindir; rüzgâr ve yangın tehlikesi etkisi üçüncü sekmededir. Zaman 10 dakikalık dilimlerle ilerler. Haritada dronların hareketi dilim boyunca yayılarak gösterilir, gerçek uçuşlar daha kısadır.",
 bil=["Toplam risk","Bitki örtüsü (%30)","Bina yoğunluğu (%25)","Eğim (%15)","Yola yakınlık (%15)","Tarihi/koruma alanı (%15)"],
 risk_ac="Her hücre beş özelliğe göre puanlandı. Puan yükseldikçe o hücrenin daha sık ziyaret edilmesi gerekir: en riskli hücreler en geç 3 saatte bir, en düşük riskliler 6 saatte bir.",
 enriskli="En riskli 10 hücre", h_id="Hücre",
 kar_ac="Aynı günler üç yöntemle planlandı. Basit kural en uzun süredir ziyaret edilmeyen riskli hücreye gider. Gurobi her 2 saati ayrı ayrı en iyiler. ALNS 24 saatin tamamına birlikte bakar.",
 gun="Gün", g_a="Sakin hava (hava etkisi yok)", g=["Düşük tehlike (15.08.2022)","Normal (02.09.2017)","Yüksek tehlike (14.07.2023)","Kritik (01.07.2019)"],
 m_kural="Basit kural", m_gurobi="Gurobi", m_alns="ALNS", eks="Toplam gecikme (dk·dilim)",
 kar_s="ALNS, en iyi ikinci yönteme göre gecikmeyi %{p} azalttı.", kar_0="Bu günde üç yöntem de hiç gecikme bırakmadı.", kar_e="Bu günde en az bir yöntem hiç gecikme bırakmadı.",
 kritik="Kritik günde gecikmenin büyük kısmı rüzgâr nedeniyle uçuş yasağı olan saatlerden gelir. Hiçbir yöntem bunu önleyemez.",
 filo_b="Kaç dron gerekir?", filo_ac="110 hücre, sakin hava, basit kural. Doluluk %60 civarındayken gecikme neredeyse kayboluyor.", filo_x="Dron sayısı", dol="doluluk",
 tum="Tüm sonuçlar", kay="Kaynak: projenin GitHub deposundaki sonuç tabloları. ALNS ve Gurobi sonuçları uzun koşumlardan alınmıştır; canlı sekmedeki kısa arama aynı değere ulaşmayabilir.",
 t_olcek="Hücre", t_kol="Senaryo", t_gun="Gün", kol={"A":"Havasız","B":"Yangın tehlikesi","C":"Yangın tehlikesi + rüzgârlı enerji"},
 hak="""
**Ne yapar?** Bölge altıgen hücrelere ayrıldı ve her hücreye bir yangın riski puanı verildi. Model, dronların hangi hücreye ne zaman gideceğini ve ne zaman şarj olacağını planlar. Yangını kendisi tespit etmez; tespit için gereken devriyeyi düzenler.

**Proje:** Dinamik Çevresel Kısıtlar Altında Çoklu-Drone İşbirlikçi Rotalama Modeli Geliştirilmesi: Önleyici Orman Yangını Tespiti Uygulaması. TÜBİTAK 2209-A, proje no 1919B012523616.

**Ekip:** Büşra Gündoğdu (proje yürütücüsü), Firdevs Kutlu (araştırmacı öğrenci), Prof. Dr. Şener Akpınar (danışman). Dokuz Eylül Üniversitesi, Endüstri Mühendisliği.

**Kod:** [github.com/BBusraGundogdu/drone-fire-detection](https://github.com/BBusraGundogdu/drone-fire-detection)

**Bilinen sınırlılıklar**
- Ziyaret aralıkları (3–6 saat) ve risk ağırlıkları tasarım varsayımıdır.
- Enerji modeli havada beklemenin tüm tüketimini içermez. Bu yüzden gereken dron sayısı olduğundan az çıkabilir.
- Gün başında bütün hücrelerin yeni ziyaret edildiği varsayılır.
- Tehlike sınıfları gerçek yangın kayıtlarıyla doğrulanmamıştır.

**Veri:** CORINE Arazi Örtüsü, OpenStreetMap, SRTM; hava verisi ERA5 (Open-Meteo, CC BY 4.0). Dron: DJI Matrice 30T.

**Yapay zekâ kullanımı:** Kodun ve bu demonun yazımında Anthropic'in Claude aracından yararlanılmıştır.
""",
 js=dict(uydu="Uydu",harita="Sade harita",istasyon="Şarj istasyonu",risk="Risk puanı",sinir="En geç ziyaret aralığı",gecen="Son ziyaretten beri",ziyaret="Günlük ziyaret",dk="dk",
  iyi="Zamanında",yakin="Süresi doluyor",gec="Gecikti",riskyon="(yüksek = riskli)",durum="Ziyaret durumu",riskkat="Risk puanı",riskinfo="Kesik çizgi 110 hücrelik, düz çizgi 44 hücrelik çalışma alanını gösterir. Puanlar için hücrelerin üzerine gel.",
  gorevde="Görevde",sarjda="Şarjda",bekleyen="Bekliyor",gecikenh="Şu an geciken hücre",ev="istasyon",batarya="batarya",a_m="uçuyor",a_v="hücreyi tarıyor",a_c="şarj oluyor",a_i="istasyonda bekliyor",
  sec="Rotasını ve bataryasını görmek için bir drona tıkla.",dur="Durdur",oynat="Oynat",hiz="Hız",saat="Saat"))
EN = dict(
 baslik="Drone patrol planner for wildfire monitoring",
 alt="Computes a 24-hour flight and charging plan for a drone fleet so that high-risk areas in the Seferihisar–Teos pilot region (İzmir, Türkiye) are visited on time.",
 dil="Dil / Language", s1="Live plan", s2="Risk map", s3="Method comparison", s4="About",
 olcek="Area", hucre="cells", dron="Number of drones", yontem="Method", kural="Simple rule (instant)", alns="ALNS (searches)",
 sure="Search time (seconds)", hesapla="Compute with ALNS", calisiyor="ALNS is searching for a better plan",
 alns_bekle="Showing the simple rule's plan. Press “Compute with ALNS” to start the search.",
 alns_ok="ALNS cut total delay from {a} to {b} (min·slots).",
 alns_0="The simple rule already leaves no delay with these settings, so there is nothing to search for.",
 k_gec="Total delay", k_gec_y="min·slots, lower is better", k_hex="Late cells", k_hex_y="at least once in the day",
 k_maks="Longest delay", k_maks_y="beyond the allowed interval", k_dol="Fleet load", k_dol_y="required visits / capacity", k_ziy="Visits", k_ziy_y="in 24 hours",
 dk="min",
 y_yok="This fleet can visit every cell on time.",
 y_az="The fleet is too small: more visits are required than it can make. Add drones.",
 y_orta="Capacity is enough on paper, but some cells are visited late. A few more drones, or ALNS, may reduce the delay.",
 y_alns="The ALNS plan may still leave some delay. A longer search or a few more drones can reduce it.",
 not_plan="This plan assumes calm weather; the third tab shows the effect of wind and fire danger. Time advances in 10-minute slots. Drone movement is stretched over each slot on the map; real flights are shorter.",
 bil=["Total risk","Vegetation (30%)","Building density (25%)","Slope (15%)","Road proximity (15%)","Heritage/protected area (15%)"],
 risk_ac="Each cell is scored on five features. A higher score means more frequent visits: the riskiest cells at least every 3 hours, the lowest-risk cells every 6 hours.",
 enriskli="10 riskiest cells", h_id="Cell",
 kar_ac="The same days were planned with three methods. The simple rule flies to the risky cell that has waited longest. Gurobi optimises each 2-hour block separately. ALNS looks at the full 24 hours at once.",
 gun="Day", g_a="Calm (no weather effect)", g=["Low danger (15 Aug 2022)","Normal (2 Sep 2017)","High danger (14 Jul 2023)","Critical (1 Jul 2019)"],
 m_kural="Simple rule", m_gurobi="Gurobi", m_alns="ALNS", eks="Total delay (min·slots)",
 kar_s="ALNS reduced delay by {p}% compared with the next best method.", kar_0="All three methods left no delay on this day.", kar_e="At least one method left no delay on this day.",
 kritik="On the critical day most of the delay comes from hours when wind forbids flight. No method can avoid it.",
 filo_b="How many drones are needed?", filo_ac="110 cells, calm weather, simple rule. Delay almost disappears at around 60% load.", filo_x="Number of drones", dol="load",
 tum="All results", kay="Source: result tables in the project's GitHub repository. ALNS and Gurobi results come from long runs; the short search in the live tab may not reach the same value.",
 t_olcek="Cells", t_kol="Scenario", t_gun="Day", kol={"A":"No weather","B":"Fire danger","C":"Fire danger + wind energy"},
 hak="""
**What it does.** The region is divided into hexagonal cells, each with a wildfire risk score. The model plans which cell each drone visits, when, and when it recharges. It does not detect fires itself; it organises the patrol that detection needs.

**Project:** Development of a Collaborative Multi-Drone Routing Model under Dynamic Environmental Constraints: Preventive Forest Fire Detection. TÜBİTAK 2209-A, project no. 1919B012523616.

**Team:** Büşra Gündoğdu (project lead), Firdevs Kutlu (student researcher), Prof. Dr. Şener Akpınar (advisor). Dokuz Eylül University, Industrial Engineering.

**Code:** [github.com/BBusraGundogdu/drone-fire-detection](https://github.com/BBusraGundogdu/drone-fire-detection)

**Known limitations**
- Visit intervals (3–6 hours) and risk weights are design assumptions.
- The energy model does not cover all hovering consumption, so the required fleet may be underestimated.
- Every cell is assumed to have just been visited at the start of the day.
- Danger classes have not been validated against real fire records.

**Data:** CORINE Land Cover, OpenStreetMap, SRTM; weather from ERA5 (Open-Meteo, CC BY 4.0). Drone: DJI Matrice 30T.

**AI use:** Anthropic's Claude was used in writing the code and this demo.
""",
 js=dict(uydu="Satellite",harita="Plain map",istasyon="Charging station",risk="Risk score",sinir="Maximum visit interval",gecen="Since last visit",ziyaret="Visits per day",dk="min",
  iyi="On time",yakin="Due soon",gec="Late",riskyon="(higher = riskier)",durum="Visit status",riskkat="Risk score",riskinfo="The dashed line marks the 110-cell area, the solid line the 44-cell area. Hover over a cell for its scores.",
  gorevde="On mission",sarjda="Charging",bekleyen="Waiting",gecikenh="Cells late now",ev="station",batarya="battery",a_m="flying",a_v="scanning cell",a_c="charging",a_i="waiting at station",
  sec="Click a drone to see its route and battery.",dur="Pause",oynat="Play",hiz="Speed",saat="Time"))
