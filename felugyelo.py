# ================================================================
#  FELÜGYELŐ SZOLGÁLTATÁS  (3. lépés)
#
#  Mit csinál?
#    - feliratkozik a négy hűtő méréseire (labor/huto/+/homerseklet),
#    - minden hűtőre lefuttatja a választott riasztási szabályt,
#    - új riasztáskor: naplóz, publikál a riasztás-topicra,
#      és tartalek_be parancsot küld a hűtőnek,
#    - fogadja a szimulátor nyugtáit (labor/huto/+/allapot),
#    - mindent a logs/riasztasok.csv fájlba naplóz.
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

import paho.mqtt.client as mqtt

from szabalyok import EgymastKoveto, FixKuszob, MozgoAtlag


# ----------------------------------------------------------------
# 1. PARAMÉTEREK
# ----------------------------------------------------------------

BROKER = "localhost"
PORT = 1883
HUTOK = [1, 2, 3, 4]

KUSZOB = 8.0           # °C
ABLAK = 24             # mozgóátlag ablakmérete (24 mérés = 2 perc)
N_EGYMAS_UTAN = 24     # ennyi egymást követő magas mérés kell (24 mérés = 2 perc)

# A riasztás végét csak akkor jelentjük, ha a szabály ennyi mérésen át
# folyamatosan "nem riaszt". Így a küszöb körül ingadozó jel nem okoz
# riasztás-vége-riasztás villogást. (12 mérés = 1 perc)
VEGE_VARAKOZAS = 12

NAPLO = "logs/riasztasok.csv"


# ----------------------------------------------------------------
# 2. A SZABÁLY KIVÁLASZTÁSA (parancssorból)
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

# Minden hűtőnek saját szabálypéldány és saját állapot kell
szabalyok = {h: uj_szabaly(SZABALY_NEV) for h in HUTOK}
riaszt = {h: False for h in HUTOK}          # éppen riasztásban van-e a hűtő
nem_riaszt_db = {h: 0 for h in HUTOK}       # hány mérés óta nem riaszt a szabály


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
naplo_iro.writerow(["szabaly", "huto", "ido_s", "ido", "esemeny", "ertek_C"])


def naploz(ido, huto, esemeny, ertek=""):
    naplo_iro.writerow([SZABALY_NEV, huto, ido, ora_perc(ido), esemeny, ertek])
    naplo_fajl.flush()
    print(f"  {ora_perc(ido)}  {huto}. hűtő  {esemeny}  {ertek}")


# ----------------------------------------------------------------
# 4. A MÉRÉSEK FELDOLGOZÁSA
# ----------------------------------------------------------------

def meres_feldolgozasa(kliens, adat):
    h = adat["huto"]
    t = adat["ido_s"]
    ertek = adat["homerseklet_C"]

    most_riaszt = szabalyok[h].frissit(ertek)

    # Új riasztás = FELFUTÓ ÉL: a szabály most riaszt, de eddig nem riasztottunk
    if most_riaszt and not riaszt[h]:
        riaszt[h] = True
        naploz(t, h, "riasztas_kezdete", ertek)
        kliens.publish(f"labor/huto/{h}/riasztas",
                       json.dumps({"allapot": "riaszt", "szabaly": SZABALY_NEV, "ido_s": t}), qos=1)
        # Beavatkozás: a tartalék hűtőegység bekapcsolása
        kliens.publish(f"labor/huto/{h}/parancs",
                       json.dumps({"parancs": "tartalek_be", "ido_s": t, "ok": "riasztas"}), qos=1)
        naploz(t, h, "parancs_kuldve", "tartalek_be")

    # Riasztás vége: csak ha a szabály már VEGE_VARAKOZAS mérésen át nem riaszt
    if most_riaszt:
        nem_riaszt_db[h] = 0
    else:
        nem_riaszt_db[h] += 1
        if riaszt[h] and nem_riaszt_db[h] >= VEGE_VARAKOZAS:
            riaszt[h] = False
            naploz(t, h, "riasztas_vege", ertek)
            kliens.publish(f"labor/huto/{h}/riasztas",
                           json.dumps({"allapot": "normal", "szabaly": SZABALY_NEV, "ido_s": t}), qos=1)


# ----------------------------------------------------------------
# 5. MQTT-KAPCSOLAT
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
        # A szimulátor nyugtája: a parancsot végrehajtotta
        naploz(adat["ido_s"], adat["huto"], "nyugta_jott", f"tartalek={adat['tartalek']}")


if __name__ == "__main__":
    uj_szabaly(SZABALY_NEV)                 # rossz név esetén itt álljon le hibaüzenettel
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