# ================================================================
#  ZÁRT HURKOS KIÉRTÉKELÉS  (útmutató 14.1–14.3)
#
#  A futtato.py által mentett élő futásokból (eredmenyek/futasok/) kiszámolja
#  a beavatkozás mérőszámait (definíciók: 14.2. fejezet):
#    - beavatkozási idő:   a termék 8 °C-os átlépésétől a tartalék bekapcsolásáig (nyugta);
#                          0, ha a tartalék az átlépéskor már be volt kapcsolva
#    - visszatérési idő:   a 8 °C-os átlépéstől, amíg a termék visszatér 8 °C alá
#    - sávon kívül töltött idő: hány percig volt a termék 8 °C felett
#    - fölösleges beavatkozás: a tartalék bekapcsolása hiba nélkül (téves riasztás miatt)
#  Összehasonlításként ugyanarra a seedre kiszámolja a sávon kívüli időt
#  beavatkozás NÉLKÜL is (a szimulátor nyílt hurkos futásából).
#
#  Verifikáció: ellenőrzi, hogy az élő felügyelő riasztási időpontjaiban
#  az offline lefuttatott szabály is riaszt-e (egyezés aránya).
#
#  Indítás (a futtato.py után):   python zart_hurok.py
#  Eredmények:  eredmenyek/zart_hurok/
# ================================================================

import glob
import os
import re

import matplotlib.pyplot as plt
import pandas as pd

from kiertekeles import KUSZOB, egy_nap, hibak_a_meresekbol
from szabalyok import FixKuszob, MozgoAtlag

BEMENET = "eredmenyek/futasok"
KIMENET = "eredmenyek/zart_hurok"


def felugyelo_ablak():
    """A felügyelőben beállított mozgóátlag-ablak (a felugyelo.py szövegéből)."""
    with open("felugyelo.py", encoding="utf-8") as f:
        m = re.search(r"^ABLAK\s*=\s*(\d+)", f.read(), re.MULTILINE)
    return int(m.group(1)) if m else 24


def uj_szabaly(nev):
    return FixKuszob(KUSZOB) if nev == "fix" else MozgoAtlag(KUSZOB, felugyelo_ablak())


def egy_futas(mappa):
    seed, szabaly = re.match(r"seed_(\d+)_(.+)", os.path.basename(mappa)).groups()
    seed = int(seed)
    m = pd.read_csv(os.path.join(mappa, "meresek.csv"))
    r = pd.read_csv(os.path.join(mappa, "riasztasok.csv"))
    hibak = hibak_a_meresekbol(m)

    def hiba_alatt(huto, ido):
        return any(h["huto"] == huto and h["kezdet"] <= ido <= h["veg"] for h in hibak)

    kezdetek = r[r.esemeny == "riasztas_kezdete"]
    nyugtak_be = r[(r.esemeny == "nyugta_jott") & r.ertek.astype(str).str.startswith("tartalek=1")]

    # --- hibánkénti mérőszámok ---
    hiba_sorok = []
    for h in hibak:
        d = m[m.huto == h["huto"]]
        riaszt = kezdetek[(kezdetek.huto == h["huto"]) & kezdetek.ido_s.between(h["kezdet"], h["veg"])]
        be = nyugtak_be[(nyugtak_be.huto == h["huto"]) & nyugtak_be.ido_s.between(h["kezdet"], h["veg"])]
        elso_be = be.ido_s.min() if len(be) else None
        sor = {"seed": seed, "szabaly": szabaly, "huto": h["huto"],
               "riasztas": len(riaszt) > 0,
               "tartalek_bekapcsolt": elso_be is not None,
               "atlepte_a_8C_ot": h["atlepes"] is not None,
               "beavatkozas_hibatol_s": (elso_be - h["kezdet"]) if elso_be is not None else None,
               "beavatkozasi_ido_s": None, "visszateresi_ido_s": None}
        if h["atlepes"] is not None:
            # Beavatkozási idő: ha a tartalék az átlépés pillanatában már be volt kapcsolva, 0;
            # különben az átlépés utáni első bekapcsolásig eltelt idő
            pillanat = d[d.ido_s == h["atlepes"]]
            if len(pillanat) and pillanat.tartalek.iloc[0] == 1:
                sor["beavatkozasi_ido_s"] = 0
            else:
                utana_be = be[be.ido_s >= h["atlepes"]].ido_s
                if len(utana_be):
                    sor["beavatkozasi_ido_s"] = int(utana_be.min() - h["atlepes"])
            utana = d[(d.ido_s > h["atlepes"]) & (d.termek_C <= KUSZOB)]
            if len(utana):
                sor["visszateresi_ido_s"] = int(utana.ido_s.min() - h["atlepes"])
        hiba_sorok.append(sor)

    # --- napi mérőszámok ---
    teves = sum(not hiba_alatt(row.huto, row.ido_s) for row in kezdetek.itertuples())
    sav_kivul = (m.termek_C > KUSZOB).sum() * 5 / 60

    # összehasonlítás: ugyanez a nap beavatkozás nélkül
    nyilt, _ = egy_nap(seed)
    sav_kivul_nyilt = (nyilt.termek_C > KUSZOB).sum() * 5 / 60

    # verifikáció: az élő riasztások időpontjában az offline szabály is riaszt-e?
    egyezik = 0
    for huto, d in m.groupby("huto"):
        sz = uj_szabaly(szabaly)
        kimenet = {int(t): sz.frissit(e) for t, e in zip(d.ido_s, d.mert_C)}
        for t in kezdetek[kezdetek.huto == huto].ido_s:
            egyezik += bool(kimenet.get(int(t), False))

    nap = {"seed": seed, "szabaly": szabaly, "hibak": len(hibak), "riasztasok": len(kezdetek),
           "folosleges_beavatkozas": teves,
           "savon_kivul_perc": round(sav_kivul, 1),
           "savon_kivul_perc_beavatkozas_nelkul": round(sav_kivul_nyilt, 1),
           "offline_egyezes": f"{egyezik}/{len(kezdetek)}"}
    return nap, hiba_sorok


