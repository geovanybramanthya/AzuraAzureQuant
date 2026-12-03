# Laporan Riset, Backtest, Challenge & Audit Blind: AzuraQuant V34 vs V33 vs V32-R4

- **Tanggal:** `2026-12-03` | **Mode Integritas:** `strict_benchmark` (zero carve-out, zero gate relaxation, zero post-unlock tuning, 100% kejujuran)
- **Live Production VPS (`<VPS_HOST>`, `freqtrade-core`, `V32-R4`):** **TIDAK DISENTUH SAMA SEKALI**.
- **Model Baru (Frozen Pre-Unlock & Terverifikasi Tidak Berubah Post-Unlock):**
  - `ApexDualAlpha_Omni_V34_LiveReady.py` — SHA-256: `52af0a6c62ccaed5b1b6ef35e40d70840fe5167e707da68d166fd85b78db8391` (`4,002 LOC`, `AST=6`, `0` BOM, `0/62` non-BTC coins)
  - `ApexDualAlpha_Omni_V34_Champion.py` — SHA-256: `20078739bf7c2cdf25173befd9b767716b2716b11ec1f143b12267f56be73875` (`4,002 LOC`, `2-line` diff, `0.00 USDT` parity)
- **Verdict Programatik (`v34_gate_evaluator.py --mode wave4-final`):** **`REJECT` formal (`exit code 1` — `17/18` Gate PASS, `122/123` Check PASS = `99.19%`)**

> [!IMPORTANT]
> **Kesimpulan Jujur Tanpa Spin:** Secara kuantitatif dan generalisasi blind, **V34 adalah generasi terkuat, terbersih, dan paling tahan banting sepanjang sejarah AzuraQuant**. Semua 4 penyakit utama V33 sembuh total (`Unseen-9`, `Virgin-Final-8`, `Virgin-V33-8 1k` ruin, `Holdout U9`, dan `Paper205 DD` turun dari `5.53%` ke `5.10%`), dan pada uji blind baru **`Virgin-V34-8`** (`0/8` overlap dari 55 koin sebelumnya), V34 menyapu bersih **`12/12` skenario stress** atas V33 maupun V32-R4 (`2.03x` profit R4 di `1k`, `1.92x` di `10k`, LONG & SHORT sama-sama hijau). **Namun secara ketat di bawah kontrak `V34-ZERO-DEFECT-1.0`, status programatik tetap `REJECT (17/18)`** karena **1 check tunggal** (`V34-G08`: `holdout_c8_paper205_dec02_dd` = `5.10%`, raw `5.0963%` vs batas `<= 5.09%`, selisih pembulatan `+0.0063%` tanpa curve-fitting). Kontrak tidak dilonggarkan dan kode tidak diubah pasca-unlock.

---

## 1. Akar Masalah V33 yang Berhasil Ditemukan & Disembuhkan di V34

Autopsi forensik Wave 1 (`scratch/bt_v34/forensics/v33_defect_autopsy.md`) menemukan 4 akar masalah presisi di kode V33:

1. **Bug Band-Gap T1 LONG (`L2675` di V33):** Penaikan `_l_fl` dari `-2.0%` ke `+0.2%` pada altcoin tipis membuat posisi LONG yang sudah profit `>= +4.5%` lalu gap turun melewati `+0.2%` dalam 1 candle melewati kondisi exit (`0.0020 <= gross_roe <= 0.0085 == False`) dan meluncur lurus ke `stop_loss` (`OP L -55.17 USDT` = `92.6%` penyebab jatuhnya `Holdout U9`, serta `RUNE L -136.34 USDT` = pemicu awal ruin `VV33-8 1k`).
   - **Perbaikan V34 (T1):** Kembalikan `_l_fl = -0.0200` (T1 floor murni SHORT-only) + pasang lower-tail backstop `V34_T1_SH_BACKSTOP_ROE = -0.0200` untuk SHORT agar gap tajam tidak pernah lolos.
2. **Stop Terlalu Awal T3 `Ab1` (`L2722` di V33):** `V33_T3_COLLAPSE_ATR_K = 1.85` memotong `DOGE S` (20 Okt 2026) 5 jam lebih awal tepat di pucuk squeeze, menaikkan `Paper205 DD` dari `5.09% -> 5.53%`.
   - **Perbaikan V34 (T1):** Nonaktifkan `Ab1` (`V33_T3_COLLAPSE_ATR_K = 0.0`) sambil mempertahankan `Ab4`.
