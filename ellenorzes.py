# ================================================================
#  ELLENŐRZÉS: működött-e helyesen a zárt hurok?
#
#  Egy futás után (szimulátor + felügyelő) a három naplóból ellenőrzi:
#    1. Minden parancsra jött-e nyugta (30 s-on belül)?
#    2. Minden valódi hibára (kompresszorhiba) jött-e riasztás?
#    3. Mennyire melegedett a termék a hibák alatt?
#    4. Nem ragadt-e be a tartalék hiba nélkül?
#    5. Hány riasztás volt valódi és hány téves?
#
#  Indítás (a futás és a felügyelő leállítása után):
#    python ellenorzes.py
# ================================================================

import pandas as pd

NYUGTA_HATARIDO_S = 30      # ennyi időn belül kell nyugtának jönnie
BERAGADAS_PERC = 20         # hiba nélkül ennél tovább bekapcsolt tartalék = beragadt

meresek = pd.read_csv("logs/meresek.csv")
esemenyek = pd.read_csv("logs/esemenyek.csv")
riasztasok = pd.read_csv("logs/riasztasok.csv")

hibak_szama = 0             # összesen hány ellenőrzés bukott el


def eredmeny(rendben, szoveg):
    global hibak_szama
    if not rendben:
        hibak_szama += 1
    print(("  [OK]    " if rendben else "  [HIBA]  ") + szoveg)


def perc(mp):
    return f"{mp / 60:.1f} perc"


def ora_perc(mp):
    mp = int(mp)
    return f"{mp // 3600:02d}:{mp % 3600 // 60:02d}"


# ----------------------------------------------------------------
# A valódi hibák időszakai a szimulátor eseménynaplójából
# ----------------------------------------------------------------
hiba_idoszakok = []         # (hűtő, kezdet, vég)
for _, kezd in esemenyek[esemenyek.esemeny == "kompresszorhiba_kezdete"].iterrows():
    javitas = esemenyek[(esemenyek.huto == kezd.huto) & (esemenyek.esemeny == "kompresszor_javitva")
                        & (esemenyek.ido_s > kezd.ido_s)]
    veg = javitas.ido_s.min() if len(javitas) else meresek.ido_s.max()
    hiba_idoszakok.append((kezd.huto, kezd.ido_s, veg))


def hiba_alatt(huto, ido):
    return any(h == huto and k <= ido <= v for h, k, v in hiba_idoszakok)


# ----------------------------------------------------------------
print("\n1. Parancsok és nyugták")
# ----------------------------------------------------------------
parancsok = riasztasok[riasztasok.esemeny == "parancs_kuldve"]
nyugtak = riasztasok[riasztasok.esemeny == "nyugta_jott"]
hianyzo = 0
kesesek = []
for _, p in parancsok.iterrows():
    vart = "tartalek=1" if p.ertek == "tartalek_be" else "tartalek=0"
    jo = nyugtak[(nyugtak.huto == p.huto) & (nyugtak.ido_s >= p.ido_s)
                 & (nyugtak.ertek.str.startswith(vart))]
    if len(jo) == 0 or jo.ido_s.min() - p.ido_s > NYUGTA_HATARIDO_S:
        hianyzo += 1
    else:
        kesesek.append(jo.ido_s.min() - p.ido_s)
eredmeny(hianyzo == 0, f"{len(parancsok)} parancs, ebből {hianyzo} kapott késve vagy nem kapott nyugtát")
if kesesek:
    print(f"          a nyugta késése: átlag {sum(kesesek) / len(kesesek):.1f} s, legfeljebb {max(kesesek)} s")

# ----------------------------------------------------------------
print("\n2–3. Valódi hibák")
# ----------------------------------------------------------------
if not hiba_idoszakok:
    print("  Ebben a futásban nem volt kompresszorhiba.")
kezdetek = riasztasok[riasztasok.esemeny == "riasztas_kezdete"]
for huto, kezdet, veg in hiba_idoszakok:
    print(f"  {huto}. hűtő, hiba {ora_perc(kezdet)} – {ora_perc(veg)}")
    alatta = kezdetek[(kezdetek.huto == huto) & (kezdetek.ido_s >= kezdet) & (kezdetek.ido_s <= veg)]
    eredmeny(len(alatta) > 0, f"riasztás a hiba alatt: {len(alatta)} db")

    d = meresek[(meresek.huto == huto) & (meresek.ido_s >= kezdet) & (meresek.ido_s <= veg)]
    felett = d[d.termek_C > 8.0]
    if len(alatta) > 0:
        if len(felett) > 0:
            atlepes = felett.ido_s.min()
            keses = alatta.ido_s.min() - atlepes
            if keses >= 0:
                print(f"          első riasztás {keses:.0f} s-mal a termék 8 °C-os átlépése után")
            else:
                print(f"          az első riasztás {-keses:.0f} s-mal MEGELŐZTE a termék 8 °C-os átlépését"
                      " (negatív késés, pl. egy hiba alatti ajtónyitás miatt)")
        else:
            print("          a termék nem lépte át a 8 °C-ot (a riasztás és a tartalék időben jött)")
    print(f"          a termék legmagasabb hőmérséklete: {d.termek_C.max():.2f} °C, "
          f"8 °C felett összesen: {perc(len(felett) * 5)}")

# ----------------------------------------------------------------
print("\n4. Beragadt-e a tartalék hiba nélkül?")
# ----------------------------------------------------------------
beragadt = []
for huto in sorted(meresek.huto.unique()):
    d = meresek[meresek.huto == huto].reset_index(drop=True)
    kezdet = None
    for i, sor in d.iterrows():
        bent = sor.tartalek == 1 and not hiba_alatt(huto, sor.ido_s)
        if bent and kezdet is None:
            kezdet = sor.ido_s
        if (not bent or i == len(d) - 1) and kezdet is not None:
            hossz = sor.ido_s - kezdet
            if hossz > BERAGADAS_PERC * 60 and i < len(d) - 1:
                beragadt.append((huto, kezdet, hossz))
            kezdet = None
eredmeny(len(beragadt) == 0,
         f"hiba nélkül {BERAGADAS_PERC} percnél tovább bekapcsolt tartalék: {len(beragadt)} eset")
for huto, kezdet, hossz in beragadt:
    print(f"          {huto}. hűtő, {ora_perc(kezdet)}-tól, {perc(hossz)}")

# ----------------------------------------------------------------
print("\n5. Riasztások összesítése")
# ----------------------------------------------------------------
valodi = sum(hiba_alatt(r.huto, r.ido_s) for _, r in kezdetek.iterrows())
teves = len(kezdetek) - valodi
print(f"  szabály: {riasztasok.szabaly.iloc[0] if len(riasztasok) else '-'}")
print(f"  összes riasztás: {len(kezdetek)}, valódi (hiba alatt): {valodi}, téves: {teves}")
print(f"  fölösleges beavatkozás (tartalék bekapcsolása hiba nélkül): {teves}")

eszk = riasztasok[riasztasok.esemeny == "hatas_nem_igazolt"]
print(f"  eszkaláció (a beavatkozás nem hatott): {len(eszk)}")

print("\n" + ("MINDEN ELLENŐRZÉS RENDBEN." if hibak_szama == 0
              else f"{hibak_szama} ELLENŐRZÉS NEM SIKERÜLT – nézd meg a fenti [HIBA] sorokat."))