
# EGYSÉGTESZTEK: A SZIMULÁTOR HŐMODELLJE

from szimulator import LEPES, homerseklet_frissites, levego, uj_huto

LEPES_PER_PERC = 60 // LEPES


def futtat(huto, perc):
    levegok, termekek = [], []
    for _ in range(perc * LEPES_PER_PERC):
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
    assert termekek[-1] > termekek[0] + 1.5


def test_hiba_alatt_a_tartalek_8_alatt_tartja():
    huto = uj_huto(1, 1.0, 5.0)
    huto["hibas"] = True
    huto["tartalek"] = True
    _, termekek = futtat(huto, 120)
    assert max(termekek) < 8.0


def test_ajtonyitas_a_levegot_gyorsan_a_termeket_alig_melegiti():
    huto = uj_huto(1, 1.0, 5.0)
    huto["ajto_hatra"] = 60
    levegok, termekek = futtat(huto, 1)
    assert max(levegok) - 5.0 > 1.5
    assert max(termekek) - 5.0 < 0.5


def test_ajtonyitas_utan_a_levego_visszaall():
    huto = uj_huto(1, 1.0, 5.0)
    huto["ajto_hatra"] = 60
    futtat(huto, 1)
    levegok, _ = futtat(huto, 5)
    assert levegok[-1] < 6.2
