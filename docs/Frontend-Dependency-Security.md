# Frontend dependency security update

The VPS audit reported five vulnerable dependency entries. Targeted compatible updates keep Vite on major 6 and React Router on major 7.

| Dependency | Before | Locked after |
| --- | --- | --- |
| React Router / DOM | 7.18.2 | 7.18.8 |
| Vite | 6.4.3 | 6.4.6 |
| semver | 6.3.1 | 6.3.2 |
| source-map-js | 1.2.1 | 1.3.0 |
| set-cookie-parser (router dependency) | 2.7.2 | 2.7.3 |

Raised direct minimums to react-router-dom ^7.18.5 and vite ^6.4.6. No forced major upgrade or dependency override was needed.

Clean npm ci passed. Full audit and production-only audit returned zero reported vulnerabilities. Production build including TypeScript passed; frontend 96 tests passed; npm ls verified a consistent tree. Backend source was unchanged, so its suite was not repeated. The esbuild install-script approval warning still appears, but the clean-install build passed without blanket script approval.

This static application uses BrowserRouter; server-rendering advisories alone do not establish live exposure. Vite development servers must remain unexposed; production serves compiled assets. Automated checks do not replace Linux staging and browser routing checks, which remain pending. Release metadata, live website, DNS, private storage and installed software are unchanged.