if __name__ == "__main__":
    os.makedirs(KIMENET, exist_ok=True)
    mappak = sorted(glob.glob(os.path.join(BEMENET, "seed_*")))
    if not mappak:
        raise SystemExit(f"Nincs futás a {BEMENET} mappában. Előbb: python futtato.py")

    napok, hibak = [], []
    for mappa in mappak:
        print(f"  {os.path.basename(mappa)}")
        n, h = egy_futas(mappa)
        napok.append(n)
        hibak.extend(h)
    napok = pd.DataFrame(napok)
    hibak = pd.DataFrame(hibak)
    napok.to_csv(f"{KIMENET}/napok.csv", index=False)
    hibak.to_csv(f"{KIMENET}/hibak.csv", index=False)

    # --- összesítés szabályonként ---
    sorok = []
    for szabaly, n in napok.groupby("szabaly"):
        h = hibak[hibak.szabaly == szabaly]
        bi = h.beavatkozasi_ido_s.dropna()
        vi = h.visszateresi_ido_s.dropna()
        sorok.append({
            "szabaly": szabaly, "futasok": len(n), "hibak": len(h),
            "tartalek_bekapcsolt_%": round(100 * h.tartalek_bekapcsolt.mean(), 1),
            "atlepte_a_8C_ot_%": round(100 * h.atlepte_a_8C_ot.mean(), 1),
            "beavatkozasi_ido_atlag_s": round(bi.mean(), 1) if len(bi) else None,
            "beavatkozasi_ido_max_s": int(bi.max()) if len(bi) else None,
            "visszateresi_ido_atlag_s": round(vi.mean(), 1) if len(vi) else None,
            "visszateresi_ido_max_s": int(vi.max()) if len(vi) else None,
            "folosleges_beavatkozas_per_nap": round(n.folosleges_beavatkozas.mean(), 2),
            "savon_kivul_perc_per_nap": round(n.savon_kivul_perc.mean(), 1),
            "savon_kivul_perc_per_nap_beavatkozas_nelkul": round(n.savon_kivul_perc_beavatkozas_nelkul.mean(), 1),
        })
    tabla = pd.DataFrame(sorok)
    tabla.to_csv(f"{KIMENET}/osszesites.csv", index=False)
    print("\nZÁRT HURKOS EREDMÉNYEK")
    print(tabla.to_string(index=False))
    print("\nVerifikáció: az élő riasztások időpontjában az offline szabály is riasztott")
    print(napok[["seed", "szabaly", "offline_egyezes"]].to_string(index=False))

    # --- ábra: sávon kívül töltött idő ---
    fig, ax = plt.subplots(figsize=(7, 4.5))
    cimkek = ["beavatkozás nélkül"] + [f"beavatkozással\n({s})" for s in tabla.szabaly]
    ertekek = [tabla.savon_kivul_perc_per_nap_beavatkozas_nelkul.iloc[0]] + list(tabla.savon_kivul_perc_per_nap)
    ax.bar(cimkek, ertekek, color=["#999999", "#c0504d", "#4f81bd"][:len(ertekek)])
    for i, v in enumerate(ertekek):
        ax.annotate(f"{v:.1f}", (i, v), ha="center", textcoords="offset points", xytext=(0, 3))
    ax.set_ylabel("perc / nap")
    ax.set_title("A termék 8 °C felett töltött ideje naponta\n(ugyanazokon a napokon)")
    fig.tight_layout()
    fig.savefig(f"{KIMENET}/savon_kivul.png", dpi=130)
    print(f"\nEredmények mentve: {KIMENET}/")
