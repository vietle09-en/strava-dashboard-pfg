from strava_pfg.cli import main


def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("STRAVA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("STRAVA_GIAI_DIR", str(tmp_path / "giai"))


def test_tao_giai_chi_voi_ma_va_2_moc(monkeypatch, tmp_path, capsys):
    _env(monkeypatch, tmp_path)
    rc = main(["tao-giai", "--ma", "2027-tam-long",
               "--bat-dau", "2027-03-01 05:00:00", "--ket-thuc", "2027-04-30 21:30:00"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "2027-03-01 05:00:00" in out and "2027-04-30 21:30:00" in out
    assert main(["xem-giai"]) == 0


def test_tao_giai_loi_tra_ma_2(monkeypatch, tmp_path, capsys):
    _env(monkeypatch, tmp_path)
    rc = main(["tao-giai", "--ma", "x-1", "--bat-dau", "2027-03-01 05:00", "--ket-thuc", "2027-04-01"])
    assert rc == 2
    assert "sai định dạng" in capsys.readouterr().err


def test_nang_cap_db_cli(monkeypatch, tmp_path, capsys):
    _env(monkeypatch, tmp_path)
    assert main(["nang-cap-db"]) == 0
    assert main(["nang-cap-db"]) == 0
    assert "không cần nâng cấp" in capsys.readouterr().out
