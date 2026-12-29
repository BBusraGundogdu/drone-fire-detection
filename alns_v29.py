# -*- coding: utf-8 -*-
"""
================================================================================
ALNS_V29.PY  --  Tam gün ALNS (Uyarlamalı Büyük Komşuluk Araması)
================================================================================
Neden yeni ALNS?
  Eski alns/ klasöründeki kod eski veriye ve gevşek kurallara göre yazılmıştı
  (ziyaretler arası uçuş süresi, kalkış enerjisi, soket/S_WAIT kuralları yoktu).
  Adil karşılaştırma için ALNS de MILP ile AYNI kurallara uymalı.

Yöntem (dolaylı kodlama / "öncelik kodlu çözücü"):
  - Çözüm = her blok ve her hücre için bir öncelik çarpanı w[b][i] (0.25-4).
  - Çözüm, basit kuralın (ktsdp_v27.greedy_start) bu çarpanlarla çalıştırılması
    ile 24 saatlik plana dönüştürülür. Kural tüm kısıtlara uyduğu için her ALNS
    çözümü MILP modelinde de olurludur (aynı enerji, soket, çarpışma kuralları).
  - Amaç: TÜM GÜNÜN risk ağırlıklı gecikmesi (MILP her bloğu ayrı çözer;
    ALNS ise 24 saate birlikte bakar -> kısa görüşlülük yok).
  - Bozma (destroy): rastgele | en kötü | mekânsal | zaman penceresi
  - Onarma (repair): aciliyet | ileriye bakış | risk | rastgele
  - Kabul: benzetimli tavlama (zamana bağlı soğuma), operatör ağırlıkları
    uyarlamalı (Ropke & Pisinger 2006).
  - Başlangıç = basit kural (tüm w = 1) -> ALNS hiçbir zaman kuraldan kötü olmaz.

KULLANIM
  python alns_v29.py 44 A                         (44 hücre, Kol A, 20 dk)
  python alns_v29.py 44 B 2017-09-02
  python alns_v29.py 110 A --dron 15              (40 dk)
  python alns_v29.py 110 B 2017-09-02 --dron 15
  python alns_v29.py bolge A                      (340: 3 bölge x 30 dk)
  python alns_v29.py bolge B 2017-09-02
  python alns_v29.py 44 hepsi                     (Kol A + 4 gün x Kol B/C)
  python alns_v29.py 110 hepsi --dron 15
  python alns_v29.py bolge hepsi                  (Kol A + Kol B normal gün)
  --sure <dakika> ile süre değiştirilebilir. Biten koşumlar atlanır.
  --tohum <n> ile rastgele sayı tohumu değiştirilir (varsayılan 42); verilirse
  etikete "_s<n>" eklenir, ör. kolB_2017-09-02_uc6_ilk_alns_s7.

Çıktı: aynı CSV/PNG düzeni, etikete "_alns" eklenir (ör. kolA_uc6_ilk_alns),
       ayrıca alns_gunluk.csv (iterasyon geçmişi).
================================================================================
"""
import io
import math
import os
import random
import sys
import time
import contextlib
import shutil
import tempfile

import pandas as pd

SURE_DK = {"44": 20, "110": 40, "bolge": 30}
W_MIN, W_MAX = 0.25, 4.0
SEED = 42
TOHUM_EKI = ""          # --tohum verilirse "_s<n>"
ISLEM_ADLARI_B = ["rastgele", "en_kotu", "mekansal", "zaman"]
ISLEM_ADLARI_O = ["aciliyet", "ileri_bakis", "risk", "rastgele"]


