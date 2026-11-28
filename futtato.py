
# FUTTATÓ: ÉLŐ, ZÁRT HURKOS FUTÁSOK AUTOMATIKUSAN

import glob
import os
import shutil
import socket
import subprocess
import sys
import time

SEEDEK = [1, 2, 3, 4, 5]
SZABALYOK = ["fix", "mozgoatlag"]
FORGATOKONYV = "veletlen"
KIMENET = "eredmenyek/futasok"

KORNYEZET = dict(os.environ, PYTHONIOENCODING="utf-8")


def broker_fut():
    try:
        with socket.create_connection(("localhost", 1883), timeout=2):
            return True
    except OSError:
        return False


if __name__ == "__main__":
    if not broker_fut():
        sys.exit("Nem érem el a brokert (localhost:1883). Indítsd el egy másik terminálban: "
                 "mosquitto -c mosquitto.conf")

    osszes = len(SEEDEK) * len(SZABALYOK)
    kezdes = time.time()
    db = 0

    for seed in SEEDEK:
        for szabaly in SZABALYOK:
            db += 1
            mappa = os.path.join(KIMENET, f"seed_{seed}_{szabaly}")
            os.makedirs(mappa, exist_ok=True)
            print(f"[{db}/{osszes}] seed {seed}, szabály: {szabaly} ...", flush=True)

            # Régi naplók törlése

            os.makedirs("logs", exist_ok=True)
            for f in glob.glob("logs/*.csv"):
                os.remove(f)

            # 1. A felügyelő indítása

            fel_ki = open(os.path.join(mappa, "felugyelo_kimenet.txt"), "w", encoding="utf-8")
            felugyelo = subprocess.Popen([sys.executable, "felugyelo.py", szabaly],
                                         stdout=fel_ki, stderr=subprocess.STDOUT, env=KORNYEZET)
            time.sleep(3)

            if felugyelo.poll() is not None:
                sys.exit(f"A felügyelő leállt indításkor, nézd meg: {mappa}/felugyelo_kimenet.txt")

            # 2. A szimulátor futtatása

            with open(os.path.join(mappa, "szimulator_kimenet.txt"), "w", encoding="utf-8") as sim_ki:
                subprocess.run([sys.executable, "szimulator.py", FORGATOKONYV, str(seed)],
                               stdout=sim_ki, stderr=subprocess.STDOUT, env=KORNYEZET)

            # 3. A felügyelő leállítása

            time.sleep(3)
            felugyelo.terminate()
            felugyelo.wait()
            fel_ki.close()

            # 4. A naplók elmentése

            for f in ["meresek.csv", "esemenyek.csv", "riasztasok.csv"]:
                if os.path.exists(os.path.join("logs", f)):
                    shutil.copy(os.path.join("logs", f), mappa)
                else:
                    print(f"   FIGYELEM: hiányzik a logs/{f}")

            eltelt = (time.time() - kezdes) / 60
            print(f"   kész ({eltelt:.1f} perc telt el, hátra kb. {eltelt / db * (osszes - db):.0f} perc)")

    print(f"\nMinden futás kész. A naplók: {KIMENET}/  Következő lépés: python zart_hurok.py")
