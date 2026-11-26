# ================================================================
#  FELÜGYELŐ SZOLGÁLTATÁS  (3–5. lépés)
#
#  Mit csinál?
#    - feliratkozik a négy hűtő méréseire (labor/huto/+/homerseklet),
#    - minden hűtőre lefuttatja a választott riasztási szabályt,
#    - riasztáskor bekapcsolja a tartalék hűtőegységet (tartalek_be),
#    - ellenőrzi, hogy a beavatkozás hatott-e (csökken-e a hőmérséklet),
#    - ha a hőmérséklet tartósan visszatért a sávba, kikapcsolja
#      a tartalékot (tartalek_ki), hogy ne maradjon fölöslegesen bekapcsolva,
#    - mindent a logs/riasztasok.csv fájlba naplóz.
#
#  Hűtőnként egy állapotgép fut (lásd az útmutató 10.1. fejezetét):
#
#    NORMAL ──(a szabály riaszt)──> RIASZT ──(nyugta jött)──> BEAVATKOZVA
#    BEAVATKOZVA ──(a hőmérséklet csökken)──> HATAS_IGAZOLVA
#    BEAVATKOZVA ──(10 perc alatt sem csökken)──> ESZKALACIO
#    HATAS_IGAZOLVA / ESZKALACIO ──(10 percig a sávban)──> tartalek_ki, NORMAL
#    bármelyik állapot ──(a karbantartó javítást jelez)──> NORMAL
#
#  Indítás (a broker után, a szimulátor ELŐTT):
#    python felugyelo.py                  -> fix 8 °C-os szabály
#    python felugyelo.py mozgoatlag       -> mozgóátlagos szabály
#    python felugyelo.py egymast_koveto   -> N egymást követő mérés
#  Leállítás: Ctrl+C
# ================================================================

import csv
import json
import os
import sys
from collections import deque

import paho.mqtt.client as mqtt

from szabalyok import EgymastKoveto, FixKuszob, MozgoAtlag


# ----------------------------------------------------------------
# 1. PARAMÉTEREK
# ----------------------------------------------------------------

BROKER = "localhost"
PORT = 1883
HUTOK = [1, 2, 3, 4]

# A riasztási szabályok paraméterei
KUSZOB = 8.0             # °C
ABLAK = 24               # mozgóátlag ablakmérete (24 mérés = 2 perc)
N_EGYMAS_UTAN = 24       # ennyi egymást követő magas mérés kell (2 perc)
MAX_UJRAKULDES = 5       # ennyi sikertelen újraküldés után eszkalál

# A beavatkozás és a hatásellenőrzés paraméterei (szimulált időben)
SAV_ALSO = 2.0           # °C, a megengedett sáv alja
SAV_FELSO = 8.0          # °C, a megengedett sáv teteje
TREND_ABLAK = 24         # a hatásellenőrzés ennyi mérés átlagát nézi (2 perc)
NYUGTA_VARAS_S = 30      # ha ennyi ideig nincs nyugta, újraküldjük a parancsot
HATAS_CSOKKENES_C = 0.2  # ennyivel kell csökkennie az átlagnak, hogy "hatott"
HATAS_HATARIDO_S = 600   # ennyi idő alatt kell a csökkenésnek bekövetkeznie (10 perc)
SAVBAN_KIKAPCS_S = 600   # ennyi ideig kell a sávban lennie a tartalék kikapcsolásához (10 perc)

NAPLO = "logs/riasztasok.csv"


# ----------------------------------------------------------------
# 2. A SZABÁLY KIVÁLASZTÁSA ÉS A HŰTŐK ÁLLAPOTA
# ----------------------------------------------------------------

def uj_szabaly(nev):
    """Egy új szabálypéldányt ad vissza a név alapján."""
    if nev == "fix":
        return FixKuszob(KUSZOB)
    if nev == "mozgoatlag":
        return MozgoAtlag(KUSZOB, ABLAK)
    if nev == "egymast_koveto":
        return EgymastKoveto(KUSZOB, N_EGYMAS_UTAN)
    raise ValueError(f"Ismeretlen szabály: {nev} (fix / mozgoatlag / egymast_koveto)")


SZABALY_NEV = sys.argv[1] if len(sys.argv) > 1 else "fix"


