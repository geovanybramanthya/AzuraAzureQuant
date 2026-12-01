# AZURA QUANT - Warm Parchment Live Desk V3 Design & Mobile Engineering Spec

**Implementation Paths:** [`dashboard_server.py`](../../dashboard_server.py), [`user_data/dashboard/`](../../user_data/dashboard/)  
**Deployment Model:** Self-hosted static SPA served by Python `ThreadingHTTPServer` (`:5050`), zero Node.js runtime on VPS, zero external CDN dependencies.

---

## 1. Visual Direction & Verified Color System (28/28 WCAG AA)

The Live Desk V3 transitions from stark pure-white glare to a **Warm Parchment Light-First** aesthetic paired with a cohesive **Warm Charcoal Dark Mode**, using one deliberate accent (`Botanical Slate Teal`) plus semantic P&L and watch states.

### Light Mode Tokens (`tokens.css`)
| Token | Value | Contrast / Role |
| :--- | :---: | :--- |
| `--bg-canvas` | `#FAF4E5` | Warm Parchment main canvas |
| `--bg-shell` | `#F5EFE1` | Top header & secondary chrome |
| `--bg-surface` | `#FEFCF7` | Elevated warm ivory cards |
| `--bg-subtle` | `#EFE8D8` | Table headers, inset bands, pill backgrounds |
| `--text-primary` | `#231F1A` | `14.92:1` on canvas / `15.97:1` on card |
| `--text-secondary` | `#595246` | `7.04:1` on canvas / `7.53:1` on card |
| `--border-hairline` | `#E2D9C5` | Structural 1px warm dividers |
| `--border-control` | `#7A705D` | `4.76:1` on card (exceeds WCAG 1.4.11 `3:1`) |
| `--accent` / `--accent-ink` | `#1F5C4D` / `#FEFCF7` | `7.60:1` Botanical Slate Teal active/focus accent |
| `--pnl-profit` / `--pnl-loss` | `#16653E` / `#B42318` | `6.91:1` / `6.41:1` |
| `--warn` | `#8F4F0A` | `6.22:1` Watch/caution state |

### Dark Mode Tokens (`Warm Charcoal Espresso`)
- Surfaces: `--bg-canvas: #151310`, `--bg-shell: #1C1915`, `--bg-surface: #211E19`, `--bg-subtle: #2A2620`.
- Text & Accent: `--text-primary: #F4EFE4` (`14.48:1`), `--text-secondary: #B6ADA0` (`7.49:1`), `--accent: #63BFA4` (`7.53:1`), `--pnl-profit: #4ADE97` (`9.64:1`), `--pnl-loss: #F87171` (`6.00:1`).

---

## 2. Ergonomic Typography & Elevation Hierarchy

- **Self-Hosted Typefaces (`assets/fonts/`):** `IBM Plex Sans` (UI copy) + `IBM Plex Mono` (`font-variant-numeric: tabular-nums lining-nums` for all numeric values, prices, timestamps, and conviction scores).
- **Major Second Scale (`1.125`, Root `16px`):**
  - `--text-xs`: `0.8125rem` (`13px` strict legibility floor; zero `10px-11px` micro-text).
  - `--text-sm`: `0.875rem` (`14px` table cells, inputs, secondary labels).
  - `--text-base`: `0.9375rem - 1rem` (`15px-16px` primary copy & navigation).
  - `--text-lg` / `--text-xl`: `18px` headings / `22px` KPI values.
  - `--text-hero`: `clamp(2.35rem, 3.8vw, 3.25rem)` (`38px-52px` live account equity).
- **Disciplined Multi-Layer Elevation:** Subtle 2-layer warm shadows applied selectively to sticky header (`--shadow-header`), elevated workspace cards (`--shadow-card`), floating capsule bar, interactive candidate hover (`--shadow-card-hover`), and emergency confirmation dialogs (`--shadow-dialog`).

---

