# ================================================================
#  ELLENŐRZŐ ÁBRA  (1. hét)
#  A simulator.py naplóiból kirajzolja a négy hűtő napját.
#
#  Indítás (előbb a simulator.py-t futtasd):  python ellenorzo_abra.py
# ================================================================

import matplotlib.pyplot as plt
import pandas as pd

meresek = pd.read_csv("logs/meresek.csv")
meresek["ora"] = meresek["ido_s"] / 3600       # másodperc -> óra

fig, tengelyek = plt.subplots(4, 1, figsize=(14, 12), sharex=True)

for szam, ax in enumerate(tengelyek, start=1):
    h = meresek[meresek["huto"] == szam]        # csak ennek a hűtőnek a sorai

    # Háttérszínek: piros = kompresszorhiba, narancs = nyitott ajtó, zöld = tartalék
    ax.fill_between(h["ora"], 0, 20, where=h["kompresszor_hibas"] == 1, color="red", alpha=0.1)
    ax.fill_between(h["ora"], 0, 20, where=h["ajto_nyitva"] == 1, color="orange", alpha=0.6)
    ax.fill_between(h["ora"], 0, 20, where=h["tartalek"] == 1, color="green", alpha=0.15)

    ax.plot(h["ora"], h["mert_C"], ".", color="grey", markersize=1, label="mért")
    ax.plot(h["ora"], h["levego_C"], color="tab:blue", linewidth=0.8, label="levegő (valódi)")
    ax.plot(h["ora"], h["termek_C"], color="black", linewidth=1.2, label="termék")
    ax.axhline(8, color="red", linestyle="--", label="8 °C határ")

    ax.set_ylabel(f"{szam}. hűtő (°C)")
    ax.set_ylim(2, 17)
    ax.grid(alpha=0.3)

tengelyek[0].legend(loc="upper left", ncol=4)
tengelyek[-1].set_xlabel("idő (óra)")
fig.suptitle("Laborhűtő-park – egy szimulált nap")
fig.tight_layout()
fig.savefig("logs/ellenorzo_abra.png", dpi=120)
print("Ábra mentve: logs/ellenorzo_abra.png")