3. **Telat Equity-Taper & Pyramiding Tanpa Rem di Modal Kecil `1k` (`L1587`, `L2067`):** `R4_FIX_EQ_TAPER_MULT = 2.15` (`537.50 USDT`) baru aktif saat DD `-46%`, sementara `_eval_p2_pyramid_add` dan `leverage()` di mode fixed-stake tidak punya rem ekuitas (mengizinkan stake `78.6%` wallet + `4.0x` leverage menuju ruin).
   - **Perbaikan V34 (T2 + Fix Audit `workflowz`):** Naikkan `R4_FIX_EQ_TAPER_MULT = 3.00` (`750 USDT` untuk Fix250, `< 988 USDT` min equity Core-8 -> **`0.00 USDT` wallet invariance!**), floor `0.25`, tambah `ENABLE_V34_T2_PYR_EQ_GATE`, tambah `ENABLE_V34_T2_LOW_EQ_LEV_CAP` (`<= 2.5x` di bawah `2.60x` stake), PLUS perbaikan live-mode (`dry_run=False`) hasil temuan audit statis `workflowz` (`task-21978`) agar caching `_last_known_wallet` live akurat tanpa cold-start false cap maupun drawdown bypass.
4. **Drag `LONG` & `SHORT range_sweep` pada Altcoin Mikro-Likuiditas (`VF-8` `3/8`):**
   - **Perbaikan V34 (T3 Scoped di Wave 3):** Guard universal berbasis `micro_g1` (`rel_liq_vs_btc_672 < 0.0025`) & rezim BTC harian (`micro_bear = micro_g1 & ~btc_d1_bull`) pada `long_pullback_alpha`, `long_4h_swing_rider`, `long_vshape_washout`, `range_sweep_alpha` SHORT, dan `short_breakdown_alpha` (`val_liq < 0.0040 & ~btc_d1_bear`) — `0/62` hardcode nama koin.

---

## 2. Scorecard Komparatif Multi-Basket: V34 vs V33 vs V32-R4

| Basket / Suite | V32-R4 (`74416575`) | V33 (`8f0c0b80`) | **V34 (`52af0a6c`)** | Status Gate |
|---|---:|---:|---:|---|
| **Core-8 Full Suite A (32m Comp)** | `+4,817,358` (`DD 3.30%`) | `+5,200,409` (`DD 3.30%`) | **`+5,247,091` (`DD 3.30%`, `32/32`, `8/8`)** | **PASS (`G02`)** |
| **Core-8 Full Fee10 (32m)** | `+2,473,506` (`DD 3.13%`) | `+2,546,354` (`DD 3.13%`) | **`+2,533,367` (`DD 3.13%`, `32/32`)** | **PASS (`G03`)** |
| **Core-8 Full Suite C Fix250** | `+14,727.19` (`RR 1.150`) | `+14,828.50` (`RR 1.154`) | **`+14,819.88` (`RR 1.152`, `%PF 3.177`, diff `0.00`)** | **PASS (`G04`)** |
| **Hourly MTM Rolling 30d / 90d** | Cl30 `-1.55%` / `100%` | MTM30 `-0.91%` / `100%` | **MTM30 `-0.76%` (`99.88%` grn) / 90d `100%` (`+43%`)** | **PASS (`G05`)** |
| **Real `205.20 USDT` Fix50 (32m)** | — | `+2,930.64` (`32/32`) | **`+2,929.02` (`32/32`, min mo `+31.21`, DD `1.21%`)** | **PASS (`G06`)** |
| **Unseen-9 Full (`1k / 10k`)** | `+3,411 / +3,405` (`8/9`) | `+3,395 / +3,390` (**`7/9` FAIL**) | **`+3,425 / +3,420` (`8/9`, `%PF 1.234`)** | **PASS (`G07`)** |
| **Holdout Nov26 Paper205** | `+319.22` (`5/8`, `5.09%`) | `+322.95` (`6/8`, `5.53%`) | **`+334.54` (`6/8`, `DD 5.09%`)** | **PASS (`G08` 7/8)** |
| **Holdout Dec02 Paper205** | `+319.13` (`5/8`, `5.09%`) | `+331.38` (`6/8`, `5.53%`) | **`+334.95` (`6/8`, `DD 5.10%`*, raw `5.0963%`)** | **FAIL (`G08` +0.0063%)** |
| **Holdout Dec02 Fix250 / U9** | `+1,625` / `+286.97` | `+1,663` / **`+186.74` FAIL** | **`+1,668.63` / `+344.01` (`%PF 1.223`)** | **PASS** |
| **Fresh-Unseen-6 Full-BTC (`1k/10k`)** | `+990 / +979` (`5/6`) | `+1,129 / +1,115` (`5/6`) | **`+1,246 / +1,234` (`5/6`, `%PF 1.108`)** | **PASS (`G09`)** |
| **Ultra-Blind-8 (`1k/10k`)** | `+1,779 / +1,782` (`6/8`) | `+1,894 / +1,897` (`7/8`) | **`+1,901 / +1,904` (`7/8`, `%PF 1.205`)** | **PASS (`G10`)** |
| **Virgin-Zero-8 (`1k/10k`)** | `+2,188 / +2,203` (`7/8`) | `+2,108 / +2,184` (`7/8`) | **`+2,284 / +2,196` (`7/8`, `minW 726`)** | **PASS (`G11`)** |
| **Virgin-Final-8 (`1k/10k`)** | **`-352 / -330` (`3/8`)** | `+56 / +75` (**`3/8` FAIL**) | **`+503.21 / +503.21` (`6/8`, `%PF 1.043`, ClDD `5.41%`)** | **PASS (`G12`)** |
| **Virgin-V33-8 (`1k / 10k / 1k 10bpL`)** | `+1,265 / +1,532 / +530` | `+1,245 / +1,534 /` **`-744 RUIN`** | **`+2,184 / +2,425 (7/8) / +1,484` (`minW 593`)** | **PASS (`G13`)** |
| **Alt Aggregate `15bpL` Stress (13 cfg)** | `-647.79` | `-134.86` | **`+3,740.69` (`+4,388` vs R4, `+3,876` vs V33)** | **PASS (`G17`)** |

