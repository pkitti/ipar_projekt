
# LABORHŰTŐ-PARK SZIMULÁTOR

import csv
import json
import os
import queue
import random
import sys
import time

import paho.mqtt.client as mqtt


# 1. PARAMÉTEREK

LEPES = 5
IDOTARTAM_ORA = 24
SEED = 42

SZOBA = 22.0
HATAR = 8.0

# Termosztát

TERMOSZTAT_BE = 6.0
TERMOSZTAT_KI = 4.0

# Hőmodell

MELEGEDES_ZART = 0.0001
MELEGEDES_NYITOTT = 0.0004
KOMPRESSZOR_HUTES = 0.004
TARTALEK_HUTES = 0.003
LEVEGO_MELEGEDES = 0.003
LEVEGO_VISSZAALLAS = 0.95

# Érzékelő

ZAJ = 0.2

# Ajtónyitás

AJTO_ESELY = 2 * LEPES / 3600
AJTO_MIN = 20
AJTO_MAX = 90

# Kompresszorhibák

HIBAK = [
    {"huto": 2, "kezdet": 10.0, "javitas_utan": 2.0},
    {"huto": 4, "kezdet": 15.5, "javitas_utan": 1.5},
]

# Tartalék hűtőegység

TARTALEK_BE = []


# 2. A HŰTŐK KEZDŐÁLLAPOTA

def uj_huto(azonosito, szorzo, kezdo_homerseklet):
    return {
        "id": azonosito,
        "szorzo": szorzo,
        "termek": kezdo_homerseklet,
        "levego_tobblet": 0.0,
        "hutes_kell": False,
        "hibas": False,
        "tartalek": False,
        "ajto_hatra": 0,
        "termek_felett": False,
        "levego_felett": False,
    }


hutok = [
    uj_huto(1, 1.00, 5.0),
    uj_huto(2, 1.10, 4.5),
    uj_huto(3, 0.90, 5.5),
    uj_huto(4, 1.05, 4.8),
]

esemenyek = []


# 3. SEGÉDFÜGGVÉNYEK

def ora_perc(mp):
    mp = int(mp)
    return f"{mp // 3600:02d}:{mp % 3600 // 60:02d}:{mp % 60:02d}"


def esemeny(ido, huto, mi_tortent, megjegyzes=""):
    esemenyek.append({"ido_s": ido, "ido": ora_perc(ido), "huto": huto["id"],
                      "esemeny": mi_tortent, "megjegyzes": megjegyzes})


def levego(huto):
    return huto["termek"] + huto["levego_tobblet"]


# 4. ESEMÉNYEK KEZELÉSE

def esemenyek_kezelese(huto, ido):
    ora = ido / 3600

    # Kompresszorhiba kezdete és javítása

    for h in HIBAK:
        if h["huto"] != huto["id"]:
            continue
        if round(h["kezdet"] * 3600) == ido:
            huto["hibas"] = True
            esemeny(ido, huto, "kompresszorhiba_kezdete")
        if round((h["kezdet"] + h["javitas_utan"]) * 3600) == ido:
            huto["hibas"] = False
            huto["tartalek"] = False
            esemeny(ido, huto, "kompresszor_javitva")

    # Tartalék kézi bekapcsolása

    for t in TARTALEK_BE:
        if t["huto"] == huto["id"] and round(t["ido"] * 3600) == ido:
            huto["tartalek"] = True
            esemeny(ido, huto, "tartalek_be", "kézi teszt")

    # Ajtónyitás és zárás

    if huto["ajto_hatra"] > 0:
        huto["ajto_hatra"] -= LEPES
        if huto["ajto_hatra"] <= 0:
            esemeny(ido, huto, "ajto_zarul")
    elif 7 <= ora < 18 and random.random() < AJTO_ESELY:
        huto["ajto_hatra"] = random.randint(AJTO_MIN, AJTO_MAX)
        esemeny(ido, huto, "ajto_nyilik", f"{huto['ajto_hatra']} s")


# 5. A HŐMODELL

