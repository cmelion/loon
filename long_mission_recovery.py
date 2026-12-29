"""Long missions with radio recovery: can 99-99.9% recovery coexist with
14+ useful days per flight? Plus payload economics and a separate H2 store.

Inputs: results/multipass_tracks_canada_era5.csv (hourly tracks of the
Canada-launched hemispheric flights, track_multipass.py: ERA5 band grid,
10 kWh battery emulation, 3 m/s latitude-hold thrust, 60 days), and
results/multipass_tracks_canada_era5_summary.jsonl (end mode per flight).

1. Release (glide_tuning / forecast_release logic, unchanged physics): the
   recommended glider (L/D 14, 20 kg/m^2, crab + speed-to-fly). At every
   flight-hour the nominal glide to every site within 500 km is simulated on
   the ERA5 band grid (150-30 hPa, tapered 150 hPa wind below, ring in
   longitude and year). Policy causal120-100: release when a site is
   reachable with >= 100 km margin now and none is forecast reachable in the
   next 120 h, restricted to hours in [L days, D days] (minimum mission L,
   envelope life / deadline D). Robustness Monte Carlo per release as in
   glide_tuning (bias U(0,5) m/s, AR(1) 1 m/s gusts, taper U(0.1,1)).
   Unplanned flight ends (power, pressure) are bounded two ways:
     foreseen    the operator sees the end coming >= 5 days ahead
                 (the track's end is treated like the deadline);
     unforeseen  a decision at hour j needs the track to run to j+120 h,
                 so a flight that dies inside the lookahead is lost unless
                 it was already released (lower bound).
   Site sets: EU (the 21 coverage stations, release only over the Europe
   region, as in forecast_release), +NA (Nordic and Atlantic coasts),
   +CA (Canada), ALL. Release anywhere within reach for the extended sets.
2. Payload economics and fleet cost (cost_model / combined_cost forms).
3. Separate compressed-H2 store for the class M vehicle (analytic,
   calibrated on the measured lift-gas fuel-cell burn rate).

Usage: python long_mission_recovery.py [--k 200] [--econ]
  --econ re-runs parts 2-3 from part 1's CSVs (needs results/powered_release.csv).
  GLIDE_GRID=data/era5_europe_2025.npz re-runs the glides on ERA5's full
  column (Europe only, -20..60E; use its EU rows only) as a taper check;
  OUT_TAG suffixes the output names.
Outputs: results/long_mission_recovery.csv, results/long_mission_flights.csv,
results/long_mission_economics.csv, results/long_mission_h2.csv
(results/long_mission_recovery.md is written by hand from these).
"""
import json
import math
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canada  # noqa: E402
import glide  # noqa: E402
import glide_batch as gb  # noqa: E402
from europe_ble import WindGrid  # noqa: E402
from run_drift import RECOVERY, in_region  # noqa: E402

TRACKS = os.environ.get('TRACKS', 'results/multipass_tracks_canada_era5.csv')
SUMMARY = TRACKS.replace('.csv', '_summary.jsonl')
GRID = os.environ.get('GLIDE_GRID', 'data/era5_band_2025.npz')
RANGE_KM, MARGIN_KM, LOOKAHEAD_H = 500.0, 100.0, 120
OUT_TAG = os.environ.get('OUT_TAG', '')
K = int(sys.argv[sys.argv.index('--k') + 1]) if '--k' in sys.argv else 200
YEAR_H = 8760.0
DAYS = np.array([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])

# Added recovery sites, ASSUMPTION (airfields / coastal towns; not surveyed).
NORDIC_ATL = {
    'Reykjavik': (64.1, -21.9), 'Akureyri': (65.7, -18.1), 'Torshavn': (62.0, -6.8),
    'Nuuk': (64.2, -51.7), 'Lerwick': (60.2, -1.1), 'Stornoway': (58.2, -6.4),
    'Shannon': (52.7, -8.9), 'A Coruna': (43.4, -8.4), 'Lajes (Azores)': (38.8, -27.1),
    'Brest': (48.4, -4.5), 'Bergen': (60.4, 5.3), 'Trondheim': (63.4, 10.4),
    'Bodo': (67.3, 14.4), 'Tromso': (69.7, 18.9), 'Kirkenes': (69.7, 30.0),
    'Lulea': (65.6, 22.1), 'Umea': (63.8, 20.3), 'Oulu': (65.0, 25.5),
    'Rovaniemi': (66.5, 25.7), 'Helsinki': (60.2, 24.9)}
