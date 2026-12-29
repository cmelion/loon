# Long missions with radio recovery, payload economics and a separate hydrogen store

Status 2026-10-17. Scripts: `track_multipass.py` (tracks), `long_mission_recovery.py`
(release, Monte Carlo, economics, hydrogen), `powered_release.py` (one-way powered
extension), `run_multipass.py FUEL_CELL=drop` (ice-ballast run). Every number is
**measured** (simulation in this repo), **estimate** (calculation, not simulated) or
**ASSUMPTION** (an input chosen here). Fiction levers are kept in their own section.

## Answer

**Can 99–99.9% recovery coexist with 14+ useful days per flight?** In this sample,
yes, but only if three assumptions hold together. It is not demonstrated, and 72
flights cannot demonstrate it:

| Case (all site sets, 60-day envelope, release allowed from day 20) | Recovered | 95% upper bound on loss | Useful days per flight, mean (launch-rate weighted) |
| --- | --- | --- | --- |
| Glide only, flight end unforeseen | 84.4% | 25.7% | 12.9 (10.4) |
| Glide only, end foreseen 5 days ahead | 96.6% | 10.5% | 12.7 (9.8) |
| 300 km powered extension, end unforeseen | 88.9% | 20.4% | 16.4 (11.7) |
| **300 km powered extension, end foreseen** | **100% (72/72)** | **5.1%** | **16.3 (11.7)**; 53% of flights ≥ 14 d |
| 300 km extension, flights that reach the 60-day deadline only | 100% (55/55) | 6.5% | 18.6 (12.3) |

The three assumptions: (1) recovery sites in Canada and along the Nordic and
Atlantic coasts as well as Europe (ASSUMPTION, sites not surveyed); (2) a glider
that can fly up to 300 km under power after its glide (ASSUMPTION, motor, energy and
mass not modelled); (3) the operator sees an unplanned end (17 of 72 flights run out
of power) at least five days ahead, or the vehicle stops running out of power.

- **The losses come from flights that die, not from the glide.** On flights that
  reach their deadline, the plain glider already recovers 96% (D60, L20). On
  flights that end early on power, it recovers about half unless the operator
  sees the end coming.
- **The statistics cannot reach 99.9%.** Zero losses in 72 flights bounds the loss
  rate only below about 5% (95%). Showing ≤ 1% needs about 300 loss-free flights;
  ≤ 0.1% needs about 3,000.
- The "14+ days" holds for the mean (16.3 d) but not launch-rate weighted (11.7 d),
  because winter flights are short. 47% of flights stay under 14 days.

