# Reading benchmark

Real windows of apps Hush can only read from their pixels, each with what a person sees in it,
scored against what Hush's reader finds. No model and no live app: a run takes seconds.

```sh
scripts/quiet cargo test --release -p hush-macos --lib reading_benchmark -- --ignored --nocapture
```

Each `fixtures/NAME.png` is the window as Hush captures it in the lane (SkyLight's window capture,
twice the window's size in points), and `fixtures/NAME.txt` lists what a person sees, one thing a
line:

- `text X`: X is read exactly, as a label or a table cell.
- `checkbox X on|off`: a check box on the row of X (or named X), ticked or not.
- `disabled X`: X is greyed out. Not read yet: every one counts as missed.

The run prints, for each window, what it found, what it missed, and what it read that matches
nothing expected, so noise shows as well as gaps.

| Reader | GnuCash (4 windows) | FilmCraft | All |
|---|---|---|---|
| main before this benchmark | 87/118 | 40/51 | 127/169 |
| ink on paper, minus signs, check boxes | 103/118 | 41/51 | 144/169 |
| underlines erased | 102/118 | 44/51 | 146/169 |
