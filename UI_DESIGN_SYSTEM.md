# TracePilot — UI Design System (Phase 6A)

TracePilot uses an enterprise observability design system built with **Tailwind CSS**, CSS custom properties, **Inter** (UI & display), and **JetBrains Mono** (case IDs, timestamps, metrics, JSON evidence, tabular numerals).

---

## 1. Color Tokens (Light & Dark Themes)

Theme state persists in `localStorage['tracepilot_theme']`, respects `prefers-color-scheme` on first visit, and applies via an inline pre-paint script in [index.html](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/frontend/index.html) to eliminate flash-of-unstyled-theme (FOUT).

| Token | Light Mode | Dark Mode (`html.dark`) | Role |
| --- | --- | --- | --- |
| `--tp-canvas` | `#F6F8FB` | `#0B1120` | Application background |
| `--tp-panel` | `#FFFFFF` | `#111827` | Cards, rails, headers, modals |
| `--tp-panel-subtle` | `#F1F5F9` | `#1E293B` | Secondary wells, previews, hover surfaces |
| `--tp-border` | `#E2E8F0` | `#263244` | Subtle structural borders |
| `--tp-text` | `#0F172A` | `#F1F5F9` | Primary headings & data values |
| `--tp-text-secondary` | `#475569` | `#CBD5E1` | Body prose |
| `--tp-text-muted` | `#64748B` | `#94A3B8` | Labels, timestamps, captions |
| `--tp-accent` | `#1D4ED8` | `#3B82F6` | Primary actions, active nav, focus ring |
| `--tp-accent-hover` | `#1E40AF` | `#60A5FA` | Primary hover state |
| `--tp-accent-soft` | `#EFF6FF` | `rgba(59,130,246,0.16)` | Active pill / subtle highlight |
| `--tp-indigo` | `#4338CA` | `#818CF8` | Secondary accent (ML / workflow) |

Semantic status roles remain accessible across both themes: Emerald (healthy/verified), Teal (local-only privacy), Amber (synthetic sample / warning / fallback), Rose (critical / failed / error).

---

## 2. Typography & Motion
- **UI & Headings:** `Inter`, tight tracking (`-0.025em`) on the landing hero `h1`, tabular numerals (`.tabular-nums`) on all KPI counters, latencies, and tables.
- **Technical Identifiers:** `JetBrains Mono` for Case IDs (`INC-042`), UTC timestamps, evidence refs (`E01`–`E03`), runbook refs (`R01:v1:s2`), and JSON log previews.
- **Restrained Motion:** Short `180–240 ms` transitions and slide-up drawer animations (`animate-fade-in`, `animate-slide-up`), strictly disabled under `@media (prefers-reduced-motion: reduce)`.
- **Focus & Accessibility:** Global `2px solid var(--tp-accent)` `:focus-visible` outlines, semantic ARIA labels, keyboard-dismissible dialogs (`Escape`), XSS-safe pure-React Markdown rendering in chat (zero `dangerouslySetInnerHTML`).

---

## 3. Core Component Inventory
- [ThemeToggle.tsx](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/frontend/src/components/ThemeToggle.tsx) — Light/dark switch persisted in `localStorage`.
- [NavRail.tsx](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/frontend/src/components/NavRail.tsx) — Responsive desktop sidebar + compact mobile top bar; hides `System Health` for guest demo accounts.
- [LandingPage.tsx](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/frontend/src/pages/LandingPage.tsx) — Separate product overview with interactive `INC-042` 5-tab preview, verified metrics, architecture, and privacy boundaries.
- [WorkspacePage.tsx](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/frontend/src/pages/WorkspacePage.tsx) — Real DB-backed KPI row, severity distribution, 7 synthetic scenario cards, and clearly tagged `synthetic` / `private` recent investigations.
- [NewInvestigationPage.tsx](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/frontend/src/pages/NewInvestigationPage.tsx) — Drag-and-drop `.jsonl` & `.pcap` dropzones with client-side extension/size validation and Ollama-only privacy lock.
- [CaseQA.tsx](file:///c:/Users/Mrinmoy/Downloads/Tracepilot/frontend/src/components/CaseQA.tsx) — Grounded incident chatbot with safe Markdown, copy-response action, 5 suggested investigation questions, and clickable evidence refs.
