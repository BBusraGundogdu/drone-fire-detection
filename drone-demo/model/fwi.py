# -*- coding: utf-8 -*-
"""
================================================================================
FWI.PY  --  Kanada Orman Yangini Hava Indeksi (FWI) Sistemi
================================================================================
Kaynaklar
  Van Wagner, C. E. (1987). Development and structure of the Canadian Forest
      Fire Weather Index System. Forestry Technical Report 35, Ottawa.
  Van Wagner, C. E., & Pickett, T. L. (1985). Equations and FORTRAN program
      for the Canadian Forest Fire Weather Index System. Forestry Technical
      Report 33, Ottawa.  (gunluk denklemler)
  Van Wagner, C. E. (1977). A method of computing fine fuel moisture content
      throughout the diurnal cycle. Information Report PS-X-69.  (saatlik FFMC)
  Saatlik FFMC denklemleri R paketi cffdrs'in hffmc() uygulamasini izler
  (Wang, Wotton, Martell vd.; Anderson 2009 karsilastirmasi).

Birimler (FWI sisteminin standardi):
  T   : degC (2 m)          RH : %
  WS  : km/h (10 m!)        P  : mm (24 saatlik, oglen-oglen)

Bu modul yalniz denklemleri icerir; veri hazirlama ve rejim atamasi
weather.py'dedir.

Dogrulama: `python fwi.py` -> Van Wagner & Pickett (1985) standart ornegi
(T=17, RH=42, WS=25, P=0, Nisan; FFMC0=85, DMC0=6, DC0=15)
beklenen: FFMC=87.7, DMC=8.5, DC=19.0, ISI=10.9, BUI=8.5, FWI=10.1
================================================================================
"""

import math

# Varsayilan baslangic degerleri (Van Wagner 1987)
FFMC0 = 85.0
DMC0 = 6.0
DC0 = 15.0

# Gun uzunlugu faktorleri, kuzey yarikure >30 derece (Seferihisar 38.2 N)
_LE_DMC = [6.5, 7.5, 9.0, 12.8, 13.9, 13.9, 12.4, 10.9, 9.4, 8.0, 7.0, 6.0]
_LF_DC = [-1.6, -1.6, -1.6, 0.9, 3.8, 5.8, 6.4, 5.0, 2.4, 0.4, -1.6, -1.6]


def _clip_rh(rh):
    return min(100.0, max(0.0, float(rh)))


# ------------------------------------------------------------------------------
# GUNLUK KODLAR
# ------------------------------------------------------------------------------
def ffmc_daily(T, RH, WS, P, ffmc0):
    """Ince Yakit Nem Kodu (gunluk, oglen kosullari)."""
    RH = _clip_rh(RH)
    mo = 147.2 * (101.0 - ffmc0) / (59.5 + ffmc0)
    if P > 0.5:
        rf = P - 0.5
        if mo > 150.0:
            mo = (mo + 42.5 * rf * math.exp(-100.0 / (251.0 - mo))
                  * (1.0 - math.exp(-6.93 / rf))
                  + 0.0015 * (mo - 150.0) ** 2 * math.sqrt(rf))
        else:
            mo = (mo + 42.5 * rf * math.exp(-100.0 / (251.0 - mo))
                  * (1.0 - math.exp(-6.93 / rf)))
        mo = min(mo, 250.0)

    ed = (0.942 * RH ** 0.679 + 11.0 * math.exp((RH - 100.0) / 10.0)
          + 0.18 * (21.1 - T) * (1.0 - math.exp(-0.115 * RH)))
    if mo > ed:
        ko = (0.424 * (1.0 - (RH / 100.0) ** 1.7)
              + 0.0694 * math.sqrt(WS) * (1.0 - (RH / 100.0) ** 8))
        kd = ko * 0.581 * math.exp(0.0365 * T)
        m = ed + (mo - ed) * 10.0 ** (-kd)
    else:
        ew = (0.618 * RH ** 0.753 + 10.0 * math.exp((RH - 100.0) / 10.0)
              + 0.18 * (21.1 - T) * (1.0 - math.exp(-0.115 * RH)))
        if mo < ew:
            k1 = (0.424 * (1.0 - ((100.0 - RH) / 100.0) ** 1.7)
                  + 0.0694 * math.sqrt(WS) * (1.0 - ((100.0 - RH) / 100.0) ** 8))
            kw = k1 * 0.581 * math.exp(0.0365 * T)
            m = ew - (ew - mo) * 10.0 ** (-kw)
        else:
            m = mo
    ffmc = 59.5 * (250.0 - m) / (147.2 + m)
    return min(101.0, max(0.0, ffmc))


def dmc_daily(T, RH, P, dmc0, month):
    """Duff Nem Kodu (gunluk)."""
    RH = _clip_rh(RH)
    T = max(T, -1.1)
    rk = 1.894 * (T + 1.1) * (100.0 - RH) * _LE_DMC[month - 1] * 1e-6
    if P > 1.5:
        re = 0.92 * P - 1.27
        mo = 20.0 + math.exp(5.6348 - dmc0 / 43.43)
        if dmc0 <= 33.0:
            b = 100.0 / (0.5 + 0.3 * dmc0)
        elif dmc0 <= 65.0:
            b = 14.0 - 1.3 * math.log(dmc0)
        else:
            b = 6.2 * math.log(dmc0) - 17.2
        mr = mo + 1000.0 * re / (48.77 + b * re)
        pr = max(0.0, 244.72 - 43.43 * math.log(mr - 20.0))
    else:
        pr = dmc0
    return max(0.0, pr + 100.0 * rk)


