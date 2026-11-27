# ================================================================
#  KÍSÉRLETEK ÉS KIÉRTÉKELÉS – offline, nyílt hurok  (útmutató 14. fejezet)
#
#  Mit csinál?
#    1. Sok seedre (alapból 40) lefuttatja a szimulátor hőmodelljét
#       a "veletlen" forgatókönyvvel (1–2 véletlen kompresszorhiba naponta),
#       MQTT és broker NÉLKÜL, beavatkozás nélkül (nyílt hurok).
#    2. Ugyanazokra a mért adatokra lefuttatja az összes vizsgált szabályt
#       (párosított összehasonlítás: minden szabály ugyanazt a napot "látja").
#    3. Kiszámolja a 14.2. fejezet mérőszámait (téves riasztás, észlelési arány,
#       riasztási késés a 8 °C-os átlépéstől és a hiba kezdetétől).
#    4. Ábrák: összehasonlítás, a késések dobozábrája, egy jellemző hiba
#       idősora, érzékenységvizsgálat (átváltás). Ha telepítve van a scipy,
#       párosított Wilcoxon-próbát is számol.
#
#  Miért nyílt hurokban? A riasztási késést a termék 8 °C-os átlépéséhez mérjük.
#  Zárt hurokban a tartalék ezt megakadályozhatja, akkor a késés nem értelmezhető.
#  A beavatkozás hatását (zárt hurok) a futtato.py + zart_hurok.py méri.
#
#  Indítás (broker nem kell):   python kiertekeles.py
#  Eredmények:  eredmenyek/kiserlet/
# ================================================================

import copy
import os
import random

import matplotlib.pyplot as plt
import pandas as pd

import szimulator as sim
from szabalyok import EgymastKoveto, FixKuszob, MozgoAtlag

SEEDEK = range(1, 41)            # 40 szimulált nap
KUSZOB = 8.0
VEGE_VARAKOZAS = 12              # ugyanaz, mint a felügyelőben (1 perc)
KIMENET = "eredmenyek/kiserlet"

# Az összehasonlított szabályok (név -> függvény, ami új példányt ad)
SZABALYOK = {
    "fix":               lambda: FixKuszob(KUSZOB),
    "mozgoatlag_24":     lambda: MozgoAtlag(KUSZOB, 24),
    "mozgoatlag_48":     lambda: MozgoAtlag(KUSZOB, 48),
    "egymast_koveto_24": lambda: EgymastKoveto(KUSZOB, 24),
}
SZINEK = ["#c0504d", "#4f81bd", "#1f3d7a", "#9bbb59"]

# Érzékenységvizsgálat: ezekkel az ablakméretekkel / N értékekkel is lefut
ABLAKOK = [6, 12, 18, 24, 36, 48, 72]

KEZDO_HUTOK = copy.deepcopy(sim.hutok)   # a hűtők kezdőállapota a szimulátorból
HUTOK_SZAMA = len(KEZDO_HUTOK)


# ----------------------------------------------------------------
# 1. Egy szimulált nap lefuttatása (MQTT nélkül)
# ----------------------------------------------------------------

def egy_nap(seed):
    """Lefuttat egy napot, és visszaadja a méréseket és a valódi hibákat."""
    sim.hutok = copy.deepcopy(KEZDO_HUTOK)
    sim.esemenyek.clear()
    sim.forgatokonyv_beallitasa("veletlen", seed)
    random.seed(seed)

    sorok = []
    for ido in range(0, sim.IDOTARTAM_ORA * 3600, sim.LEPES):
        sorok.extend(sim.egy_lepes(ido))
    meresek = pd.DataFrame(sorok)
    return meresek, hibak_a_meresekbol(meresek)


def hibak_a_meresekbol(meresek):
    """A valódi hibák: azok az időszakok, amikor a kompresszor ténylegesen hibás volt
    (így az esetleg átfedő véletlen hibák is egy hibának számítanak), és a termék
    első 8 °C-os átlépése a hiba alatt."""
    hibak = []
    for huto, d in meresek.groupby("huto"):
        hibas = d.kompresszor_hibas.values
        idok = d.ido_s.values
        kezdet = None
        for i in range(len(d)):
            if hibas[i] and kezdet is None:
                kezdet = idok[i]
            if kezdet is not None and (not hibas[i] or i == len(d) - 1):
                veg = idok[i]
                szakasz = d[(d.ido_s >= kezdet) & (d.ido_s <= veg)]
                felett = szakasz[szakasz.termek_C > KUSZOB]
                atlepes = int(felett.ido_s.min()) if len(felett) else None
                hibak.append({"huto": int(huto), "kezdet": int(kezdet), "veg": int(veg), "atlepes": atlepes})
                kezdet = None
    return hibak


