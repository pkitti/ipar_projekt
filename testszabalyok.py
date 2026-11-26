from szabalyok import FixKuszob, EgymastKoveto
 
def test_fix_kuszob_riaszt_8_felett():
    sz = FixKuszob(8.0)
    assert sz.frissit(8.1) is True
    assert sz.frissit(7.9) is False
 
def test_rovid_ajtonyitas_nem_riaszt():
    sz = EgymastKoveto(kuszob=8.0, n=24)
    jel = [5.0] * 10 + [9.0] * 20 + [5.0] * 10     # 100 s-os tüske
    assert not any(sz.frissit(x) for x in jel)
 
def test_tartos_hiba_riaszt():
    sz = EgymastKoveto(kuszob=8.0, n=24)
    jel = [5.0] * 10 + [8.5] * 30
    eredmeny = [sz.frissit(x) for x in jel]
    assert eredmeny.index(True) == 10 + 24 - 1      # pontosan a 24. magas mérésnél
