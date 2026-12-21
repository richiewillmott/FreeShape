# Translating FreeShape

Each language is one file in `freeshape/locale`, such as `ja.ts` for Japanese. Anything it doesn't translate shows in
English, so a part-finished language is fine. Choose yours in **View ▸ Language**; it's used from the next start.

## Checking or adding translations

Open the `.ts` file in [Qt Linguist](https://doc.qt.io/qt-6/qtlinguist-index.html), a free editor. From FreeShape's
folder, once it has been run from source:

    .venv\Scripts\pyside6-linguist freeshape\locale\ja.ts        (Windows)
    .venv/bin/pyside6-linguist freeshape/locale/ja.ts            (Mac, Linux)

Change what needs changing, mark each line finished, save, and send the `.ts` file (a pull request, or attached to the
issue). Only finished lines are used. Three things to keep:

- `{name}` and other words in curly brackets: FreeShape puts a value there. They can move within the sentence.
- Key hints such as `(Shift+F)`, with ordinary brackets.
- The ` — ` between a tool's name and its explanation.

To see your changes in the app:

    python tools/update_translations.py

with FreeShape's own Python (the one in `.venv`), then restart FreeShape.

## Starting a language

    python tools/update_translations.py --add de

makes `de.ts` with all the text to translate. It appears in View ▸ Language by itself, marked "(unchecked)" until its
code is added to `CHECKED` in `freeshape/i18n.py`: do that once a native speaker has been through it.

## In the code

Most text needs nothing: menu entries, toolbar buttons and dialog boxes are made by helpers (`_add_action`, `_tb`,
`_num`, `_sel`, `_choice` …) that translate what they're given, and the update script collects it from them. Text put
on a window directly is marked:

    from ..i18n import tr, N_

    QLabel(tr("Thickness"))
    tr("{n} faces picked").format(n=3)        # not tr(f"…"): the text must be the same every time
    LABELS = [("blind", N_("Blind"))]         # a table made before the language is known: tr() it where it's shown

    N_("Close", "hole fit")                   # a word with two meanings: the note keeps them apart

Then run `python tools/update_translations.py`, which collects new and reworded text into every language's file. With
`--check` it changes nothing and reports what's missing or wrong, including text in a finished window that nobody marked; the tests run it too.

Translate only what's shown. Ids, settings, shortcuts and anything saved in a document stay in English, and code must
never work out what something is from the words on it: give a button a `command_id` or a list entry its own data.
Names in a document, such as "Extrude 1" and the Top, Front and Right planes, stay as they are too.

Translated so far: the menus, home screen, side panels, tool search, all the toolbars, the feature dialogs, the S menu
and Customize toolbar. Still in English: status bar messages, warnings and errors, the Help window, and the Assembly,
Drawing and Simulation panels. Still to change before its text is translated: the Simulation window's lists (material, mesh, direction, cooling,
finish), which are saved by the words shown.
