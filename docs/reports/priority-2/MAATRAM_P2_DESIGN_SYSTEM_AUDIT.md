# MAATRAM — P2.0 DESIGN SYSTEM AUDIT

**Scope:** Consistency across Flutter (`mobile/lib/core/theme/`), Volunteer Web (`web/src/app/globals.css`), and Admin Web (`web/src/components/navigation/admin-shell.tsx`).

---

## 1. Token Comparison Against Approved Design System

| Token | Approved Reference | Flutter (`colors.dart` / `typography.dart`) | Web (`globals.css` / `layout.tsx`) | Admin (`admin-shell.tsx`) | Status |
|---|---|---|---|---|---|
| **Background** | `#FAF8F5` | `#FAF8F5` (`MaatramColors.background`) | `#FAF8F5` (`--color-canvas`) | `#FAF8F3` (slight drift) | **PARTIAL** |
| **Gold** | `#F5B817` | `#F5B817` (`MaatramColors.primaryGold`) | `#F5B817` (`--color-brand-primary`) | `#F5B817` | **MATCH** |
| **Navy** | `#1B2B48` | `#1B2B48` (`MaatramColors.deepNavy`) | `#1F2421` (`--color-text-primary`, charcoal) | `#16171A` (dark sidebar) | **DRIFT** |
| **White** | `#FFFFFF` | `#FFFFFF` (`MaatramColors.white`) | `#FFFFFF` (`--color-card-surface`) | `#FFFFFF` | **MATCH** |
| **Border** | `#EFECE6` | `#EFECE6` (`MaatramColors.warmBorder`) | `#EFECE6` (`--color-border-subtle`) | `border-stone-200` / `charcoal-200` | **PARTIAL** |
| **Secondary Text** | `#827D73` | `#827D73` (`MaatramColors.secondaryText`) | `#4B5563` (`--color-text-secondary`) | `text-charcoal-500` | **DRIFT** |
| **Editorial Headings** | `Georgia` | `Georgia` (`MaatramTypography.headingFamily`) | `font-serif` (system fallback) | `font-serif` | **MATCH** |
| **Body Font** | `Roboto` | `Roboto` (`MaatramTypography.bodyFamily`) | `-apple-system, ..., Roboto` | System sans | **PARTIAL** |

---

## 2. Key Visual & Structural Recommendations

1. **Unify Navy & Secondary Text Tokens on Web**: Align `--color-text-primary` / primary headings on Volunteer Web toward `#1B2B48` (or explicit `navy` token) and `--color-text-secondary` toward `#827D73` / `#6E6A61` (ensuring WCAG AA contrast >= 4.5:1 on `#FAF8F5` and `#FFFFFF`).
2. **Standardize Admin Canvas**: Replace `bg-[#FAF8F3]` in `admin/layout.tsx` and `admin-shell.tsx` with canonical `bg-[#FAF8F5]`.
3. **Preserve Original Brand Assets**: Keep the Maatram logo (`maatram_logo-removebg-preview.png`) and all 19 mentor-provided 3D PNG badge assets untouched.
4. **Reference Design Comparison**:
   - *Matches*: Flutter Home Screen (`home_screen.dart` + modular widgets), 4-tab bottom navigation with gold capsule, warm ivory cards with `#EFECE6` borders, and 19 3D badge PNGs.
   - *Differs / Missing*: Admin Reports UI (`redirect` placeholder) and web color token drift (`#1F2421` vs `#1B2B48`).
