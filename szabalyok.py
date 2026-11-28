
# RIASZTÁSI SZABÁLYOK

from collections import deque


class FixKuszob:
    nev = "fix"

    def __init__(self, kuszob=8.0):
        self.kuszob = kuszob

    def frissit(self, ertek):
        return ertek > self.kuszob


class MozgoAtlag:
    nev = "mozgoatlag"

    def __init__(self, kuszob=8.0, ablak=24):
        self.kuszob = kuszob
        self.puffer = deque(maxlen=ablak)

    def frissit(self, ertek):
        self.puffer.append(ertek)
        if len(self.puffer) < self.puffer.maxlen:
            return False
        atlag = sum(self.puffer) / len(self.puffer)
        return atlag > self.kuszob


class EgymastKoveto:
    nev = "egymast_koveto"

    def __init__(self, kuszob=8.0, n=24):
        self.kuszob = kuszob
        self.n = n
        self.szamlalo = 0

    def frissit(self, ertek):
        if ertek > self.kuszob:
            self.szamlalo += 1
        else:
            self.szamlalo = 0
        return self.szamlalo >= self.n
