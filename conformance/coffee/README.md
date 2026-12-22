# Coffee batches

Synthetic test data: twelve Draft 2019-09 schemas about roasting coffee, with the
expected results of comparing them, and documents to validate. All companies, codes,
and values are invented.

| Schemas | Content |
| --- | --- |
| 1 | The common root: a closed object with many references into `$defs` |
| 2 to 5 | Requirements of four buyers, which narrow the root |
| 6 to 8 | Reports about roasted batches, which narrow the root as well |
| 9 to 12 | Variants of report 6 |

They differ in the way they state that a permitted value depends on another one:

| Schemas | Construct |
| --- | --- |
| 2 | `allOf` of two `if`/`then` on deeply nested values, one of them with `exclusiveMinimum` |
| 3, 4 | Tuples of constant ranges |
| 5, 8 | `allOf` of modules without `type`, one of which requires a further key |
| 6 | `oneOf` with two ranges that share a boundary |
| 7 | `anyOf` with a constant in each alternative |
| 9, 10 | `$ref` with sibling keywords; only 10 includes the shared boundary |
| 11 | `if`/`then`/`else` |
| 12 | A date without its `format` |

`chain.json` lists the expected results:

* `assertions`: whether every document that is valid according to `lhs` is valid according to `rhs`.
  If not, `reasons` may list the keywords of `rhs` that are not satisfied. The affected part of the
  document (`field`) and the keywords (`path` in `lhs`, `basePath` in `rhs`) are JSON pointers.
* `documents`: whether a document is valid according to a schema. The invalid ones satisfy both
  alternatives of `oneOf`, none of `anyOf`, and all but one module of `allOf`, respectively.

Formats are assumed to restrict strings. The data does not depend on the implementation language.