# ==============================================================================
# Veri ve çözücü (dekoder)
# ==============================================================================
class Dekoder:
    """Öncelik çarpanlarından tam gün planı üretir ve gecikmeyi ölçer."""

    def __init__(self, K, cfg):
        self.K, self.cfg = K, cfg
        K.apply_kol(cfg)
        coords, risks, hex_ids, stn_ids, *_ = K.load_data(cfg)
        self.coords, self.risks, self.hex_ids, self.stn_ids = coords, risks, hex_ids, stn_ids
        self.V = hex_ids + stn_ids
        self.DRONES = list(cfg.DRONES_HOME.keys())
        self.home = cfg.DRONES_HOME
        _, self.travel_energy = K.compute_geometry(coords, self.V, cfg)
        self.allowed = K.range_filter(self.V, self.travel_energy, hex_ids, stn_ids, cfg)
        base, _, _ = K.compute_max_interval(risks, hex_ids, cfg)
        gecici = cfg.OUTPUT_DIR
        cfg.OUTPUT_DIR = tempfile.mkdtemp(prefix="alns_")     # hava_rejimi.csv buraya
        with contextlib.redirect_stdout(io.StringIO()):
            self.MI, self.REG, self.NOFLY, self.SCALE, _ = K.setup_weather(cfg, hex_ids, base)
        shutil.rmtree(cfg.OUTPUT_DIR, ignore_errors=True)
        cfg.OUTPUT_DIR = gecici
        self.N = cfg.N_BLOCKS
        self.mi = [K.wx.max_interval_for_block(self.MI, hex_ids, b) for b in range(self.N)]
        self.ucus = [b for b in range(self.N) if not self.NOFLY[b]]
        # mekânsal komşuluk (en yakın 6 hücre)
        def uz(a, b):
            (x1, y1), (x2, y2) = coords[a], coords[b]
            return math.hypot(x1 - x2, y1 - y2)
        self.yakin = {i: sorted(hex_ids, key=lambda j: uz(i, j))[:7] for i in hex_ids}
        rv = list(risks[i] for i in hex_ids)
        self.r_min, self.r_max = min(rv), max(rv)
        self.durumlar = None     # önbellek: her blok başındaki durum

    def _blok(self, b, loc, E, tau, w):
        cfg, K = self.cfg, self.K
        g = K.greedy_start(cfg, self.V, self.hex_ids, self.stn_ids, self.DRONES, self.home,
                           self.travel_energy, self.allowed, loc, E, tau, self.risks,
                           self.mi[b], b == self.N - 1, self.NOFLY[b], self.SCALE[b],
                           prio=w.get(b))
        T = cfg.BLOCK_LEN
        E2 = {d: g["E"][(d, T)] for d in self.DRONES}
        tau2 = {i: min(g["tau"][(i, T)], 1400.0) for i in self.hex_ids}
        sl = {}
        for (i, t), s in g["slack"].items():
            if s > 0:
                sl[i] = sl.get(i, 0.0) + s
        ener = sum(self.SCALE[b] * self.travel_energy[(i, j)] for (_, i, j, _) in g["x"])
        return dict(loc={d: self.home[d] for d in self.DRONES}, E=E2, tau=tau2, slack=sl,
                    enerji=ener)

    def coz(self, w, bas=0, onbellek=None):
        """w ile günü çöz; 'bas' bloğundan önceki sonuçlar önbellekten alınır."""
        if onbellek is None or bas == 0:
            loc = {d: self.home[d] for d in self.DRONES}
            E = {d: self.cfg.E_CAP for d in self.DRONES}
            tau = {i: 0.0 for i in self.hex_ids}
            bloklar, bas = [], 0
        else:
            bloklar = list(onbellek[:bas])
            son = bloklar[-1]
            loc, E, tau = son["loc"], son["E"], son["tau"]
        for b in range(bas, self.N):
            r = self._blok(b, loc, E, tau, w)
            bloklar.append(r)
            loc, E, tau = r["loc"], r["E"], r["tau"]
        return bloklar

    def amac(self, bloklar):
        rs = sum(self.risks[i] * s for r in bloklar for i, s in r["slack"].items())
        en = sum(r["enerji"] for r in bloklar)
        return rs + 1e-3 * en, rs, sum(sum(r["slack"].values()) for r in bloklar)


# ==============================================================================
# Operatörler
# ==============================================================================
def _kirp(x):
    return max(W_MIN, min(W_MAX, x))


