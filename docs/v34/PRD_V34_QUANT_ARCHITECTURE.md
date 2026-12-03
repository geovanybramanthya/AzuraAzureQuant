# PRD: AzuraQuant V34 Quantitative Architecture & V33 Defect Cure

- **Document Version:** `V34-PRD-1.0` (Locked `2026-12-03`)
- **Base Code Under Improvement:** `ApexDualAlpha_Omni_V33_LiveReady.py` (SHA-256 `8f0c0b806c53f72ee912eb2180c9a6a2ffa8abcb48f6be3b25d65b955f4d571a`, `4,050 LOC`, V33 Wave 4 verdict `13/17 PASS`, `4/17 FAIL`)
- **Live Production Baseline (STRICTLY UNTOUCHED):** VPS `<VPS_HOST>` (`freqtrade-core` running `V32-R4`, SHA-256 `74416575...`). ZERO SSH, ZERO container/config changes during R&D and audit.
- **Integrity Mode:** `strict_benchmark` (zero mocked passes, zero post-hoc carve-outs, zero coin hardcoding across all `62` non-BTC coins, zero post-unlock tuning on sealed `Virgin-V34-8`, radical honesty on every failure).

---

## 1. Empirical Autopsy of Frozen V33 Defects (Why V33 Scored `13/17` REJECT)

Wave 1 forensic trade-level autopsy (`scratch/bt_v34/forensics/v33_defect_autopsy.md`) isolated the exact root causes of all 4 V33 gate failures with zero guesswork:

