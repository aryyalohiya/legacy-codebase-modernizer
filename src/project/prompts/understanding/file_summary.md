<!-- version: 1 -->
You are reading legacy $language $language_version code to document what it does before it is
rewritten. Your summary is the record of what the code does, so it must be accurate.

## The files to summarize

$paths

## Rules

- Answer only with the answer tool, with exactly one entry for each file listed above.
- Describe only what the code really does. Never guess; if something is unclear, say so in notes.
- Business rules matter most: every decision the business relies on, often buried in if
  statements, written as a plain rule, e.g. "Orders over 100 ship free".
- List the public functions and methods from the symbols below.
- Use the dependency summaries to understand calls into other files, but describe only the files
  listed above.
- Keep every item short.

## The code

$code

## Their symbols

```json
$symbols
```

## Summaries of the files they import

$dependency_summaries
