Use Textual for a full-screen Python TUI like a dashboard. To add tab completion to an existing prompt, use prompt_toolkit.

How to choose:

- A dashboard with live logs: Textual
- Command completion: prompt_toolkit
- A Twisted app: Urwid
- ASCII animations: Asciimatics

### Textual

Use Textual for a dashboard with a [table of running jobs](https://textual.textualize.io/widgets/data_table/). In `compose()`, add a [`Log` widget](https://textual.textualize.io/widgets/log/) to show their output as it comes in.

### prompt_toolkit

Use prompt_toolkit if typing `st` should suggest `start` and `stop`. Pass a [`WordCompleter`](https://python-prompt-toolkit.readthedocs.io/en/latest/pages/asking_for_input.html#autocompletion) with your command names to `prompt()`.

### Urwid

Pick Urwid if your app uses Twisted. Its [`TwistedEventLoop`](https://urwid.org/manual/mainloop.html#twistedeventloop) runs the UI on Twisted's reactor.

### Asciimatics

Use Asciimatics for ASCII animations like falling snow behind a title. Put both effects in [a `Scene`](https://asciimatics.readthedocs.io/en/latest/animation.html#scenes-and-effects) with the title last.

### TUI apps

For existing apps, see [awesome-tuis](https://github.com/rothgar/awesome-tuis).