# ----------------------------------------------------------------
# 2. Egy szabály lefuttatása a mért adatokon -> riasztási epizódok
# ----------------------------------------------------------------

def riasztasok(meresek, uj_szabaly):
    """A felügyelővel azonos logika: riasztás kezdete a felfutó élnél,
    vége VEGE_VARAKOZAS nem-riasztó mérés után. Visszaadja a kezdetek listáját."""
    kezdetek = []
    for huto, d in meresek.groupby("huto"):
        szabaly = uj_szabaly()
        riaszt, nem_db = False, 0
        for ido, ertek in zip(d.ido_s, d.mert_C):
            most = szabaly.frissit(ertek)
            if most and not riaszt:
                riaszt = True
                kezdetek.append((int(huto), int(ido)))
            if most:
                nem_db = 0
            else:
                nem_db += 1
                if riaszt and nem_db >= VEGE_VARAKOZAS:
                    riaszt = False
    return kezdetek


def kiertekel(kezdetek, hibak, seed=None, szabaly=None):
    """Mérőszámok egy napra és egy szabályra (definíciók: 14.2. fejezet).
    Visszaad egy napi összesítőt és hibánként egy sort."""
    def hiba_alatt(huto, ido):
        return any(h["huto"] == huto and h["kezdet"] <= ido <= h["veg"] for h in hibak)

    teves = sum(not hiba_alatt(h, t) for h, t in kezdetek)
    hiba_sorok = []
    for h in hibak:
        alatta = [t for hu, t in kezdetek if hu == h["huto"] and h["kezdet"] <= t <= h["veg"]]
        elso = min(alatta) if alatta else None
        hiba_sorok.append({
            "seed": seed, "szabaly": szabaly, "huto": h["huto"],
            "hiba_kezdete_s": h["kezdet"], "atlepes_s": h["atlepes"],
            "eszlelve": elso is not None,
            # Riasztási késés a termék 8 °C-os átlépésétől (negatív: megelőzte az átlépést)
            "keses_atlepestol_s": (elso - h["atlepes"]) if (elso is not None and h["atlepes"] is not None) else None,
            # Kiegészítésként: késés a hiba kezdetétől
            "keses_hibatol_s": (elso - h["kezdet"]) if elso is not None else None,
        })
    nap = {"seed": seed, "szabaly": szabaly, "riasztas": len(kezdetek), "teves": teves,
           "valodi": len(kezdetek) - teves, "hibak": len(hibak),
           "eszlelt": sum(r["eszlelve"] for r in hiba_sorok)}
    return nap, hiba_sorok


# ----------------------------------------------------------------
# 3. Összesítés: átlag, szórás, minimum, maximum
# ----------------------------------------------------------------

def osszesit(nev, napok_df, hibak_df):
    k = hibak_df["keses_atlepestol_s"].dropna()
    kh = hibak_df["keses_hibatol_s"].dropna()
    osszes_riasztas = napok_df.riasztas.sum()
    return {
        "szabaly": nev,
        "napok": len(napok_df),
        "hibak": int(napok_df.hibak.sum()),
        "eszlelesi_arany_%": round(100 * napok_df.eszlelt.sum() / napok_df.hibak.sum(), 1),
        "teves_per_nap": round(napok_df.teves.mean(), 2),
        "teves_per_huto_per_nap": round(napok_df.teves.mean() / HUTOK_SZAMA, 2),
        "teves_az_osszes_riasztasbol_%": round(100 * napok_df.teves.sum() / osszes_riasztas, 1) if osszes_riasztas else None,
        "keses_atlag_s": round(k.mean(), 1) if len(k) else None,
        "keses_szoras_s": round(k.std(), 1) if len(k) > 1 else None,
        "keses_min_s": int(k.min()) if len(k) else None,
        "keses_max_s": int(k.max()) if len(k) else None,
        "negativ_keses_db": int((k < 0).sum()),
        "keses_hibatol_atlag_s": round(kh.mean(), 1) if len(kh) else None,
        "keses_hibatol_max_s": int(kh.max()) if len(kh) else None,
    }


def szabaly_futtatasa(nev, uj, napok):
    napi, hibas = [], []
    for seed, meresek, hibak in napok:
        n, h = kiertekel(riasztasok(meresek, uj), hibak, seed, nev)
        napi.append(n)
        hibas.extend(h)
    return pd.DataFrame(napi), pd.DataFrame(hibas)


