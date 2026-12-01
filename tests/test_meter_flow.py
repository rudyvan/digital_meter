import asyncio
import pickle

import pytest
from conftest import make_telegram

from src.config import usage_rows

ROW = usage_rows.index


def feed(meter, telegram):
    return asyncio.run(meter.process_telegram(telegram))


def test_usage_follows_the_meter(meter):
    assert feed(meter, make_telegram(day_plus=100.0, ts="261130174230W"))
    assert feed(meter, make_telegram(day_plus=101.5, gas=1235.567, ts="261130174231W"))
    today = meter.usage["Today"]
    assert today[ROW("+Day")] == pytest.approx(1.5)
    assert today[ROW("Σ kWh")] == pytest.approx(1.5)
    assert today[ROW("+€ Day")] == pytest.approx(1.5 * meter.e_rate["+"]["Day"])
    assert today[ROW("Σ € kWh")] == pytest.approx(1.5 * meter.e_rate["+"]["Day"])
    assert today[ROW("m3 Gas")] == pytest.approx(1.0)
    assert today[ROW("Σ € Gas")] == pytest.approx(1.0 * meter.g_rate)
    assert meter.log.errors() == []


def test_rate_change_does_not_make_the_totals_jump(meter):
    """the January 2026 problem: after editing rates.json the euro totals jumped with meter reading x rate change"""
    feed(meter, make_telegram(day_plus=20000.0, night_plus=30000.0, gas=5000.0, ts="261130174230W"))
    meter.e_rate["+"]["Day"] += 0.05
    meter.e_rate["+"]["Night"] += 0.05
    meter.g_rate += 0.5
    feed(meter, make_telegram(day_plus=20001.0, night_plus=30000.0, gas=5000.0, ts="261130174231W"))
    today = meter.usage["Today"]
    assert today[ROW("Σ € kWh")] == pytest.approx(1.0 * meter.e_rate["+"]["Day"])   # not 2500 euro more
    assert today[ROW("Σ € Gas")] == pytest.approx(0.0)                               # not 2500 euro more


def test_feeding_back_lowers_the_cost(meter):
    feed(meter, make_telegram(day_min=10.0, ts="261130174230W"))
    feed(meter, make_telegram(day_min=12.0, ts="261130174231W"))
    today = meter.usage["Today"]
    assert today[ROW("Σ kWh")] == pytest.approx(-2.0)
    assert today[ROW("Σ € kWh")] == pytest.approx(-2.0 * meter.e_rate["-"]["Day"])


def test_bad_telegrams_are_dropped_and_good_ones_continue(meter):
    garbled = bytearray(make_telegram())
    garbled[60] = 0xFF
    feed(meter, make_telegram(day_plus=100.0, ts="261130174230W"))
    assert not feed(meter, bytes(garbled))
    assert meter.bad_telegrams == 1 and len(meter.log.errors()) == 1
    assert feed(meter, make_telegram(day_plus=100.5, ts="261130174232W"))
    assert meter.bad_telegrams == 0
    assert meter.usage["Today"][ROW("+Day")] == pytest.approx(0.5)


def test_application_stops_when_every_telegram_is_bad(meter):
    garbled = bytearray(make_telegram())
    garbled[60] = 0xFF
    with pytest.raises(RuntimeError):
        for _ in range(meter.max_bad_telegrams + 1):        # the first one after a start does not count
            feed(meter, bytes(garbled))
    # the log is not flooded: the first three, not all thirty
    assert len(meter.log.errors()) == 3


def test_state_file_is_written_once_a_minute_not_every_second(meter, monkeypatch, tmp_path):
    saves = []
    real_save = meter.save_state.__func__.__globals__["pi"].pickle_app.var_save
    monkeypatch.setattr("src.app.pi.pickle_app.var_save", lambda selfie: (saves.append(1), real_save(selfie)))
    clock = [1000.0]
    monkeypatch.setattr("src.dm_app.usage.time.monotonic", lambda: clock[0])
    for second in range(120):
        clock[0] = 1000.0 + second
        feed(meter, make_telegram(day_plus=100.0 + second / 1000, ts=f"2611301742{second % 60:02d}W"
                                  if second < 60 else f"2611301743{second % 60:02d}W"))
    assert len(saves) == 2
    # and what is on disk is a complete, readable state with no temporary file left behind
    with open(tmp_path / "data.pickle", "rb") as f:
        assert pickle.load(f)["meters"]["Electricity"]["+Day"] >= 100.0
    assert not (tmp_path / "data.pickle.tmp").exists()
    # the readable copy sits next to the application, the history folder only gets a file when a day ends
    assert (tmp_path / "data.json").exists() and not (tmp_path / "data.json.tmp").exists()
    assert not list((tmp_path / "history").iterdir())


def test_restart_from_an_older_state_loses_nothing(meter):
    feed(meter, make_telegram(day_plus=100.0, ts="261130174230W"))
    meter.save_state(force=True)
    saved = pickle.loads(pickle.dumps(meter.data))
    feed(meter, make_telegram(day_plus=100.4, ts="261130174300W"))     # booked in memory only, then power cut
    meter.data = saved
    meter.set_pointers()
    feed(meter, make_telegram(day_plus=101.0, ts="261130174400W"))
    assert meter.usage["Today"][ROW("+Day")] == pytest.approx(1.0)


def test_unreadable_state_file_is_kept_aside(meter, tmp_path):
    (tmp_path / "data.pickle").write_bytes(b"not a pickle")
    from src.app import pi
    pi.pickle_app.var_restore(meter)
    assert [p.name for p in tmp_path.glob("data.pickle.unreadable-*")]


def test_screen_renders(meter):
    from src.app import pi
    feed(meter, make_telegram(ts="261130174230W"))
    feed(meter, make_telegram(day_plus=124.0, ts="261130174231W"))
    pi.console.print(meter.layout)
    text = pi.console.file.getvalue()
    assert "Digital Meter" in text and "Quarters Peak" in text and "Months Peak" in text


def test_end_of_day_keeps_the_ended_day_in_the_history_folder(meter, tmp_path):
    import json
    feed(meter, make_telegram(day_plus=100.0, ts="261130235958W"))
    feed(meter, make_telegram(day_plus=103.0, ts="261130235959W"))
    feed(meter, make_telegram(day_plus=103.5, ts="261201000001W"))      # a new day, and a new month
    history = json.loads((tmp_path / "history" / "11-29_data.json").read_text())   # the name comes from the test logger
    assert history["usage"]["Today"][ROW("+Day")] == pytest.approx(3.0)           # the ended day, as before
    assert meter.usage["Day-1"][ROW("+Day")] == pytest.approx(3.0)
    # the reading that crosses midnight is booked on the new day (and the new month), also as before
    assert meter.usage["Today"][ROW("+Day")] == pytest.approx(0.5)
    assert meter.usage["Month"][ROW("+Day")] == pytest.approx(0.5)
    # later readings of the new day do not touch the file of the ended day any more
    feed(meter, make_telegram(day_plus=109.0, ts="261201000500W"))
    meter.json_snapshot(force=True)
    assert json.loads((tmp_path / "history" / "11-29_data.json").read_text()) == history


def test_a_cut_off_first_telegram_after_a_start_is_skipped_silently(meter):
    garbled = bytearray(make_telegram())
    garbled[60] = 0xFF
    assert not feed(meter, bytes(garbled))
    assert meter.bad_telegrams == 0 and meter.log.errors() == []
    assert not feed(meter, bytes(garbled))                  # a second one is reported
    assert meter.bad_telegrams == 1 and len(meter.log.errors()) == 1
