# ================================================================
#  LABORHŰTŐ-PARK SZIMULÁTOR  (1. hét)
#
#  Mit csinál?
#    Négy laborhűtőt szimulál egy napon át, 5 másodperces lépésekben.
#    Minden lépésben kiszámolja a hűtők hőmérsékletét, "megméri" őket
#    (zajjal együtt), és mindent naplóz két CSV-fájlba:
#      logs/meresek.csv    - minden mérés
#      logs/esemenyek.csv  - a valódi események (ajtó, hiba, 8 °C átlépése)
#
#  Minden hűtőnél két hőmérsékletet követünk:
#    termék  = a hűtő tartalma. Lassan változik. A minták szempontjából ez számít.
#    levegő  = ezt méri az érzékelő. Ajtónyitáskor gyorsan felmelegszik,
#              utána gyorsan visszaáll.
#
#  Indítás:  előbb a broker (mosquitto -c mosquitto.conf -v), utána
#             python simulator.py
# ================================================================

import csv
import json
import os
import queue
import random
import sys
import time

import paho.mqtt.client as mqtt


# ----------------------------------------------------------------
# 1. PARAMÉTEREK  (itt lehet mindent állítani)
# ----------------------------------------------------------------

LEPES = 5                  # egy lépés hossza = mintavételi idő (másodperc)
IDOTARTAM_ORA = 24         # ennyi órát szimulálunk
SEED = 42                  # véletlen mag: ugyanaz a szám -> ugyanaz az eredmény

SZOBA = 22.0               # a szoba hőmérséklete (°C)
HATAR = 8.0                # a megengedett felső határ (°C)

# Termosztát: 6 °C fölött bekapcsol a hűtés, 4 °C alatt kikapcsol
TERMOSZTAT_BE = 6.0
TERMOSZTAT_KI = 4.0

# Hőmodell
MELEGEDES_ZART = 0.0001    # milyen gyorsan melegszik a termék zárt ajtónál
MELEGEDES_NYITOTT = 0.0004 # ... és nyitott ajtónál
KOMPRESSZOR_HUTES = 0.004  # mennyit hűt a kompresszor másodpercenként (°C/s)
TARTALEK_HUTES = 0.003     # mennyit hűt a tartalék egység (°C/s)
LEVEGO_MELEGEDES = 0.003   # nyitott ajtónál milyen gyorsan melegszik a levegő
LEVEGO_VISSZAALLAS = 0.95  # zárt ajtónál lépésenként ennyiszeresére csökken a többlet

# Érzékelő
ZAJ = 0.2                  # a mérési zaj szórása (°C)

# Ajtónyitás (csak munkaidőben, 7 és 18 óra között)
AJTO_ESELY = 2 * LEPES / 3600   # óránként átlag 2 nyitás -> ennyi az esély lépésenként
AJTO_MIN = 20              # legrövidebb nyitás (s)
AJTO_MAX = 90              # leghosszabb nyitás (s)

# Kompresszorhibák: melyik hűtő, hány órakor romlik el, hány óra múlva javítják
HIBAK = [
    {"huto": 2, "kezdet": 10.0, "javitas_utan": 2.0},
    {"huto": 4, "kezdet": 15.5, "javitas_utan": 1.5},
]

# Tartalék hűtőegység kézi bekapcsolása (csak 1. heti teszt;
# a 2. héttől ezt a felügyelő program kapcsolja be MQTT-parancsra)
TARTALEK_BE = []   # kikapcsolva: a tartalékot a felügyelő kapcsolja MQTT-parancsra


# ----------------------------------------------------------------
# 2. A HŰTŐK KEZDŐÁLLAPOTA
#    Minden hűtő egy szótár (dict). A "szorzo" azt adja meg, hogy
#    mennyivel jobban vagy rosszabbul szigetel az átlagnál.
# ----------------------------------------------------------------

def uj_huto(azonosito, szorzo, kezdo_homerseklet):
    return {
        "id": azonosito,
        "szorzo": szorzo,
        "termek": kezdo_homerseklet,   # a tartalom hőmérséklete
        "levego_tobblet": 0.0,         # mennyivel melegebb a levegő a terméknél
        "hutes_kell": False,           # a termosztát hűtést kér-e
        "hibas": False,                # elromlott-e a kompresszor
        "tartalek": False,             # be van-e kapcsolva a tartalék egység
        "ajto_hatra": 0,               # hány másodpercig van még nyitva az ajtó
        "termek_felett": False,        # a termék most 8 °C felett van-e
        "levego_felett": False,        # a levegő most 8 °C felett van-e
    }

hutok = [
    uj_huto(1, 1.00, 5.0),
    uj_huto(2, 1.10, 4.5),
    uj_huto(3, 0.90, 5.5),
    uj_huto(4, 1.05, 4.8),
]

esemenyek = []   # ide gyűjtjük a valódi eseményeket


# ----------------------------------------------------------------
# 3. SEGÉDFÜGGVÉNYEK
# ----------------------------------------------------------------

