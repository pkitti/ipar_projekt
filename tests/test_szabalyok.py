# ================================================================
#  EGYSÉGTESZTEK: a riasztási szabályok  (útmutató 12.1)
#  Futtatás a projekt gyökerében:  pytest -v
#
#  Minden teszt kitalált, ismert bemenettel eteti a szabályt,
#  és ellenőrzi, hogy pontosan azt csinálja-e, amit várunk.
# ================================================================

from szabalyok import EgymastKoveto, FixKuszob, MozgoAtlag


# --- Fix küszöb -------------------------------------------------

def test_fix_kuszob_riaszt_8_felett():
    sz = FixKuszob(8.0)
    assert sz.frissit(8.1) is True
    assert sz.frissit(7.9) is False


def test_fix_kuszob_pontosan_8_nem_riaszt():
    # a feltétel "nagyobb, mint 8", tehát a 8,0 még rendben van
    assert FixKuszob(8.0).frissit(8.0) is False


def test_fix_kuszob_egyetlen_tuskere_is_riaszt():
    # ez a fix szabály gyengesége: egy zajos mérés is riasztást okoz
    sz = FixKuszob(8.0)
    jel = [5.0] * 10 + [8.3] + [5.0] * 10
    assert any(sz.frissit(x) for x in jel)


# --- N egymást követő mérés ----------------------------------------

def test_egymast_koveto_rovid_tuske_nem_riaszt():
    sz = EgymastKoveto(kuszob=8.0, n=24)
    jel = [5.0] * 10 + [9.0] * 20 + [5.0] * 10       # 100 s-os tüske (20 mérés < 24)
    assert not any(sz.frissit(x) for x in jel)


def test_egymast_koveto_tartos_hiba_riaszt_a_24_meresnel():
    sz = EgymastKoveto(kuszob=8.0, n=24)
    jel = [5.0] * 10 + [8.5] * 30
    eredmeny = [sz.frissit(x) for x in jel]
    assert eredmeny.index(True) == 10 + 24 - 1       # pontosan a 24. magas mérésnél


def test_egymast_koveto_egy_alacsony_meres_nullaz():
    sz = EgymastKoveto(kuszob=8.0, n=5)
    jel = [9.0] * 4 + [7.0] + [9.0] * 4               # a megszakítás miatt sosincs meg az 5 egymás után
    assert not any(sz.frissit(x) for x in jel)


# --- Mozgóátlag -------------------------------------------------

def test_mozgoatlag_amig_nincs_eleg_adat_nem_riaszt():
    sz = MozgoAtlag(kuszob=8.0, ablak=24)
    assert not any(sz.frissit(20.0) for _ in range(23))   # 23 mérés még kevés
    assert sz.frissit(20.0) is True                       # a 24.-nél már van átlag


def test_mozgoatlag_rovid_tuske_nem_riaszt():
    sz = MozgoAtlag(kuszob=8.0, ablak=24)
    jel = [5.0] * 30 + [10.0] * 6 + [5.0] * 30            # 30 s-os tüske: az átlag kb. 6,25 °C
    assert not any(sz.frissit(x) for x in jel)


def test_mozgoatlag_tartos_emelkedes_riaszt():
    sz = MozgoAtlag(kuszob=8.0, ablak=24)
    jel = [5.0] * 30 + [9.0] * 60
    assert any(sz.frissit(x) for x in jel)
