# competition-radar

Public, pure-stdlib GitHub Actions event watcher monitoring open-source verification, optimization, and grant repositories.

- Runs every 15 minutes on free public GitHub Actions minutes.
- Stores only public repository metadata (`pushed_at`, latest release tags, open issue/PR counts) in `state.json`.
- Posts concise delta summaries to the tracking issue when upstream activity changes.
