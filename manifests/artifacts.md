# Stored ADC outputs

The [selection](artifacts.json) maps each stored output's logical repository
path to the lowercase SHA-256 of its bytes. An empty object means the existing
tracked files are current. A selection overrides even a tracked file at that
path. Keep the logical paths in requests, citations and envelopes.

New generated outputs **over 5 MB as produced** go to the fleet artifact
store. Apply the limit before compression or splitting. Leave historical
files, manifests and Git history intact. Do not use Git LFS. Check every
companion when refreshing a route, including the routed DEF and the extraction
report before gzip. The resolver accepts these paths.

| Output | Logical name | Stored media type |
| --- | --- | --- |
| Routed GDS | `layout/digital/decimator.gds` | `application/octet-stream` |
| Assembled GDS | `layout/top/adc_top.gds` | `application/octet-stream` |
| Routed DEF | `layout/digital/decimator.def` | `text/plain` |
| Extraction report | `layout/digital/spef-decimator.report.json.gz` | `application/gzip` |
| Transient report | `sim/modulator-tran/report.json` | `application/json` |

## Recording a revision

1. Commit the design inputs. Generate in a separate checkout of that revision
   and retain the actual command, pins and results, including failures. Keep
   the large files out of the change. On a broker-authorized host set
   `KLT_ARTIFACT_BROKER` and use the pinned klt. For each output create a
   **new, single-entry** manifest. For example, run the following from the
   repository root with `build` pointing to that generating checkout.

   ```sh
   name=layout/top/adc_top.gds
   sha=$(sha256sum "$build/$name" | cut -d' ' -f1)
   manifest="manifests/artifacts/$sha.json"
   mkdir -p manifests/artifacts
   test ! -e "$manifest" || exit 1
   klt artifact put "$build/$name" --name "$name" --media-type application/octet-stream \
       --repo 2AMLogic/sky130-sigma-delta-adc --commit "$(git -C "$build" rev-parse HEAD)" \
       --manifest "$manifest"
   klt artifact verify "$manifest"
   ```

2. Write `manifests/artifacts/<sha>.summary.json` alongside it. Substitute the
   actual values in this template. Include the manifest producer in `tools`,
   plus the exact versions of the other generating tools. Use the hash of the
   stored file, including gzip framing for the compressed extraction report.
   Store GDS uncompressed.

   ```json
   {
     "name": "layout/top/adc_top.gds",
     "sha256": "<64 hex digits>",
     "design_revision": "<40 hex digits matching producer.commit>",
     "tools": {"klt": "<version>", "klayout": "<version>"},
     "pdk": "sky130A@<open_pdks_revision>",
     "command": "python3 layout/top/gen_adc_top.py",
     "checks": {"DRC": "<result and report path>", "components": "<result and report path>"}
   }
   ```

3. Set the corresponding key in `manifests/artifacts.json` to that SHA-256.
   Commit the selection, manifest and summary together before grading.
   Repeat with new files for a new digest. Refresh the affected pins,
   reports, characterization, attestations and verdict in the same PR.
   A report's own SHA-256 selects its bytes. Its `provenance.input.content_hash`
   still pins the input, such as the transient netlist. Keep both checks.
   Follow [attestation regeneration](../attestation/README.md), then run
   `python3 -I scripts/artifacts.py --render` and `./scripts/check-ci.sh`.

## Checking a revision

`python3 -I scripts/artifacts.py` checks committed metadata offline.
`python3 layout/digital/run_pnr.py --check` and
`python3 layout/top/gen_adc_top.py --check` compare fresh GDS digests offline
when generator inputs are available. Top assembly also checks the independent
decimator pin. Its reproduction check can use a local decimator matching the
selection. A missing or stale selected input requires retrieval.

For custody, the pinned `klt artifact verify MANIFEST` must report the exact
entry as `ok` through the broker. The resolver then runs
`klt artifact get MANIFEST#NAME` and checks the receipt's key, name, digest,
size and the actual bytes. A summary, `--local`, a public download or a
successful regeneration alone cannot establish custody.

The gate and layout drivers supply the verified inputs at their logical paths
in a disposable clone. Only its private index receives the verified files so
klt 0.10.0 can grade them with its normal tracked-input checks. For a manual
tool run, use `python3 -I scripts/artifacts.py --prepare "$scratch/tree"`
with a fresh scratch directory and run the tool in that tree. With no stored
selection the command leaves the tree absent and the checkout is already the
input. Discard the scratch directory after use. Never commit its index.
If a Git hook runs a tool in the prepared tree, unset the variables listed
by `git rev-parse --local-env-vars` in the subshell that runs the tool.
Otherwise Git can still read the hook's index after changing directories.
The gate and layout drivers do this automatically.

The required `signoff` job runs the hosted metadata checks and a loopback
broker replay. The real byte checks are mandatory. Before activating storage,
arrange broker connectivity for those checks and set the repository variable
`KLT_ARTIFACT_BROKER` to the broker URL. Access is by network identity. An
unreachable broker, lost object or digest mismatch fails the job.

## Public layout download

In the **first PR storing a layout**, publish its GDS as a GitHub release
asset for the design revision. Repeat for each new public layout revision.
Use a versioned filename and attach either the original GDS or its gzip
copy. Download the published asset again and calculate `sha256sum` on the
uncompressed GDS (for gzip, use `gzip -dc asset.gds.gz | sha256sum`).
Require equality with the selected manifest digest. State the **uncompressed**
SHA-256, logical name and revision in the release notes and add or update the
direct asset link and digest in the README. Switch any preview reading the
tree to that checked asset. The external gallery is maintained upstream.
