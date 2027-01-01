# The experiment

The question: **can AI follow what's on a screen from changes alone, and how many changes can it take
before it loses track?**

See examples of what the AI is shown:

```
python -P -m changeview samples sample-screens
```

See the estimated cost. This sends nothing:

```
python -P -m changeview experiment --out results
```

Run it for real by adding `--yes`. This uses your own AI key, and the AI company charges you for it. Install the packages it needs with
`pip install ".[experiment]"` and put the key in `ANTHROPIC_API_KEY`, never in a file here. To start small, leave out the most expensive version:

```
python -P -m changeview experiment --out pilot --conditions current,changes,refresh --yes
```

If it stops partway, run the same command again and it continues. The folder then holds `chart.png`,
`results.csv` and `mistakes.csv`.

| Version | What the AI sees |
|---|---|
| `current` | Only the current screen. The best score to expect |
| `all` | Every full screen in order |
| `changes` | The first screen, then only changes. **The main test** |
| `refresh` | The same, plus a fresh screen every 10 changes |

Options worth knowing:

- `--kinds replace,add,remove,move,mixed` picks what sort of changes happen
- `--crop-style tight` shows only the changed word, without the card's name beside it. This is harder,
  because the AI has to match each crop to its place using the position alone
- `--refresh-every 5` changes how often a fresh screen appears
- `--seed 2` makes a new set of recordings
- `--pretend` tests the software with **made-up** answers. Never use those numbers as results

How it avoids misleading results:

- The program makes every change, so the right answer is always known.
- The automated tests check that applying the crops rebuilds the true screen, so the changes really
  do contain the information needed.
- A fresh screen is always at least 3 changes old when questions are asked. Otherwise the AI could
  simply read the answer from it.
- Prices never repeat, so an outdated answer can be told apart from a random mistake.
- Error bars resample whole recordings, because questions about one recording are related.

The full plan for the default run is 10 recordings. Use more (`--sequences 20`) before drawing firm conclusions.

## Known weak spots, to fix before a real run

- By default the crops often show the card's name next to the new value, which makes the task easy.
  Use `--crop-style tight` as the main test.
- Recent large models may score close to 100% at 10 to 50 changes. Longer recordings and a small
  model next to a large one are needed.
- The number of changes and the share of overwritten values grow together. They should be varied
  separately before saying which one causes mistakes.
- A text-only version is needed to tell reading problems from tracking problems.
