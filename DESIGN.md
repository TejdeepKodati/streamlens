# StreamLens Design Specification

## Visual Concept
**Clinical Scientific Telemetry Workbench**: A bright, crisp daylight analytical workstation inspired by modern scientific instruments and notebook observability consoles. Designed for sustained analytical reading of streaming time-series, SQL rollup tables, and statistical anomaly model evaluations without dark-mode glare or ornamental card clutter.

## Palette (Semantic Roles)
- **Canvas Background (`--bg-canvas`)**: `#F6F8FA` (clean laboratory alabaster)
- **Data Surface (`--bg-surface`)**: `#FFFFFF` (high-clarity tabular and chart surface)
- **Filter / Toolbar Surface (`--bg-subtle`)**: `#EEF2F6` (recessed query bar and table header)
- **Structural Border (`--border-default`)**: `#D0D7DE` (clean 1px slate rules)
- **Primary Ink (`--text-primary`)**: `#0F172A` (deep slate ink, >15:1 contrast on white)
- **Secondary Ink (`--text-muted`)**: `#475569` (axis labels, metadata, timestamps, >6.8:1 on white)
- **Analytical Primary (`--accent-primary`)**: `#1D4ED8` (cobalt blue for active tab indicators, primary run/ingest buttons, and chart primary line; paired with `#FFFFFF` text)
- **Baseline / Healthy (`--status-normal`)**: `#0D9488` (teal for normal telemetry baseline and passing precision targets)
- **Drift Warning (`--status-warn`)**: `#D97706` (warm ochre for elevated Z-score / latency drift)
- **Anomaly Flag (`--status-anomaly`)**: `#DC2626` (crimson for detected anomalies, false-positive/negative deltas, and critical incident markers)

## Typography
- **UI & Analytical Narrative**: `Fira Sans` (400, 500, 600, 700) for crisp labels, SQL explanation copy, and incident root-cause summaries.
- **Queries, Metrics & Confusion Matrix**: `Fira Code` (400, 500, 600) with tabular numerals for SQL expressions, anomaly scores, EWMA weights, Precision/Recall/F1 readouts, and timestamps.
- **Type Scale**: Brand/view title `18px / 600`, Section title `15px / 600`, Primary chart readout `24px / 600`, Table/SQL `13px / 400`, Axis/caption `12px / 500`.

## Layout and Navigation Model
- **Top Command Bar (`56px` sticky header)**: Houses StreamLens wordmark, active telemetry stream scenario selector (e.g., Edge Gateway Spike, Payment DB Lock, CDN Cache Miss), primary horizontal mode tabs (`Live Stream`, `Anomaly Inspector`, `SQL Explorer`, `Model Evaluation`), and an explicit `Ingest Batch` trigger. Main content starts with explicit top padding (`pt-20` / `72px` clearance when needed, or non-overlapping flex shell) so sticky navigation never clips or hides page headings or first-row metrics.
- **Workbench Grid**: Main workspace uses a clean 12-column analytical sheet with full-width interactive SVG time-series + anomaly threshold band on top and a 2-column split below (detected incident clusters + parameter sensitivity / SQL rollup table). On mobile (`< 768px`), command tabs wrap or scroll cleanly inside a dedicated sub-bar and panes stack vertically.
- **Footer Credit**: Anchored cleanly in a dedicated bottom-right footer bar (`made with ♥ by Tejdeep` linking to the GitHub repository) separated by a `1px` top border.

## Why This Fits StreamLens
Data engineers and ML practitioners inspecting streaming pipelines, SQL aggregations, and Precision/Recall trade-offs need crisp daylight contrast, uncluttered chart bands, and dense aligned numerical tables. A clinical white-and-cobalt workbench distinguishes analytical data investigation cleanly from infrastructure control planes.
