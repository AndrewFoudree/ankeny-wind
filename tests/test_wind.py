import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import wind  # noqa: E402

CFG = {
    "place": "Test",
    "alert_arc": {"label": "north or east", "from_deg": 337.5, "to_deg": 112.5},
    "daytime": {"first_hour": 7, "last_hour": 20},
    "min_share": 0.5,
}


def test_arc_wraps_through_north():
    for deg in (337.5, 350, 0, 45, 90, 112.5):
        assert wind.in_arc(deg, 337.5, 112.5), deg
    for deg in (113, 180, 270, 337):
        assert not wind.in_arc(deg, 337.5, 112.5), deg


def test_arc_without_wrap():
    assert wind.in_arc(250, 247.5, 292.5)
    assert not wind.in_arc(300, 247.5, 292.5)


def test_compass():
    assert wind.compass(0) == "N"
    assert wind.compass(359) == "N"
    assert wind.compass(90) == "E"
    assert wind.compass(225) == "SW"
    assert wind.compass(300) == "WNW"


def _day(directions, date="2027-01-05"):
    return [{"time": f"{date}T{h:02d}:00", "direction_deg": d, "speed_mph": 5, "gust_mph": 9}
            for h, d in zip(range(24), directions)]


def test_half_the_daytime_is_enough():
    # hours 0-6 and 21-23 are night and must not count either way
    dirs = [0] * 7 + [10] * 7 + [200] * 7 + [0] * 3
    v = wind.day_verdicts(_day(dirs), CFG)["2027-01-05"]
    assert (v["matching_hours"], v["daytime_hours"]) == (7, 14)
    assert v["alert"]
    assert v["first_match"] == "07:00" and v["last_match"] == "13:00"


def test_mostly_south_is_no_alert():
    dirs = [0] * 7 + [10] * 6 + [200] * 8 + [0] * 3
    v = wind.day_verdicts(_day(dirs), CFG)["2027-01-05"]
    assert not v["alert"]


def test_mean_direction_is_circular():
    assert wind.compass(wind._mean_direction(_day([350, 10]))) == "N"


def test_upsert_history_overwrites_by_time(tmp_path):
    p = tmp_path / "h.csv"
    wind.upsert_history([{"time": "2027-01-01T00:00", "direction_deg": 1, "speed_mph": 2, "gust_mph": 3}], p)
    n = wind.upsert_history([{"time": "2027-01-01T00:00", "direction_deg": 9, "speed_mph": 2, "gust_mph": 3},
                             {"time": "2027-01-01T01:00", "direction_deg": 5, "speed_mph": 2, "gust_mph": 3}], p)
    assert n == 2
    assert "2027-01-01T00:00,9," in p.read_text()
