"""Re-fly run_multipass.py's flights, logging the hourly balloon track so
long-mission release policies can be evaluated after the fact
(long_mission_recovery.py).

Same approach as track_slow.py, but instead of copying the controller this
wraps europe_ble.EuropeArena in the worker so that run_multipass.fly runs
unmodified, step for step, and every 20th step (1 h) the state is appended
to a track. run_multipass.py is not modified. Each job is the same tuple
run_multipass.main builds (same seeds), so the 1st-of-month flights must
reproduce results/multipass_2025_nochina_bat10000_thrust3_canada_era5.jsonl;
--mid adds flights launched on the 15th (new seeds) for more samples.

Env as run_multipass.py (set here before import, inherited by workers):
  WIND_GRID=data/era5_band_2025.npz LAUNCH_SET=canada MAX_DAYS=60
  BATTERY_WH=10000 THRUST_MS=3
A 30-day mission is the first 30 days of the 60-day track: MAX_DAYS only
sets the loop limit, so nothing before day 30 depends on it.

Outputs: results/multipass_tracks_canada_era5.csv (one row per flight-hour),
results/multipass_tracks_canada_era5_summary.jsonl (run_multipass's per-flight
dict, plus 'flight').
Usage: python track_multipass.py [--procs 6] [--mid] [--limit N]
"""
import csv
import datetime as dt
import json
import multiprocessing as mp
import os
import sys
import time

for k, v in dict(WIND_GRID='data/era5_band_2025.npz', LAUNCH_SET='canada',
                 MAX_DAYS='60', BATTERY_WH='10000', THRUST_MS='3').items():
  os.environ.setdefault(k, v)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_multipass as rmp  # noqa: E402

_TRACK = []


def _patch():
  import europe_ble as eb
  if getattr(eb.EuropeArena, '_logged', False):
    return eb
  base = eb.EuropeArena

  class LoggedArena(base):
    _logged = True

    def __init__(self, *a, **kw):
      super().__init__(*a, **kw)
      self._n = 0
      self._log()

    def _log(self):
      s = self.get_balloon_state()
      _TRACK.append(dict(
          step=self._n, h=self._n * rmp.STEP_MIN / 60,
          hours=round((s.date_time - eb.T0).total_seconds() / 3600, 3),
          lat=round(s.latlng.lat().degrees, 4), lon=round(s.latlng.lng().degrees, 4),
          pa=round(float(s.pressure), 1),
          bat_wh=round(s.battery_charge.watt_hours, 1),
          solar_w=round(s.solar_charging.watts, 1),
          sp_pa=round(float(s.superpressure), 1)))

    def step(self, action):
      out = super().step(action)
      self._n += 1
      if self._n % 20 == 0:
        self._log()
      return out

  eb.EuropeArena = LoggedArena
  return eb


def fly_track(job):
  _patch()
  _TRACK.clear()
  r = rmp.fly(job)
  site, _, _, start, seed = job
  fid = f'{site}_{start.date().isoformat()}_{seed}'
  r['flight'] = fid
  track = [dict(flight=fid, site=site, start=start.date().isoformat(), seed=seed, **row)
           for row in _TRACK]
  return r, track


def jobs(mid):
  import europe_ble as eb
  year = int(os.environ.get('YEAR', eb.T0.year))
  starts = [dt.datetime(year, m, 1, 6, tzinfo=dt.timezone.utc) for m in range(1, 13)]
  sites = list(rmp.CANADA_LAUNCH.items())
  out = [(n, la, lo, st, 104729 * i + 17 * j)
         for i, (n, (la, lo)) in enumerate(sites) for j, st in enumerate(starts)]
  if mid:  # 15th of each month, seeds disjoint from the 1st-of-month set
    out += [(n, la, lo, st.replace(day=15), 104729 * i + 17 * j + 7)
            for i, (n, (la, lo)) in enumerate(sites) for j, st in enumerate(starts)]
  return out


def main():
  procs = int(sys.argv[sys.argv.index('--procs') + 1]) if '--procs' in sys.argv else 6
  limit = int(sys.argv[sys.argv.index('--limit') + 1]) if '--limit' in sys.argv else None
  js = jobs('--mid' in sys.argv)
  if limit:
    js = js[:limit]
  tag = os.environ.get('TAG', '_canada_era5')
  out_t = f'results/multipass_tracks{tag}.csv'
  out_s = f'results/multipass_tracks{tag}_summary.jsonl'
  t = time.time()
  with mp.get_context('spawn').Pool(procs) as pool, open(out_t, 'w') as ft, open(out_s, 'w') as fs:
    wt = None
    for k, (r, track) in enumerate(pool.imap_unordered(fly_track, js)):
      if wt is None:
        wt = csv.DictWriter(ft, fieldnames=list(track[0])); wt.writeheader()
      wt.writerows(track); fs.write(json.dumps(r) + '\n'); ft.flush(); fs.flush()
      print(f'{k + 1}/{len(js)} {r["site"]:>13} {r["start"]} {r["days"]:6.1f}d '
            f'europe={r["europe_days"]:5.1f}d canada={r["canada_days"]:5.1f}d {r["end"]} '
            f'({time.time() - t:.0f}s)', flush=True)


if __name__ == '__main__':
  main()