CANADA = {
    'Vancouver': (49.3, -123.1), 'Prince George': (53.9, -122.7), 'Calgary': (51.0, -114.1),
    'Edmonton': (53.5, -113.5), 'Fort McMurray': (56.7, -111.4), 'Yellowknife': (62.5, -114.4),
    'Saskatoon': (52.1, -106.7), 'Winnipeg': (49.9, -97.1), 'Churchill': (58.8, -94.2),
    'Thunder Bay': (48.4, -89.2), 'Toronto': (43.7, -79.4), 'Ottawa': (45.4, -75.7),
    'Val-d\'Or': (48.1, -77.8), 'Quebec': (46.8, -71.2), 'Sept-Iles': (50.2, -66.4),
    'Goose Bay': (53.3, -60.4), 'Iqaluit': (63.7, -68.5), 'Moncton': (46.1, -64.8),
    'Halifax': (44.6, -63.6), 'Gander': (48.9, -54.6), "St John's": (47.6, -52.7)}
# EXCLUDE_SITES (comma list) drops sites, e.g. EXCLUDE_SITES=Sochi for a run
# without a recovery site in Russia (policy check; use with OUT_TAG).
_EXCL = set(filter(None, os.environ.get('EXCLUDE_SITES', '').split(',')))
EU = {k: v for k, v in RECOVERY.items() if k not in _EXCL}
SITES = list(EU.items()) + list(NORDIC_ATL.items()) + list(CANADA.items())
SITE_LAT = np.array([v[0] for _, v in SITES])
SITE_LON = np.array([v[1] for _, v in SITES])
GROUP = np.array(['EU'] * len(EU) + ['NA'] * len(NORDIC_ATL) + ['CA'] * len(CANADA))
SETS = {'EU': ('EU',), 'EU+NA': ('EU', 'NA'), 'EU+CA': ('EU', 'CA'), 'ALL': ('EU', 'NA', 'CA')}
EXT_KM = [0.0, 100.0, 200.0, 300.0]
WINDOWS = [(30, 0), (30, 10), (30, 20), (60, 0), (60, 10), (60, 20), (60, 30), (60, 40)]


class RingBatchGrid(gb.BatchGrid):
  """glide_batch.BatchGrid on a ring grid: wrap longitude and the year."""

  def __init__(self, grid):
    self.u, self.v = grid.u, grid.v
    self.lats, self.lons = grid.lats, grid.lons
    self.logp = grid.logp
    self.nt = grid.nt
    self.dt_h = getattr(grid, 'dt_h', 1.0)
    self.p_min = float(np.exp(self.logp.min()))
    self.p_max = float(np.exp(self.logp.max()))
    self.alt_pmax = float(gb.isa_altitude(np.array(self.p_max)))
    self.ring = getattr(grid, 'ring', False)

  def lookup(self, lat, lon, p, hours):
    if self.ring:
      lon = self.lons[0] + (np.asarray(lon) - self.lons[0]) % 360.0
    hours = np.asarray(hours) % YEAR_H
    return super().lookup(lat, lon, p, hours)


def design():
  t = pd.read_csv('results/glider_tuning_design_table.csv')
  r = t[(t.ld == 14.0) & (t.wing_kg_m2 == 20.0)].iloc[0]
  return dict(ld=14.0, sink_sl=float(r.sink_sl)), r


