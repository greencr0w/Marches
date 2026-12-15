import pytest

from app.modules.characters import dice


def test_parse_and_bounds():
    assert str(dice.parse("4d6kh3")) == "4d6kh3"
    assert str(dice.parse(" 2D6 + 6 ")) == "2d6+6"
    for bad in ("", "d6", "4d6kh4", "21d6", "1d1", "4d6x3", "1d6+100"):
        with pytest.raises(ValueError):
            dice.parse(bad)


def test_keep_and_drop():
    for _ in range(200):
        r = dice.roll(dice.parse("4d6kh3"))
        assert len(r["dice"]) == 4 and len(r["kept"]) == 3
        assert sorted(r["kept"]) == sorted(r["dice"])[1:]
        assert 3 <= r["total"] <= 18
        low = dice.roll(dice.parse("2d20kl1"))
        assert low["kept"] == [min(low["dice"])]
        dl = dice.roll(dice.parse("4d6dl1-1"))
        assert dl["total"] == sum(sorted(dl["dice"])[1:]) - 1


def test_every_face_comes_up():
    assert {dice.die(6) for _ in range(500)} == {1, 2, 3, 4, 5, 6}
