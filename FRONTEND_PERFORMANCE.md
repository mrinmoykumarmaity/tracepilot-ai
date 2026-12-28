# TracePilot — Frontend Performance Measurements (Phase 6A)

All numbers below are actual measured **Vite 6.4.6** production build outputs (`tsc -b && vite build`).

---

## 1. Bundle Comparison (Phase 5.1 vs. Phase 6A)

| Asset / Chunk | Phase 5.1 (Raw / Gzip) | Phase 6A (Raw / Gzip) | Delta / Notes |
| --- | ---: | ---: | --- |
| `index.html` | `0.99 kB` / `0.51 kB` | `1.34 kB` / `0.68 kB` | `+0.35 kB` (adds pre-paint dark-mode script to avoid FOUT) |
| `index.css` | `30.22 kB` / `5.88 kB` | `34.37 kB` / `6.85 kB` | `+4.15 kB` (light/dark CSS variable tokens + dark overrides) |
| `index.js` (initial entry) | `244.42 kB` / `75.14 kB` | `255.93 kB` / `77.90 kB` | `+11.51 kB` raw / `+2.76 kB` gzip (now includes full `LandingPage` + `ThemeToggle` while lazy-loading `WorkspacePage`!) |
| `WorkspacePage.js` | *(in entry)* | `13.83 kB` / `3.79 kB` | **Newly code-split** (`React.lazy`) |
| `NewInvestigationPage.js` | `7.76 kB` / `2.39 kB` | `9.18 kB` / `2.77 kB` | Drag-and-drop dropzones + client-side validation |
| `CaseDetailPage.js` | `42.56 kB` / `9.61 kB` | `44.21 kB` / `10.19 kB` | Safe Markdown chatbot + Copy response |
| `SystemHealthPage.js` | `12.18 kB` / `2.87 kB` | `12.45 kB` / `2.92 kB` | Disk scope indicator (`container_vm_filesystem`) |
| `AnalyticsPage.js` | `22.74 kB` / `4.88 kB` | `22.74 kB` / `4.89 kB` | Unchanged |
| `charts.js` (Recharts) | `450.31 kB` / `119.55 kB` | `450.31 kB` / `119.55 kB` | Isolated lazy chunk — never downloaded on Landing Page |
| **Total build time** | `8.13 s` | **`7.93 s`** (Docker) / `8.61 s` (host) | `2,039` modules transformed |

---

## 2. Optimisations Preserved & Applied
- **Zero new heavy runtime dependencies** (pure-React XSS-safe Markdown renderer replaces needing `marked` / `dompurify`).
- **Route-level lazy loading (`React.lazy` + `Suspense`):** `LandingPage` loads with **zero Recharts download** and **zero `WorkspacePage` download** until navigated.
- **No duplicate API requests:** `WorkspacePage` fetches `fetchAnalyticsOverview` once per session/case-count change with cancellation guard; `CaseQA` loads chat history once per `caseId` with cancellation guard.
- **Reduced-motion compliance:** Transitions and animations respect `prefers-reduced-motion: reduce`.
