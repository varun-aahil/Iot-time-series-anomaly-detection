<!-- LOVABLE:BEGIN -->
> [!IMPORTANT]
> This project is connected to [Lovable](https://lovable.dev). Avoid rewriting
> published git history — force pushing, or rebasing/amending/squashing commits
> that are already pushed — as it rewrites history on Lovable's side and the
> user will likely lose their project history.
>
> Commits you push to the connected branch sync back to Lovable and show up in
> the editor, so keep the branch in a working state.
<!-- LOVABLE:END -->

- All backend calls go through src/api (axios instance + typed functions); VITE_USE_MOCK=true swaps in src/api/mock.ts — the real FastAPI backend is external.
- Plotly is browser-only: always render charts through components/charts/Plot.tsx (lazy, client-mounted).
- Charts get timestamps only via toPlotTime() (local wall-clock strings) and colours via sensorColor()/useChartColors(), so times and sensor colours agree everywhere.
- Monitoring rules (thresholds, severity, incident numbering, normal-ratio cutoffs) live in src/lib/monitor.ts and are covered by src/test/monitor-rules.test.ts.
