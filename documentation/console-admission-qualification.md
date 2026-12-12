# Console administrative qualification

Run as the development user, from a reviewed Infrastructure checkout or an
archive of an exact Infrastructure commit. Install its locked development
dependency using `npm ci --prefix admission --ignore-scripts`.

```sh
npm --prefix admission run qualify -- /absolute/console-source --snapshot
npm --prefix admission run qualify -- /absolute/console-git-checkout --git
```

Snapshot mode runs nine checks (five fixture regressions and four real-source
validators). It does not claim to qualify an upstream Git diff. Git mode adds
the actual upstream diff check and fails if the upstream is missing or the
baseline is unavailable. Neither mode changes the catalog, admission manifest,
Git refs, runtime or system services. The command uses its own policy directory
and analyzer, not a consumer-supplied JavaScript entry point.

Use exact, reviewed source revisions for release evidence. This command is a
development/qualification entry point, not an authorization, sealing, deployment
or protected-branch verification mechanism. The existing Console release
harness remains unchanged until the external qualification input is integrated
and verified.
