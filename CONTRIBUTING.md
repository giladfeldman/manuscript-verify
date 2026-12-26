# Contributing

## Reporting a mistake

The most useful report is a small one: the sentence or table as printed, what the skill said, and what is right. Issues are public. Replace unpublished text with an invented example that shows the same problem.

## Changing the code

```
python -m pip install -r requirements.txt pytest
python -m pytest engine/tests tests
python bin/rule_lint.py
```

- Every fix comes with a test that fails without it.
- Think of the kind of error, not of the one case: if a program misread one table, test the other forms of table it can meet.
- A program that cannot run says so. It never returns an empty list of findings in that case.
- No real manuscripts, participant data or names in tests; use invented examples.
- A change to the rules in `SKILL.md` or `references/` must keep `bin/rule_lint.py` at exit 0.

The tests run on your own computer; this repository uses no automatic test service, so say in a pull request on which system you ran them. They need no network, no Claude account, no R and no Node.

By contributing you agree that your contribution is licensed under AGPL-3.0-only, like the rest of the repository.