def homerseklet_frissites(huto):
    ajto_nyitva = huto["ajto_hatra"] > 0

    # A termék melegedése

    if ajto_nyitva:
        melegedes = MELEGEDES_NYITOTT
    else:
        melegedes = MELEGEDES_ZART
    huto["termek"] += LEPES * melegedes * huto["szorzo"] * (SZOBA - huto["termek"])

    # Hűtés

    if huto["hutes_kell"]:
        if not huto["hibas"]:
            huto["termek"] -= LEPES * KOMPRESSZOR_HUTES
        elif huto["tartalek"]:
            huto["termek"] -= LEPES * TARTALEK_HUTES

    # A levegő hőmérséklete

    if ajto_nyitva:
        huto["levego_tobblet"] += LEPES * LEVEGO_MELEGEDES * (SZOBA - levego(huto))
    else:
        huto["levego_tobblet"] *= LEVEGO_VISSZAALLAS

    # Termosztát

    if levego(huto) > TERMOSZTAT_BE:
        huto["hutes_kell"] = True
    if levego(huto) < TERMOSZTAT_KI:
        huto["hutes_kell"] = False


# 6. A 8 °C-OS HATÁR ÁTLÉPÉSÉNEK NAPLÓZÁSA

def hatar_figyeles(huto, ido):
    megjegyzes = "kompresszorhiba alatt" if huto["hibas"] else ""

    if huto["termek"] > HATAR and not huto["termek_felett"]:
        huto["termek_felett"] = True
        esemeny(ido, huto, "termek_8C_felett", megjegyzes)
    if huto["termek"] <= HATAR and huto["termek_felett"]:
        huto["termek_felett"] = False
        esemeny(ido, huto, "termek_8C_ala", megjegyzes)

    if levego(huto) > HATAR and not huto["levego_felett"]:
        huto["levego_felett"] = True
        esemeny(ido, huto, "levego_8C_felett", megjegyzes)
    if levego(huto) <= HATAR and huto["levego_felett"]:
        huto["levego_felett"] = False
        esemeny(ido, huto, "levego_8C_ala", megjegyzes)


# 7. EGY LÉPÉS AZ ÖSSZES HŰTŐRE

def egy_lepes(ido):
    meresek = []
    for huto in hutok:
        esemenyek_kezelese(huto, ido)
        homerseklet_frissites(huto)
        hatar_figyeles(huto, ido)

        mert = round(levego(huto) + random.gauss(0, ZAJ), 1)

        meresek.append({
            "ido_s": ido,
            "ido": ora_perc(ido),
            "huto": huto["id"],
            "termek_C": round(huto["termek"], 3),
            "levego_C": round(levego(huto), 3),
            "mert_C": mert,
            "hutes_kell": int(huto["hutes_kell"]),
            "kompresszor_hibas": int(huto["hibas"]),
            "tartalek": int(huto["tartalek"]),
            "ajto_nyitva": int(huto["ajto_hatra"] > 0),
        })
    return meresek


# 8. MQTT: A MÉRÉSEK KIKÜLDÉSE ÉS A PARANCSOK FOGADÁSA

BROKER = "localhost"
PORT = 1883
GYORSITAS = 300

parancsok = queue.Queue()


def parancs_jott(kliens, userdata, msg):
    huto_id = int(msg.topic.split("/")[2])
    adat = json.loads(msg.payload)
    parancsok.put((huto_id, adat["parancs"]))


def parancsok_vegrehajtasa(kliens, ido):
    while not parancsok.empty():
        huto_id, parancs = parancsok.get()
        huto = hutok[huto_id - 1]
        if parancs == "tartalek_be":
            huto["tartalek"] = True
        elif parancs == "tartalek_ki":
            huto["tartalek"] = False
        else:
            print(f"Ismeretlen parancs: {parancs}")
            continue

        esemeny(ido, huto, parancs, "MQTT-parancs")
        nyugta = {"huto": huto_id, "tartalek": int(huto["tartalek"]), "ido_s": ido, "ok": "parancs"}
        kliens.publish(f"labor/huto/{huto_id}/allapot", json.dumps(nyugta), qos=1)


def naplok_mentese(osszes_meres):
    with open("logs/meresek.csv", "w", newline="", encoding="utf-8") as f:
        iro = csv.DictWriter(f, fieldnames=osszes_meres[0].keys())
        iro.writeheader()
        iro.writerows(osszes_meres)

    with open("logs/esemenyek.csv", "w", newline="", encoding="utf-8") as f:
        iro = csv.DictWriter(f, fieldnames=["ido_s", "ido", "huto", "esemeny", "megjegyzes"])
        iro.writeheader()
        iro.writerows(esemenyek)

    print(f"Mentve: {len(osszes_meres)} mérés és {len(esemenyek)} esemény a logs mappába.")