# ----------------------------------------------------------------
# 4. A kísérlet
# ----------------------------------------------------------------

if __name__ == "__main__":
    os.makedirs(KIMENET, exist_ok=True)

    print(f"{len(SEEDEK)} szimulált nap futtatása...")
    napok = [(seed, *egy_nap(seed)) for seed in SEEDEK]
    print("  kész.")

    # --- A szabályok összehasonlítása ---
    osszes, napi_tablak, hiba_tablak = [], [], []
    for nev, uj in SZABALYOK.items():
        napi, hibas = szabaly_futtatasa(nev, uj, napok)
        napi_tablak.append(napi)
        hiba_tablak.append(hibas)
        osszes.append(osszesit(nev, napi, hibas))

    pd.concat(napi_tablak).to_csv(f"{KIMENET}/napok_reszletesen.csv", index=False)
    hibak_mind = pd.concat(hiba_tablak)
    hibak_mind.to_csv(f"{KIMENET}/hibak_reszletesen.csv", index=False)
    tabla = pd.DataFrame(osszes)
    tabla.to_csv(f"{KIMENET}/osszehasonlitas.csv", index=False)
    print("\nA SZABÁLYOK ÖSSZEHASONLÍTÁSA (a késések a termék 8 °C-os átlépésétől, s)")
    print(tabla.to_string(index=False))

    # --- Párosított statisztikai próba (ha van scipy) ---
    try:
        from scipy.stats import wilcoxon
        sorok = []
        parok = [("fix", "mozgoatlag_48"), ("mozgoatlag_24", "mozgoatlag_48"),
                 ("mozgoatlag_48", "egymast_koveto_24")]
        napi_mind = pd.concat(napi_tablak)
        for a, b in parok:
            # téves riasztások naponta: ugyanazon a napon párosítva
            ta = napi_mind[napi_mind.szabaly == a].sort_values("seed").teves.values
            tb = napi_mind[napi_mind.szabaly == b].sort_values("seed").teves.values
            p_teves = wilcoxon(ta, tb).pvalue
            # késés: ugyanazon a hibán párosítva
            ka = hibak_mind[hibak_mind.szabaly == a].reset_index(drop=True).keses_atlepestol_s
            kb = hibak_mind[hibak_mind.szabaly == b].reset_index(drop=True).keses_atlepestol_s
            jo = ka.notna() & kb.notna()
            p_keses = wilcoxon(ka[jo], kb[jo]).pvalue
            sorok.append({"A": a, "B": b, "p_teves_riasztas": f"{p_teves:.2g}", "p_keses": f"{p_keses:.2g}"})
        stat = pd.DataFrame(sorok)
        stat.to_csv(f"{KIMENET}/wilcoxon.csv", index=False)
        print("\nPárosított Wilcoxon-próba (p < 0,05: a különbség szignifikáns)")
        print(stat.to_string(index=False))
    except ImportError:
        print("\n(A scipy nincs telepítve, a Wilcoxon-próba kimarad: pip install scipy)")

    # --- Érzékenységvizsgálat ---
    print("\nÉrzékenységvizsgálat...")
    erz = []
    for tipus, osztaly in [("mozgoatlag", MozgoAtlag), ("egymast_koveto", EgymastKoveto)]:
        for a in ABLAKOK:
            napi, hibas = szabaly_futtatasa(tipus, lambda: osztaly(KUSZOB, a), napok)
            o = osszesit(tipus, napi, hibas)
            o["ablak"] = a
            erz.append(o)
    erz = pd.DataFrame(erz)
    erz.to_csv(f"{KIMENET}/erzekenyseg.csv", index=False)
    print(erz[["szabaly", "ablak", "teves_per_nap", "keses_atlag_s", "keses_max_s",
               "eszlelesi_arany_%"]].to_string(index=False))

    # --- Ábra 1: összehasonlítás (oszlopdiagram) ---
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.5))
    ax1.bar(tabla.szabaly, tabla.teves_per_nap, color=SZINEK)
    ax1.set_title("Téves riasztás naponta (4 hűtő)")
    ax1.set_ylabel("db / nap")
    ax2.bar(tabla.szabaly, tabla.keses_max_s, color=SZINEK)
    ax2.axhline(300, color="red", linestyle="--", label="5 perces követelmény")
    ax2.axhline(0, color="black", linewidth=0.8)
    ax2.set_title("Legrosszabb észlelési késés a termék 8 °C-os átlépésétől\n(negatív: a riasztás megelőzte az átlépést)")
    ax2.set_ylabel("s")
    ax2.legend()
    for ax in (ax1, ax2):
        ax.tick_params(axis="x", rotation=15)
    fig.suptitle(f"A riasztási szabályok összehasonlítása ({len(SEEDEK)} szimulált nap)")
    fig.tight_layout()
    fig.savefig(f"{KIMENET}/osszehasonlitas.png", dpi=130)

    # --- Ábra 2: a késések dobozábrája ---
    fig, ax = plt.subplots(figsize=(8, 4.5))
    adatok = [hibak_mind[hibak_mind.szabaly == n].keses_atlepestol_s.dropna() for n in SZABALYOK]
    ax.boxplot(adatok, tick_labels=list(SZABALYOK))
    ax.axhline(300, color="red", linestyle="--", label="5 perces követelmény")
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_ylabel("riasztási késés a 8 °C-os átlépéstől (s)")
    ax.set_title(f"A riasztási késés eloszlása ({len(SEEDEK)} nap, hibánként egy érték)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(f"{KIMENET}/keses_dobozabra.png", dpi=130)

    # --- Ábra 3: egy jellemző hiba idősora ---
    # Az első munkaidős hiba, amelynél a termék átlépte a 8 °C-ot
    pelda = None
    for seed, meresek, hibak in napok:
        for h in hibak:
            if h["atlepes"] is not None and 8 * 3600 <= h["kezdet"] <= 17 * 3600:
                pelda = (seed, meresek, h)
                break
        if pelda:
            break
    if pelda:
        seed, meresek, h = pelda
        d = meresek[(meresek.huto == h["huto"]) & (meresek.ido_s >= h["kezdet"] - 1800)
                    & (meresek.ido_s <= h["atlepes"] + 1800)]
        fig, ax = plt.subplots(figsize=(11, 4.5))
        ax.plot(d.ido_s / 3600, d.mert_C, ".", color="grey", markersize=2, label="mért (levegő, zajos)")
        ax.plot(d.ido_s / 3600, d.termek_C, color="black", label="termék (valódi)")
        ax.axhline(KUSZOB, color="red", linestyle="--", linewidth=0.8)
        ax.axvline(h["kezdet"] / 3600, color="red", alpha=0.4, linewidth=6, label="kompresszorhiba kezdete")
        for (nev, uj), szin in zip(SZABALYOK.items(), SZINEK):
            t = [t for hu, t in riasztasok(meresek, uj)
                 if hu == h["huto"] and h["kezdet"] <= t <= h["veg"]]
            if t:
                ax.axvline(min(t) / 3600, color=szin, linewidth=1.5, label=f"első riasztás: {nev}")
        ax.set_xlabel("idő (óra)")
        ax.set_ylabel("°C")
        ax.set_title(f"Egy jellemző hiba: seed {seed}, {h['huto']}. hűtő")
        ax.legend(fontsize=8, loc="upper left")
        ax.grid(alpha=0.3)
        fig.tight_layout()
        fig.savefig(f"{KIMENET}/pelda_idosor.png", dpi=130)

    # --- Ábra 4: átváltás (téves riasztás – késés) ---
    fig, ax = plt.subplots(figsize=(7, 5))
    for tipus, szin in [("mozgoatlag", "#4f81bd"), ("egymast_koveto", "#9bbb59")]:
        d = erz[erz.szabaly == tipus]
        ax.plot(d.keses_max_s, d.teves_per_nap, "o-", color=szin, label=tipus)
        for _, r in d.iterrows():
            ax.annotate(f"{int(r.ablak)}", (r.keses_max_s, r.teves_per_nap),
                        textcoords="offset points", xytext=(5, 5), fontsize=8)
    f = tabla[tabla.szabaly == "fix"].iloc[0]
    ax.scatter([f.keses_max_s], [f.teves_per_nap], color="#c0504d", s=60, label="fix", zorder=3)
    ax.axvline(300, color="red", linestyle="--", linewidth=1, label="5 perces követelmény")
    ax.set_xlabel("legrosszabb észlelési késés (s) a termék 8 °C-os átlépésétől")
    ax.set_ylabel("téves riasztás naponta")
    ax.set_title("Átváltás: téves riasztás – késés\n(a pontok mellett az ablakméret / N, mérésben)")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(f"{KIMENET}/atvaltas.png", dpi=130)

    print(f"\nEredmények mentve: {KIMENET}/")