# ----------------------------------------------------------------------------
# 1. Release and recovery
# ----------------------------------------------------------------------------
def load():
  df = pd.read_csv(TRACKS).sort_values(['flight', 'step']).reset_index(drop=True)
  summ = {r['flight']: r for r in map(json.loads, open(SUMMARY))}
  lonw = ((df.lon.values + 180) % 360) - 180
  df['lonw'] = lonw
  df['eu'] = [in_region(a, b) for a, b in zip(df.lat.values, lonw)]
  df['ca'] = [canada.in_canada(a, b) for a, b in zip(df.lat.values, lonw)]
  df['dark'] = df.solar_w.values <= 0
  return df, summ


def candidates(df):
  dist = gb.haversine_km(df.lat.values[:, None], df.lonw.values[:, None],
                         SITE_LAT[None, :], SITE_LON[None, :])
  cand = (dist <= RANGE_KM) & (df.step.values[:, None] > 0)
  # Europe sites count only from over the Europe region in the EU set, but
  # the margin itself does not depend on the set, so compute every pair once.
  return dist, np.nonzero(cand)


def nominal(bg, df, rows, sites, dsg, chunk=150_000):
  out = np.full(len(rows), -np.inf)
  for a in range(0, len(rows), chunk):
    r, s = rows[a:a + chunk], sites[a:a + chunk]
    g = gb.glide_batch(bg, df.lat.values[r], df.lonw.values[r], df.pa.values[r],
                       df.hours.values[r], SITE_LAT[s], SITE_LON[s],
                       guidance='crab', stf=True, **dsg)
    out[a:a + chunk] = g['margin_km']
    print(f'  nominal glides {a + len(r):,}/{len(rows):,}', flush=True)
  return out


def choose(df, f_idx, M, summ, dmax, lmin, groups, foreseen, ext=0.0):
  """Release (row, site) per flight under causal120-100 within [lmin, dmax] days.
  ext: powered extension (km) the glider can fly after its glide, so a site
  counts as reachable at margin >= 100 - ext."""
  mask_site = np.isin(GROUP, groups)
  eu_only = groups == ('EU',)
  out = {}
  for f, ix in f_idx.items():
    h = df.h.values[ix]
    keep = (h <= 24 * dmax) & (df.step.values[ix] > 0)
    ix, h = ix[keep], h[keep]
    Mf = np.where(mask_site[None, :], M[ix], -np.inf)
    if eu_only:
      Mf = np.where(df.eu.values[ix][:, None], Mf, -np.inf)
    best, bsite = Mf.max(axis=1), Mf.argmax(axis=1)
    ok = (best >= MARGIN_KM - ext) & (h >= 24 * lmin)
    flown_h = summ[f]['days'] * 24
    planned_end = flown_h >= 24 * dmax - 1e-6 or summ[f]['end'] == 'MAX_DAYS'
    last_h = h[-1] if len(h) else 0.0
    k = None
    for j in np.flatnonzero(ok):
      fut = ok[j + 1:j + 1 + LOOKAHEAD_H]
      if fut.any():
        continue
      # Track runs out inside the lookahead: fine at the deadline; for an
      # unplanned end, only if the operator foresaw it.
      if h[j] + LOOKAHEAD_H > last_h and not planned_end and not foreseen:
        continue
      k = j
      break
    if k is None and foreseen and not planned_end:
      # an end seen coming before any post-L window: take the last window left
      early = np.flatnonzero(best >= MARGIN_KM - ext)
      k = early[-1] if len(early) else None
    out[f] = None if k is None else (ix[k], bsite[k])
  return out


def mc(bg, df, rel, dsg, k=K, seed=0):
  fl = [f for f, v in rel.items() if v is not None]
  if not fl:
    return {}
  rows = np.array([rel[f][0] for f in fl]); sites = np.array([rel[f][1] for f in fl])
  n = len(fl)
  rng = np.random.default_rng(seed)
  mag = rng.uniform(0, 5.0, (n, k)); ang = rng.uniform(0, 2 * np.pi, (n, k))
  taper = rng.uniform(0.1, 1.0, (n, k))
  rep = lambda a: np.repeat(a, k)
  r = gb.glide_batch(bg, rep(df.lat.values[rows]), rep(df.lonw.values[rows]),
                     rep(df.pa.values[rows]), rep(df.hours.values[rows]),
                     rep(SITE_LAT[sites]), rep(SITE_LON[sites]), guidance='crab', stf=True,
                     bias_u=(mag * np.sin(ang)).ravel(), bias_v=(mag * np.cos(ang)).ravel(),
                     taper=taper.ravel(), noise_sd=1.0, rng=rng, **dsg)
  miss = r['miss_km'].reshape(n, k)
  arrived = r['arrived'].reshape(n, k).mean(axis=1)
  return {f: (m, a) for f, m, a in zip(fl, miss, arrived)}