def uj_huto_allapot():
    """Egy hűtő felügyeleti állapota. Minden hűtőnek saját példánya van."""
    return {
        "szabaly": uj_szabaly(SZABALY_NEV),
        "allapot": "NORMAL",            # az állapotgép aktuális állapota
        "trend": deque(maxlen=TREND_ABLAK),   # az utolsó mérések a hatásellenőrzéshez
        "simitott": None,               # az utolsó mérések átlaga
        "riasztas_ido": None,           # mikor kezdődött a riasztás
        "parancs_ido": None,            # mikor küldtük az utolsó parancsot
        "ref_atlag": None,              # az átlag a beavatkozás pillanatában
        "ref_ido": None,                # a beavatkozás (nyugta) ideje
        "savban_ota": None,             # mióta van a sávban (None = nincs a sávban)
        "ujrakuldes": 0,                # hányszor küldtük újra a parancsot nyugta nélkül
    }


hutok = {h: uj_huto_allapot() for h in HUTOK}


# ----------------------------------------------------------------
# 3. NAPLÓZÁS
#    Minden sort azonnal kiírunk (flush), hogy Ctrl+C után se vesszen el semmi.
# ----------------------------------------------------------------

def ora_perc(mp):
    mp = int(mp)
    return f"{mp // 3600:02d}:{mp % 3600 // 60:02d}:{mp % 60:02d}"


os.makedirs("logs", exist_ok=True)
naplo_fajl = open(NAPLO, "w", newline="", encoding="utf-8")
naplo_iro = csv.writer(naplo_fajl)
naplo_iro.writerow(["szabaly", "huto", "ido_s", "ido", "esemeny", "ertek"])


def naploz(ido, huto, esemeny, ertek=""):
    naplo_iro.writerow([SZABALY_NEV, huto, ido, ora_perc(ido), esemeny, ertek])
    naplo_fajl.flush()
    print(f"  {ora_perc(ido)}  {huto}. hűtő  {esemeny}  {ertek}")


# ----------------------------------------------------------------
# 4. KÜLDÉS: parancs, riasztás, állapotváltás
# ----------------------------------------------------------------

def parancs_kuldes(kliens, h, t, parancs):
    kliens.publish(f"labor/huto/{h}/parancs",
                   json.dumps({"parancs": parancs, "ido_s": t}), qos=1)
    hutok[h]["parancs_ido"] = t
    naploz(t, h, "parancs_kuldve", parancs)


def riasztas_kuldes(kliens, h, t, allapot):
    kliens.publish(f"labor/huto/{h}/riasztas",
                   json.dumps({"allapot": allapot, "szabaly": SZABALY_NEV, "ido_s": t}), qos=1)


def allapot_valtas(h, t, uj):
    regi = hutok[h]["allapot"]
    hutok[h]["allapot"] = uj
    naploz(t, h, "allapot", f"{regi} -> {uj}")


def vissza_normalba(kliens, h, t):
    """Riasztás vége: vissza NORMAL állapotba."""
    naploz(t, h, "riasztas_vege")
    riasztas_kuldes(kliens, h, t, "normal")
    allapot_valtas(h, t, "NORMAL")


# ----------------------------------------------------------------
# 5. A MÉRÉSEK FELDOLGOZÁSA: az állapotgép
# ----------------------------------------------------------------

