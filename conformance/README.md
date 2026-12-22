# Conformance data

Test data that does not depend on the implementation language. All implementations
have to agree on it.

* [coffee](coffee): realistic schemas about one topic, and documents to validate.
* `pairs.json`: small schemas, and whether `lhs` is a subschema of `rhs`. The result is
  `"unsupported"` if this cannot be decided, which is reported as an error. The pairs are those
  of the Python unit tests, and random ones for the Drafts 4, 7, and 2019-09.

The results of the pairs come from the Python implementation. If an improvement of all
implementations changes some of them, update the file.