def ora_perc(mp):
    """Másodpercből olvasható időt csinál: 37800 -> '10:30:00'."""
    mp = int(mp)
    return f"{mp // 3600:02d}:{mp % 3600 // 60:02d}:{mp % 60:02d}"


def esemeny(ido, huto, mi_tortent, megjegyzes=""):
    """Felír egy valódi eseményt a listába."""
    esemenyek.append({"ido_s": ido, "ido": ora_perc(ido), "huto": huto["id"],
                      "esemeny": mi_tortent, "megjegyzes": megjegyzes})


def levego(huto):
    """A levegő hőmérséklete = termék + az ajtónyitás miatti többlet."""
    return huto["termek"] + huto["levego_tobblet"]


# ----------------------------------------------------------------
# 4. ESEMÉNYEK KEZELÉSE  (hiba, javítás, tartalék, ajtó)
# ----------------------------------------------------------------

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

    # Ajtó: ha nyitva van, fogy a hátralévő idő; ha lejárt, becsukódik
    if huto["ajto_hatra"] > 0:
        huto["ajto_hatra"] -= LEPES
        if huto["ajto_hatra"] <= 0:
            esemeny(ido, huto, "ajto_zarul")
    # Ha zárva van, munkaidőben kis eséllyel kinyitják
    elif 7 <= ora < 18 and random.random() < AJTO_ESELY:
        huto["ajto_hatra"] = random.randint(AJTO_MIN, AJTO_MAX)
        esemeny(ido, huto, "ajto_nyilik", f"{huto['ajto_hatra']} s")


# ----------------------------------------------------------------
# 5. A HŐMODELL: egy hűtő egy lépése
# ----------------------------------------------------------------

def homerseklet_frissites(huto):
    ajto_nyitva = huto["ajto_hatra"] > 0

    # a) A termék melegszik: minél nagyobb a különbség a szobához képest,
    #    annál gyorsabban. Nyitott ajtónál gyorsabban.
    if ajto_nyitva:
        melegedes = MELEGEDES_NYITOTT
    else:
        melegedes = MELEGEDES_ZART
    huto["termek"] += LEPES * melegedes * huto["szorzo"] * (SZOBA - huto["termek"])

    # b) Hűtés, ha a termosztát kéri: a kompresszor, vagy ha az hibás,
    #    a tartalék egység (ha be van kapcsolva).
    if huto["hutes_kell"]:
        if not huto["hibas"]:
            huto["termek"] -= LEPES * KOMPRESSZOR_HUTES
        elif huto["tartalek"]:
            huto["termek"] -= LEPES * TARTALEK_HUTES

    # c) A levegő: nyitott ajtónál gyorsan melegszik, zárt ajtónál visszaáll
    if ajto_nyitva:
        huto["levego_tobblet"] += LEPES * LEVEGO_MELEGEDES * (SZOBA - levego(huto))
    else:
        huto["levego_tobblet"] *= LEVEGO_VISSZAALLAS

    # d) Termosztát: a levegő hőmérséklete alapján kapcsol
    if levego(huto) > TERMOSZTAT_BE:
        huto["hutes_kell"] = True
    if levego(huto) < TERMOSZTAT_KI:
        huto["hutes_kell"] = False


# ----------------------------------------------------------------
# 6. A 8 °C-OS HATÁR ÁTLÉPÉSÉNEK NAPLÓZÁSA
#    Csak a változást írjuk fel: amikor fölé megy, és amikor visszajön.
# ----------------------------------------------------------------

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


# ----------------------------------------------------------------
# 7. EGY LÉPÉS AZ ÖSSZES HŰTŐRE
#    Visszaadja a mérések listáját. A 2. héten ezt fogjuk MQTT-n elküldeni.
# ----------------------------------------------------------------

def egy_lepes(ido):
    meresek = []
    for huto in hutok:
        esemenyek_kezelese(huto, ido)
        homerseklet_frissites(huto)
        hatar_figyeles(huto, ido)

        # Az érzékelő: a levegő hőmérséklete + véletlen zaj, egy tizedesre kerekítve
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


# ----------------------------------------------------------------
# 8. MQTT: a mérések kiküldése és a parancsok fogadása
# ----------------------------------------------------------------

BROKER = "localhost"   # a broker címe (ha másik gépen fut, annak az IP-címe)
PORT = 1883
GYORSITAS = 300        # 100x gyorsabb a valós időnél: egy nap kb. 14 perc

# A beérkező parancsok sora. A parancsokat egy háttérszál fogadja,
# ezért nem módosítja közvetlenül a hűtőket, csak beteszi ide a parancsot.
# A főciklus minden lépés elején innen veszi ki és hajtja végre őket.
parancsok = queue.Queue()


