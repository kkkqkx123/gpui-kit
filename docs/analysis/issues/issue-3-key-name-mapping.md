# Issue Draft 3: Standard Key-Name Mapping for Accelerators

One of three independent issue drafts derived from
`docs/cpui/tray-cpui-support-analysis.md` (see `docs/analysis/tray-cpui-upstream-issue-plan.md`).

## Suggested title

```
Canonical key-name mapping for converting accelerators to native names
```

## Labels

`enhancement`

## Body

### What you are building

Satellite crates that deal with system-level accelerators (tray menus, global
hotkey registration) must translate CPUI's `KeyCode::Char` / `Key::Named` into
framework-native accelerator names (`"a"`, `"f1"`, `"space"`, `"left"`, …).
Because `Key` is `#[non_exhaustive]`, a hand-rolled table in each satellite
cannot rely on exhaustive matching and risks diverging as new keys are added.

I would like CPUI to own one canonical mapping table, or at least bless a
single shared one, covering:

- modifier naming: CPUI `ctrl` / `alt` / `shift` / `cmd` → native
  `control` / `alt` / `shift` / `platform`;
- key naming for `Char` and the common `Key::Named` variants (`f1…`, `space`,
  arrows, etc.);
- unknown-key behavior: fail at registration time, with an explicit
  string-based escape hatch for keys CPUI cannot name yet (Super-family keys,
  and any future `Key` variants).

I am indifferent to the form it takes and would like the maintainer to pick:

1. **Guide text only** — a table in the docs that satellites can copy, 
    or confire what should be done when registration-time failure;
2. **A small public function** — e.g.
   `accelerator_name(key, mods) -> Option<String>` in `cpui`, so
   `#[non_exhaustive]` additions are handled in one place;

### How it might look in code

Sketch from a working implementation in a satellite crate:

```rust
fn hotkey_from_cpui(shortcut: Shortcut) -> Result<Hotkey, HotkeyError> {
    match shortcut.key {
        Key::Char(c) => /* named accelerator from char */,
        Key::Named(n) => match n {
            "space" | "left" | "f1" | /* … */ => named_accelerator(n),
            other => Err(HotkeyError::UnsupportedKey(other)), // registration-time failure
        },
    }
    // mods: ctrl -> control, alt -> alt, shift -> shift, cmd -> platform
}
```

### What you do today instead

A satellite crate (`global-hotkey` host for CPUI) ships a verified
`hotkey_from_cpui` / `cpui_key_name` table with exactly the shape above,
including a `from_str`-style escape hatch for unnameable keys. It works; the
request is to prevent every future satellite from forking a private copy.

## Filing notes

- File against the `feature_request` template. This is deliberately a light
  proposal — form option 1 (docs) is acceptable if the maintainer prefers not
  to grow the API during the 0.1.x freeze.
- Mention explicitly that `Key` being `#[non_exhaustive]` is the reason a
  centrally owned table (in any form) is preferable to per-crate matching.