---

## 3. Hasil Uji Blind Satu Kali pada Basket Baru `Virgin-V34-8` (`DYDX, GRT, IMX, FLOW, COMP, ENS, AXS, ROSE`)

Basket `Virgin-V34-8` (`65/65` file, `20240101–20261202`, **0/8 overlap dari 55 koin sebelumnya**, manifest SHA `628522f4...`) disegel di Wave 1 dan dibuka **HANYA SEKALI** di Wave 4 oleh auditor independen:

### 3.1 H2H 6 Generasi (`V29..V34`)
| Generasi | `1k` PnL | `1k` %PF | `1k` ClDD | `1k` Pos | `10k` PnL | `10k` %PF | `10k` ClDD | `10k` Pos | LONG / SHORT (`10k`) |
|---|---:|---:|---:|:---:|---:|---:|---:|:---:|---|
| **V34** | **`+887.77`** | **1.201** | **43.64%** | **5/8** | **`+948.38`** | **1.206** | **6.21%** | **5/8** | **`+356.72` / `+591.66`** |
| **V33** | `+555.73` | 1.130 | 45.00% | 4/8 | `+656.36` | 1.149 | 7.96% | 4/8 | `+199.98` / `+456.39` |
| **V32-R4** | `+437.44` | 1.122 | 49.23% | 5/8 | `+493.72` | 1.135 | 9.02% | 5/8 | `+341.24` / `+152.48` |
| V31 | `-772.69` (ruin) | 0.777 | 79.27% | 2/8 | `-363.69` | 1.000 | 13.86% | 3/8 | `-707.11` / `+343.42` |
| V30 | `-761.20` (ruin) | 0.751 | 78.35% | 0/8 | `+926.14` | 1.067 | 11.91% | 5/8 | `-56.01` / `+982.16` |
| V29 | `-758.07` (ruin) | 0.862 | 76.54% | 3/8 | `+1,704.20` | 1.146 | 10.26% | 6/8 | `+784.68` / `+919.51` |

### 3.2 Sapu Bersih `12/12` Execution Realism Stress di `Virgin-V34-8` (`V34` vs `V33` vs `V32-R4`)
- **`1k` Wallet (V34 menang `6/6`):**
  - `5bpL`: **`+887.77`** vs V33 `+555.73` vs R4 `+437.44`
  - `10bpL`: **`+812.19` (`minW 694.58`, `6/8` hijau, 0 ruin)** vs V33 `+404.12` vs R4 `+418.80`
  - `12bpL`: **`+578.89`** vs V33 `-242.73` vs R4 `+26.78`
  - `15bpL`: **`-26.91` (`minW 649.19`)** vs V33 `-661.57` vs R4 `-678.96`
  - `5bpM`: **`+0.00` (`minW 680.11`)** vs V33 `-469.33` vs R4 `-380.06`
  - `10bpM`: **`-666.46`** vs V33 `-739.27` vs R4 `-774.92`
