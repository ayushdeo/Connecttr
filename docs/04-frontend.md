# 4. Frontend

Create React App (`react-scripts` 5, React 19), Tailwind 3 with CSS-variable themes (light/dark via `ThemeContext`), lucide icons, framer-motion, React Router 6. The package is still called `nexus-dashboard`. Builds cleanly (5 lint warnings). CRA itself is no longer maintained; moving to Vite is on the roadmap.

## Configuration
`src/config.js`: `API_BASE = REACT_APP_API_BASE || "https://connecttr.onrender.com"`. Every call sends `credentials: "include"` so the cookies go along. `public/_redirects` handles SPA fallback on static hosts.

## Routing (`src/App.js`)

| Path | Element |
|---|---|
| `/` | `LandingPage` (marketing) |
| `/features`, `/pricing`, `/changelog`, `/about`, `/careers`, `/contact`, `/privacy`, `/terms`, `/gdpr` | `StaticPage` (copy in one 446-line file) |
| `/login` | `Login` → `MinimalAuthPage` (Google button → backend `/auth/login/google`) |
| `/forbidden` | 403 page |
| `/dashboard`, `/campaigns`, `/email-hub`, `/emailhub`, `/analytics`, `/settings`, `/demo` | `ProtectedRoute` → `Shell` |
| `/settings/organization` | Same, roles owner/admin |
| `*` | 404 |

**The URL doesn't pick the screen.** `Shell` keeps `activePage` in React state, starting at `"dashboard"`. Every app URL shows the dashboard, `/settings/organization` included. Navigating with `navigate()` (as `SettingsPanel` does) remounts `Shell`, which replays the **6-second "Welcome to Connecttr" splash** and lands on the dashboard again (**F4**). The sidebar works because it calls `setActivePage`. Refresh, back button and deep links don't.

## Auth (`context/AuthContext.jsx`, `components/ProtectedRoute.jsx`)
On mount: `GET /auth/me`. `ProtectedRoute` waits, redirects to `/login` if there's no user, and to `/forbidden` if there's no `org_id` or the role is wrong. No refresh: after the 30-minute access cookie expires, the next `/auth/me` fails and the user is bounced to login (**F1**). `MinimalAuthPage` reads `?error=invite_only` from the URL, but the backend never redirects with that parameter.

## Screens

| Screen | What it does | Backend calls | Problems |
|---|---|---|---|
| `DashboardHome` | Welcome card + 4 stats computed client-side from all leads | `GET /emailhub/leads` | Counts other orgs' leads (backend leak) |
| `CampaignManager` (1 019 lines) | List → website step (`StartNewCampaign`) → description fallback (`EnterKeywords`) → brief review with editable `QueryBuilder` → save → campaign view → "Find Leads" with streamed progress (`LoadingScreen`) → `LeadReviewModal` (verified / guessed / no email, manual email entry) → confirm → success screen | `/campaigns/analyze`, `POST /campaigns`, `GET /campaigns`, `/discover`, `/confirm`, `/emailhub/leads` | Stream parser splits each network chunk on `\n` and parses each piece. When the big `final` line arrives in several chunks, the pieces fail to parse silently and **the review modal never opens** (**F5**). "Edit Brief" has no handler. Campaign leads are found by filtering all leads client-side. |
| `EmailHub` (624 lines) | Lead list with filters (Has Email / All / Replied / No Email), thread view with open/click/bounce badges and quote folding, composer with AI drafts A/B/C | `/emailhub/leads`, `/threads/{id}`, `/templates`, `/send` | Sender list hard-coded to three `@connecttr.com` addresses, one of them a named person (**F7**). Always sends `campaign_id: "default"` and `choice: "manual"` (**F6**). Event badges read `ev.RecordType`, but stored events have `type` and `payload.RecordType`, so the open/click/bounce icons never render. |
| `AnalyticsDashboard` | Stat cards, a bar chart and a line chart, plus a lead repository table | `/campaigns`, `/emailhub/leads` | **Stat cards and charts are hard-coded fake numbers** ("1,248 leads", "42.3%") (**F8**). Only the table is real. |
| `SettingsPanel` | Links to org settings, logout, placeholder rows | none | Navigation bug above |
| `OrganizationSettings` | Members, invites, roles | `/orgs/members`, `/orgs/invites`, … | Backend crashes on invite/resend/revoke/transfer (**B1**). Reloads the page after role change. |
| `DemoSidebar` | Glassmorphism sidebar demo | none | Remove |
| `LandingPage`, `StaticPage` | Marketing site, theme toggle, pricing | none | Pricing and feature copy describes things that don't work yet. Review before anyone public sees it. |

Dead files: `screens/index.js` (imports a non-existent `LeadsPage` and calls `createRoot`; unused), `screens/LandinIntro.jsx`, `screens/DemoLeadsPage.jsx`, `build_error.log`, `build_log.txt`, `App.test.js` (CRA default, will fail).
