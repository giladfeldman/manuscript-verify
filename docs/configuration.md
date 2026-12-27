# Settings

Settings are optional. They live in one text file:

- Windows: `%APPDATA%\manuscript-verify\config.yaml`
- macOS and Linux: `~/.config/manuscript-verify/config.yaml`

The environment variable `MV_CONFIG` can name another file. An unknown key is an error, so a typing mistake cannot go unnoticed.

```yaml
read_models: [opus, sonnet, opus]   # models of the blind reads, in turn
second_model: sonnet                # checks what was set aside or corrected differently
careful_model: null                 # reads the original article and checks merges and wordings
house_rules: null                   # a Python file with your own wording rules
house_rules_brief: null             # a text file with the same rules in words, for the blind reads
private_folders: []                 # full paths of folders the blind reads may never open
skip: []                            # what you do not want: links, effectcheck, citelink, referencecheck
stages: null                        # your own list of stages, added to the one of the skill
rscript: null                       # path of Rscript when it is not found by itself
citelink: null                      # folder of citelink when you installed it yourself
referencecheck: null                # folder of referencecheck when you installed it yourself
```

**`read_models`** must name at least two different models. This cannot be switched off: programs miss most errors that need understanding, and a single model tends to repeat its own misses. Two versions of one model count as one.

**`careful_model`** is used for the read against the original article and for the two checks of merged findings and of wording. Empty means Opus when it is among your `read_models`, otherwise the first of them.

**`house_rules`** adds rules of your lab or journal, such as words you never use. [references/house-rules-example.md](../references/house-rules-example.md) shows the form. The file is a program that runs with your rights: name only a file you wrote or have read. It checks the corrections; to let the blind reads look for the same things, write the rules in words in a text file and name it in **`house_rules_brief`**. Without it the skill corrects errors only, not style.

**`second_model`** never checks its own decisions: when it is the model that settled the findings, the first other model of `read_models` is asked instead.

**`private_folders`** takes full paths; `~/patients` is fine, `patients` is refused, because nobody could tell which folder it means.

**`skip`** switches a program off. `links` keeps the check of how addresses are written, but no address is opened. The report still says that it did not run, but the verdict is no longer lowered for it. A program that is on but missing lowers the verdict to PARTIAL at most.

**`stages`** names a YAML file in the form of [checks/stages.yaml](../checks/stages.yaml), for example with the steps that your lab always wants. It adds stages, or replaces one of the same id. A stage that is not done keeps the verdict from PASS and is named in the report.
