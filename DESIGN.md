# Design System Specification: ClickHouse & Apple Minimalist Precision

version: 1.0
name: AutoMail-Design-System
description: High-performance, clean, non-neon dark interface combining ClickHouse precision styling with Apple-grade usability, spacious layouts, and crisp typography.

## Colors

- **Canvas (Background)**: `#0a0a0a`
- **Surface Card**: `#141414`
- **Surface Elevated / Hover**: `#1f1f1f`
- **Surface Soft**: `#181818`
- **Hairline / Border**: `#262626`
- **Hairline Strong / Border Focus**: `#383838`
- **Primary Accent (Signature Yellow)**: `#faff69`
- **Primary Active**: `#e6eb52`
- **On-Primary**: `#0a0a0a`
- **Ink / Heading**: `#ffffff`
- **Body Text**: `#e0e0e0`
- **Muted Text**: `#8c8c8c`
- **Muted Soft**: `#5c5c5c`
- **Semantic Accents**:
  - **Success / Healthy**: `#22c55e` (used cleanly without neon glow)
  - **Warning / Pending**: `#f59e0b`
  - **Error / Danger / Halted**: `#ef4444`
  - **Info / Queued**: `#60a5fa`

## Typography

- **Display / Headers**: `Inter, var(--font-geist-sans), -apple-system, system-ui, sans-serif`
- **Monospace / Code**: `JetBrains Mono, var(--font-geist-mono), ui-monospace, monospace`
- **Display LG**: 36px, font-weight 700, tracking -0.03em
- **Title LG**: 22px, font-weight 600, tracking -0.02em
- **Title MD**: 16px, font-weight 600, tracking -0.01em
- **Body MD**: 14px, font-weight 400, line-height 1.5
- **Caption**: 12px, font-weight 500
- **Stat Value**: 32px-40px, font-weight 700, tabular-nums

## Radii & Spacing

- **Border Radius**:
  - `sm`: 6px (inputs, small buttons)
  - `md`: 8px (standard buttons, action items)
  - `lg`: 12px (cards, modal panels)
  - `pill`: 9999px (badges, status tags)
- **Spacing Scale**: 4px, 8px, 12px, 16px, 24px, 32px, 48px

## Design Principles

1. **Zero Neon / AI Aesthetics**: No glowing saturated borders, purple gradients, or fuzzy shadow overlays. High contrast is achieved through crisp `#262626` borders and pure `#ffffff` / `#e0e0e0` typography on `#141414` cards.
2. **Openness & Clarity**: Clean whitespace, generous padding, simplified multi-step workflows, and clear mental models.
3. **Apple-grade Usability**: Every interactive element has clear focus rings, keyboard accessibility, smooth hover states, and obvious primary/secondary hierarchy.
