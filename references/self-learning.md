# Lessons: how the skill gets better for you

The skill keeps its lessons on your computer and sends nothing anywhere.

**Where:** `lessons.md` in the same folder as your `config.yaml`: `%APPDATA%\manuscript-verify\` on Windows,
`~/.config/manuscript-verify/` elsewhere, or the folder of the file named by `MV_CONFIG`. Create it when there is a first lesson.

**At the start of a run:** read it, and look for those kinds of mistake while you settle the findings. Do not give it to the blind reads:
they have to stay blind.

**After a run:** write down what the skill missed or got wrong. A run without surprises needs no entry. Sources: errors that the user
or a reviewer found and the run did not; corrections that the user rejected, and why; a program that failed or raised
false alarms; a step of the instructions that was unclear.

```
## <year-month>: <the kind of mistake, in one line>
- What happened: <in general words>
- Why it was missed: <no read saw it | set aside wrongly | the program cannot read it | ...>
- Next time: <what to do>
- Seen: 1
```

**Never put manuscript text, results, titles, file names or names of people in it.** Write "a percentage was given for the
wrong group", not the sentence. A lesson has to be of use for another paper, and unpublished work stays private.

- If the kind of mistake is already there, raise its `Seen` count and improve the entry instead of adding a second one.
- At three, tell the user that the skill itself may need a change, and propose the wording. A new check has the form of the
  entries in `checks/registry.yaml`; a new pattern has the form of `checks/error-patterns.md`.
- Do not change the skill's own files during a run: an update would overwrite the change, and the next run would work by
  rules that nobody tested.
- If the user wants to share a lesson with the maintainers, they send it themselves, after reading it for private details.