**Vehicle.** Every long-mission number belongs to BLE's Loon-class balloon (92.5 kg
payload, 1,804 m³ helium), the mass of class M, with two emulations: a 10 kWh
battery (BATTERY_WH=10000) and a 3 m/s latitude-hold thrust (THRUST_MS=3). BLE
changes the capacity without adding mass. At 150 Wh/kg, 10 kWh is about 67 kg, more
than the light vehicle's whole 40 kg payload. **Long missions on the light vehicle
are non-viable unless that mass closes.** The thrust's power and mass are not
costed. 71% of flights clip China, 67% go above 66.5°N, and the median peak is
69.4°N (ERA5 grid to 90°N; BLE's 60°N solar check is bypassed, as in reruns §8).

## 1. Setup

| Item | Value | Status |
| --- | --- | --- |
| Flights | 72: Vancouver, Prince George, Calgary × launches on the 1st and 15th of each month, 2025 | measured |
| Winds | ERA5 2025 band, 25–90°N, ring, 150–30 hPa, 6-hourly (`data/era5_band_2025.npz`) | data |
| Controller | `run_multipass.fly` unchanged (track_multipass wraps the arena to log hourly) | measured |
| Reproduction | the 36 first-of-month flights match `multipass_2025_nochina_bat10000_thrust3_canada_era5.jsonl` exactly | checked |
| Ends | 55 reach day 60; 17 OUT_OF_POWER at 14–58 d (median 30 d) | measured |
| 30-day missions | the first 30 days of each 60-day track (MAX_DAYS only sets the loop limit) | by construction |
| Glider | L/D 14 at 20 kg/m², crab + speed-to-fly, landing ~20 m/s (forecast_release design) | ASSUMPTION (design), measured (glide) |
| Glide winds | same band grid, 150 hPa wind tapered below (no troposphere) | ASSUMPTION; on Europe tracks the taper was within 0.2–0.6 pp of ERA5's full column (reruns), not re-checked here |
| Release rule | causal120-100: release when a site is reachable with ≥ 100 km margin now and none is forecast reachable in the next 120 h, only between day L and the deadline D | as forecast_release |
| Monte Carlo | 200 per release: wind bias U(0,5) m/s, AR(1) 1 m/s gusts, surface taper U(0.1,1) | as glide_tuning |
| Recovered | glide ends within 25 km of the site (+E km with a powered extension of E) | as glide_tuning |
| Unplanned end | *unforeseen*: a decision at hour j needs the track to run to j+120 h (lower bound); *foreseen*: the operator sees the end coming and takes the last window left (upper bound) | ASSUMPTION (bounds) |
| Sites | EU: the 21 coverage stations, release only over the Europe region. +NA: 20 Nordic/Atlantic coast sites (Iceland, Faroes, Nuuk, Shetland, Hebrides, Shannon, A Coruña, Azores, Brest, Norway, Sweden, Finland). +CA: 21 Canadian sites. ALL: 62 | ASSUMPTION |
| Useful days | hours over Canada or the Europe region before release | measured |
| Launch-rate weighted | monthly harmonic mean, forecast_release's `littles()` | as before |

## 2. Recovery against mission window and site network

Recovery and useful days, all sites, end foreseen / unforeseen, with no powered
extension and with a 300 km one:

| D (days) | L (days) | End | Ext. | Recovered | Useful d mean (weighted) | Europe d (weighted) | Mission d | ≥ 14 d |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 30 | 10 | foreseen | 0 | 95.0% | 8.2 (6.6) | 3.8 | 18.9 | 14% |
| 30 | 10 | foreseen | 300 | 100% | 10.5 (8.0) | 5.1 | 20.4 | 26% |
| 30 | 10 | unforeseen | 0 | 87.0% | 8.3 (6.9) | 3.9 | 19.6 | 14% |
| 30 | 20 | foreseen | 0 | 77.1% | 10.9 (8.6) | 4.8 | 25.2 | 32% |
| 30 | 20 | foreseen | 300 | 95.8% | 11.7 (9.7) | 5.8 | 25.6 | 36% |
| 60 | 10 | foreseen | 0 | 99.2% | 8.5 (6.9) | 3.8 | 19.9 | 18% |
| 60 | 10 | foreseen | 300 | 100% | 13.1 (8.4) | 5.5 | 23.8 | 32% |
| 60 | 10 | unforeseen | 0 | 91.2% | 8.7 (7.2) | 4.0 | 20.6 | 18% |
| 60 | 20 | foreseen | 0 | 96.6% | 12.7 (9.8) | 5.7 | 28.9 | 43% |
| 60 | 20 | foreseen | 300 | **100%** | **16.3 (11.7)** | 7.8 | 31.9 | 53% |
| 60 | 20 | unforeseen | 0 | 84.4% | 12.9 (10.4) | 6.1 | 30.1 | 43% |
| 60 | 20 | unforeseen | 300 | 88.9% | 16.4 (11.7) | 7.9 | 32.8 | 53% |
| 60 | 30 | foreseen | 0 | 84.9% | 16.7 (12.9) | 8.0 | 40.4 | 60% |
| 60 | 30 | foreseen | 300 | 94.4% | 18.6 (14.1) | 9.2 | 41.4 | 63% |
| 60 | 40 | foreseen | 300 | 91.7% | 19.7 (15.3) | 9.6 | 46.1 | 69% |

A later minimum mission buys useful days and costs recovery. After day 30 many
flights never pass a site again before day 60. For comparison, the one-way
5-day-release flight gives 2.0 useful days.

**Adding recovery sites** (D60, L20, glide only):

| Sites | Recovered, end unforeseen | Recovered, end foreseen | Recovered, flights reaching day 60 only | Never released (unforeseen) |
| --- | --- | --- | --- | --- |
| EU (21, over Europe only) | 76.4% | 85.7% | 87.3% | 17 |
| EU + Nordic/Atlantic | 80.3% | 91.0% | 90.6% | 14 |
| EU + Canada | 83.0% | 95.2% | 94.2% | 12 |
| All 62 | 84.4% | 96.6% | 96.0% | 11 |

The Canadian sites add more than the Nordic/Atlantic ones because flights pass
Canada again on the next lap. With every site, the plain glider recovers 96% of
flights that reach their deadline. The rest of the gap is flights that die.

**Powered extension** (all sites, D60, L20): with the end foreseen, recovery is
96.6% → 100% at 100 km, and useful days are 12.7 → 13.1 (100 km) → 14.8 (200 km) →
16.3 (300 km), because the release can wait. With the end unforeseen, recovery
stops at 88.9%: the lost flights die before any release.

**Catcher nets.** "Net arrival" is the share of gliders that reach the site with
height to spare (glide_batch's 3 km arrival with altitude), the condition for a
controlled net approach. Plain glides arrive this way 84–98% of the time. Powered
extensions arrive low: 4–6% at 200–300 km, so a net there needs a powered
approach (ASSUMPTION). A net raises the landing-intact fraction toward 1.0.
cost_model's 0.85–0.95 has no basis in a measurement. Precedent: the 200 kg RQ-2
Pioneer was net-recovered at sea. Section 4 uses intact 1.0 as the net case.

**Policy flag.** In the 300 km case, 15 of 72 releases go to **Sochi** (Russia) and
16 to Kyiv. Both are in the existing 21-station list. A re-run without Sochi is in
`results/long_mission_*_nosochi.csv`. It changes nothing material (section 6).

## 3. One-way flights with a powered extension (light vehicle)

`powered_release.py`, the 120 slow-controller tracks of forecast_release on ERA5
(`data/era5_europe_upper_2025.npz`), causal120-100, 200 Monte Carlo per release:

| Extension | Recovered | The 2 flights never within glide reach | Useful days (weighted) | Release later than today, mean / median |
| --- | --- | --- | --- | --- |
| none (today) | 97.9% | 0% | 2.03 | — |
| 100 km | 98.3% | 0% | 2.64 | 22 h / 4 h |
| 200 km | 99.2% | 50% | 3.06 | 45 h / 8 h |
| 300 km | 100% | 99% | 3.37 | 59 h / 14 h |

The zero-extension row reproduces forecast_release_era5 (2.03 d, 97.9%). Of the
releases that fail today, a 100 km extension recovers none, 200 km half and 300 km
all. The larger gain is dwell: a 300 km extension lets the 5-day-forecast release
come 2.5 days later on average and lifts useful dwell by 66%, close to the
hindsight figure (2.55 d). This benefit was assumed before; it is now measured. The
extension's motor, battery and their mass and cost are not modelled (ASSUMPTION),
so it is a design target.

## 4. Payload economics and fleet cost

Payload per flight = unit × [(1 − r) + r/life + r × refurb], r = recovered × intact
(cost_model.balloon_model's form, **with RECOVERED_INTACT kept**). Unit €24.5k
(combined_cost mid: €35k × 0.7, light 40 kg payload; ASSUMPTION; a class M payload
would cost more, so these are lower bounds). Useful days are launch-rate weighted
(Canada + Europe).

**Payload € per useful balloon-day:**

| Case | r | Useful d | refurb 10%, life 15, intact 0.95 | 5%, 60, 0.95 | 5%, 60, 0.85 | 2.5%, 60, 1.0 (net) | 5%, 200, 0.95 | 2.5%, 200, 1.0 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| One-way, 5-day release | 97.9% | 2.03 | €2,706 | €1,585 | €2,686 | €739 | €1,454 | €602 |
| One-way, 300 km extension | 100% | 3.37 | €1,514 | €824 | €1,502 | €304 | €744 | €219 |
| Long, EU sites, D60 L20, glide, unforeseen | 76.4% | 11.8 | €823 | €672 | €820 | €558 | €654 | €539 |
| Long, all sites, D60 L20, glide, unforeseen | 84.4% | 10.4 | €784 | €594 | €781 | €451 | €572 | €428 |
| Long, all sites, D60 L20, glide, foreseen | 96.6% | 9.8 | €591 | €361 | €587 | €187 | €334 | €159 |
| **Long, all sites, D60 L20, 300 km, foreseen** | 100% | 11.7 | €437 | €238 | €434 | **€87** | €215 | **€63** |

- **Loss sets the cost, not refurbishment.** At 84% recovery, payload stays at
  €430–780 per day whatever the life. Life and refurbishment start to matter only
  near 100% recovery and intact 1.0.
- **Life in flights is capped by calendar life.** 200 flights of 30–60 days is
  16–33 years aloft. For long missions, 15–60 flights (2.5–10 years) is the
  realistic range. The €63-a-day figure needs life 200. At life 60 it is €87 a day
  (refurb 2.5%, net), and €238 a day at refurb 5% and intact 0.95. (The review's
  €55/€75 used an earlier draft's dwell; same pattern.)

**Fleet cost** scales cost_model's €15.4 B baseline by per-flight cost and Europe
dwell, as combined_cost does. Combined_cost's payload line keeps RECOVERED_INTACT
(mode 0.95). Check: the one-way mid case gives €12.0k a flight, €3.68 B as first
costed and €6.78 B with 5-day release (the review's €12.0k / €3.66 B / €6.7 B).
The long-mission rows use: class M envelope (100 kg payload, €1,531, envelope_cost
60-day design scaled to combined_cost's redesigned €1,068), Europe-only weighted
dwell, and no launch-site-choice factor (fixed Canada sites, ×1.0 instead of ×1.35).

| Case | Europe d (weighted) | Per flight (life 15, refurb 10%, intact 0.95) | Fleet €/yr | Fleet, 150 kg vehicle | Fleet, life 60, refurb 5%, intact 0.95 |
| --- | --- | --- | --- | --- | --- |
| One-way, 5-day release (light) | 2.03 | €12.0k | €6.6 B | — | €4.8 B |
| One-way, 300 km extension (light) | 3.37 | €11.4k | €3.8 B | — | €2.7 B |
| Long, EU sites, glide, unforeseen | 7.6 | €18.6k | €3.7 B | €3.8 B | €3.2 B |
| Long, all sites, glide, unforeseen | 6.1 | €16.3k | €4.0 B | €4.1 B | €3.3 B |
| Long, all sites, 300 km, foreseen | 7.8 | €11.9k | €2.3 B | €2.4 B | €1.7 B |

**What the long-mission fleet rows leave out** (each would raise them): the 10 kWh
store (~67 kg) or its hydrogen replacement (section 5); the thrust system; a class M
radio's higher unit cost; the 300 km powered extension; overflight of China (71% of
flights) and the Arctic; and Canada launch sites at a fleet rate. They are
comparisons of recovery and dwell, not a costed long-mission service. As a
comparison, the long missions with every site and foreseen ends land at €1.7–2.3 B,
against €6.6–6.8 B for the one-way forecast case. Most of that gain is available
to the one-way flight too, through the powered extension alone (€3.8 B).

## 5. Separate hydrogen store for class M

Calibration (measured): class M burning the lift gas in winter uses **0.17 kg H₂ a
day** median (0.15–0.25), 13.6 dark hours a day, with the fuel cell topping the
battery to 50% (`multipass_2025_nochina_fcvent_winter60d_heavy.jsonl`, 20 flights).
Those flights end ZEROPRESSURE after burning **10–17% of the lift gas** (median
12.5%, 1.58 kg). A separate store removes that limit, because burning stored
hydrogen leaves the lift gas alone. Fuel cell 50% of LHV (16.7 kWh electric per kg
H₂, ASSUMPTION).

| Store (system wt% H₂) | H₂ per 10 kg | kWh electric per 10 kg | **Winter mission days per 10 kg** (0.25 / 0.17 / 0.15 kg/d) |
| --- | --- | --- | --- |
| Type IV 700 bar (5.5%) | 0.55 kg | 9.2 | **2.2 / 3.2 / 3.7** |
| Type IV 350 bar (4.0%) | 0.40 kg | 6.7 | 1.6 / 2.3 / 2.7 |
| Metal hydride, room temperature (1.5%) | 0.15 kg | 2.5 | 0.6 / 0.9 / 1.0 |

The store wt% values are estimates from published automotive and hydride figures.

**Against the payload budget** (class M payload 100 kg, ASSUMPTION): each 10 kg of
Type IV tank is 10% of the payload for about 3 winter days. Carrying all night
loads on stored hydrogen for the measured long-mission tracks (dark hours from
the tracks × the winter calibration, estimate):

| Mission | H₂ needed, P10 / median / P90 | Type IV 700 bar tank, P10 / median / P90 |
| --- | --- | --- |
| 30 days | 2.6 / 3.9 / 5.4 kg | 48 / 70 / 98 kg |
| 60 days | 4.2 / 6.9 / 9.9 kg | 77 / 125 / 179 kg |

A 60-day mission on stored hydrogen does not fit in a 100 kg payload. A workable
mix is a ~50 kg tank (2.75 kg H₂, about 16 winter days) plus a lift-gas burn kept
well under the 10–17% limit. That makes the vehicle a **150 kg payload, class M
+ 50%**: vehicle.py sizes it at 2,447 m³ of hydrogen (16.6 kg), 227 kg system mass
on the 60 kg class M film. Re-costed envelope (envelope_cost 60-day design,
volume-production mode): €2,319 against €1,907 at 100 kg (+22%). In combined_cost's
redesigned scale that is €1,862 against €1,531. Fleet effect: +3% (section 4,
"150 kg" column). If the tank rides in the glider's fuselage, the glider carries
150 kg home. At 20 kg/m² that is a 7.5 m² wing, net-recoverable in principle
(RQ-2 class).

**Fuselage tank vs uprated envelope.** Holding extra hydrogen in the envelope at
about 6.7 kPa overpressure would store ~14 kg of H₂ in 1,864 m³ (estimate,
ΔP·V/RT). The pressure-vessel argument covers only the tendons, though. Film lobe
hoop stress at 6.7 kPa is about 4× the allowable for 25 µm film. A realistic add is
**+40–60 kg of film** (review estimate), not +15–25 kg. On paper that is still ~20%
H₂ by weight against 5.5% for Type IV. **The comparison prefers the fuselage tank**:
the tank is recovered and reused while extra film is consumed every flight; a
burst at twice ambient pressure ends the flight; and the uprated film is unflown.

**Ice ballast from fuel-cell water** (measured, `FUEL_CELL=drop`, new opt-in mode:
keep the water and drop the whole tank at every sunset and whenever superpressure
falls below 200 Pa; same 20 class M winter flights):

| Water handling | Flight days, median (range) | Ends |
| --- | --- | --- |
| Vent as vapour (default) | 9.15 (5.9–12.3) | 19 ZEROPRESSURE, 1 NO_SAFE_ALTITUDE |
| Drop as ice at dusk / low superpressure | 9.04 (5.9–12.3) | 19 ZEROPRESSURE, 1 NO_SAFE_ALTITUDE |
| Retain (10 kg tank) | 6.23 (4.4–10.2) | 15 ZEROPRESSURE, 5 NO_SAFE_ALTITUDE |

Dropping water you could have vented never makes the balloon lighter than venting
it as it is made; carrying it in between only adds mass. The water is 8 parts
oxygen from the air to 1 part hydrogen from the store, so it is real mass gained,
but as ballast it is worth at most what venting already gives. Dropping it can
help only when the water comes from a store that does not burn the lift gas, and
even then venting is as good. Default modes were re-flown and match their earlier
outputs exactly.

**Station-keeping check** (estimate, out of scope): holding against wind v takes
0.5 ρ Cd A v³ / η. For the 676 m³ envelope that is 0.09 / 3.3 / 11.2 / 26.5 kW at
3 / 10 / 15 / 20 m/s (ρ 0.089, Cd 0.4, η 0.5), matching the brief's
0.09/3.5/12/28 kW; class M's 1,864 m³ needs about twice that. On hydrogen, 3.5 kW
is 5 kg of H₂ a day, a 90 kg Type IV tank per day. Propulsion station-keeping is
out on mass alone.

## 6. Without Sochi

Same run with `EXCLUDE_SITES=Sochi` (`results/long_mission_*_nosochi.csv`):
recovery is unchanged in every key case, and useful days fall by under 0.1 d (all
sites, D60, L20, 300 km, foreseen: 100%, 16.27 d against 16.34 d). Trabzon
(Turkey) takes Sochi's releases. Kyiv and Odesa still take 25 of 72 releases, so
the result depends on Ukrainian sites; a run without them is not done. The one-way
`powered_release.py` rows still use the full 21-station list, Sochi included.

## Fiction levers (speculative, not policy numbers)

- A recovery ship or catcher drone stationed where the long-mission flights die
  (Sochi/Black Sea, Kyiv corridor) makes the "foreseen" bound the real one.
- A glider with a 300 km powered leg and a net at every site: recovery is set by
  how often the balloon dies, not by the glide.
- A fuel cell on a store that never touches the lift gas, with water vented, flies
  until the store is empty: about 3 winter days per 10 kg of tank.

## Files

`results/multipass_tracks_canada_era5.csv` (+ `_summary.jsonl`, `.log`),
`results/long_mission_recovery.csv` (every set × window × end bound × extension),
`results/long_mission_flights.csv` (per flight), `results/long_mission_key_cases.csv`,
`results/long_mission_economics.csv`, `results/long_mission_h2.csv`,
`results/long_mission_h2_need.csv`, `results/powered_release.csv`,
`results/multipass_2025_nochina_fc{drop,retain}_winter60d_heavy.jsonl`.
