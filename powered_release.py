"""Powered extension on the one-way glider: how much later can the radio be
released on a 5-day forecast, and what does it recover?

Same flights, glider and rule as forecast_release.py (120 slow-controller
tracks, L/D 14 at 20 kg/m^2, crab + speed-to-fly, causal120 with a 100 km
margin), but a glider with a powered extension of E km (100/200/300) counts a
site as reachable at margin >= 100 - E, and is recovered when its glide ends
within 25 + E km of the site. ASSUMPTION: motor, propeller and battery for E
km are carried and work after a stratospheric glide; their mass and cost are
not modelled here.

Usage: WIND_GRID=data/era5_europe_upper_2025.npz python powered_release.py
Output: results/powered_release.csv
"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import forecast_release as fr  # noqa: E402
import glide  # noqa: E402
import glide_batch as gb  # noqa: E402
import glide_tuning as gt  # noqa: E402

EXT_KM = [0.0, 100.0, 200.0, 300.0]
K = 200


def mc_miss(bg, tr, rel, design, k=K, seed=0):
  fl = [f for f in tr.flights if rel[f] is not None]
  rows = np.array([rel[f][0] for f in fl]); sites = np.array([rel[f][1] for f in fl])
  n = len(fl)
  rng = np.random.default_rng(seed)
  mag = rng.uniform(0, gt.BIAS_MAX, (n, k)); ang = rng.uniform(0, 2 * np.pi, (n, k))
  taper = rng.uniform(*gt.TAPER_RANGE, (n, k))
  df = tr.df
  rep = lambda a: np.repeat(a, k)
  r = gb.glide_batch(bg, rep(df.lat.values[rows]), rep(df.lon.values[rows]),
                     rep(df.pa.values[rows]), rep(df.hours.values[rows]),
                     rep(gt.SITE_LAT[sites]), rep(gt.SITE_LON[sites]),
                     guidance='crab', stf=True,
                     bias_u=(mag * np.sin(ang)).ravel(), bias_v=(mag * np.cos(ang)).ravel(),
                     taper=taper.ravel(), noise_sd=gt.NOISE_SD, rng=rng, **design)
  return dict(zip(fl, r['miss_km'].reshape(n, k)))


def main():
  table = pd.read_csv('results/glider_tuning_design_table.csv')
  rec = table[(table.ld == 14.0) & (table.wing_kg_m2 == 20.0)].iloc[0]
  design = dict(ld=14.0, sink_sl=float(rec.sink_sl))
  bg, tr = gt._setup()
  r = gt.nominal_margins(bg, tr, design, 'crab', True)
  M = gt.margin_matrix(tr, r)[0]
  months = [int(f.split('_')[1].split('-')[1]) for f in tr.flights]
  full = {f: tr.dwell[f] / 24 for f in tr.flights}
  rows = []
  for pol in ('causal120', 'last'):
    base_rel = None
    for e in EXT_KM:
      rel = gt.releases(tr, M, pol, 100.0 - e)
      miss = mc_miss(bg, tr, rel, design)
      useful = {f: (tr.df.h.values[rel[f][0]] / 24) if rel[f] is not None else full[f]
                for f in tr.flights}
      p = {f: float(np.mean(miss[f] < glide.REACH_KM + e)) if f in miss else 0.0
           for f in tr.flights}
      # flights that the plain glider (E=0) does not recover with certainty
      if e == 0:
        base_rel, base_p = rel, p
      weak = [f for f in tr.flights if base_p[f] < 0.5]
      later_h = [24 * (useful[f] - (tr.df.h.values[base_rel[f][0]] / 24 if base_rel[f] is not None else full[f]))
                 for f in tr.flights]
      rows.append(dict(policy=pol, ext_km=e, recovered=np.mean(list(p.values())),
                       never_reachable_base=len(weak),
                       weak_recovered=np.mean([p[f] for f in weak]) if weak else np.nan,
                       useful_days_littles=fr.littles([useful[f] for f in tr.flights], months),
                       release_later_h_mean=np.mean(later_h),
                       release_later_h_median=np.median(later_h)))
  t = pd.DataFrame(rows)
  pd.set_option('display.width', 200)
  print(t.round(3).to_string(index=False))
  t.to_csv('results/powered_release.csv', index=False)


if __name__ == '__main__':
  main()