def meres_feldolgozasa(kliens, adat):
    h = adat["huto"]
    t = adat["ido_s"]
    ertek = adat["homerseklet_C"]
    a = hutok[h]

    # Óránként egy jelzés, hogy a mérések megérkeznek
    if h == 1 and t % 3600 == 0:
        print(f"  {ora_perc(t)}  mérések érkeznek")

    # A szabályt és az átlagot MINDEN mérésnél frissítjük, hogy legyen előzményük
    most_riaszt = a["szabaly"].frissit(ertek)
    a["trend"].append(ertek)
    a["simitott"] = sum(a["trend"]) / len(a["trend"])
    savban = SAV_ALSO <= a["simitott"] <= SAV_FELSO

    # --- NORMAL: figyelünk, új riasztásnál beavatkozunk ---
    if a["allapot"] == "NORMAL":
        if most_riaszt:
            a["riasztas_ido"] = t
            naploz(t, h, "riasztas_kezdete", ertek)
            riasztas_kuldes(kliens, h, t, "riaszt")
            a["ujrakuldes"] = 0
            parancs_kuldes(kliens, h, t, "tartalek_be")
            allapot_valtas(h, t, "RIASZT")

    # --- RIASZT: várjuk a nyugtát; ha nem jön, újraküldjük, de csak néhányszor ---
    elif a["allapot"] == "RIASZT":
        if t - a["parancs_ido"] >= NYUGTA_VARAS_S:
            a["ujrakuldes"] += 1
            if a["ujrakuldes"] > MAX_UJRAKULDES:
                naploz(t, h, "beavatkozo_nem_elerheto", "emberi beavatkozás kell")
                a["savban_ota"] = None
                allapot_valtas(h, t, "ESZKALACIO")
            else:
                naploz(t, h, "nincs_nyugta", f"{a['ujrakuldes']}. újraküldés")
                parancs_kuldes(kliens, h, t, "tartalek_be")

    # --- BEAVATKOZVA: csökken-e a hőmérséklet? ---
    elif a["allapot"] == "BEAVATKOZVA":
        if a["simitott"] <= a["ref_atlag"] - HATAS_CSOKKENES_C:
            naploz(t, h, "hatas_igazolva", f"{a['ref_atlag']:.2f} -> {a['simitott']:.2f} °C")
            a["savban_ota"] = None
            allapot_valtas(h, t, "HATAS_IGAZOLVA")
        elif t - a["ref_ido"] >= HATAS_HATARIDO_S:
            naploz(t, h, "hatas_nem_igazolt", "emberi beavatkozás kell")
            a["savban_ota"] = None
            allapot_valtas(h, t, "ESZKALACIO")

    # --- HATAS_IGAZOLVA / ESZKALACIO: várjuk, hogy tartósan a sávban legyen ---
    elif a["allapot"] in ("HATAS_IGAZOLVA", "ESZKALACIO"):
        if not savban:
            a["savban_ota"] = None
        elif a["savban_ota"] is None:
            a["savban_ota"] = t
            naploz(t, h, "savba_visszatert", f"{t - a['riasztas_ido']} s a riasztás óta")
        elif t - a["savban_ota"] >= SAVBAN_KIKAPCS_S:
            # A hőmérséklet tartósan rendben: a tartalékot kikapcsoljuk,
            # hogy ne maradjon fölöslegesen bekapcsolva (pl. téves riasztás után).
            # Ha a hiba valódi és még tart, a hőmérséklet újra emelkedni kezd,
            # és a szabály újra riaszt.
            parancs_kuldes(kliens, h, t, "tartalek_ki")
            vissza_normalba(kliens, h, t)


# ----------------------------------------------------------------
# 6. A SZIMULÁTOR ÁLLAPOTÜZENETEI: nyugta és javítás
# ----------------------------------------------------------------

def allapot_jott(kliens, adat):
    h = adat["huto"]
    t = adat["ido_s"]
    a = hutok[h]
    naploz(t, h, "nyugta_jott", f"tartalek={adat['tartalek']} ({adat.get('ok', '')})")

    # A tartalék bekapcsolt: innen figyeljük a hatást
    if adat["tartalek"] == 1 and a["allapot"] == "RIASZT":
        a["ref_atlag"] = a["simitott"]
        a["ref_ido"] = t
        allapot_valtas(h, t, "BEAVATKOZVA")

    # A karbantartó megjavította a kompresszort: minden visszaáll alaphelyzetbe
    if adat.get("ok") == "javitas":
        a["szabaly"] = uj_szabaly(SZABALY_NEV)   # a szabály előzménye is újraindul
        if a["allapot"] != "NORMAL":
            vissza_normalba(kliens, h, t)


# ----------------------------------------------------------------
# 7. MQTT-KAPCSOLAT ÉS FŐPROGRAM
# ----------------------------------------------------------------

def csatlakozott(kliens, userdata, flags, reason_code, properties):
    # A feliratkozás itt van, így újracsatlakozás után is megtörténik
    kliens.subscribe("labor/huto/+/homerseklet", qos=1)
    kliens.subscribe("labor/huto/+/allapot", qos=1)
    print(f"Felügyelő csatlakozott, szabály: {SZABALY_NEV}. Leállítás: Ctrl+C")


def uzenet_jott(kliens, userdata, msg):
    adat = json.loads(msg.payload)
    if msg.topic.endswith("/homerseklet"):
        meres_feldolgozasa(kliens, adat)
    elif msg.topic.endswith("/allapot"):
        allapot_jott(kliens, adat)


if __name__ == "__main__":
    kliens = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="felugyelo")
    kliens.on_connect = csatlakozott
    kliens.on_message = uzenet_jott
    kliens.connect(BROKER, PORT)
    try:
        kliens.loop_forever()               # itt vár és dolgozza fel az üzeneteket
    except KeyboardInterrupt:
        print("Felügyelő leállítva.")
    finally:
        kliens.disconnect()
        naplo_fajl.close()