def dc_daily(T, P, dc0, month):
    """Kuraklik Kodu (gunluk)."""
    T = max(T, -2.8)
    pe = max(0.0, (0.36 * (T + 2.8) + _LF_DC[month - 1]) / 2.0)
    if P > 2.8:
        rd = 0.83 * P - 1.27
        qo = 800.0 * math.exp(-dc0 / 400.0)
        qr = qo + 3.937 * rd
        dr = max(0.0, 400.0 * math.log(800.0 / qr))
        return dr + pe
    return dc0 + pe


# ------------------------------------------------------------------------------
# DAVRANIS INDEKSLERI
# ------------------------------------------------------------------------------
def isi_index(ffmc, WS):
    """Ilk Yayilma Indeksi."""
    m = 147.2 * (101.0 - ffmc) / (59.5 + ffmc)
    fw = math.exp(0.05039 * WS)
    ff = 91.9 * math.exp(-0.1386 * m) * (1.0 + m ** 5.31 / 4.93e7)
    return 0.208 * fw * ff


def bui_index(dmc, dc):
    """Birikim Indeksi."""
    if dmc <= 0.0 and dc <= 0.0:
        return 0.0
    if dmc <= 0.4 * dc:
        u = 0.8 * dmc * dc / (dmc + 0.4 * dc)
    else:
        u = dmc - (1.0 - 0.8 * dc / (dmc + 0.4 * dc)) * (0.92 + (0.0114 * dmc) ** 1.7)
    return max(0.0, u)


def fwi_index(isi, bui):
    """Yangin Hava Indeksi."""
    if bui <= 80.0:
        fd = 0.626 * bui ** 0.809 + 2.0
    else:
        fd = 1000.0 / (25.0 + 108.64 * math.exp(-0.023 * bui))
    b = 0.1 * isi * fd
    if b > 1.0:
        return math.exp(2.72 * (0.434 * math.log(b)) ** 0.647)
    return b


# ------------------------------------------------------------------------------
# SAATLIK FFMC (Van Wagner 1977; cffdrs hffmc)
# ------------------------------------------------------------------------------
def ffmc_hourly(T, RH, WS, P, ffmc0):
    """Bir saatlik adim. P: o saatteki yagis (mm)."""
    RH = _clip_rh(RH)
    mo = 147.2 * (101.0 - ffmc0) / (59.5 + ffmc0)
    if P > 0.0:
        rf = P
        # [DUZELTME] Ek terimin (0.0015 ...) kosulu ve degeri YAGIS ONCESI
        # nem (mo) ile hesaplanir (Van Wagner 1987 Denk. 3b; ffmc_daily ile
        # ayni). Eski surum yagis eklendikten sonraki degere bakiyordu.
        mo_yeni = (mo + 42.5 * rf * math.exp(-100.0 / (251.0 - mo))
                   * (1.0 - math.exp(-6.93 / rf)))
        if mo > 150.0:
            mo_yeni += 0.0015 * (mo - 150.0) ** 2 * math.sqrt(rf)
        mo = min(mo_yeni, 250.0)

    ed = (0.942 * RH ** 0.679 + 11.0 * math.exp((RH - 100.0) / 10.0)
          + 0.18 * (21.1 - T) * (1.0 - math.exp(-0.115 * RH)))
    ew = (0.618 * RH ** 0.753 + 10.0 * math.exp((RH - 100.0) / 10.0)
          + 0.18 * (21.1 - T) * (1.0 - math.exp(-0.115 * RH)))
    if mo > ed:
        ko = (0.424 * (1.0 - (RH / 100.0) ** 1.7)
              + 0.0694 * math.sqrt(WS) * (1.0 - (RH / 100.0) ** 8))
        kd = ko * 0.0579 * math.exp(0.0365 * T)
        m = ed + (mo - ed) * 10.0 ** (-kd)
    elif mo < ew:
        k1 = (0.424 * (1.0 - ((100.0 - RH) / 100.0) ** 1.7)
              + 0.0694 * math.sqrt(WS) * (1.0 - ((100.0 - RH) / 100.0) ** 8))
        kw = k1 * 0.0579 * math.exp(0.0365 * T)
        m = ew - (ew - mo) * 10.0 ** (-kw)
    else:
        m = mo
    ffmc = 59.5 * (250.0 - m) / (147.2 + m)
    return min(101.0, max(0.0, ffmc))


# ------------------------------------------------------------------------------
# KOLAYLIK: bir gunluk tum kodlar
# ------------------------------------------------------------------------------
def daily_step(T, RH, WS, P, month, ffmc0, dmc0, dc0):
    ffmc = ffmc_daily(T, RH, WS, P, ffmc0)
    dmc = dmc_daily(T, RH, P, dmc0, month)
    dc = dc_daily(T, P, dc0, month)
    isi = isi_index(ffmc, WS)
    bui = bui_index(dmc, dc)
    return dict(FFMC=ffmc, DMC=dmc, DC=dc, ISI=isi, BUI=bui,
                FWI=fwi_index(isi, bui))


if __name__ == "__main__":
    r = daily_step(17.0, 42.0, 25.0, 0.0, 4, 85.0, 6.0, 15.0)
    beklenen = dict(FFMC=87.7, DMC=8.5, DC=19.0, ISI=10.9, BUI=8.5, FWI=10.1)
    print(" Van Wagner & Pickett (1985) standart ornegi")
    ok = True
    for k, v in beklenen.items():
        fark = abs(r[k] - v)
        durum = "OK" if fark < 0.06 else "HATA"
        ok &= durum == "OK"
        print(f"  {k:5s} hesap={r[k]:7.2f}  beklenen={v:6.1f}  {durum}")
    print("[OK] FWI denklemleri dogrulandi." if ok else "[HATA] Fark var!")
