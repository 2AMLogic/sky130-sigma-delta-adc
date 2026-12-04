# sim/bmodel — behavioural modulator model B

**Simulated, behavioural.** Model B is the long-record half of the
[DR-001](../../spec/decisions/DR-001-evidence-split.md) evidence split: a
discrete-time model of the second-order single-bit loop whose non-ideality
parameters are inputs taken from the transistor-level runs, which produces the
long-record SNDR numbers (spec row 2). Its records are append-only evidence.

    python3 -I sim/bmodel/run.py --params sim/bmodel/ideal.json
    python3 -I -m unittest discover -s sim/bmodel -p 'test_*.py'
    python3 -I sim/bmodel/check_provenance.py

## The analysed window

A record's `record_len` is the number of output samples the FFT analyses,
exactly. `sndr.sinc3_decimate`'s kernel spans `3*DECIM - 2` clocks, so the
input carries `FILTER_TAIL_OUT` (two) more output periods of the tone past
the analysed window for the filter tail; they are never measured, and a
stream too short to hold the record is an error (`run.settled_record`), never
a shorter FFT. Until issue #114 the runner generated no tail and analysed
`record_len - 2` samples (65,534 for 65,536; 1638.95 tone cycles at
1.220740 Hz/bin). With the post-#107 estimator, extending that window
raises ideal sinc^3 SNDR by 0.0925 dB at −6 dBFS and N = 2^16. Ideal
records from before #107 also include its superseded 3.02 dB ENBW correction.

## Records and `code_sha256`

`run.py` writes one JSON record per run under `records/` (exclusive create:
an existing record is never overwritten). Besides the number and the facts
that qualify it (record length, window, bin bandwidth, the amplitude sweep),
every record since `666923c` (issue #110) carries a `code_sha256` map — the
repo-relative path and sha256 of each source file that determines the number
— because `git_commit` / `git_dirty` cannot name that code: a record is
written before the commit that contains it, so the tree is usually dirty
(`git_dirty` is `true` on most records, not all: `20261118T071215Z-f45c2c29.json`
reports `false`) and the stamped commit is only the base the run started from. The eight
records written before the map carry none.

## `DRIFT` is expected and is not a defect by itself

`check_provenance.py` re-hashes every committed record's map against the
working tree and prints one line per entry: `OK` (the file hashes to the
stamp), `DRIFT` (the file exists but its content changed after the record was
written) or `MISSING` (the file is gone), plus one line per record without a
map. It is report-only: it never rewrites a record, exits 0 whatever the
drift, and is non-zero only for a record it cannot read or parse.

A record is append-only evidence, so its stamp is never updated, and **a
`DRIFT` is simply what a fixed record looks like once the code under it has
moved on** — the expected state of every old record in a living repository,
not a sign that the record is wrong. On `main` at `22a2597` all nine mapped
records show `DRIFT` on `sim/bmodel/run.py` (from `56fcd44`, which removed an
uncalled `load_params`) and `OK` on every other entry; the next refactor will
add more.

What a `DRIFT` does mean is that the reader has to judge whether the change
could have moved the number. The record's `git_commit` is the tree the run
started from:

    git diff <git_commit> -- sim/bmodel/run.py

Treat this diff as a clue, not proof. An empty diff does not prove nothing
moved: edits made while the tree was dirty may have been reverted before the
commit. A non-empty one also shows the edits that were uncommitted at the time,
and the base commit can return different bytes from the stamped file (for
`20261116T202526Z-155d8e27.json`, `9fa9dd8286:sim/bmodel/run.py` hashes to
`e77fc261e6f6…`, the stamp is `6f51b30618fc…`). The exact
version is the one that hashes to the stamp:

    git log --format=%h -- sim/bmodel/run.py
    git show <commit>:sim/bmodel/run.py | sha256sum

Walk the commits until one hashes to the record's `run.py` entry and verify the
recovered bytes against the stamp; the diff from there is the whole change under
the number. If no commit's blob matches the stamp, the exact change is unknown. For the nine mapped records
that version is `5c8a286`, and `git diff 5c8a286 -- sim/bmodel/run.py` is
exactly `56fcd44`'s removal of an uncalled `load_params`.

Then judge each hunk. If no changed line runs on the way from the parameters
to the recorded number — `run_point` and `sweep` in `run.py` and what they
call in `model.py` and `sndr.py`; `seed_rows` in `span_seed_spread.py` for
the seed-spread records — the number stands. If one does, the record
describes superseded code: the answer is a new record, never an edit.
`MISSING` is the one status that is always a loss — the diff cannot be run
against the tree, though `git show <git_commit>:<path>` still recovers the
code the number came from.
