# ================================================================
#  EGYSÉGTESZTEK: a szimulátor hőmodellje
#  Futtatás a projekt gyökerében:  pytest -v
#
#  Itt nem kell broker: csak a hőmodell függvényét hívjuk egy új hűtőre,
#  és megnézzük, hogy fizikailag hihetően viselkedik-e.
# ================================================================

from szimulator import LEPES, homerseklet_frissites, levego, uj_huto

LEPES_PER_PERC = 60 // LEPES


def futtat(huto, perc):
    """A hűtőt `perc` percig lépteti, és visszaadja a levegő- és a termékhőmérsékleteket."""
    levegok, termekek = [], []
    for _ in range(perc * LEPES_PER_PERC):
        # az ajtó visszaszámlálása (a szimulátorban ezt az esemenyek_kezelese végzi)
        if huto["ajto_hatra"] > 0:
            huto["ajto_hatra"] -= LEPES
        homerseklet_frissites(huto)
        levegok.append(levego(huto))
        termekek.append(huto["termek"])
    return levegok, termekek


def test_normal_uzemben_a_termosztat_4_es_6_kozott_tart():
    huto = uj_huto(1, 1.0, 5.0)
    levegok, _ = futtat(huto, 120)
    assert min(levegok) > 3.8 and max(levegok) < 6.2


def test_kompresszorhiba_utan_a_termek_melegszik():
    huto = uj_huto(1, 1.0, 5.0)
    huto["hibas"] = True
    _, termekek = futtat(huto, 30)
    assert termekek[-1] > termekek[0] + 1.5            # fél óra alatt érezhetően melegszik


def test_hiba_alatt_a_tartalek_8_alatt_tartja():
    huto = uj_huto(1, 1.0, 5.0)
    huto["hibas"] = True
    huto["tartalek"] = True
    _, termekek = futtat(huto, 120)
    assert max(termekek) < 8.0


def test_ajtonyitas_a_levegot_gyorsan_a_termeket_alig_melegiti():
    huto = uj_huto(1, 1.0, 5.0)
    huto["ajto_hatra"] = 60                            # 60 s-ig nyitva
    levegok, termekek = futtat(huto, 1)
    assert max(levegok) - 5.0 > 1.5                     # a levegő jelentősen felmelegszik
    assert max(termekek) - 5.0 < 0.5                    # a termék alig


def test_ajtonyitas_utan_a_levego_visszaall():
    huto = uj_huto(1, 1.0, 5.0)
    huto["ajto_hatra"] = 60
    futtat(huto, 1)
    levegok, _ = futtat(huto, 5)                       # 5 perccel a zárás után
    assert levegok[-1] < 6.2
