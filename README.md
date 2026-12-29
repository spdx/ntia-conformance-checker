# NTIA Conformance Checker

[![Build Status](https://github.com/spdx/ntia-conformance-checker/workflows/build/badge.svg)](https://github.com/spdx/ntia-conformance-checker/actions)
![CodeQL](https://github.com/spdx/ntia-conformance-checker/actions/workflows/codeql.yml/badge.svg)
[![PyPI version](https://img.shields.io/pypi/v/ntia-conformance-checker.svg)](https://pypi.org/project/ntia-conformance-checker/)
[![Pylint Score](https://img.shields.io/badge/pylint-10/10-green)](https://github.com/spdx/ntia-conformance-checker)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/spdx/ntia-conformance-checker/badge)](https://scorecard.dev/viewer/?uri=github.com/spdx/ntia-conformance-checker)
[![OpenSSF Best Practices](https://www.bestpractices.dev/projects/10727/badge)](https://www.bestpractices.dev/projects/10727)
[![DOI](https://img.shields.io/badge/doi-10.5281%2Fzenodo.17068669-blue)](https://doi.org/10.5281/zenodo.17068669)

Validate the SPDX SBOM against NTIA, CISA, and other minimum element requirements.

This tool determines whether a [SPDX](https://spdx.dev/) software bill of
materials (SBOM) document contains informational items as required by a
certain specification.

It supports SPDX specification versions 2.2, 2.3, and 3.0.

> Note that while the SPDX 3.0 specification allows for multiple SBOMs
> within a single SPDX document, this tool currently limits support
> to one SBOM per document.

A web-based version of the tool is available (no installation needed) at:
<https://tools.spdx.org/app/ntia_checker/>

## Conformance

Currently, the supported specifications are:

- [2021 NTIA SBOM Minimum Elements][ntia]
- [2024 CISA Framing Software Component Transparency (FSCT3) (minimum expected)][fsct3]
- [2025 BSI TR-03183-2 v2.1.0 content requirements][bsi]

The minimum elements include:

- Supplier Name
- Component Name
- Version of the Component
- Other Unique Identifiers (recommended: NTIA 2021 IV. Minimum Elements > Data
  Fields says that they "should be used if they exist")
- Dependency Relationship
- Author of SBOM Data
- Timestamp

As defined by the NTIA, the minimum elements are
"the essential pieces that support basic SBOM functionality and will serve as
the foundation for an evolving approach to software transparency."

In addition to information similar to NTIA minimum elements,
FSCT3 requires these Baseline Attributes as part of its "minimum expected":

- License
- Copyright Holder (inside Copyright Notice)

Where the FSCT3 checks differ from FSCT3 "minimum expected":

- Weaker: "Dependency relationships provided?" (rule `BOM-FSCT2024-COMP-006`)
  checks that the SBOM declares at least one dependency relationship. FSCT 3rd
  ed. §2.2.2.6 "Relationship" expects relationships and relationship
  completeness for the primary component and its direct dependencies; neither
  the relationships of each component nor completeness is checked.
- Not checked: "Cryptographic Hash" (FSCT 3rd ed. §2.2.2.5).
- Stricter: license and copyright notice are checked for every component;
  clause 2.2.2.7 "License" and clause 2.2.2.8 "Copyright Notice" expect them
  for the primary component only.
- Stricter: SBOM type is recommended; §2.2.1.3 "Type" calls it optional and an
  aspirational goal. An SBOM without a type can conform.

`fsct3` requires a unique identifier (FSCT 3rd ed. §2.2.2.4 "Unique
Identifier").

An SBOM that lacks only recommended information conforms. For `ntia` and
`fsct3`, the text and HTML reports show a recommendation that is not met as
`False (recommended, not required)`.

BSI TR-03183-2 introduces stricter requirements for component files and relationships, including:
- SHA-512 Hashes for deployable components
- Structured component properties (e.g., container, firmware)
- Strict concluded licensing targets
- Explicit dependency completeness definitions

Mappings:

- The mapping of the NTIA elements required data fields to the SPDX 2.3
  specification can be found [here][ntia-spdx23].
- The mapping of FSCT3 Baseline Attributes to ISO/IEC 5962:2021 (SPDX 2.2.1)
  and SPDX 3.0 can be found at Section 2.5 of the FSCT3 document.
- More comparison of SBOM requirements and their mapping to SPDX can be found
  in [this slide][sbom-reqs] from Takashi Ninjouji of OpenChain Japan SBOM
  Sub-WG, presented at SPDX General Meeting 2024-12-05.

> [!NOTE]
> ### BSI TR-03183-2 Implementation Notes
> To ensure strict compatibility with the official SPDX 3.0.1 specification, this checker adapts two of the examples provided in the BSI TR-03183-2 v2.1.0 document:
> 
> * **Deployable URIs:** `binaryArtifact` is evaluated strictly as an `ExternalRefType` inside an `externalRef` array (rather than a direct property of `software_File`).
> * **Source Code URIs:** Artifacts must be defined using concrete subclasses (e.g., `software_File`, `software_Package`, `software_Snippet`) instead of the abstract `software_SoftwareArtifact` class.
> 
> For full technical details regarding these design decisions, please refer to [PR #428](https://github.com/spdx/ntia-conformance-checker/pull/428).

## Installation

This tool requires Python 3.10 or newer.
Its dependencies may require a more recent version of Python.

*Installation Method #1*:
Install from the [Python Package Index (PyPI)][pypi] with `pip`.

```bash
pip install ntia-conformance-checker
```

*Installation Method #2*: Install from local source.
Clone the repo and install dependencies using the following commands:

```bash
git clone https://github.com/spdx/ntia-conformance-checker.git
cd ntia-conformance-checker
pip install .
```

It is recommended to use a virtual environment, especially
if you work with multiple Python versions.
`virtualenv` is a tool for creating isolated Python environments;
it lets you keep a project's dependencies in a single environment
or create separate environments for testing with different Python versions.

## CLI usage

```text
usage: sbomcheck [OPTIONS] PATH

positional arguments:
  PATH                  Filepath for SBOM input

options:
  -h, --help            show this help message and exit
  -s, --sbom-spec {spdx2,spdx3}
                        SBOM specification of the input file; see below for details [default: spdx2]
  -c, --comply {bsi,fsct3,fsct3-min,ntia}
                        Compliance standards to check against; see below for details [default: ntia]
  -m, --mature LEVEL    Maturity level of the compliance standard to check up to, as a number or an id; 0 is the
                        baseline [default: 0]
  -k, --skip-validation
                        Skip validation
  -r, --output TYPE     Report output type; see below for details [default: print]
  -o, --output-file PATH
                        Filepath for report output; if omitted, prints to console
  -v, --verbose         Increase log verbosity to info
  -vv, --debug          Increase log verbosity to debug
  -q, --quiet           Quiet logs: show errors only
  -V, --version         Display version of sbomcheck

choices:
  SBOM specifications (for --sbom-spec):
    spdx2       Software Package Data Exchange (SPDX) 2.x
    spdx3       System Package Data Exchange (SPDX) 3.x

  Compliance standards (for --comply):
    bsi         BSI TR-03183-2 v2.1.0 content requirements
    fsct3       2024 CISA Framing Software Component Transparency (minimum expected)
    ntia        2021 NTIA SBOM Minimum Elements
    fsct3-min   Deprecated; use fsct3

  Report output types (for --output):
    html        Report in HTML format
    json        Report in JSON format
    none        No report
    print       Report in regular text format
    sarif       Report in SARIF 2.1.0 format
    sarif-sbom  Report in SARIF 2.1.0 format, with the SBOM embedded

Examples:
  sbomcheck sbom.spdx
  sbomcheck -s spdx3 -c fsct3 -v sbom.json
  sbomcheck sbom.yaml --output json --output-file report.json
```

The user can then analyze a particular file:

```bash
sbomcheck sbom.json
```

To generate the output in machine-readable JSON, run:

```bash
sbomcheck sbom.spdx --output json
```

With `--output-file`, the JSON is
[RFC 8785](https://www.rfc-editor.org/rfc/rfc8785) canonical.

For `ntia` and `fsct3`, `ruleResults` in the JSON lists every rule of the
standard with its outcome: `present`, `missing` (with what is missing),
`not-applicable` (the standard does not cover the SBOM's specification),
`out-of-scope` (the rule is above the maturity level) or `not-checked` (the
tool has no check for the rule yet). A rule without a check is `not-checked`
on any SBOM. A checked rule is `missing` if the SBOM cannot be parsed or has
no component to check.

To generate a [SARIF 2.1.0][sarif] log, run:

```bash
sbomcheck sbom.json --output sarif --output-file report.sarif
```

- The results are problems only: each component, or the document, that misses a
  required or recommended element. `runs[0].properties` has the verdict,
  `conformant`, and, for `ntia` and `fsct3`, the outcome of every rule,
  `ruleOutcomes`.
- `ntia` and `fsct3` describe all their rules. The full description of a rule
  says so if it was not checked, and can name what its check leaves out. `bsi`
  describes only the requirements that are not met.
- Every standard reports validation messages, remarks of the compliance check,
  links to missing elements, and components that are not connected to the SBOM
  root.
- An SBOM that cannot be parsed has one result: `executionSuccessful` is
  `false`, all the errors are in `toolExecutionNotifications`, and every rule
  that would be checked is `missing` in `ruleOutcomes`. There is no log at all if
  the SPDX version of the file cannot be detected or is not supported.
- `sarif-sbom` also puts the contents of the SBOM file in the log.
- The SBOM is located by its path relative to the working directory, with the
  base id `%SRCROOT%`. Run `sbomcheck` from the root of the repository, so that
  other tools can match the path to the file. An SBOM outside the working
  directory is located by its file name only, with the base id `SBOMDIR`, and a
  warning is logged.
- A result has the line that defines its element. It has none if it concerns the
  whole document or if the line is not certain, as in JSON without line breaks
  and SPDX 2 RDF/XML.
- A result has a fingerprint, `primaryLocationLineHash`, so that GitHub can track
  it when the SBOM changes. It is of the file, the rule and the element, and, for
  a problem in the document, the message.
- Element IDs are shown as the SBOM parser gives them. For an SPDX 2 RDF/XML
  file that uses relative references without `xml:base`, they can include a
  local path.
- Text from the SBOM is shown as plain text. If it has link syntax, such as
  `[text](address)`, it is escaped and a warning is logged.

In a CI job, use the exit code to decide whether to fail, not the number of
results. It is 1 if the SBOM is not conformant or cannot be parsed; the log is
written first. To show the problems of an SBOM that is committed to a GitHub
repository as code scanning alerts:

```yaml
permissions:
  contents: read
  security-events: write
  actions: read  # only for a private repository, which needs Code Security
steps:
  - uses: actions/checkout@v7
  - run: pip install ntia-conformance-checker
  - run: sbomcheck sbom.json --comply ntia --output sarif --output-file ntia.sarif
  - uses: github/codeql-action/upload-sarif@v4
    if: ${{ !cancelled() && hashFiles('ntia.sarif') != '' }}
    with:
      sarif_file: ntia.sarif
      category: sbom-ntia  # one for each SBOM and standard
```

- Require the job, not the code scanning check, in a pull request. GitHub
  comments on and counts only alerts on lines that the pull request changes. If it
  removes a supplier, for example, the alert is on the line with the ID of the
  component, so only the job fails.
- While the SBOM cannot be parsed, GitHub shows only that alert, and the others
  of the SBOM as fixed.
- The upload logs a warning about an "inconsistent fingerprint value" for each
  result with a line. It is harmless: GitHub keeps the fingerprint of the log.
- Use an SBOM with line breaks, so that the results have lines. GitLab keeps only
  one result for each rule and line, or for each rule if there is no line.
- For an SBOM that is not committed, such as one made in the job, use the exit
  code and another report format: the alerts would have no file to show.
- GitLab reads the log, as `artifacts:reports:sarif`, only if the job succeeds.
  Add `|| test $? -eq 1` to the command, and check the result in another job.

To analyze an SPDX 3 JSON file, run:

```bash
sbomcheck sbom.json --sbom-spec spdx3
```

To check up to a maturity level of the compliance standard, give its number or
id with `--mature`:

```bash
sbomcheck sbom.json --comply fsct3 --mature recommended
```

`fsct3` has three levels (FSCT 3rd ed. §2.2 "Baseline Attributes"): `0`
(`minimum`, the default), `1` (`recommended`) and `2` (`aspirational`). An SBOM
conforms at a level if it meets every checked requirement up to that level. All FSCT3
checks are currently at level 0, so the higher levels give the same result.
`bsi` and `ntia` have only level 0. The report states the level when it is not
the default.

Use `-h` for help:

```bash
sbomcheck -h
```

### Exit codes

- `0`: the SBOM conforms, or help or the version was shown.
- `1`: the SBOM does not conform or cannot be parsed (the report says why),
  or the file cannot be found or its SPDX version cannot be detected (an
  error is logged, with no report).
- `2`: a usage error, a maturity level that the compliance standard does not
  have (the file is not read), or a report file (`--output-file`) that cannot be
  written.

## Usage as a library

`ntia-conformance-checker` can also be imported as a library. For example:

```python
from ntia_conformance_checker import SbomChecker

sbom_checker = SbomChecker("SBOM_filepath")

print(sbom_checker.compliant)
```

See the API documentation at:
<https://spdx.github.io/ntia-conformance-checker/>

Additional properties and methods can be found in `BaseChecker` class
at [`base_checker.py`](ntia_conformance_checker/base_checker.py).
Specific properties and methods for a particular specification can be found
at the checker for that specification. For example, `NTIAChecker` class
at [`ntia_checker.py`](ntia_conformance_checker/ntia_checker.py).

## Online usage

With the SPDX Online Tool, you can check the SBOM conformance without the need
to install the Python package.

Go to this page: <https://tools.spdx.org/app/ntia_checker/>.

## HTML output

The HTML output is organized into four distinct div blocks,
each with a specific CSS class for easy styling and targeting:

- Errors (parsing, etc.): `<div class="conformance-err">`
- Conformance results: `<div class="conformance-res">`
- Components missing required or recommended information (one block for each):
  `<div class="conformance-mis">`
- Detailed validation information: `<div class="conformance-val">`
- Graph structural issues: `<div class="conformance-graph">`

Text taken from the SBOM or the command line, such as names, IDs, file names
and error messages, is HTML-escaped.

## History

- The project is the result of an initial [Google Summer of Code (GSoC)][gsoc]
  [contribution in 2022][gsoc2022] by [@linynjosh][].
- SPDX 3 support and improved FSCT3 checker, available in [v4.0.0][],
  are [GSoC 2025 contribution][gsoc2025] by [@bact][].
- BSI TR-03183-2 conformance checker and structural graph validation architecture
  are [GSoC 2026 contribution][gsoc2026] by [@InduwaraGunasena][].
- The project is maintained by a community of SPDX adopters and enthusiasts.
- See SPDX's participation in Google Summer of Code (GSoC):
  <https://github.com/spdx/GSoC>.

[gsoc]: https://summerofcode.withgoogle.com/
[gsoc2022]: https://github.com/spdx/ntia-conformance-checker/wiki/Project-Origin
[@linynjosh]: https://github.com/linynjosh
[v4.0.0]: https://github.com/spdx/ntia-conformance-checker/blob/main/CHANGELOG.md#400---2025-09-05
[gsoc2025]: https://github.com/spdx/ntia-conformance-checker/wiki/Adding-SPDX-3.0-Support
[gsoc2026]: https://github.com/spdx/ntia-conformance-checker/wiki/BSI-TR%E2%80%9003183%E2%80%902-Conformance-and-Structural-Graph-Validation-for-SPDX-SBOMs
[@bact]: https://github.com/bact
[@InduwaraGunasena]: https://github.com/InduwaraGunasena

## License

[Apache-2.0](./LICENSE)

## Dependencies

- [spdx-tools](https://pypi.org/project/spdx-tools/)
  used for parsing the SPDX 2 SBOM.
- [spdx-python-model](https://pypi.org/project/spdx-python-model/)
  used for parsing the SPDX 3 SBOM.
- [rfc8785](https://pypi.org/project/rfc8785/)
  used for canonical JSON output (RFC 8785).

## Support

- Submit issues, questions or feedback at
  <https://github.com/spdx/ntia-conformance-checker/issues>
- Join the discussion on <https://lists.spdx.org/g/spdx-tech> and
  <https://spdx.dev/participate/tech/>

## Contributing

Contributions are very welcome! See [CONTRIBUTING.md](./CONTRIBUTING.md)
for instructions on how to contribute to the codebase.

## Further help

Check out the [frequently asked questions](./FAQ.md) document.

[bsi]: https://www.bsi.bund.de/SharedDocs/Downloads/EN/BSI/Publications/TechGuidelines/TR03183/BSI-TR-03183-2_v2_1_0.html
[ntia]: https://www.ntia.gov/report/2021/minimum-elements-software-bill-materials-sbom
[ntia-spdx23]: https://spdx.github.io/spdx-spec/v2.3/how-to-use/#k22-mapping-ntia-minimum-elements-to-spdx-fields
[fsct3]: https://www.cisa.gov/resources-tools/resources/framing-software-component-transparency-2024
[bsi]: https://www.bsi.bund.de/SharedDocs/Downloads/EN/BSI/Publications/TechGuidelines/TR03183/BSI-TR-03183-2_v2_1_0.html
[sarif]: https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/sarif-v2.1.0-errata01-os-complete.html
[sbom-reqs]: https://drive.google.com/file/d/14HZGYD7pSSWEmtaHZzWrzPhxCXaCnloJ/view
[pypi]: https://pypi.org/project/ntia-conformance-checker/