## 3. Decision-First UX & Live Engine Features

1. **Floating Capsule Model Indicator & Diagnostic Popover:**
   - Displays clean human-readable model naming (`Apex Omni V32-R4`, zero raw underscores in primary UI) inside a soft elevated ivory capsule (`LIVE V32-R4`) with a live status dot.
   - Clicking the capsule opens a clean floating diagnostic popover showing raw strategy class, exchange margin mode (`Isolated`), open/closed trade counts, and last UTC sync timestamp.
2. **Dynamic 5-Pillar V32-R4 Execution Conviction Score (`0-100`):**
   - Computed live in `dashboard_server.py` directly from `freqtrade-core`'s 149-column dataframe (`/api/v1/pair_candles`) across all 8 Core-8 pairs.
   - Surfaces top 4 highest-conviction candidates on `Overview` (with progressive `Show all 8 pairs` disclosure) and full matrix on `Market & Chart`. Each card reports score, direction bias (`LONG`/`SHORT`/`NEUTRAL`), tier (`ARMED`/`HIGH WATCH`/`WATCHING`/`STANDBY`), animated progress bar, key indicators, and primary blocking gate. Clicking a card jumps straight into `Market & Chart` for that pair.
3. **Dual-Currency Equity Readout (`USDT` + Bybit Unified `USD`):**
   - Reads real Bybit Unified balance directly (`bybit_unified_direct`, 20s cache) and renders native `USDT` alongside Bybit UI mark-equivalent `USD` so balance readings stay transparent.
4. **GPU-Only Motion Choreography:**
   - Directional view-switch whoosh (`translateX(+-14px)` + opacity + `scale(0.992 -> 1)`, `240ms cubic-bezier(0.22, 1, 0.36, 1)`) using `animation-fill-mode: backwards` with zero lingering `will-change` compositing layers.
   - Full `@media (prefers-reduced-motion: reduce)` compliance.

---

## 4. Mobile Responsive & Horizontal Touch-Scroll Architecture (`<= 639px`)

To ensure every table and telemetry card fits cleanly on phone viewports (tested at iPhone `390x844` touch) while keeping Desktop (`>= 1024px`) **100% unchanged**:

- **Grid Blowout Prevention:** All responsive single-column tracks in `@media (max-width: 1023px)` and `@media (max-width: 639px)` (`.overview-lead`, `.split-65-35`, `.split-50-50`, `.split-40-60`, `.candidates-grid`, `.popover-grid`) use `minmax(0, 1fr)` paired with `min-width: 0` on all grid children so wide `<table>` elements never push cards past the viewport edge.
- **iOS Safari Nested Horizontal Touch-Scroll:** `.table-wrap` sets `max-width: 100%; min-width: 0; overflow-x: auto; overflow-y: hidden; -webkit-overflow-scrolling: touch; overscroll-behavior-x: contain; touch-action: pan-x pan-y;`, and `.view-stage` clears transform layers post-animation (`animation-fill-mode: backwards`) so iOS Safari never locks nested horizontal swiping.
- **Sticky First Column (`PAIR`) on Mobile:** Strictly inside `@media (max-width: 639px)`, the first column (`th:first-child, td:first-child`) pins to the left edge with a soft theme-aware separator shadow during horizontal scroll, keeping coin symbols visible while reading distant columns (`CONVICTION`, `PNL`, `EXIT`).
- **Key-Value & Calendar Reflow:** `.kv-row` uses `flex-wrap: wrap` and `.calendar-panel` enables horizontal touch-scroll on narrow screens.
- **Verified Invariants (Playwright `390x844` + `1440x900`):** `0` document overflow, `0` clipped cards, `0` clipped key-value rows, all 6 tables across all 4 views verified horizontally scrollable with sticky first column on mobile, and `0` desktop layout drift (`candidatesGridCols: 4`, `split6535Cols: 2`, `desktopFirstColSticky: false`).
