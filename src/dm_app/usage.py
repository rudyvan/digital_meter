#!/usr/bin/python3

import datetime
import json
import os
import time
from ..app import pi
from ..config import usage_columns, usage_rows, day_peak_columns

class Usage:
    def __init__(self, *args, **kwargs):
        self.producing = False
        self.prev_kW_min = 0.0
        super().__init__(*args, **kwargs)

    # unfortunately namedtuples cannot be used in pickle, so for day_peak we have to use a list
    _day_peak_zero = [0, None]

    @property
    def zero_cumul(self):
        if not hasattr(self, "_zero_cumul"):
            self._zero_cumul = [0 for _ in range(len(usage_rows))]
        return self._zero_cumul

    def get_delta_cumul(self, new_cumul, old_cumul):
        """ calculate the difference between 2 cumuls, one value per row of usage_rows.
            - the meter values can flip over, f.e. when the meter goes from 9999 to 0, the difference is 1, not -9999
            - every money row is the volume used since the previous reading times the rate of today.
              It is never the difference of "whole meter reading x rate": that makes the totals jump with
              meter reading x rate change each time rates.json is edited """
        # the counter flipped over if new < old
        get_diff_meter_flips = lambda old, new: 10**(len(str(abs(old)).partition(".")[0])) + new - old if abs(new) < abs(old) else new - old
        row = usage_rows.index
        diff = lambda r: new_cumul[row(r)] - old_cumul[row(r)]
        delta = {r: get_diff_meter_flips(old_cumul[row(r)], new_cumul[row(r)]) for r in ["+Day", "-Day", "+Night", "-Night"]}
        delta["Σ kWh"] = delta["+Day"] - delta["-Day"] + delta["+Night"] - delta["-Night"]
        delta["+€ Day"] = delta["+Day"] * self.e_rate["+"]["Day"]
        delta["-€ Day"] = delta["-Day"] * self.e_rate["-"]["Day"]
        delta["+€ Night"] = delta["+Night"] * self.e_rate["+"]["Night"]
        delta["-€ Night"] = delta["-Night"] * self.e_rate["-"]["Night"]
        delta["Σ € kWh"] = delta["+€ Day"] - delta["-€ Day"] + delta["+€ Night"] - delta["-€ Night"]
        delta["m3 Gas"] = diff("m3 Gas")
        delta["Σ € Gas"] = delta["m3 Gas"] * self.g_rate
        delta["m3 Water"] = diff("m3 Water")
        delta["Σ € Water"] = delta["m3 Water"] * self.w_rate
        return [delta[r] for r in usage_rows]

    def set_data(self):
        # make a default data structure, read actual from pickle if any, else start from this
        self.data = {"meters": {"Electricity": {"+Day": 0, "-Day": 0, "+Night": 0, "-Night": 0, "unit": "kWh"},
                                "Gas": {"value": 0, "time": datetime.datetime.now(), "unit": "m3"},
                                "Water": {"value": 0, "time": datetime.datetime.now(), "unit": "m3"}},
                     "usage": dict((x, self.zero_cumul[:]) for x in usage_columns),
                     "cur_time": datetime.datetime.now(),
                     "start_time": datetime.datetime.now(),
                     "day_peak": dict((x, Usage._day_peak_zero[:]) for x in day_peak_columns),
                                           #  peak value, time of peak
                     "quarter_peak": 0}

    @property
    def rates_dct(self):
        if not hasattr(self, "_rates_dct"):
            self._rates_dct = json.loads(open(os.path.join(os.path.dirname(__file__), "..", "rates.json")).read())
        return self._rates_dct

    def set_pointers(self):
        # these pointer must be set before self.data is used (after restore or creation)
        self.e_meter = self.data["meters"]["Electricity"]
        self.meters = self.data["meters"]
        self.usage = self.data["usage"]                # beware, self.usage is updated automatically
        self.day_peak = self.data["day_peak"]
        self.peak_forecast = self.data["quarter_peak"]
        # pointers into rates_dct
        self.e_rate = self.rates_dct["Electricity"]
        self.g_rate = self.rates_dct["Gas"]["+"]
        self.w_rate = self.rates_dct["Water"]["+"]

    def json_it(self, dct):
        """ dump the data in json format"""
        encode_JSON = lambda x: self.ts_str(x) if isinstance(x, datetime.datetime) else repr(x)
        return json.dumps(dct, indent=4, sort_keys=True, default=encode_JSON)

    def json_file(self, dct, file_path):
        """ dump the data in json format in file_path.
            Written to a temporary file first, so a power cut never leaves half a file behind """
        with open(f"{file_path}.tmp", "w") as f:
            f.write(self.json_it(dct))
        os.replace(f"{file_path}.tmp", file_path)

    def json_history(self):
        """ the data of the day that just ended, kept in history_dir under the date of that day """
        self.json_file(self.data, f"{pi.log_app.prefix_history}data.json")

    # The meter sends a telegram every second. Writing the state files at that pace wears out the SD card, so they
    # are written once per save_every_s, and directly at the moments that matter (new day, new day peak, stop).
    # Nothing is lost by this: the state holds the meter totals of the last saved reading, so after a restart
    # the first difference simply covers the time in between.
    save_every_s = 60

    def _is_due(self, what, force):
        now = time.monotonic()
        if force or now - getattr(self, f"_last_{what}", -self.save_every_s) >= self.save_every_s:
            setattr(self, f"_last_{what}", now)
            return True
        return False

    def save_state(self, force=False):
        """ save the state (self.data) to the pickle file, see save_every_s """
        if hasattr(self, "data") and self._is_due("save_state", force):
            pi.pickle_app.var_save(self)

    def json_snapshot(self, force=False):
        """ write data.json, the readable copy of the current state, next to the application, see save_every_s.
            It used to be written over the history file of the day before, all day long """
        if hasattr(self, "data") and self._is_due("json_snapshot", force):
            self.json_file(self.data, "data.json")

    def update_quarter_peak(self):
        self.clock_todo = 15*60  # seconds in a quarter
        self.clock_done = (self.cur_time.minute % 15) * 60 + self.cur_time.second  # seconds in the current quarter
        if not all(hasattr(self, x) for x in ["prev_time", "cur_time"]):
            self.peak_gap_style = "green"
            return False
        self.new_peak_forecast = self.quarter_peak
        if clock_step := (self.cur_time - self.prev_time).total_seconds():
            peak_step = self.quarter_peak - self.data["prev_quarter_peak"]
            self.new_peak_forecast += peak_step / clock_step * (self.clock_todo - self.clock_done)
        # for the first 5 seconds in the quarter, if the peak forecast is not within 1kW of the prev_quarter_peak,
        # then use the prev_quarter_peak as the forecast peak
        if self.clock_done > 5 or abs(self.peak_forecast - self.new_peak_forecast) < 1.0:
            self.peak_forecast = self.new_peak_forecast
        # check against the day peak
        if (self.clock_todo - self.clock_done) < 5:
            if self.peak_forecast > self.day_peak["Today"][0]:
                # add nty new peak for the day
                self.day_peak["Today"] = [self.peak_forecast, self.cur_time-datetime.timedelta(seconds=self.clock_done)]
                pi.log_app.add(f"New Day Peak - {self.day_peak['Today']=}")
                self.save_state(force=True)
        # beware, when producing energy, the quarter_peak is ZERO
        self.peak_gap = self.month_peak['value']-self.peak_forecast
        self.peak_gap_style = "green" if self.peak_gap > 0 else "red"
        return True

    @property
    def sum_utilities(self):
        """ calculate the sum of all utilities at the spot to ensure it is always a correct sum when used"""
        if not hasattr(self, "usage"):
            return [f"{x:.2f}" for x in self.zero_cumul]
        # make the sum of water, gas and electricity for each column in usage
        self.usage["Σ € Utilities"] = [f"{sum(self.usage[c][usage_rows.index(r)] for r in ['Σ € kWh', 'Σ € Gas', 'Σ € Water']):.2f}" for c in usage_columns]
        return self.usage["Σ € Utilities"]


    def update_usage(self):
        """ calculate delta between 2 readings for electricity day/night produced/consumed, water and or gas
            use the meter timestamp for the day/week/month/year transition and reset
        return True if usage has been calculated, else False"""
        def end_of(period):
            str_period = f"{', '.join(f'{u}={self.usage[period][x]:.2f}' for x, u in enumerate(usage_rows))}"
            pi.log_app.add(f"{period} Ended --> {self.sum_utilities[usage_columns.index(period)]} Σ € Utilities\n{str_period}")
            self.usage[period] = self.zero_cumul[:]
        def end_of_day():
            self.json_history()
            # move the usage and day_peak one day back
            for old, prev in [("Day-3", "Day-2"), ("Day-2", "Day-1"), ("Day-1", "Today")]:
                if prev in self.usage:
                    self.usage[old] = self.usage[prev].copy()
                if prev in self.day_peak:
                    self.day_peak[old] = self.day_peak[prev].copy()
            end_of("Today")
            pi.log_app.add(f"Day Peak - {self.day_peak['Today']=}")
            self.day_peak["Today"] = Usage._day_peak_zero[:]
        # 1. if no current time then return
        if not hasattr(self, "cur_time"):
            return False
        # 2. update meters values in self.data
        self.e_meter["+Day"] = self.kwH_day_plus
        self.e_meter["-Day"] = self.kwH_day_min
        self.e_meter["+Night"] = self.kwH_night_plus
        self.e_meter["-Night"] = self.kwH_night_min
        get_v = lambda nme: 0 if not hasattr(self, nme) else getattr(self, nme).get("value", 0)
        # 3. current total of the meters
        self.now_cumul = \
            [self.kwH_day_plus, self.kwH_day_min, self.kwH_night_plus, self.kwH_night_min,
             self.kwH_day_plus - self.kwH_day_min + self.kwH_night_plus - self.kwH_night_min,
             self.kwH_day_plus * self.e_rate["+"]["Day"], self.kwH_day_min * self.e_rate["-"]["Day"],
             self.kwH_night_plus * self.e_rate["+"]["Night"], self.kwH_night_min * self.e_rate["-"]["Night"],
             self.kwH_day_plus * self.e_rate["+"]["Day"] - self.kwH_day_min * self.e_rate["-"]["Day"] +
             self.kwH_night_plus * self.e_rate["+"]["Night"] - self.kwH_night_min * self.e_rate["-"]["Night"],
             get_v("gas_meter"), get_v("gas_meter") * self.g_rate,
             get_v("water_meter"), get_v("water_meter") * self.w_rate]
        # 4. when have prev_time, a previous total exists and the difference is 'added', else add zero and set prev_time
        new_day = False
        if "cumul" in self.data:
            self.prev_cumul = self.data["cumul"]
            self.prev_time = self.data["cur_time"]
            # day processing is possible as we have a previous measurement
            self.delta_cumul = self.get_delta_cumul(self.now_cumul, self.prev_cumul)
            if self.prev_time.day != self.cur_time.day:
                # a new day has started, push the last data as json file
                new_day = True
                end_of_day()
                # check if a new week, month or year has started
                if self.prev_time.weekday() == 6:
                    end_of("Week")
                if self.prev_time.month != self.cur_time.month:
                    end_of("Month")
                if self.prev_time.year != self.cur_time.year:
                    end_of("Year")
                # save and restart the log
                pi.log_app.log_restart()
        else:  # first time, no previous measurement
            self.delta_cumul = self.zero_cumul[:]
            self.prev_time = self.cur_time
            self.data["quarter_peak"] = 0
        # 5. add the difference between both measurements to the usage
        for period in usage_columns:
            if "Day-" in period:
                continue  # these are not updated
            for pos, val in enumerate(self.delta_cumul):
                self.usage[period][pos] += val
        # 6. update Σ € Utilities
        self.data["cur_time"] = self.cur_time
        self.data["cumul"] = self.now_cumul
        # 2026-01-22: example of making correction in the usage data
        # index 9 = "Σ € kWh" in usage_rows
        # if self.data["usage"]["Day-3"][9] < 0:
        #     self.data["usage"]["Day-3"][9]=22.28
        #     self.data["usage"]["Week"][9]=65.42+13.20
        #     self.data["usage"]["Month"][9]=269.88+0.01+156.99
        #     self.data["usage"]["Year"][9]=269.88+0.01+156.99
        self.data["prev_quarter_peak"], self.data["quarter_peak"] = self.data["quarter_peak"], self.quarter_peak
        self.sum_utilities
        self.save_state(force=new_day)
        # 7. make special notification when producing energy, but make a dead band of 1 kW to avoid flooding messages
        if self.producing and self.kW_plus > 0.5:
            self.producing = False
            pi.log_app.add("Producing stopped")
            self.prev_kW_min = self.kW_min
        elif not self.producing and self.kW_min > 0.5:
            self.producing = True
            pi.log_app.add(f"Producing Energy Started {self.kW_min=}")
        if self.producing and abs(self.kW_min - self.prev_kW_min) > 2:
            pi.log_app.add(f"Producing Energy going {'up' if self.kW_min > self.prev_kW_min else 'down'} {self.kW_min=}")
            self.prev_kW_min = self.kW_min
        # 7. update the quarter_peak
        return self.update_quarter_peak()