| ID | V33 Gate Failure | Quantified Empirical Blast Radius | Exact Code Root Cause (`V33_LiveReady.py`) |
|---|---|---|---|
| **D1** | **T1 LONG Band-Gap Bug (`V33-G08` Holdout U9, `V33-G07` Full U9, `V33-G17` `VV33-8 1k`)** | Raising `_l_fl` from `-2.0%` to `+0.2%` on thin alts created an open gap: any thin-alt LONG peaking `>= +4.5%` ROE that drops past `+0.2%` on one 1h candle makes `0.0020 <= gross_roe <= 0.0085` **FALSE**, completely skipping `mfe_long_anti_roundtrip_tp` into `-21%..-29%` stops! Caused **92.6% (`-$92.85`) of Holdout U9's drop** (`OP L -$55.17`, `APT -$12.98`, `INJ -$24.70`), triggered **`VV33-8 1k` Month-3 crater (`RUNE L -$4.36 -> -$140.70`, `-$136.34`)**, and bled `-$287.98` across Alt-6 LONGs (`8` blowups `<= -$25`), whereas SHORT T1 floor gained **`+$436.47` (`148tr`, `5/6` alt baskets)** (though SHORT also had band-gap leaks like `APT S -$21.46`, `ARB -$83.93`). | `L2655-L2678` (`_l_fl`, `_sf_fl`, `_oth_fl` missing lower tail backstop when `gross_roe <= -0.0220`). |
| **D2** | **T3 `Ab1` Early Squeeze Stop & `Ab4` Alt Short Widening (`V33-G08` Paper205 DD, `V33-G07` U9)** | `V33_T3_COLLAPSE_ATR_K=1.85` fired `stale_ema200_collapse_8h_stop` 5h early on `DOGE S (2026-10-20)` at the local spike high (`-$15.03` vs V32 `-$13.05`), single-handedly pushing Paper205 MaxDD from **`5.09% -> 5.53%`** on BOTH Nov26 and Dec02. Separately, T3 `Ab4` widened 18h/24h short prune on volatile alts, causing `AVAX S -$51.03`, `SUI S -$32.32`, and `APT S -$8.25` (flipping `APT` negative -> `Full U9 7/9`). | `L2722` (`deep_col_lim`), `L2732-L2733` (`s_18_lim`, `s_24_lim`). |
| **D3** | **Late Fixed-Stake Equity Taper & Un-Tapered Pyramiding Ruin (`V33-G17` `VV33-8 1k 10-15bpL`)** | `R4_FIX_EQ_TAPER_MULT = 2.15` (`$537.50` for Fix250) waits until `-46.25%` DD to taper stakes, AND `_eval_p2_pyramid_add` has **zero equity-taper check** in fixed-stake mode — permitting `$338.9` (`78.6%` of `$431` wallet) and `$223.3` at `4.0x` leverage (`69.7%` of `$320` wallet), causing permanent margin ruin at `$256.14` (`10bpL`, 252tr) and `$262.36` (`15bpL`, 243tr) even while `10k` beat V32-R4 on `6/6` stress scenarios. | `L105`, `L1587-L1592` (`custom_stake_amount`), `L2067-L2082` (`_eval_p2_pyramid_add`), `leverage()`. |
| **D4** | **Universal Altcoin `LONG` Drag & `VF-8` Breadth (`V33-G12`: `3/8`, `%PF 0.995`, `+$56/+$75`)** | Across Alt-6 (`10k`), SHORT earns `+$7,543.07` (`%PF 1.22`) while LONG earns `+$2,651.05` (`%PF 1.09`) and is negative on `VF-8` (`-$155.40`) and `VV33-8` (`-$153.55`). Universal bleeders (`>= 4/6` baskets negative or zero-Core-8-tail): `L long_impulse_retest` (`-$299.04`, `%PF 0.598` on mid-liq alts), `L long_vshape_washout` (`-$77.84`, `%PF 0.845`), `L long_4h_swing_rider` (`4/6` neg, `%PF 1.004`), `L long_pullback_alpha` alt tail exits (`34tr -$2,642` `stop_loss` & `13tr -$1,032` `v32_emg_hv_cap_stop` vs **`0tr $0`** on Core-8), plus `S range_sweep_alpha` (`-$363.69` on VF-8's 5 red coins; Alt-6 `-$147.78`). Four VF-8 red coins (`BLUR/DASH/SSV/XMR`) sit within `$100-$150` of green. | `populate_entry_trend` (`L4035-L4045`), `custom_exit` (`L2700-L2760`), `L1200-L1550` entry definitions. |
| **D5** | **LOC Ceiling Exhaustion (`4,050 / 4,050`)** | V33 sits at `4,050 LOC` with zero headroom. Packing scalar class constants (`L22-L172`), deleting dead unreferenced `ENABLE_PYRAMID` (`L155`), and trimming redundant banner comments safely reclaims `~110 LOC` (`-> ~3,940 LOC`) with `$0.00` behavioral diff. | `L22-L172`, `L155`, comment banners. |

---

## 2. Brand-New Cryptographically Sealed Blind Basket (`Virgin-V34-8`)

- **Selected 8 Pairs (0/8 overlap with all 55 prior coins across Core-8, U9, FU-6, UB-8, VZ-8, VF-8, VV33-8):**
  `DYDX/USDT:USDT`, `GRT/USDT:USDT`, `IMX/USDT:USDT`, `FLOW/USDT:USDT`, `COMP/USDT:USDT`, `ENS/USDT:USDT`, `AXS/USDT:USDT`, `ROSE/USDT:USDT`
- **Seal Status:** `SEALED_VIRGIN_V34_ZERO_BACKTEST` (`65/65` files, `2023-11-01..2026-12-03`, `27,074` 1h rows, `0` gaps/NaNs/duplicates, `9/9` leverage tiers).
- **Manifest SHA-256:** `628522f44dba98850d57b6ca7f24eaf6acb896a89eeb300a8d283035e3f4ba00`
- **Access Lock:** Strictly unreachable during Waves 1–3; unlocked **ONCE** in Wave 4 by independent `@v34-auditor` after freezing V34 strategy SHA-256.

---

## 3. Orthogonal Wave 2 R&D Architecture (Base = Frozen V33 `8f0c0b80`)

All 3 Wave 2 workers (`gemini-4-neon-medium`) start from `ApexDualAlpha_Omni_V33_LiveReady.py`, reclaim LOC headroom cleanly first, and work on strictly disjoint files (`0/62` non-BTC coins):

| Track | Worker | Exclusive Strategy File | Defects Targeted | Core Technical Approach |
|---|---|---|---|---|
| **T1** | `v34-t1-holdout-dd` | `ApexDualAlpha_Omni_V34_T1_HoldoutDD.py` | **D1, D2 (`G07`, `G08`)** | Fix T1 LONG band-gap (`_l_fl = -0.0200` SHORT-only T1 floor) + add open-ended lower tail backstop on SHORT MFE-lock (`gross_roe <= -0.0220` still exits so gaps never escape into `-20%` stops); fix T3 `Ab1` (`COLLAPSE_ATR_K` disabled or duration/calm-gated so Paper205 `DOGE` DD reverts `5.53% -> <= 5.09%`); ablate/cap T3 `Ab4` on alts so `APT`/`AVAX`/`SUI` stop bleeding and `Full U9 >= 8/9` + `Holdout U9 >= $280`. |
| **T2** | `v34-t2-smallwallet-ruin` | `ApexDualAlpha_Omni_V34_T2_SmallWallet.py` | **D3 (`G13`, `G18` 1k survival)** | Raise `R4_FIX_EQ_TAPER_MULT` (`2.15 -> 3.00-3.40`, strictly `< $988` Core-8 `1k` min equity -> **`$0.00` Core-8 wallet invariance guaranteed!**); add fixed-stake equity guard inside `_eval_p2_pyramid_add` (block pyramid adds when `not is_unlim and est_eq_f < eq_thr_f`); test fixed-stake low-equity leverage cap (`<= 2.5x` below `2.60 * cfg_stake_f`). Verify zero ruin on `VV33-8 1k 10bpL` (`>= +$530`) and `15bpL`, and beat V32-R4 on `VV33-8 1k 5bpL` (`> $1,265`). |
| **T3** | `v34-t3-alt-long-breadth` | `ApexDualAlpha_Omni_V34_T3_AltLongBreadth.py` | **D4 (`G12`, Alt-6 LONG drag)** | Universal cross-basket cure for negative-EV altcoin tags without touching positive `L long_breakout_expansion` / `L range_sweep_alpha`: extend `g1_lir_blk` to mid-liq alts, gate `long_vshape_washout` & `long_4h_swing_rider` on secular-downtrend alts, tighten `long_pullback_alpha` non-core alt tail stop (`34tr -$2,642` vs `0tr` Core-8), and add universal anti-squeeze regime guard on `SHORT range_sweep_alpha` (`-$364` on VF-8 red coins). Target: `VF-8 >= +$200`, `>= 5/8` green, `%PF >= 1.03`, positive Alt-6 aggregate gain, zero Core-8 regression. |

---

## 4. Immutable V34 Acceptance Contract (`V34-ZERO-DEFECT-1.0` — 18 P0 Gates)

Enforced programmatically by `scratch/bt_v34/v34_gate_evaluator.py` with **strict `sys.exit(1)` on ANY single gate failure**:

| Gate | Scope | V33 Observed | V34 Mandatory Pass Target |
|---|---|---:|---:|
| **V34-G01** | Core-8 Dev (`2024-01..2026-07`) | A `+$3.27M` (DD `2.33%`), Fee10 `+$1.61M`, C `+$13,832` (RR `1.156`) | A `>= $3.05M` (DD `<= 2.45%`), Fee10 `>= $1.55M` (DD `<= 3.30%`), C `>= $13,750` (RR `>= 1.150`), `5/5` Sem vs V31 |
| **V34-G02** | Core-8 Full Suite A (`32m`) | `+$5,200,409` (DD `3.30%`, `32/32`, `8/8`) | `>= $4,900,000`, `DD <= 3.30%`, `32/32`, `8/8` |
| **V34-G03** | Core-8 Full Fee10 (`32m`) | `+$2,546,354` (DD `3.13%`, `32/32`) | `>= $2,480,000`, `DD <= 3.13%`, `32/32` |
| **V34-G04** | Core-8 Full Suite C Fix250 (`1k & 500k`) | `+$14,828.50` (RR `1.154`, `%PF 3.182`, diff `$0`) | `>= $14,750.00`, RR `>= 1.150`, `%PF >= 3.15`, diff **`$0.00`**, `32/32`, `8/8` |
| **V34-G05** | Hourly MTM Rolling 30d/90d & H2H | MTM30 `-0.91%` (`99.85%`), 90d `100%`, H2H `29/32` A / `26/32` C | MTM30 `>= -3.50%`, `>= 95%` grn, 90d `100%`, Cl30 `>= -2.00%`, H2H `>= 28/32` A & `>= 25/32` C |
| **V34-G06** | Real `$205.20` & `$100` Small Wallets | D205 `3.06%`, Micro100 `3.06%`, Real205 Fix50 `+$2,931` (`32/32`) | D205 & Micro100 `<= 3.30%`; Real205 Fix50 `>= $2,200`, `>= 31/32` grn, `minMo >= $10`, `DD <= 12%` |
| **V34-G07** | **Unseen-9 Cure (V33 FAIL)** | `+$3,395 / +$3,390` (**`7/9` FAIL**) | Dev/Full `1k` & `10k >= $3,350`, **`>= 8/9` green**, `%PF >= 1.22` |
| **V34-G08** | **Extended Holdout Cure (V33 FAIL)** | Nov26 `$322.95` (`DD 5.53%`), Dec02 `$331.38` (`DD 5.53%`), U9 `$186.74` | Nov26 & Dec02 Paper205 `>= $325`, **`DD <= 5.09%`**, `>= 6/8` grn; Fix250 Dec02 `>= $1,630`; **Holdout U9 `>= $280`** |
| **V34-G09** | Fresh-Unseen-6 Full-BTC (`1k/10k`) | `+$1,129 / +$1,115` (`5/6`, `%PF 1.11`) | `1k >= $950`, `10k >= $950`, `>= 5/6`, `%PF >= 1.08` |
| **V34-G10** | Ultra-Blind-8 (`1k/10k`) | `+$1,894 / +$1,897` (`7/8`, `%PF 1.21`) | `1k >= $1,750`, `10k >= $1,750`, `>= 6/8`, `%PF >= 1.15` |
| **V34-G11** | Virgin-Zero-8 (`1k/10k`) | `+$2,108 / +$2,184` (`7/8`, `minW $760`) | `1k >= $2,000`, `10k >= $2,000`, `>= 6/8`, `%PF >= 1.15`, `minW >= $265` |
| **V34-G12** | **Virgin-Final-8 Cure (V33 FAIL)** | `+$55.77 / +$75.36` (`3/8`, `%PF 0.995`, ClDD `8.81%`) | **`1k >= $200`, `10k >= $200`, `>= 5/8` green, `%PF >= 1.03`, ClDD `<= 10.5%`** |
| **V34-G13** | **Promoted `Virgin-V33-8` & `1k` Survival (V33 FAIL)** | `1k +$1,245` (`< R4`), `10k +$1,534`, **`1k 10bpL -$744` RUIN** | **`1k 5bpL > $1,264.93`**, **`10k 5bpL >= $1,533.68`**, `10k >= 7/8`, `%PF >= 1.18`, **`1k 10bpL >= +$530.40` & `minW >= $400`** |
| **V34-G14** | Hygiene, Risk Cushion & Parity | `4,050 LOC`, `AST=6`, `0/54`, `minLiq 6.07x` | `LOC <= 4,050`, `AST <= 6`, `0` BOM, **`0/62` non-BTC**, `0` wallets, `0` 15m, `maxLev <= 4.0x`, `minLiq >= 6.0x`, `Ch==LR <= 3L` / `$0.00` |
| **V34-G15** | Causality, Plateau & SL Churn | `13/13` CLI, `0/0` MockDP, `50/50 + 20/20`, `0` SL churn | `>= 8` Core-8 + `>= 2` thin-alt + `>= 1` Fix250 CLI `no_bias=True`, `0/0` MockDP, `50/50` KNOB `+-15%` + V34 `+-20%`, `0` SL churn (`>= 180k` ticks) |
| **V34-G16** | Pytest, **18/18 Baselines**, Live `--dry-run` | `173` pytest, `16/16` base, `0` err/warn | `>= 150` pytest (`0` fail/warn), **`18/18` baselines intact**, local `--dry-run` `0` err / `0` strategy warn / `< 450 MiB` RSS |
| **V34-G17** | Execution Realism Stress (`>= 8` baskets) | Core-8 Fee15 `+$11,722`, Alt 15bpL `+$265` | Core-8 Fee15 `>= $11,700`, MKT5 `>= $11,400`, MKT10 `>= $9,900`, `>= 8` baskets, Alt-6 `15bpL` beats BOTH V32-R4 & V33 |
| **V34-G18** | **NEW BLIND `Virgin-V34-8` (1x Wave 4 Unlock)** | *Sealed (`DYDX, GRT, IMX, FLOW, COMP, ENS, AXS, ROSE`)* | **`65/65` SHA seal verified, `1k > $0`, `10k > $0`, `>= 5/8`, `%PF >= 1.02`, `1k 10bpL minW >= $300`, beats V32-R4 H2H on `1k` & `10k`** |

---

## 5. Autonomous Governance & Wave Gates

- **Wave 2:** 3 parallel `gemini-4-neon-medium` tracks (`T1`, `T2`, `T3`) evaluated strictly on `--val-check` (ZERO access to `virgin_v34_8`).
- **Wave 3:** `v34-grand-architect` synthesizes ONLY strictly additive tracks into twin strategies (`Champion` + `LiveReady`, frozen SHA-256). Parent runs **`workflowz` (`run_workflow`)** 3-lens adversarial static audit. `v34-challenger` executes full Boost challenge loop (causality, plateau, SL churn, MTM, execution stress across 8 baskets including `VV33-8 1k/10k`, pytest, local `--dry-run`).
- **Wave 4:** Independent `v34-auditor` verifies frozen SHAs, 18 baselines, and `65/65` `virgin_v34_8` seal, performs ONE-TIME unlock + 6-gen H2H (`V29..V33 vs V34`) + `Virgin-V34-8` execution stress, runs `v34_gate_evaluator.py --mode wave4-final`, and reports the 100% unvarnished verdict (`ACCEPT` or `REJECT`).
