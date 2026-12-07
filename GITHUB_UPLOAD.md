# Upload TraceLens to GitHub

Destination: https://github.com/kavyachauhan0/tracelens

The local repository is already configured with that URL as `origin` and with branch `main`. The remote had no commits when checked. No push was performed automatically. The cleanup and rename are committed locally.

## First push from your existing project

Open PowerShell:

```powershell
Set-Location 'C:\data investigation agent'
git -c safe.directory='C:/data investigation agent' status --short
git -c safe.directory='C:/data investigation agent' remote -v
git -c safe.directory='C:/data investigation agent' branch --show-current
```

The branch should be `main`, the remote should be your TraceLens URL, and status should be empty after this work. If you make further edits first, review and commit them before pushing:

```powershell
git -c safe.directory='C:/data investigation agent' add .
git -c safe.directory='C:/data investigation agent' commit -m "Update TraceLens"
```

Skip those two commands when there are no changes to commit. Confirm private files are excluded:

```powershell
git -c safe.directory='C:/data investigation agent' ls-files .env .local
git -c safe.directory='C:/data investigation agent' check-ignore .env .local/TraceLens_Interview_Prep.html
```

The first command must print nothing. The second should list the ignored paths. Then upload:

```powershell
git -c safe.directory='C:/data investigation agent' push -u origin main
```

Complete GitHub authentication when prompted, usually in your browser. A GitHub account password is not a Git HTTPS token. If authentication fails, follow GitHub's sign-in instructions; do not paste credentials into source files or the remote URL.

Refresh https://github.com/kavyachauhan0/tracelens. You should see the README, app, frontend, tests, five samples, dependency files, Dockerfile and Render blueprint. You should not see `.env`, `.local`, `venv`, uploaded files or runtime databases. Git uploads tracked project files, so there is no need to drag individual folders into the web interface.

If Git says the remote has changes you do not have, stop and inspect them instead of using force-push. The repository may have been initialized or changed since it was checked. The existing local Git history is preserved; obsolete files were removed from the current tree, not erased from earlier commits.

## Later updates

```powershell
git -c safe.directory='C:/data investigation agent' status --short
git -c safe.directory='C:/data investigation agent' add .
git -c safe.directory='C:/data investigation agent' commit -m "Describe your change"
git -c safe.directory='C:/data investigation agent' push
```

Review the files listed before committing. `.env.example` contains placeholders and belongs in Git; `.env` contains your real key and does not.

## Deploy after pushing

Follow [MANUAL_STEPS.md](MANUAL_STEPS.md). Connect the GitHub repository to Render and use the root `render.yaml`. The deployed UI and API run on Render, not on your laptop. Add your API key privately in the hosting environment if you want AI assistance.

The HTML revision guide is local only: `.local/TraceLens_Interview_Prep.html`. Open it directly in a browser. The entire `.local/` directory is excluded from both Git and Docker.

Official reference: [GitHub's instructions for locally hosted code](https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github).