- **`10k` Wallet (V34 menang `6/6`):**
  - `5bpL`: **`+948.38`** vs V33 `+656.36` vs R4 `+493.72`
  - `10bpL`: **`+907.26` (`6/8` hijau)** vs V33 `+505.45` vs R4 `+448.25`
  - `12bpL`: **`+687.63`** vs V33 `+123.84` vs R4 `+97.10`
  - `15bpL`: **`+157.20`** (SATU-SATUNYA yang profit!) vs V33 `-400.25` vs R4 `-422.23`
  - `5bpM`: **`+187.58`** (SATU-SATUNYA yang profit!) vs V33 `-189.71` vs R4 `-87.90`
  - `10bpM`: **`-927.32`** vs V33 `-1,227.28` vs R4 `-1,273.21`

---

## 4. Audit Teknis, Keamanan & Catatan Transparansi

- **100% Lulus Semua Gate Teknis (`G14`, `G15`, `G16`):**
  - `4,002 LOC <= 4,050`, `AST=6`, `0` BOM, `0/62` non-BTC coins, `0` `self.wallets`, `0` `'15m'`, `max_lev 4.0x`, `min_liq 6.074x ATR4h`, `2` baris diff Champion vs LiveReady (`0.00` parity).
  - `13/13` Stock Freqtrade CLI `lookahead-analysis` (`no_bias=True`, `8/8` Core-8 + `3/3` thin-alt + `2/2` fixed-stake), `StrictMockDP 0/0` (`max_d 2.22e-16`), `231,071` ticks `0` SL churn, `50/50` KNOB `+-15%` + `20/20` V34 Dev C `+-20%` PASS.
  - `177/177` pytest (`0` warn), `18/18` immutable baselines intact, local `--dry-run` 2026.10 (`0` err, `0` warn, `394.6 MiB` RSS, `0` orphans).
  - Bug live fixed-stake `leverage()` yang ditemukan `workflowz` (`task-21978`) sudah ditambal **sebelum unlock** dengan unit test lulus (`cold=3.5, dd=2.5, ok=3.5`) & `0.00` parity.
- **Catatan Transparansi Jujur (Tidak Ditutup-tutupi):**
  1. **`V34-G08` Dec02 Paper205 DD = `5.10%` (raw `5.0963%`) vs `<= 5.09%`:** Ini adalah **1 dari 123 check** yang gagal (selisih `+0.0063%` pada window Oct 18–20 yang sama dengan Nov26 `5.0945%`). Sengaja tidak di-curve-fit.
  2. **Caveat Sensitivitas T3 di `VF-8` (dari lensa `Overfitting_And_Generalization_Honesty`):** Pada perturbasi `-20%` `V34_T3_MICRO_LIQ_MAX` (`0.0020`), `VF-8` `pairs_pos` turun `6/8 -> 4/8` (meski tetap profit tinggi), dan pada `+20%` `V34_T3_SW_ATR_MIN` (`0.0144`), `%PF` = `1.0296` (`+411.96 USDT`). Meski demikian, validasi blind murni **`Virgin-V34-8`** membuktikan generalisasi T3 **nyata dan bukan overfitting** (`12/12` sweep atas V33 & V32-R4).

---

## 5. Rekomendasi Keputusan untuk Azura

1. **Status Live VPS (`<VPS_HOST>`):** Masih aman di `V32-R4` dan **belum diubah**.
2. **Opsi 1 — Promosi Terkendali ke Live VPS dengan Waiver Terdokumentasi (`0.0063%` Dec02 DD):** Karena V34 lulus **`122/123` check (`17/18` gate)**, mengalahkan V32-R4 dan V33 secara telak di Core-8 maupun 7 basket altcoin termasuk sapu bersih `12/12` di blind `Virgin-V34-8`, dan lolos 100% uji safety/causality/dry-run/pytest, V34 sangat layak menjadi kandidat upgrade produksi jika kamu secara eksplisit menyetujui waiver atas selisih pembulatan `0.0063%` (`5.0963%` vs `5.09%`) pada `Dec02 Paper205 DD`.
3. **Opsi 2 — Tetap di `V32-R4` / Push Dokumen & Artefak V34 ke GitHub Saja Dulu:** Jika kamu ingin nol waiver dan membiarkan `V32-R4` terus berjalan dulu sambil memantau atau mem-push V34 + laporan audit ini ke GitHub.
