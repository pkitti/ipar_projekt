# ================================================================
#  RIASZTÁS-ÁBRA  (útmutató 12.4)
#  Egy futás után kirajzolja a négy hűtőt a riasztásokkal együtt:
#    - szürke pontok: mért hőmérséklet, fekete vonal: termék
#    - piros háttér: kompresszorhiba, zöld háttér: a tartalék be van kapcsolva
#    - piros függőleges vonal: riasztás kezdete
#    - zöld szaggatott vonal: tartalék kikapcsolása (tartalek_ki)
#  Ezzel szemmel ellenőrizhető, hogy a riasztások és a beavatkozások
#  ott vannak-e, ahol lenniük kell.
#
#  Indítás (a futás és a felügyelő leállítása után):  python riasztas_abra.py
# ================================================================

import matplotlib.pyplot as plt
import pandas as pd

meresek = pd.read_csv("logs/meresek.csv")
riasztasok = pd.read_csv("logs/riasztasok.csv")
meresek["ora"] = meresek["ido_s"] / 3600
riasztasok["ora"] = riasztasok["ido_s"] / 3600
szabaly = riasztasok["szabaly"].iloc[0] if len(riasztasok) else "?"

fig, tengelyek = plt.subplots(4, 1, figsize=(14, 12), sharex=True)

for szam, ax in enumerate(tengelyek, start=1):
    h = meresek[meresek["huto"] == szam]
    r = riasztasok[riasztasok["huto"] == szam]

    ax.fill_between(h["ora"], 0, 20, where=h["kompresszor_hibas"] == 1, color="red", alpha=0.1)
    ax.fill_between(h["ora"], 0, 20, where=h["tartalek"] == 1, color="green", alpha=0.15)

    ax.plot(h["ora"], h["mert_C"], ".", color="grey", markersize=1, label="mért")
    ax.plot(h["ora"], h["termek_C"], color="black", linewidth=1.2, label="termék")
    ax.axhline(8, color="red", linestyle="--", linewidth=0.8)

    for ora in r[r["esemeny"] == "riasztas_kezdete"]["ora"]:
        ax.axvline(ora, color="red", linewidth=1.2)
    ki = r[(r["esemeny"] == "parancs_kuldve") & (r["ertek"] == "tartalek_ki")]
    for ora in ki["ora"]:
        ax.axvline(ora, color="green", linestyle="--", linewidth=1.2)

    db = (r["esemeny"] == "riasztas_kezdete").sum()
    ax.set_ylabel(f"{szam}. hűtő (°C)\n{db} riasztás")
    ax.set_ylim(2, 17)
    ax.grid(alpha=0.3)

# Jelmagyarázat a függőleges vonalakhoz is
tengelyek[0].plot([], [], color="red", label="riasztás kezdete")
tengelyek[0].plot([], [], color="green", linestyle="--", label="tartalék kikapcsolása")
tengelyek[0].legend(loc="upper left", ncol=4)
tengelyek[-1].set_xlabel("idő (óra)")
fig.suptitle(f"Riasztások és beavatkozások – szabály: {szabaly}")
fig.tight_layout()
fig.savefig("logs/riasztas_abra.png", dpi=120)
print("Ábra mentve: logs/riasztas_abra.png")