def bozma(ad, D, bloklar, rng):
    secim = set()
    ucus = D.ucus
    if not ucus:
        return secim
    if ad == "rastgele":
        n = max(3, int(0.10 * len(ucus) * len(D.hex_ids)))
        for _ in range(n):
            secim.add((rng.choice(ucus), rng.choice(D.hex_ids)))
    elif ad == "en_kotu":
        gec = sorted(((s, b, i) for b, r in enumerate(bloklar) for i, s in r["slack"].items()),
                     reverse=True)[:max(5, len(D.hex_ids) // 8)]
        if not gec:
            return bozma("rastgele", D, bloklar, rng)
        for _, b, i in gec:
            for bb in (b - 1, b - 2, b):
                if bb in ucus:
                    secim.add((bb, i))
    elif ad == "mekansal":
        i0 = rng.choice(D.hex_ids)
        b0 = rng.choice(ucus)
        for bb in range(b0 - 1, b0 + 2):
            if bb in ucus:
                for j in D.yakin[i0]:
                    secim.add((bb, j))
    elif ad == "zaman":
        b0 = rng.choice(ucus)
        for bb in (b0 - 1, b0):
            if bb in ucus:
                for i in D.hex_ids:
                    secim.add((bb, i))
    return secim


def onarma(ad, D, bloklar, w, secim, rng):
    yeni = {b: dict(v) for b, v in w.items()}
    gec_max = max([s for r in bloklar for s in r["slack"].values()] + [1.0])
    for (b, i) in secim:
        eski = yeni.get(b, {}).get(i, 1.0)
        if ad == "aciliyet":
            s = sum(bloklar[bb]["slack"].get(i, 0.0) for bb in (b, b + 1) if bb < D.N)
            x = eski * (1.0 + 2.0 * s / gec_max) if s > 0 else 1.0
        elif ad == "ileri_bakis":
            if b + 1 < D.N:
                x = D.mi[b][i] / max(D.mi[b + 1][i], 1.0)
            else:
                x = 1.0
            x *= rng.uniform(0.9, 1.1)
        elif ad == "risk":
            rn = (D.risks[i] - D.r_min) / max(D.r_max - D.r_min, 1e-9)
            x = eski * (0.75 + 0.5 * rn) * rng.uniform(0.9, 1.1)
        else:
            x = eski * math.exp(rng.uniform(-0.7, 0.7))
        yeni.setdefault(b, {})[i] = _kirp(x)
    return yeni


# ==============================================================================
# ALNS döngüsü
# ==============================================================================
def alns(D, sure_s):
    rng = random.Random(SEED)
    w = {}
    bloklar = D.coz(w)
    J, rs, sl = D.amac(bloklar)
    en_iyi = (J, w, bloklar)
    kural_J, kural_sl = J, sl
    print(f"  Başlangıç (basit kural): gecikme={sl:,.0f} dk, risk ağırlıklı={rs:,.0f}")
    if rs <= 1e-9:
        print("  Gecikme zaten sıfır -> arama gerekmiyor.")
        return {}, kural_sl, sl, 0, []
    agir_b = {a: 1.0 for a in ISLEM_ADLARI_B}
    agir_o = {a: 1.0 for a in ISLEM_ADLARI_O}
    puan_b = {a: [0.0, 0] for a in ISLEM_ADLARI_B}
    puan_o = {a: [0.0, 0] for a in ISLEM_ADLARI_O}
    T0 = 0.05 * J
    t0 = time.time()
    it = 0
    gunluk = []

    def sec(agir):
        top = sum(agir.values())
        x = rng.uniform(0, top)
        for a, v in agir.items():
            x -= v
            if x <= 0:
                return a
        return a

    bos = 0
    while time.time() - t0 < sure_s:
        it += 1
        ab, ao = sec(agir_b), sec(agir_o)
        secim = bozma(ab, D, bloklar, rng)
        if not secim:            # bu operatör aday bulamadı -> başka operatör dene
            bos += 1
            if bos >= 500:       # hiçbir operatör aday bulamıyor -> dur
                break
            continue
        bos = 0
        w2 = onarma(ao, D, bloklar, w, secim, rng)
        bas = min(b for b, _ in secim)
        b2 = D.coz(w2, bas, bloklar)
        J2, rs2, sl2 = D.amac(b2)
        T = T0 * (0.01 ** ((time.time() - t0) / sure_s))
        puan = 0
        if J2 < en_iyi[0] - 1e-9:
            en_iyi = (J2, w2, b2)
            w, bloklar, J = w2, b2, J2
            puan = 33
        elif J2 < J - 1e-9:
            w, bloklar, J = w2, b2, J2
            puan = 13
        elif T > 0 and rng.random() < math.exp(-(J2 - J) / max(T, 1e-9)):
            w, bloklar, J = w2, b2, J2
            puan = 9
        for p, a in ((puan_b, ab), (puan_o, ao)):
            p[a][0] += puan
            p[a][1] += 1
        if it % 50 == 0:
            for agir, p in ((agir_b, puan_b), (agir_o, puan_o)):
                for a in agir:
                    if p[a][1]:
                        agir[a] = max(0.05, 0.5 * agir[a] + 0.5 * p[a][0] / p[a][1])
                    p[a] = [0.0, 0]
        if it % 25 == 0 or puan == 33:
            _, rs_b, sl_b = D.amac(en_iyi[2])
            gunluk.append(dict(iter=it, sure_s=round(time.time() - t0, 1), mevcut_J=J,
                               en_iyi_gecikme=sl_b, en_iyi_risk_gecikme=rs_b,
                               bozma=ab, onarma=ao, kabul=puan))
        if it % 100 == 0:
            _, rs_b, sl_b = D.amac(en_iyi[2])
            print(f"  iter {it:5d} | {time.time() - t0:6.0f} s | en iyi gecikme {sl_b:,.0f} dk "
                  f"(kural {kural_sl:,.0f})")
    _, rs_b, sl_b = D.amac(en_iyi[2])
    print(f"  Bitti: {it} iterasyon | gecikme {kural_sl:,.0f} -> {sl_b:,.0f} dk")
    return en_iyi[1], kural_sl, sl_b, it, gunluk


def calistir_cfg(K, cfg, sure_s, cikti_dir_fn):
    """ALNS'i koş, sonra en iyi öncelikleri ktsdp_v27.main ile yaz."""
    D = Dekoder(K, cfg)
    w, kural_sl, alns_sl, it, gunluk = alns(D, sure_s)
    cfg.ONCELIK = {b: v for b, v in w.items() if v} or {0: {}}
    cfg.SADECE_KURAL = True
    cfg.WARM_START = True
    cfg.ETIKET = K.kol_etiketi(cfg)
    cfg.OUTPUT_DIR = cikti_dir_fn(cfg)
    cfg.OUTPUT_DIR_SABIT = True
    os.makedirs(cfg.OUTPUT_DIR, exist_ok=True)
    pd.DataFrame(gunluk).to_csv(os.path.join(cfg.OUTPUT_DIR, "alns_gunluk.csv"),
                                index=False, encoding="utf-8")
    with open(os.path.join(cfg.OUTPUT_DIR, "alns_ozet.txt"), "w", encoding="utf-8") as f:
        f.write(f"iterasyon={it}\nsure_s={sure_s}\nkural_gecikme={kural_sl}\n"
                f"alns_gecikme={alns_sl}\n")
    print(f"  Plan yazılıyor -> {cfg.OUTPUT_DIR}")
    with contextlib.redirect_stdout(io.StringIO()):
        out = K.main(cfg)
    try:
        b = pd.read_csv(os.path.join(out, "blok_ozet.csv"))
        kontrol = b.toplam_slack_dk.sum()
        print(f"  Kontrol: yazılan plan gecikmesi {kontrol:,.0f} dk "
              f"({'tutarlı' if abs(kontrol - alns_sl) < 1 else 'FARKLI!'})")
    except Exception as e:
        print(f"  [UYARI] Çıktı okunamadı: {e}")
    return out


# ==============================================================================
GUNLER = [("2022-08-15", "dusuk"), ("2017-09-02", "normal"),
          ("2023-07-14", "yuksek"), ("2019-07-01", "kritik")]


def _tamam_mi(d, n=12):
    try:
        return len(pd.read_csv(os.path.join(d, "blok_ozet.csv"))) >= n
    except Exception:
        return False


def tek_kosum(K, PA, olcek, kol, tarih, dron, sure_s):
    import re
    if olcek in ("44", "110"):
        cfg = K.Config()
        cfg.KOL = kol
        if tarih:
            cfg.WEATHER_MODE, cfg.WEATHER_DATE = "csv", tarih
        cfg.UC_MALIYET, cfg.UC_AGIRLIK = True, 6.0
        if dron:
            from olcek_kosum import dron_dagilimi
            cfg.DRONES_HOME = dron_dagilimi(dron)
        K.apply_kol(cfg)
        cfg.ONCELIK = {0: {}}
        hedef = os.path.join(cfg.OUTPUT_DIR, K.kol_etiketi(cfg) + TOHUM_EKI)
        cfg.ONCELIK = None
        print(f"\n{'#' * 70}\nALNS | {olcek} hücre | Kol {kol} {tarih or ''} | "
              f"{len(cfg.DRONES_HOME)} dron | {sure_s / 60:.0f} dk | {time.strftime('%d.%m %H:%M')}")
        if _tamam_mi(hedef):
            print("  Zaten var -> atlandı.")
            return
        calistir_cfg(K, cfg, sure_s, lambda c, h=hedef: h)
        return
    import v25_zone_runner as Z
    etiket = None
    for z in PA.STATION_IDS:
        cfg = Z.make_zone_config(z, kol, tarih)
        cfg.ONCELIK = {0: {}}
        etiket = re.sub(r"_d\d+$", "", K.kol_etiketi(cfg)) + TOHUM_EKI
        cfg.ONCELIK = None
        hedef = PA.zone_result_dir(z, etiket)
        print(f"\n{'#' * 70}\nALNS | bölge {z} | {len(cfg.DRONES_HOME)} dron | Kol {kol} "
              f"{tarih or ''} | {sure_s / 60:.0f} dk | {time.strftime('%d.%m %H:%M')}")
        if _tamam_mi(hedef):
            print("  Zaten var -> atlandı.")
            continue
        out = calistir_cfg(K, cfg, sure_s, lambda c, h=hedef: h)
        for fname in Z._ZONE_TAGGED_CSV:
            p = os.path.join(out, fname)
            try:
                df = pd.read_csv(p)
            except Exception:
                continue
            if "zone" not in df.columns:
                df.insert(0, "zone", z)
                df.to_csv(p, index=False, encoding="utf-8")
    print(f"\nSonraki adım: python aggregate_zones.py {etiket}")


def main():
    argv = sys.argv[1:]
    sure = float(argv[argv.index("--sure") + 1]) if "--sure" in argv else None
    dron = int(argv[argv.index("--dron") + 1]) if "--dron" in argv else None
    global SEED, TOHUM_EKI
    if "--tohum" in argv:
        SEED = int(argv[argv.index("--tohum") + 1])
        TOHUM_EKI = f"_s{SEED}"
    args = [a for k, a in enumerate(argv) if not a.startswith("--")
            and not (k > 0 and argv[k - 1] in ("--sure", "--dron", "--tohum"))]
    if len(args) < 2 or args[0] not in ("44", "110", "bolge") or \
            args[1].upper() not in ("A", "B", "C", "HEPSI"):
        print(__doc__)
        sys.exit(1)
    olcek, kol = args[0], args[1].upper()
    tarih = args[2] if len(args) > 2 else None
    if kol in ("B", "C") and not tarih:
        print("Kol B/C için tarih gerekli (ör. 2017-09-02).")
        sys.exit(1)
    sure_s = 60.0 * (sure if sure is not None else SURE_DK[olcek])
    if olcek in ("44", "110"):
        os.environ["KTSDP_OLCEK"] = olcek
    import ktsdp_v27 as K
    import proje_ayarlari as PA

    if kol == "HEPSI":
        if olcek == "bolge":
            plan = [("A", None), ("B", "2017-09-02")]
        else:
            plan = [("A", None)] + [(k, t) for k in "BC" for t, _ in GUNLER]
    else:
        plan = [(kol, tarih)]
    t_bas = time.time()
    for k, t in plan:
        tek_kosum(K, PA, olcek, k, t, dron, sure_s)
    print(f"\nToplam süre: {(time.time() - t_bas) / 60:.1f} dk")


if __name__ == "__main__":
    main()
