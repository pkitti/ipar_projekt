# ================================================================
#  RIASZTÁSI SZABÁLYOK
#
#  Minden szabály egy kis osztály, aminek egyetlen dolga van:
#  a frissit(ertek) függvény megkapja a legújabb mért hőmérsékletet,
#  és visszaadja, hogy a szabály szerint most riasztani kell-e (True/False).
#
#  A szabályok semmit nem tudnak az MQTT-ről, ezért:
#    - egységtesztekkel kitalált adatokon is kipróbálhatók,
#    - offline, a CSV-naplókon is lefuttathatók,
#    - a felügyelőben egy szóval cserélhetők.
#
#  Miért osztály és nem sima függvény? Mert a szabálynak emlékeznie kell
#  az előző mérésekre (pl. az utolsó 24 értékre), és minden hűtőnek
#  saját példány kell, saját emlékezettel.
# ================================================================

from collections import deque


class FixKuszob:
    """Kiinduló (baseline) szabály: riaszt, ha a mért érték a küszöb fölött van."""
    nev = "fix"

    def __init__(self, kuszob=8.0):
        self.kuszob = kuszob

    def frissit(self, ertek):
        return ertek > self.kuszob


class MozgoAtlag:
    """Javított szabály: riaszt, ha az utolsó `ablak` darab mérés átlaga a küszöb fölött van.
    Az átlag kisimítja a zajt és a rövid ajtónyitásos tüskéket."""
    nev = "mozgoatlag"

    def __init__(self, kuszob=8.0, ablak=24):
        self.kuszob = kuszob
        self.puffer = deque(maxlen=ablak)   # mindig csak az utolsó `ablak` mérést tárolja

    def frissit(self, ertek):
        self.puffer.append(ertek)
        if len(self.puffer) < self.puffer.maxlen:
            return False                    # még nincs elég mérés az átlaghoz
        atlag = sum(self.puffer) / len(self.puffer)
        return atlag > self.kuszob


class EgymastKoveto:
    """Javított szabály: riaszt, ha legalább `n` egymást követő mérés a küszöb fölött van.
    Egy rövid (n mérésnél rövidebb) tüske így nem okoz riasztást."""
    nev = "egymast_koveto"

    def __init__(self, kuszob=8.0, n=24):
        self.kuszob = kuszob
        self.n = n
        self.szamlalo = 0                   # hány mérés óta vagyunk folyamatosan a küszöb fölött

    def frissit(self, ertek):
        if ertek > self.kuszob:
            self.szamlalo += 1
        else:
            self.szamlalo = 0
        return self.szamlalo >= self.n