def parancs_jott(kliens, userdata, msg):
    """Akkor fut le, amikor üzenet érkezik a labor/huto/<id>/parancs topicra."""
    huto_id = int(msg.topic.split("/")[2])        # labor/huto/2/parancs -> 2
    adat = json.loads(msg.payload)
    parancsok.put((huto_id, adat["parancs"]))


def parancsok_vegrehajtasa(kliens, ido):
    """Végrehajtja a sorban várakozó parancsokat, és nyugtát küld róluk."""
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
    """A mérések és a valódi események mentése CSV-be (a kiértékeléshez)."""
    with open("logs/meresek.csv", "w", newline="", encoding="utf-8") as f:
        iro = csv.DictWriter(f, fieldnames=osszes_meres[0].keys())
        iro.writeheader()
        iro.writerows(osszes_meres)

    with open("logs/esemenyek.csv", "w", newline="", encoding="utf-8") as f:
        iro = csv.DictWriter(f, fieldnames=["ido_s", "ido", "huto", "esemeny", "megjegyzes"])
        iro.writeheader()
        iro.writerows(esemenyek)

    print(f"Mentve: {len(osszes_meres)} mérés és {len(esemenyek)} esemény a logs mappába.")


# ----------------------------------------------------------------
# 9. FORGATÓKÖNYVEK  (hibainjektálás, útmutató 12.3)
#    Parancssorból választható:  python szimulator.py <forgatókönyv> <seed>
#    pl.  python szimulator.py veletlen 17
# ----------------------------------------------------------------

FORGATOKONYVEK = {
    "alap":        "két hiba munkaidőben: 2. hűtő 10:00, 4. hűtő 15:30",
    "veletlen":    "1–2 véletlen hiba, időpontjuk és helyük a seedből",
    "ejszaka":     "hiba éjjel 02:00-kor, amikor nincs ajtónyitás",
    "ket_hiba":    "két hűtő egyszerre hibásodik meg 11:00-kor",
    "hosszu_ajto": "nincs hiba, de az ajtónyitások hosszúak (2,5–3,5 perc)",
}


def forgatokonyv_beallitasa(nev, seed):
    """A HIBAK listát és az ajtónyitás paramétereit állítja be a forgatókönyv szerint."""
    global HIBAK, AJTO_MIN, AJTO_MAX

    if nev == "alap":
        pass                                          # marad a fájl elején megadott HIBAK
    elif nev == "veletlen":
        sorsolo = random.Random(seed + 1000)          # külön véletlen, hogy a zajt ne zavarja
        HIBAK = []
        for _ in range(sorsolo.randint(1, 2)):
            HIBAK.append({"huto": sorsolo.randint(1, 4),
                          "kezdet": sorsolo.randint(1 * 60, 20 * 60) / 60,   # 01:00 és 20:00 között, egész percre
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


# ----------------------------------------------------------------
# 10. FŐPROGRAM
# ----------------------------------------------------------------

if __name__ == "__main__":
    # Parancssori paraméterek (ha nincsenek megadva: alap forgatókönyv, SEED a fájl elejéről)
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

    # Csatlakozás a brokerhez, feliratkozás a parancsokra
    def csatlakozott(kliens, userdata, flags, reason_code, properties):
        # A feliratkozás itt van, így minden (újra)csatlakozáskor megismétlődik
        kliens.subscribe("labor/huto/+/parancs", qos=1)
        print("  Szimulátor csatlakozott a brokerhez, feliratkozott a parancsokra.")

    kliens = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="szimulator")
    kliens.on_connect = csatlakozott
    kliens.on_message = parancs_jott
    kliens.connect(BROKER, PORT)
    kliens.loop_start()

    osszes_meres = []
    try:
        for ido in range(0, IDOTARTAM_ORA * 3600, LEPES):
            parancsok_vegrehajtasa(kliens, ido)

            # Megjegyezzük, melyik hűtőnél megy a tartalék, hogy lássuk,
            # ha a lépés közben a javítás kikapcsolja (lásd lent)
            tartalek_elotte = {hu["id"]: hu["tartalek"] for hu in hutok}

            meresek = egy_lepes(ido)

            # Ha a karbantartó megjavította a kompresszort, a tartalék kikapcsolt.
            # Erről a felügyelő is értesítést kap (mintha a karbantartó jelezné).
            for hu in hutok:
                if tartalek_elotte[hu["id"]] and not hu["tartalek"]:
                    jelzes = {"huto": hu["id"], "tartalek": 0, "ido_s": ido, "ok": "javitas"}
                    kliens.publish(f"labor/huto/{hu['id']}/allapot", json.dumps(jelzes), qos=1)

            for m in meresek:
                osszes_meres.append(m)
                # Csak a mért (zajos) érték megy ki, a valódi értékek csak a CSV-be
                uzenet = {"huto": m["huto"], "ido_s": m["ido_s"], "homerseklet_C": m["mert_C"]}
                kliens.publish(f"labor/huto/{m['huto']}/homerseklet", json.dumps(uzenet), qos=1)

            # Óránként egy rövid kiírás, hogy lássuk, hol tart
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
