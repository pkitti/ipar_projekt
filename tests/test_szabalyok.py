
# EGYSÉGTESZTEK: A RIASZTÁSI SZABÁLYOK

from szabalyok import EgymastKoveto, FixKuszob, MozgoAtlag


# Fix küszöb

def test_fix_kuszob_riaszt_8_felett():
    sz = FixKuszob(8.0)
    assert sz.frissit(8.1) is True
    assert sz.frissit(7.9) is False


def test_fix_kuszob_pontosan_8_nem_riaszt():
    assert FixKuszob(8.0).frissit(8.0) is False


def test_fix_kuszob_egyetlen_tuskere_is_riaszt():
    sz = FixKuszob(8.0)
    jel = [5.0] * 10 + [8.3] + [5.0] * 10
    assert any(sz.frissit(x) for x in jel)


# N egymást követő mérés

def test_egymast_koveto_rovid_tuske_nem_riaszt():
    sz = EgymastKoveto(kuszob=8.0, n=24)
    jel = [5.0] * 10 + [9.0] * 20 + [5.0] * 10
    assert not any(sz.frissit(x) for x in jel)


def test_egymast_koveto_tartos_hiba_riaszt_a_24_meresnel():
    sz = EgymastKoveto(kuszob=8.0, n=24)
    jel = [5.0] * 10 + [8.5] * 30
    eredmeny = [sz.frissit(x) for x in jel]
    assert eredmeny.index(True) == 10 + 24 - 1


def test_egymast_koveto_egy_alacsony_meres_nullaz():
    sz = EgymastKoveto(kuszob=8.0, n=5)
    jel = [9.0] * 4 + [7.0] + [9.0] * 4
    assert not any(sz.frissit(x) for x in jel)


# Mozgóátlag

def test_mozgoatlag_amig_nincs_eleg_adat_nem_riaszt():
    sz = MozgoAtlag(kuszob=8.0, ablak=24)
    assert not any(sz.frissit(20.0) for _ in range(23))
    assert sz.frissit(20.0) is True


def test_mozgoatlag_rovid_tuske_nem_riaszt():
    sz = MozgoAtlag(kuszob=8.0, ablak=24)
    jel = [5.0] * 30 + [10.0] * 6 + [5.0] * 30
    assert not any(sz.frissit(x) for x in jel)


def test_mozgoatlag_tartos_emelkedes_riaszt():
    sz = MozgoAtlag(kuszob=8.0, ablak=24)
    jel = [5.0] * 30 + [9.0] * 60
    assert any(sz.frissit(x) for x in jel)
