# Issue Draft 1: Async Driver Convention

One of three independent issue drafts derived from
`docs/cpui/tray-cpui-support-analysis.md` (see `docs/analysis/tray-cpui-upstream-issue-plan.md`).
This one is the blocking item and should be filed first.

## Suggested title

```
Convention for driving an async event loop without a built-in executor
```

## Labels

`enhancement`

## Body

### What you are building

We are integrating satellite crates (system tray, global hotkeys) on top of
CPUI. Their platform backends expose an `async fn run()` driver loop: the Linux
backend awaits on D-Bus/ksni, which requires an executor (ksni examples use
Tokio). CPUI itself ships no async executor, so every downstream satellite must
pick its own driving strategy today.

We would like CPUI to publish an official convention so all satellites converge
on one pattern. Two options:

**Option A (no framework change):** satellites own a dedicated thread and drive
the async loop themselves, e.g. `std::thread::spawn` +
`pollster::block_on(driver.run())`.

**Option B:** CPUI provides a minimal background executor or a documented
`block_on` convention that satellites share.

Option B adds a dependency to the `cpui` tree and we understand executable size
is a budget, so we treat Option A as the likely answer — but we would like it
recorded as the blessed pattern, either in the guides or in a short
"hosting satellite crates" note, rather than each downstream crate inventing
(and documenting) its own.

### How it might look in code

Option A, as satellites do it today:

```rust
// Satellite crate: one resident thread per backend, framework untouched.
let handle = std::thread::spawn(move || {
    pollster::block_on(driver.run()).expect("driver loop");
});
```

Option B, if CPUI prefers a shared primitive:

```rust
// Hypothetical: one documented entry point in cpui for driving async loops.
cpui::spawn_blocking_driver(async move { driver.run().await });
```

### What you do today instead

We already ship a working integration this way in a satellite crate
(`global-hotkey` host for CPUI) using Option A: a resident thread running the
async driver, with events bridged into the UI frame through `cpui::Waker` /
`Ui::waker()`. It compiles and runs on all three desktop platforms; the costs
are one extra resident thread per backend and a `pollster` (and on Linux,
Tokio-requirement) dependency inside the satellite, not in `cpui`.

### References

- Upstream constraint: ksni (Linux StatusNotifierItem) requires a Tokio
  runtime for its spawn-based API, confirmed against the ksni repository.
- CPUI capabilities already reused: `Waker`, `Ui::waker()`, `Ui::trigger` /
  `Ui::action`.

## Filing notes

- File against the `feature_request` template.
- Do not link internal gpui-kit analysis documents; link public source paths of
  the satellite host if the maintainer asks for evidence.
- Expected outcome: a maintainer statement of A or B, recorded wherever the
  project keeps such conventions. No code change expected from either side
  under Option A.
