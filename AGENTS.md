# Agent instructions

See `README.md` for what this repository does and how to work on it.

## Checks

Run this from the repository root before any review, and again after every
fix:

```bash
mise exec -- pre-commit run --all-files && python3 tests/test_create_backend.py && terraform init -backend=false -input=false && terraform test
```

It mirrors `.github/workflows/pr-checks.yml`: the `pre-commit` job's hooks and
the `tests` job's three steps. CI runs the hooks only on the files a pull
request changes; this command runs them on every file. Run `mise install`
first, and run it in a shell where mise is active so `terraform` is the pinned
version. The tests also need `jq`. In the dev container, which installs the
tools without mise, drop the `mise exec --` prefix.

It needs no Azure login in a fresh clone. `-backend=false` reuses a backend
that an earlier `terraform init` saved in `.terraform/`, so in a clone already
initialised against remote state, first export `TF_DATA_DIR` as an empty
folder.

`git add` new files before you run it: the hooks skip untracked files. A hook
that fixes a file exits non-zero. `terraform init` can add hashes to the
tracked `.terraform.lock.hcl` and still pass. Commit that file only when your
change touches providers; otherwise restore it.
