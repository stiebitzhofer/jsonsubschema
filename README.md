 # jsonsubschema #

[![CI](https://github.com/IBM/jsonsubschema/actions/workflows/ci.yml/badge.svg)](https://github.com/IBM/jsonsubschema/actions/workflows/ci.yml)

**jsonsubschema** checks if one JSON schema is a subschema (subtype) of another.

For any two JSON schemas s1 and s2, s1 <: s2 (reads s1 is subschema/subtype of s2) 
if every JSON document instance that validates against s1 also validates against s2.

jsonsubschema is very useful in analysing schema evolution and ensuring that newer schema versions are backward compatible.
jsonsubschema also enables static type checking on different components of a system that uses JSON schema to describe data 
interfaces among the system's different components.

The details of JSON subschema are covered in our [**ISSTA 2021** paper](https://dl.acm.org/doi/10.1145/3460319.3464796),
which received a [Distinguished Artifact Award](https://conf.researchr.org/details/issta-2021/issta-2021-technical-papers/2/Finding-Data-Compatibility-Bugs-with-JSON-Subschema-Checking): 

```
@InProceedings{issta21JSONsubschema,
  author    = {Habib, Andrew and Shinnar, Avraham and Hirzel, Martin and Pradel, Michael},
  title     = {Finding Data Compatibility Bugs with JSON Subschema Checking},
  booktitle = {The ACM SIGSOFT International Symposium on Software Testing and Analysis (ISSTA)},
  year      = {2021},
  pages     = {620--632},
  url       = {https://doi.org/10.1145/3460319.3464796},
}
```


## I) Obtaining the tool ##

### Requirements ###

* Python 3.8 or higher
* Other python dependencies will be installed during the installation process

You can either install jsonsubschema from PyPI or from the source code on GitHub.

### A) Install from PyPI ###
Execute the following:
```bash
pip install jsonsubschema
```

### B) Install from GitHub source code ###
Execute the following:
```bash
git clone https://github.com/IBM/jsonsubschema.git
cd jsonsubschema
pip install .
```

For development installation (editable mode):
```bash
pip install -e .
```

## II) Running  subschema ##

JSON subschema provides two usage interfaces:

### A) CLI interface ###
1. Create two JSON schema examples by executing the following:
```
echo '{"type": ["null", "string"]}' > s1.json
echo '{"type": ["string", "null"], "not": {"enum": [""]}}' > s2.json
```

2. Invoke the CLI by executing:
```
python -m jsonsubschema.cli s2.json s1.json
```

### B) python API ###
```
from jsonsubschema import isSubschema

def main():
	s1 = {'type': "integer"}
	s2 = {'type': ["integer", "string"]}
	
	print(f'LHS <: RHS {isSubschema(s1, s2)}')

if __name__ == "__main__":
	main()
```


### Reasons ###
`explainSubschema(s1, s2)` lists the reasons why `s1` is not a subschema of `s2`. The list is empty if it is one.
The CLI prints them if you pass `--explain`.
```
from jsonsubschema import explainSubschema

s1 = {'type': 'object', 'properties': {'size': {'type': 'number', 'minimum': 0}}}
s2 = {'type': 'object', 'properties': {'size': {'type': 'number', 'minimum': 5}}}
explainSubschema(s1, s2)
# [{'field': '/size', 'path': '/properties/size', 'basePath': '/properties/size/minimum', 'rule': 'minimum',
#   'message': 'The lower limit must be at least as strict as minimum 5, but minimum is 0.'}]
```
`field` refers to the affected part of a document, `path` to the closest schema in `s1`, and `basePath` to the keyword in
`s2` that is not satisfied. All of them are JSON pointers. For `anyOf` and `oneOf`, `causes` contains the reasons
concerning the alternative that has the fewest ones.

### Supported schemas ###
Schemas are validated and interpreted according to the draft that `$schema` declares, from Draft 4 to Draft 2019-09. Later drafts raise `UnsupportedDraft`.
Without `$schema`, they have to be valid Draft 4 schemas, but newer keywords are respected as well.

* `format` restricts strings: `{"type": "string"}` is not a subschema of `{"type": "string", "format": "date"}`.
  Unknown formats are only subschemas of themselves. To treat formats as annotations instead, as validators do by
  default, call `set_ignore_format(True)`, or pass `--ignore-format` to the CLI.
* `$recursiveRef`, `unevaluatedItems` together with `contains`, and `propertyNames` with a `format` raise
  `UnsupportedKeyword`, as ignoring them would lead to wrong results. So do unevaluated properties or items if there are
  too many combinations of subschemas that may evaluate them.
* Recursive references, and some negated schemas, are not supported either. They raise exceptions, too.

[conformance](conformance/README.md) contains schemas with their expected results.

### TypeScript ###
There is also an implementation in TypeScript, see [typescript](typescript/README.md).

### Java ###
There is also an implementation in Java, see [java](java/README.md).

## License

jsonsubschema is distributed under the terms of the Apache 2.0
License, see [LICENSE.txt](LICENSE.txt).

## Contributions

json-subschema is still at an early phase of development and we
welcome contributions. Contributors are expected to submit a
'Developer's Certificate of Origin', which can be found in
[DCO1.1.txt](DCO1.1.txt).
