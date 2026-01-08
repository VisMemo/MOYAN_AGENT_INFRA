# Benchmark Visualization Color Palette
> Extracted from `benchmark/outputs/7. 20251213_1010_V8_FROZEN/images`

This palette defines the color scheme used in the standard benchmark visualizations.

## 1. System Identity Colors (Primary)
These colors are used to distinguish different systems in bar charts and radar charts.

| Color Hex | RGB | Description/Usage |
| :--- | :--- | :--- |
| **#D63031** | (214, 48, 49) | **MOYAN V2 (Top Highlight)** - Deep Red "Chi-Gong" |
| **#E17055** | (225, 112, 85) | **Secondary Strong System** - Orange/Red "Orangeville" |
| **#FDCB6E** | (253, 203, 110) | **Rank 3 System** - Golden "Bright Yarrow" |
| **#00B894** | (0, 184, 148) | **Rank 4 System** - Teal/Green "Mint Leaf" |
| **#0984E3** | (9, 132, 227) | **Rank 5 System** - Blue "Electron Blue" |
| **#6C5CE7** | (108, 92, 231) | **Rank 6 System** - Purple "Exodus Fruit" |
| **#636E72** | (99, 110, 114) | **Baseline/Lower Rank** - Grey "Soothing Breeze" |
| **#2D3436** | (45, 52, 54) | **Lowest Rank/Reference** - Dark Grey "Dracula Orchid" |

## 2. Gradient Palette (Derived)
Often used in bar charts where color maps to score.
*   `['#D63031', '#E17055', '#FDCB6E', '#00B894', '#00CEC9', '#0984E3', '#6C5CE7', '#B2BEC3', '#636E72', '#2D3436']`

## 3. Visualization Specific Colors

### A. Latency-Accuracy Tradeoff
*   **Real-time Zone (<2s) Background**: `#B2D8B2` (RGB: 178, 216, 178) - Pale Green
*   **Superior Accuracy (>80%) Background**: `#FFE3B2` (RGB: 255, 227, 178) - Pale Yellow
*   **Pareto Frontier Fill**: `rgba(204, 204, 204, 0.3)`

### B. Radar Chart
*   **MOYAN Overlay**: `#D63031` with alpha=0.1 fill.
*   **Competitor Outline**: `#E17055` / `#00B894` etc.

### C. General UI Elements
*   **Background**: `#FFFFFF` (White)
*   **Grid Lines**: `#CCCCCC` (Light Grey)
*   **Text/Labels**: `#262626` (Dark Grey/Black)
*   **MOYAN Highlight Border**: `#000000` (Pure Black, linewidth=2.5)
