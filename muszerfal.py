
# MŰSZERFAL

import json
from collections import deque

import pandas as pd
import paho.mqtt.client as mqtt
import streamlit as st

BROKER = "localhost"
PORT = 1883
HUTOK = [1, 2, 3, 4]
MEGORZES = 720


def ora_perc(mp):
    mp = int(mp)
    return f"{mp // 3600:02d}:{mp % 3600 // 60:02d}:{mp % 60:02d}"


# 1. MQTT-KLIENS A HÁTTÉRBEN

@st.cache_resource
def adatok_es_kliens():
    adatok = {
        "meresek": {h: deque(maxlen=MEGORZES) for h in HUTOK},
        "riaszt": {h: False for h in HUTOK},
        "tartalek": {h: False for h in HUTOK},
        "esemenyek": deque(maxlen=12),
    }

    def csatlakozott(kliens, userdata, flags, reason_code, properties):
        kliens.subscribe("labor/huto/#", qos=1)

    def uzenet_jott(kliens, userdata, msg):
        adat = json.loads(msg.payload)
        h = int(msg.topic.split("/")[2])
        tipus = msg.topic.split("/")[-1]
        t = adat.get("ido_s", 0)

        if tipus == "homerseklet":
            adatok["meresek"][h].append((t, adat["homerseklet_C"]))
        elif tipus == "riasztas":
            adatok["riaszt"][h] = adat["allapot"] == "riaszt"
            adatok["esemenyek"].appendleft(f"{ora_perc(t)}  {h}. hűtő  riasztás: {adat['allapot']}")
        elif tipus == "parancs":
            adatok["esemenyek"].appendleft(f"{ora_perc(t)}  {h}. hűtő  parancs: {adat['parancs']}")
        elif tipus == "allapot":
            adatok["tartalek"][h] = adat["tartalek"] == 1
            ok = adat.get("ok", "")
            adatok["esemenyek"].appendleft(f"{ora_perc(t)}  {h}. hűtő  nyugta: tartalék={adat['tartalek']} ({ok})")

    kliens = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="muszerfal")
    kliens.on_connect = csatlakozott
    kliens.on_message = uzenet_jott
    kliens.connect(BROKER, PORT)
    kliens.loop_start()
    return adatok


adatok = adatok_es_kliens()


# 2. AZ OLDAL

st.set_page_config(page_title="Laborhűtő-felügyelet", layout="wide")
st.title("Laborhűtő-park felügyelete")


@st.fragment(run_every="1s")
def elo_resz():

    # Hűtők állapotkártyái

    oszlopok = st.columns(len(HUTOK))
    for oszlop, h in zip(oszlopok, HUTOK):
        meresek = list(adatok["meresek"][h])
        with oszlop:
            if meresek:
                t, ertek = meresek[-1]
                st.metric(f"{h}. hűtő", f"{ertek:.1f} °C")
            else:
                st.metric(f"{h}. hűtő", "–")
            if adatok["riaszt"][h]:
                st.error("RIASZTÁS")
            else:
                st.success("Rendben")
            st.caption("Tartalék: " + ("**BE**" if adatok["tartalek"][h] else "ki"))

    # Hőmérséklet-görbék

    sorok = []
    for h in HUTOK:
        for t, ertek in list(adatok["meresek"][h]):
            sorok.append({"ido_ora": t / 3600, "huto": f"{h}. hűtő", "homerseklet_C": ertek})

    if sorok:
        df = pd.DataFrame(sorok).pivot_table(index="ido_ora", columns="huto", values="homerseklet_C")
        utolso = max(t for h in HUTOK for t, _ in list(adatok["meresek"][h])[-1:])
        st.subheader(f"Hőmérséklet az utolsó szimulált órában (most: {ora_perc(utolso)})")
        st.line_chart(df, x_label="szimulált idő (óra)", y_label="°C")
        st.caption("A megengedett sáv: 2–8 °C. A görbék a mért (zajos) értékeket mutatják.")
    else:
        st.info("Várakozás a mérésekre... Fut a broker és a szimulátor?")

    # Legutóbbi események

    st.subheader("Legutóbbi események")
    esemenyek = list(adatok["esemenyek"])
    st.code("\n".join(esemenyek) if esemenyek else "Még nem történt esemény.", language=None)


elo_resz()