# 9. FORGATÓKÖNYVEK

FORGATOKONYVEK = {
    "alap":        "két hiba munkaidőben: 2. hűtő 10:00, 4. hűtő 15:30",
    "veletlen":    "1–2 véletlen hiba, időpontjuk és helyük a seedből",
    "ejszaka":     "hiba éjjel 02:00-kor, amikor nincs ajtónyitás",
    "ket_hiba":    "két hűtő egyszerre hibásodik meg 11:00-kor",
    "hosszu_ajto": "nincs hiba, de az ajtónyitások hosszúak (2,5–3,5 perc)",
}


def forgatokonyv_beallitasa(nev, seed):
    global HIBAK, AJTO_MIN, AJTO_MAX

    if nev == "alap":
        pass
    elif nev == "veletlen":
        sorsolo = random.Random(seed + 1000)
        HIBAK = []
        for _ in range(sorsolo.randint(1, 2)):
            HIBAK.append({"huto": sorsolo.randint(1, 4),
                          "kezdet": sorsolo.randint(1 * 60, 20 * 60) / 60,
                          "javitas_utan": sorsolo.choice([1.0, 1.5, 2.0])})
    elif nev == "ejszaka":
        HIBAK = [{"huto": 1, "kezdet": 2.0, "javitas_utan": 2.0}]
    elif nev == "ket_hiba":
        HIBAK = [{"huto": 1, "kezdet": 11.0, "javitas_utan": 1.5},
                 {"huto": 3, "kezdet": 11.0, "javitas_utan": 1.5}]
    elif nev == "hosszu_ajto":
        HIBAK = []
        AJTO_MIN, AJTO_MAX = 150, 210
    else:
        raise ValueError(f"Ismeretlen forgatókönyv: {nev}. Lehetőségek: {', '.join(FORGATOKONYVEK)}")


# 10. FŐPROGRAM

if __name__ == "__main__":

    # Parancssori paraméterek

    forgatokonyv = sys.argv[1] if len(sys.argv) > 1 else "alap"
    if len(sys.argv) > 2:
        SEED = int(sys.argv[2])

    forgatokonyv_beallitasa(forgatokonyv, SEED)
    print(f"Forgatókönyv: {forgatokonyv} ({FORGATOKONYVEK[forgatokonyv]}), seed: {SEED}")

    for h in HIBAK:
        print(f"  beállított hiba: {h['huto']}. hűtő, {ora_perc(h['kezdet'] * 3600)}, "
              f"javítás {h['javitas_utan']} óra múlva")

    random.seed(SEED)
    os.makedirs("logs", exist_ok=True)

    # Csatlakozás a brokerhez

    def csatlakozott(kliens, userdata, flags, reason_code, properties):
        kliens.subscribe("labor/huto/+/parancs", qos=1)
        print("  Szimulátor csatlakozott a brokerhez, feliratkozott a parancsokra.")

    kliens = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="szimulator")
    kliens.on_connect = csatlakozott
    kliens.on_message = parancs_jott
    kliens.connect(BROKER, PORT)
    kliens.loop_start()

    # Szimuláció futtatása

    osszes_meres = []

    try:
        for ido in range(0, IDOTARTAM_ORA * 3600, LEPES):
            parancsok_vegrehajtasa(kliens, ido)

            tartalek_elotte = {hu["id"]: hu["tartalek"] for hu in hutok}

            meresek = egy_lepes(ido)

            for hu in hutok:
                if tartalek_elotte[hu["id"]] and not hu["tartalek"]:
                    jelzes = {"huto": hu["id"], "tartalek": 0, "ido_s": ido, "ok": "javitas"}
                    kliens.publish(f"labor/huto/{hu['id']}/allapot", json.dumps(jelzes), qos=1)

            for m in meresek:
                osszes_meres.append(m)
                uzenet = {"huto": m["huto"], "ido_s": m["ido_s"], "homerseklet_C": m["mert_C"]}
                kliens.publish(f"labor/huto/{m['huto']}/homerseklet", json.dumps(uzenet), qos=1)

            if ido % 3600 == 0:
                print(f"  szimulált idő: {ora_perc(ido)}")

            time.sleep(LEPES / GYORSITAS)

    except KeyboardInterrupt:
        print("Leállítva. A naplók mentése...")

    finally:
        kliens.loop_stop()
        kliens.disconnect()
        if osszes_meres:
            naplok_mentese(osszes_meres)
