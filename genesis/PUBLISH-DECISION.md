# GENESIS publish — Ani decision required for anything beyond an RC branch
Status at build: live `feature/galaxy-infinity` e9e496c untouched; main untouched; nothing hosted.
Attempted in this workstream: create `genesis-rc1` branch from live + push text files under `genesis/` only (no merge, no live change). Outcome recorded in the workstream report / CHECKPOINT.
## Exact steps if Ani approves publishing the RC preview
1. Ani says "publish genesis RC" (branch creation + file push only).
2. Create branch `genesis-rc1` from `feature/galaxy-infinity` (e9e496c) via GitHub connector `create_branch`.
3. Push `publish/genesis/**` (UTF-8 text only; PNG screenshot/icon binaries cannot go via snapshot push — SVG icon included instead) with `github push-files`, paths manifest outside source dir.
4. Verify branch head commit + read back `genesis/preview.html`; confirm live branch head still e9e496c.
5. Ani opens the RC preview on iPhone (GitHub Pages serves only the configured live branch, so an RC branch is NOT a phone-installable PWA until Ani separately approves pointing Pages at it or merging — neither is approved).
## Explicitly NOT approved / not done
Merge to main, changing Pages source, hosting the backend, spending, signups, cards, broker access, deletions.
Rollback = ignore/delete-nothing: live app never changed; RC branch can simply be abandoned (deletion itself needs Ani's word).
