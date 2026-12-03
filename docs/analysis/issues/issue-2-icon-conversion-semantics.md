# Issue Draft 2: Bitmap Semantics for Multi-Scale and Named Icons

Derived from `docs/cpui/tray-cpui-support-analysis.md` (see
`docs/analysis/tray-cpui-upstream-issue-plan.md`).

## Suggested title

```
Clarify Bitmap semantics for multi-scale and named icons
```

## Labels

`enhancement`

## Body

### What you are building

I'm building a system-tray host on top of CPUI(seen on https://github.com/kkkqkx123/gui-tray). Its icon model has three
forms: a multi-scale bitmap set with a macOS `templated` marker for
light/dark adaptation, a theme-named image, and no icon (title-only tray).
The host must convert these into CPUI's `Bitmap`, but today the only entry
point is single-scale `Bitmap::from_rgba(w, h, rgba) -> Option<Bitmap>` with a
silent `None` on failure. Before writing that conversion, I would like CPUI
to settle the rules it owns — no change to `cpui` is required on our side:

1. **Multi-scale policy** — pick only the 1x bitmap, or select per the
   monitor's scale factor? CPUI is DPI-aware, so its answer is authoritative.
2. **`templated` semantics** — is there a CPUI-side equivalent for
   appearance-adaptive images, or should hosts ignore the flag on macOS?
3. **Named icons** — should a conversion path support theme-named images at
   all, surfacing per-platform limits as errors?
4. **Error semantics** — is silent `Option` the intended contract for
   `Bitmap::from_rgba`, or would a fallible variant returning details be
   welcome for hosts that report bad icon data?

### What you do today instead

I only convert the 1x bitmap via `Bitmap::from_rgba` and propagate failure as
an error on the tray side. `templated` and named icons are not yet handled.
This works but bakes in assumptions CPUI has not confirmed, which is why we
are asking for the rules to be frozen before more satellites copy them.

## Filing notes

- File against the `feature_request` template.
- Answers landing as guide text or documentation comments on `Bitmap` are
  acceptable; the point is single ownership of the rules so downstream hosts
  do not diverge.
