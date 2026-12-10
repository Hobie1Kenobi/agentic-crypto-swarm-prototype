# Staged GitHub Actions for the settlement proof page

These workflow files could not be pushed to `.github/workflows/` from the
token used to open the proof-page PR (it lacks the `workflow` scope).

To enable automatic refresh:

1. Copy `proof-refresh.yml` to `.github/workflows/proof-refresh.yml`.
2. Apply `static.yml.patch` (or the equivalent generate step) to `.github/workflows/static.yml`.
3. Push with an account or token that has the `workflow` scope.

The workflows that run are `.github/workflows/proof-refresh.yml` and
`.github/workflows/static.yml`. This directory mirrors them.

`proof-refresh.yml` generates `docs/proof/proof.json` every 6 hours. It commits
that file on the `proof-data` branch (never `master`) and deploys GitHub Pages,
so the public proof page stays current without an MCPize rebuild. MCPize
auto-deploys pushes to the default branch and does not document path filters
or commit-message skip markers.
