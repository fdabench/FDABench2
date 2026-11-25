## Leaderboard submission

- Folder: `leaderboard/submissions/<YYYY-MM-DD>_<team>_<model>__<harness>/`
- Model (and the id sent to the endpoint):
- Harness and memory mechanism:
- Changes to the released prompt, sandbox, limits or tools (or "none"):

### Checklist

- [ ] All Lite workloads were run (`scripts/quickstart.sh lite`).
- [ ] `runs.zip` comes from `scripts/quickstart.sh submit`, or `runs_url` links to it.
- [ ] `python -m fdabench2.leaderboard validate <folder>` reports no problems.
- [ ] The data agent did not read reference programs, grading items, rubrics or other runs.
- [ ] I agree that the maintainers publish the scores they compute and keep the archive for checking.