def reached(miss, ext):
  """Recovered: glide ends within REACH_KM of the site, or within REACH_KM + ext
  with a powered extension of ext km (ASSUMPTION: motor and energy on board)."""
  return float(np.mean(miss < glide.REACH_KM + ext))


def littles(vals, months):
  s = pd.Series(vals).groupby(pd.Series(months)).mean()
  d = DAYS[s.index.values - 1]
  return d.sum() / (d / s.values).sum()


def wilson_upper_loss(lost, n, z=1.96):
  """95% upper bound on the per-flight loss rate (Wilson, one-sided-ish)."""
  p = lost / n
  den = 1 + z * z / n
  c = p + z * z / (2 * n)
  return (c + z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / den


def part1(bg, df, summ, dsg):
  f_idx = {f: np.flatnonzero(df.flight.values == f) for f in dict.fromkeys(df.flight)}
  dist, (rows, sites) = candidates(df)
  print(f'{len(f_idx)} flights, {len(df):,} flight-hours, {len(rows):,} glide candidates', flush=True)
  t = time.time()
  marg = nominal(bg, df, rows, sites, dsg)
  print(f'  nominal done {time.time() - t:.0f}s', flush=True)
  M = np.full((len(df), len(SITES)), -np.inf)
  M[rows, sites] = marg
  months = {f: int(f.split('_')[1].split('-')[1]) for f in f_idx}
  res, per = [], []
  cache = {}
  combos = [(sn, g, d, l, fo, e) for sn, g in SETS.items() for d, l in WINDOWS
            for fo in (True, False) for e in EXT_KM]
  for set_name, groups, dmax, lmin, foreseen, ext in combos:
        rel = choose(df, f_idx, M, summ, dmax, lmin, groups, foreseen, ext)
        need = {f: v for f, v in rel.items() if v is not None and v not in cache}
        if need:
          out = mc(bg, df, need, dsg)
          for f, v in need.items():
            cache[v] = out[f]
        rec, arr, useful, eu_days, ca_days, mission = {}, {}, {}, {}, {}, {}
        for f, ix in f_idx.items():
          v = rel[f]
          h = df.h.values[ix]
          if v is None:
            end_row = ix[h <= 24 * dmax][-1]
            rec[f] = arr[f] = 0.0
          else:
            end_row = v[0]
            miss, arr[f] = cache[v]
            rec[f] = reached(miss, ext)
          sel = ix[(ix <= end_row)]
          eu_days[f] = df.eu.values[sel].sum() / 24
          ca_days[f] = df.ca.values[sel].sum() / 24
          useful[f] = eu_days[f] + ca_days[f]
          mission[f] = df.h.values[end_row] / 24
          per.append(dict(set=set_name, dmax=dmax, lmin=lmin, foreseen=foreseen, ext_km=ext, flight=f,
                          released=v is not None, site=SITES[v[1]][0] if v else '',
                          rec=round(rec[f], 4), net_arrival=round(arr[f], 4),
                          mission_d=round(mission[f], 2), eu_d=round(eu_days[f], 2),
                          ca_d=round(ca_days[f], 2), end=summ[f]['end']))
        fl = list(f_idx)
        n = len(fl)
        n_rel = sum(rel[f] is not None for f in fl)
        r_mean = np.mean([rec[f] for f in fl])
        lost_eq = n * (1 - r_mean)
        res.append(dict(
            set=set_name, dmax=dmax, lmin=lmin, end_assumption='foreseen' if foreseen else 'unforeseen',
            ext_km=ext,
            flights=n, released=n_rel, recovery=r_mean,
            loss_upper95=wilson_upper_loss(lost_eq, n),
            net_arrival=np.mean([arr[f] for f in fl]),
            useful_d_mean=np.mean([useful[f] for f in fl]),
            useful_d_littles=littles([useful[f] for f in fl], [months[f] for f in fl]),
            eu_d_mean=np.mean([eu_days[f] for f in fl]),
            eu_d_littles=littles([eu_days[f] for f in fl], [months[f] for f in fl]),
            ca_d_mean=np.mean([ca_days[f] for f in fl]),
            mission_d_mean=np.mean([mission[f] for f in fl]),
            share_ge14=np.mean([useful[f] >= 14 for f in fl])))
  t1 = pd.DataFrame(res)
  t1.to_csv(f'results/long_mission_recovery{OUT_TAG}.csv', index=False)
  pd.DataFrame(per).to_csv(f'results/long_mission_flights{OUT_TAG}.csv', index=False)
  return t1, M, f_idx


# ----------------------------------------------------------------------------
# 2. Payload economics
# ----------------------------------------------------------------------------
PAYLOAD_UNIT = 24_500            # combined_cost mid: €35k x 0.7, ASSUMPTION (light 40 kg payload)
BASE_FLEET, BASE_FLIGHT = 15.4e9, 37_147   # cost_model baseline fleet and per-flight (3.65 d dwell)
BASE_DWELL = 3.65
BASE_PAYLOAD_LINE = 16_785       # cost_model per-flight payload line (median)
BASE_REC, BASE_INTACT = 0.78, 0.95
ENVELOPE_LIGHT = 1_068           # combined_cost mid, redesigned 40 kg-payload envelope
# envelope_cost.py life_design(60), VOLUME mode cost vs payload: 40 kg €1,330,
# 100 kg €1,907, 150 kg €2,319. The redesigned-envelope figure is scaled by the
# same ratio. ASSUMPTION (the class M film at 2,380 Pa is heavier still).
ENV_RATIO = {40: 1.0, 100: 1_907 / 1_330, 150: 2_319 / 1_330}
OTHER_PER_FLIGHT = 587 + 127 + 1_267 + 156 + 320   # recovery (gig), H2, launch, network, regulatory
OVERHEAD = 0.15
ONEWAY = dict(rec=0.98, useful=1.98)   # TECHNICAL_ISSUES 1, 5-day forecast release


def consumed(rec, intact, life, refurb):
  """cost_model.balloon_model: lost + retired + refurbished, per flight."""
  r = rec * intact
  return (1 - r) + r / life + r * refurb


def payload_unit_basis(rec, intact, life, refurb, unit=PAYLOAD_UNIT):
  return unit * consumed(rec, intact, life, refurb)


def payload_line(rec, intact, life, refurb):
  """combined_cost's payload line with cost_model's RECOVERED_INTACT kept
  (scaled from cost_model's median payload line). Reproduces €12.0k a flight
  and €3.66 B / €6.7 B in the one-way mid case."""
  return (BASE_PAYLOAD_LINE * PAYLOAD_UNIT / 35_000 * consumed(rec, intact, life, refurb)
          / consumed(BASE_REC, BASE_INTACT, 15, 0.10))


def fleet_cost(rec, intact, life, refurb, eu_days, payload_kg=40, dwell_mult=1.0):
  """Scale cost_model's €15.4 B baseline by per-flight cost and Europe dwell.
  dwell_mult is combined_cost's launch-site-choice factor (1.35 in the one-way
  case); fixed Canada launch sites get 1.0. ASSUMPTION."""
  pf = (ENVELOPE_LIGHT * ENV_RATIO[payload_kg] + OTHER_PER_FLIGHT
        + payload_line(rec, intact, life, refurb)) * (1 + OVERHEAD)
  return BASE_FLEET * pf / BASE_FLIGHT * BASE_DWELL / eu_days / dwell_mult, pf


# (set, D, L, end foreseen, powered extension km, survivors only)
KEY_CASES = [('EU', 60, 20, False, 0, False), ('ALL', 60, 20, False, 0, False),
             ('ALL', 60, 20, True, 0, False), ('ALL', 60, 20, False, 300, False),
             ('ALL', 60, 20, True, 300, False), ('ALL', 60, 20, False, 300, True),
             ('ALL', 60, 30, True, 300, False), ('ALL', 30, 10, True, 300, False)]


def key_case_stats(per, months):
  out = []
  for sn, d, l, fo, e, surv in KEY_CASES:
    q = per[(per.set == sn) & (per.dmax == d) & (per.lmin == l) & (per.foreseen == fo) & (per.ext_km == e)]
    if surv:
      q = q[q.end == 'MAX_DAYS']
    m = [months[f] for f in q.flight]
    u = (q.eu_d + q.ca_d).values
    out.append(dict(case=f"{sn} D{d} L{l} {'foreseen' if fo else 'unforeseen'} ext{e:g}" + (' survivors' if surv else ''),
                    flights=len(q), recovery=q.rec.mean(), lost_eq=len(q) * (1 - q.rec.mean()),
                    loss_upper95=wilson_upper_loss(len(q) * (1 - q.rec.mean()), len(q)),
                    useful_d_mean=u.mean(), useful_d_littles=littles(list(u), m),
                    eu_d_littles=littles(list(q.eu_d.values), m), share_ge14=(u >= 14).mean(),
                    pkg=100, mult=1.0))
  # one-way (light vehicle) from powered_release.py, ERA5
  pr = pd.read_csv('results/powered_release.csv')
  for e in (0.0, 300.0):
    r = pr[(pr.policy == 'causal120') & (pr.ext_km == e)].iloc[0]
    out.append(dict(case=f'one-way 5-day release ext{e:g} (light)', flights=120, recovery=r.recovered,
                    lost_eq=120 * (1 - r.recovered), loss_upper95=wilson_upper_loss(120 * (1 - r.recovered), 120),
                    useful_d_mean=np.nan, useful_d_littles=r.useful_days_littles,
                    eu_d_littles=r.useful_days_littles, share_ge14=0.0, pkg=40, mult=1.35))
  return pd.DataFrame(out)


def part2(per, months):
  rows = []
  kc = key_case_stats(per, months)
  kc.to_csv(f'results/long_mission_key_cases{OUT_TAG}.csv', index=False)
  for _, c in kc.iterrows():
    label, rec, useful, eu, pkg, mult = c.case, c.recovery, c.useful_d_littles, c.eu_d_littles, c.pkg, c.mult
    for refurb in (0.025, 0.05, 0.10):
      for life in (15, 60, 200):
        for intact in (0.85, 0.95, 1.0):
          pay = payload_unit_basis(rec, intact, life, refurb)
          row = dict(case=label, recovery=rec, useful_d=useful, eu_d=eu, refurb=refurb,
                     life=life, intact=intact, payload_per_flight=pay,
                     payload_per_useful_day=pay / useful, payload_per_eu_day=pay / eu)
          for kg in ((pkg, 150) if pkg == 100 else (pkg,)):
            fleet, pf = fleet_cost(rec, intact, life, refurb, eu, payload_kg=kg, dwell_mult=mult)
            row[f'per_flight_{kg}kg'] = pf
            row[f'fleet_eur_{kg}kg'] = fleet
          rows.append(row)
  t2 = pd.DataFrame(rows)
  t2.to_csv(f'results/long_mission_economics{OUT_TAG}.csv', index=False)
  f, pf = fleet_cost(ONEWAY['rec'], 0.95, 15, 0.10, BASE_DWELL, dwell_mult=1.35)
  f2, _ = fleet_cost(ONEWAY['rec'], 0.95, 15, 0.10, ONEWAY['useful'], dwell_mult=1.35)
  print(f'check: one-way mid with intact 0.95: €{pf:,.0f}/flight, €{f / 1e9:.2f} B (as costed), '
        f'€{f2 / 1e9:.2f} B (5-day release)')
  return t2


# ----------------------------------------------------------------------------
# 3. Separate hydrogen store (class M)
# ----------------------------------------------------------------------------
H2_KWH_LHV, FC_EFF = 33.3, 0.50     # LHV; fuel-cell efficiency, ASSUMPTION
STORES = {'Type IV 700 bar (5.5 wt%)': 0.055, 'Type IV 350 bar (4.0 wt%)': 0.040,
          'metal hydride, room temp. (1.5 wt%)': 0.015}
# Measured: class M on the lift gas, winter, burns 0.17 kg H2/day median
# (0.15-0.25) at FC_TARGET 0.5 over 13.6 dark h/day median
# (results/multipass_2025_nochina_fcvent_winter60d_heavy.jsonl).
H2_PER_DARK_H = 0.1729 / 13.6       # kg H2 per dark hour, calibration


def part3(df, summ, f_idx):
  heavy = pd.DataFrame([json.loads(l) for l in open('results/multipass_2025_nochina_fcvent_winter60d_heavy.jsonl')])
  heavy['h2_day'] = heavy.h2_kg / heavy.days
  rows = []
  for name, wt in STORES.items():
    for rate_label, rate in (('winter median 0.17', heavy.h2_day.median()),
                             ('winter worst 0.25', heavy.h2_day.max()),
                             ('winter best 0.15', heavy.h2_day.min())):
      h2 = 10 * wt
      rows.append(dict(store=name, rate=rate_label, kg_h2_per_10kg=h2,
                       kwh_e_per_10kg=h2 * H2_KWH_LHV * FC_EFF,
                       days_per_10kg=h2 / rate))
  t3 = pd.DataFrame(rows)
  # Tank needed to carry the whole night load of each long mission
  need = []
  for f, ix in f_idx.items():
    for dmax in (30, 60):
      sel = ix[df.h.values[ix] <= 24 * dmax]
      dark_h = df.dark.values[sel].sum()
      h2 = dark_h * H2_PER_DARK_H
      need.append(dict(flight=f, dmax=dmax, days=df.h.values[sel][-1] / 24, dark_h=dark_h,
                       h2_kg=h2, tank_kg_t4=h2 / 0.055))
  t4 = pd.DataFrame(need)
  t3.to_csv('results/long_mission_h2.csv', index=False)
  t4.to_csv('results/long_mission_h2_need.csv', index=False)
  return t3, t4, heavy


def main():
  pd.set_option('display.width', 250); pd.set_option('display.max_columns', 30)
  dsg, rec_row = design()
  print('glider', dsg, 'v_land', round(rec_row.v_land, 1), 'm/s')
  df, summ = load()
  t = time.time()
  bg = None if '--econ' in sys.argv else RingBatchGrid(WindGrid(GRID))
  print(f'grid loaded {time.time() - t:.0f}s', flush=True)
  f_idx = {f: np.flatnonzero(df.flight.values == f) for f in dict.fromkeys(df.flight)}
  if '--econ' not in sys.argv:  # --econ: reuse part 1's CSVs
    t1, M, f_idx = part1(bg, df, summ, dsg)
    print(t1.round(3).to_string(index=False))
  per = pd.read_csv(f'results/long_mission_flights{OUT_TAG}.csv')
  months = {f: int(f.split('_')[1].split('-')[1]) for f in f_idx}
  t2 = part2(per, months)
  print(pd.read_csv(f'results/long_mission_key_cases{OUT_TAG}.csv').round(3).to_string(index=False))
  t3, t4, heavy = part3(df, summ, f_idx)
  print(t3.round(2).to_string(index=False))
  print(t4.groupby('dmax')[['days', 'dark_h', 'h2_kg', 'tank_kg_t4']].describe(percentiles=[.1, .5, .9]).round(1).T)
  ends = pd.Series([s['end'] for s in summ.values()]).value_counts()
  print(ends)


if __name__ == '__main__':
  main()
