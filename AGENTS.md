# ACS Subtitle Studio

## Every completed project update

1. Check the working tree first. Preserve unrelated edits and any running studio jobs.
2. Test the change. Run the Python regression suite and check JavaScript when the editor changes. Use Compact mode for local AI checks on the 8 GB Windows PC.
3. Review the diff, stage only the intended project files and create a descriptive Git commit for every completed update, including changes to tests or documentation.
4. Push each commit to the matching branch of `origin` on GitHub. The repository is `Shenith2003/ACS-Subtitle-Studio`. The default branch is `main`. This workspace uses a post-commit hook for the push.
5. Verify that the GitHub branch points to the same commit as local HEAD before reporting completion. If the hook is inactive or a push failed, push explicitly and verify again. Never force-push or overwrite someone else's work. If blocked, keep the local commit and report what remains unsynced.

Keep personal videos, subtitle files, AI models, logs, generated output and credentials out of Git. Use the local fixture generator in `tests/media/make_clip.py` when needed.

## Local checks

On the Windows workspace use the RTK prefix for shell commands.

```powershell
rtk proxy .\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
rtk proxy node --check web\editor.js
rtk proxy git diff --cached --check
```

The hook configuration is local to each checkout. To enable automatic pushes in a fresh clone of this project, review `.githooks/post-commit` and run `rtk proxy git config --local core.hooksPath .githooks`.
