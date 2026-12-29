---
SPDX-FileCopyrightText: 2025-present SPDX contributors
SPDX-FileType: DOCUMENTATION
SPDX-License-Identifier: Apache-2.0
---

<!-- markdownlint-disable MD024 -->

# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog][keepachangelog]
and this project adheres to [Semantic Versioning][semver].

## [Unreleased]

### Added

- `BaseChecker.components_without(element_id)` and
  `BaseChecker.document_has(element_id)` give a checker's results by the
  element ids that rules use, so every checker can be read by rule probes
  (`probes.CheckerProtocol`). No check or report changes ([#520])
- `RuleBasedChecker`, a checker whose requirements and verdict come from a
  declarative spec (`rules/*.yaml` or a `Spec`), evaluated at the baseline
  maturity level by default ([#524])
- `-m`/`--mature LEVEL` in the CLI, and `maturity` in `SbomChecker`,
  `RuleBasedChecker`, `NTIAChecker` and `FSCT3Checker`, check up to a maturity
  level of the standard, given by number or id (for `fsct3`: `minimum`,
  `recommended` or `aspirational`; FSCT 3rd ed. §2.2 "Baseline Attributes").
  A level that the standard does not have is an error (exit code 2). Reports
  state the level if it is not the default, 0; JSON has it as `maturityLevel`.
  All current rules are at level 0, and a report for a higher level says so
  ([#526])
- `RuleBasedChecker.rule_results()` gives the outcome of every rule of the
  standard (`present`, `missing`, `not-applicable`, `out-of-scope` or
  `not-checked`) with its findings. JSON reports for `ntia` and `fsct3` list
  them in `ruleResults` ([#535])
- `sbom_specs` in a rule file limits a standard to some SBOM specifications,
  e.g. `[spdx3]`; on others the rules that it checks are `not-applicable`, the
  SBOM is not conformant, and the report says why ([#535])
- SARIF 2.1.0 report: `--output sarif`, or `sarif-sbom` to embed the SBOM file,
  and `BaseChecker.output_sarif()`, for tools such as GitHub code scanning. Each
  result is a problem, with the line of the SBOM element if known, or else a
  fingerprint. `ntia` and `fsct3` also give their rules and the outcome of each
  one. The SBOM is located by its path relative to the working directory, or by
  its file name if it is outside
- `check_limitation` of a rule in a rule file says what its check does not cover;
  the SARIF description of the rule has it. The dependency relationship rules of
  `ntia` and `fsct3` have one

### Changed

- `NTIAChecker` and `FSCT3Checker` take their requirements from
  `rules/ntia.yaml` and `rules/fsct3.yaml` through `RuleBasedChecker`. A wrong
  compliance id is now reported before the file is read. The rules are
  evaluated once, when the checker is
  created: changing a `components_without_*` list afterwards does not change
  what `check_compliance()` returns ([#525])
- Rule ids of rule files follow the BOM vocabulary 0.9.0
  (<https://w3id.org/bom/>), e.g.
  `BOM-NTIA2021-DF-001` and `BOM-FSCT2024-COMP-001`. A rule file sets the
  prefix with `rule_prefix`; without it the id starts with `CUSTOM-<ID>` ([#535])
- SBOM type is recommended, not required, for `fsct3` (FSCT 3rd ed. §2.2.1.3
  "Type"). This changes verdicts: an SBOM that lacks only its type, such as any
  SPDX 2 SBOM that meets the other requirements, now conforms ([#535])
- "Other Unique Identifiers" is recommended, not required, for `ntia` (NTIA 2021
  IV. Minimum Elements > Data Fields: "should be used if they exist") ([#535])
- For `ntia` and `fsct3`, the text and HTML reports show a failed
  recommendation as `False (recommended, not required)`, and list components that miss
  recommended information under "Missing recommended information in these
  components:". That list is `components_without_advisory_info`;
  `all_components_without_info` has only required information ([#535])
- The FSCT3 dependency relationship check is rule `BOM-FSCT2024-COMP-006` (FSCT
  3rd ed. §2.2.2.6 "Relationship"). `BOM-FSCT2024-META-005` is removed: §2.2.1
  "SBOM Meta-Information" has four attributes. The check, its label and its JSON
  key are the same ([#535])
- The text of the dependency relationship rules, `BOM-NTIA2021-DF-005` and
  `BOM-FSCT2024-COMP-006`, says what is checked: that the SBOM declares at least
  one dependency relationship. The check is the same ([#535])
- "Dependency relationships provided?" counts `hasOptionalComponent` (SPDX 2
  `OPTIONAL_COMPONENT_OF`) as a dependency relationship, like `contains`; see
  Q6 in `FAQ.md` ([#505])
- Rule slugs in `rules/ntia.yaml` and `rules/fsct3.yaml` follow the BOM
  vocabulary 0.9.0 (<https://w3id.org/bom/>): `<spec>-<term>-missing`,
  e.g. `fsct3-supplier-name-missing` is now `fsct3-component-supplier-missing`.
  The SARIF report names a rule by its slug, in PascalCase ([#532])
- The FSCT3 compliance standard id is `fsct3`, the id of its rule spec:
  `--comply fsct3`, `SbomChecker(compliance="fsct3")`, and
  `complianceStandard` in the JSON report, which was `fsct3-min` ([#519])
- Compliance standard ids match exactly: `SbomChecker` took any id starting
  with `fsct3`, such as `fsct3x`, as FSCT3, and now raises `ValueError`;
  `--conform`, the alias of `--comply`, rejects an unknown id as a usage
  error (exit code 2), not a traceback ([#519])

### Deprecated

- The `fsct3-min` compliance standard id; use `fsct3`. It still works: the
  CLI logs a warning, and `SbomChecker` and `FSCT3Checker` give a
  `DeprecationWarning`. "Minimum Expected" is one of the maturity levels of
  FSCT 3rd ed. §2.2, not a separate standard ([#519])

### Fixed

- The text and HTML reports list links to missing elements in sorted order;
  the order could differ between runs. The JSON report already sorted them
  ([#522])
- `--comply bsi` on SPDX 2 input reports why it fails: BSI TR-03183-2
  v2.1.0 §4 "SBOM formats" requires SPDX 3.0.1 or higher. The format is the
  only requirement listed, and the other checks are skipped ([#502])
- The HTML report escapes text from the SBOM and the command line, such as
  names, IDs, file names and error messages ([#506])
- A report file that cannot be written (`--output-file`) exits with 2, not
  0 or 1; `print_output` returns False when that happens ([#506])
- README lists the exit codes ([#506])
- SPDX 3 content that is JSON but not valid SPDX 3 JSON-LD, such as an
  element without `spdxId`, an unknown or abstract type, or a `@graph` that
  is not a list, is reported as a parsing error, not raised as an exception
  ([#507])
- SPDX 3 SBOM type (FSCT3 "SBOM generation context") is read from the root
  that is an `Sbom`, not only from the first root; a document may have
  several roots ([#507])
- When an SPDX 3 document has several roots that are an `Sbom`, the SBOM type
  is checked on each of them, and "SBOM generation context (SBOM type)
  provided?" is true only when every `Sbom` has a type ([#509])
- `--comply bsi`: a source code URI must be an external reference of type
  `sourceArtifact` (BSI TR-03183-2 v2.1.0 §8.2 Table 11 "Source code URI") or
  `vcs` (a repository URL, §5.2.4 Table 5) with a locator; any other external
  reference no longer counts ([#515])
- `--output-file` is honored with `--output print` (the default): the text
  report is written to the file instead of only printing to the console
  ([#517])
- Validation message context fields that are unset are `null` in the JSON
  report instead of the string `"None"`, and `elementType` is the plain
  enum name in JSON, text and HTML reports ([#523])

[#502]: https://github.com/spdx/ntia-conformance-checker/pull/502
[#505]: https://github.com/spdx/ntia-conformance-checker/pull/505
[#506]: https://github.com/spdx/ntia-conformance-checker/pull/506
[#507]: https://github.com/spdx/ntia-conformance-checker/pull/507
[#509]: https://github.com/spdx/ntia-conformance-checker/pull/509
[#515]: https://github.com/spdx/ntia-conformance-checker/pull/515
[#517]: https://github.com/spdx/ntia-conformance-checker/issues/517
[#519]: https://github.com/spdx/ntia-conformance-checker/pull/519
[#520]: https://github.com/spdx/ntia-conformance-checker/pull/520
[#522]: https://github.com/spdx/ntia-conformance-checker/pull/522
[#523]: https://github.com/spdx/ntia-conformance-checker/issues/523
[#524]: https://github.com/spdx/ntia-conformance-checker/pull/524
[#525]: https://github.com/spdx/ntia-conformance-checker/pull/525
[#526]: https://github.com/spdx/ntia-conformance-checker/pull/526
[#532]: https://github.com/spdx/ntia-conformance-checker/pull/532
[#535]: https://github.com/spdx/ntia-conformance-checker/pull/535

## [6.1.1] - 2026-11-27

### Fixed

- Release workflow: the jobs that attach, sign and attest release files could
  not read the SBOM file name and failed, so 6.1.0 has no release files
  ([#501])

[#501]: https://github.com/spdx/ntia-conformance-checker/pull/501

## [6.1.0] - 2026-11-26

This minor release improves relationship traversal and missing element
checks, so more components may be checked and new findings may appear.
Some SBOMs that passed 6.0.0 may now fail: a missing element makes an SBOM
non-compliant, and `SPDXRef-DOCUMENT DESCRIBES A` alone no longer counts as
a dependency relationship. Report messages now say "components" and
"elements"; update any scripts that match the old text. JSON output is
deterministic. Release files are now signed and attested.

### Added

- JSON output lists missing element IDs in
  `graphValidation.unknownPointers.missingElementIds`
- GitHub releases attach the wheel, the sdist and the wheel's SPDX 3 SBOM,
  each with a Sigstore bundle and a build provenance attestation;
  see "Verify release files" in `SECURITY.md`

### Changed

- "Dependency relationships provided?" needs a reachable element that
  declares a dependency relationship, with the same rule for SPDX 2 and
  SPDX 3; `SPDXRef-DOCUMENT DESCRIBES A` alone no longer counts, and
  `A DEPENDS_ON NONE` does; see Q6 in `FAQ.md` ([#410])
- Relationship directions follow the SPDX 2.3 to 3.0 translation table, and
  tool and provenance relationships are followed, so more components may be
  checked; see Q5 in `FAQ.md`
- Missing elements are checked at both ends of a relationship and at the
  roots, and reported as written; a missing element makes the SBOM
  non-compliant in every checker (NTIA, FSCT3, BSI), for SPDX 2 and SPDX 3,
  with or without validation; see Q7 in `FAQ.md` ([#493])
- `get_reachable_nodes` returns edges from parent to child
- Reports call floating packages "components", as in minimum elements, and
  relationship ends "elements", as in SPDX: "Found X disconnected 'floating'
  components", "Unknown elements detected!" and, in the text report, "Links
  to missing elements:"
- Pull request and release builds embed the SBOM with Pitloom 0.20.1 and fail
  on an invalid SBOM; content types are detected with magika
- Releases publish to PyPI only after the SBOM is validated; release files are
  attached, signed and attested after the publish, and can be re-run if that
  fails
- JSON output is deterministic: lists such as `floatingComponentIds` and
  the `unknownPointerEdges` targets are sorted; a JSON file written with
  `--output-file` is canonical per [RFC 8785] (JSON Canonicalization Scheme),
  and JSON printed to stdout has sorted keys; adds the `rfc8785` dependency
  ([#492])
- README lists where the FSCT3 checks are weaker or stricter than FSCT3
  "minimum expected", such as the dependency relationship check ([#493])

### Deprecated

- `VALID_SPDX2_COMPOSITION_RELATIONSHIPS` and
  `VALID_SPDX3_COMPOSITION_RELATIONSHIPS`; use `SPDX2_RELATIONSHIP_TRAVERSAL`
  and `SPDX3_RELATIONSHIP_TRAVERSAL`

### Removed

- `check_dependency_relationships` from the SBOM adapters and
  `spdx3_utils.has_package_dependency_relationship`; the graph analysis
  decides "Dependency relationships provided?" ([#410])

### Fixed

- A relationship to an SPDX 3 individual such as `NoneElement` is no longer
  reported as pointing to a missing element ([#478])
- SPDX 2 reverse relationships, such as `BUILD_DEPENDENCY_OF`, no longer leave
  components floating ([#481])
- Elements in a declared SPDX 2 `ExternalDocumentRef` or an SPDX 3 `import`
  are no longer reported as missing ([#482])
- SPDX 3 datasets linked to a model by `trainedOn` or `testedOn` are no
  longer reported as floating and skipped by the component checks ([#486])
- BSI "Dependency Completeness" checks each component (BSI TR-03183-2 v2.1.0
  clause 5.2.2): it needs a `contains` or `dependsOn` relationship, each with
  `completeness`; a component without dependencies uses `to` `NoneElement`
- `validate=False` (`--skip-validation`) now also skips validation for SPDX 3
  SBOMs, so no validation messages are reported ([#495])

[#410]: https://github.com/spdx/ntia-conformance-checker/issues/410
[#478]: https://github.com/spdx/ntia-conformance-checker/pull/478
[#481]: https://github.com/spdx/ntia-conformance-checker/issues/481
[#482]: https://github.com/spdx/ntia-conformance-checker/issues/482
[#486]: https://github.com/spdx/ntia-conformance-checker/issues/486
[#492]: https://github.com/spdx/ntia-conformance-checker/pull/492
[#493]: https://github.com/spdx/ntia-conformance-checker/pull/493
[#495]: https://github.com/spdx/ntia-conformance-checker/issues/495
[RFC 8785]: https://www.rfc-editor.org/rfc/rfc8785

## [6.0.0] - 2026-10-05

This major release adds support for BSI TR-03183-2 minimum elements,
graph-based validation for SPDX 3, and stricter handling of `NOASSERTION`
values.

Support for BSI TR-03183-2 and graph-based validation was completed during
the [Google Summer of Code (GSoC) 2026][gsoc2026] program by @InduwaraGunasena,
with mentorship and support from @bact, @jspeed-meyers, @rtgdk, @aerabi
the SPDX project, and the Linux Foundation.

This release is also the first to ship with an SBOM embedded directly into
the wheel at build time, following guidelines in [PEP 770].

Breaking changes:

- Default log level is now `WARNING`; use `-v` for the previous output
- `iter_relationships_by_type` now returns
  `Iterator[tuple[str, list[str]]]`
- `NOASSERTION` supplier, license and copyright values count as missing
- SPDX 3 components are discovered by traversing from `rootElement`;
  an SBOM with no reachable component is no longer reported as compliant

### Added

- `-v`/`-vv`/`--debug` log verbosity levels and `-q`/`--quiet` to show
  errors only; `-k` short flag for `--skip-validation` ([#406])
- Add structural graph validation to detect broken dependency linkages
  (unknown pointers) and disconnected (floating) elements ([#412])
- Add graph validation section to CLI report;
  to HTML output (`<div class="conformance-graph">`);
  and to JSON output (`graphValidation`) ([#413])
- Add support for BSI TR-03183-2 v2.1.0 minimum elements ([#428])
- Embed an SPDX 3 SBOM (PEP 770) into the wheel published to PyPI ([#457])

### Changed

- Default log level is now `WARNING` (previously `INFO`);
  use `-v` to restore the old default verbosity ([#406])
- `--output quiet` renamed to `--output none` (`quiet` still accepted;
  the name is now reserved for log verbosity) ([#406])
- Replaced flat-file element iteration with Breadth-First Search (BFS) graph
  traversal to discover reachable software components via `rootElement` and
  explicit relationships ([#412])

### Fixed

- BREAKING CHANGE:
  Fixed `iter_relationships_by_type` in `spdx3_utils.py`
  to correctly handle `1..*` cardinality for relationship targets
  and properly unbox `ListProxy` objects.
  This changes the return signature to `Iterator[tuple[str, list[str]]]`
  ([#398])
- Handle `OSError` when writing JSON output file in `print_output`
- Initialize per-component result lists as instance attributes,
  so checkers with a failed parse do not share state between instances ([#449])
- `FSCT3Checker` no longer raises `AttributeError` on an unparsable file
  ([#449])
- Treat `NOASSERTION` supplier, license and copyright values,
  including SPDX 3 NoAssertion references and license expressions,
  as missing (`NONE` counts as provided);
  report a supplier Agent without name as missing instead of
  raising `AttributeError` ([#451])
- Do not report an SBOM as compliant, or its component fields as provided,
  when no component is reachable from the SBOM root; add
  `componentsEvaluated` to JSON output and a note to text/HTML reports ([#453])
- Make SPDX 3 nonconformant component lists deterministic by sorting
  `iter_objects_with_property` output by (name, spdxId) ([#454])
- Report "File not found" for a missing input path, instead of
  "Could not determine SPDX version" ([#460])

[gsoc2026]: https://summerofcode.withgoogle.com/programs/2026/projects/Oo4W6HPR
[pep 770]: https://peps.python.org/pep-0770/
[#398]: https://github.com/spdx/ntia-conformance-checker/pull/398
[#406]: https://github.com/spdx/ntia-conformance-checker/pull/406
[#412]: https://github.com/spdx/ntia-conformance-checker/pull/412
[#413]: https://github.com/spdx/ntia-conformance-checker/pull/413
[#428]: https://github.com/spdx/ntia-conformance-checker/pull/428
[#449]: https://github.com/spdx/ntia-conformance-checker/pull/449
[#451]: https://github.com/spdx/ntia-conformance-checker/pull/451
[#453]: https://github.com/spdx/ntia-conformance-checker/pull/453
[#454]: https://github.com/spdx/ntia-conformance-checker/pull/454
[#457]: https://github.com/spdx/ntia-conformance-checker/pull/457
[#460]: https://github.com/spdx/ntia-conformance-checker/pull/460

## [5.0.3] - 2026-06-02

This patch release fixes an expectation in `rootElement` of `SpdxDocument`
during SPDX 3 validation.
It contains no new features or security updates.

### Fixed

- Aligned SpdxDocument's rootElement validation with SPDX 3 ([#388])

[#388]: https://github.com/spdx/ntia-conformance-checker/pull/388

## [5.0.2] - 2026-04-29

This patch release improves validation for SPDX 3 Elements to prevent
`AttributeError` when expected properties are missing.
It contains no new features or security updates.

### Fixed

- Guard from AttributeError ([#378])

[#378]: https://github.com/spdx/ntia-conformance-checker/pull/378

## [5.0.1] - 2026-04-06

This patch release improves type annotation accuracy for developers
using the NTIA Conformance Checker as a library.
It contains no new features or security updates.

### Added

- Windows setup instructions ([#359])
- AI usage policy and AGENTS.md ([#366])

### Removed

- pytype from CI and Makefile ([#365])

### Fixed

- Typing issues as reported by mypy strict=true ([#363])
- Set setuptools-scm to properly manage version ([#368])
- Sphinx version to support Python 3.10 ([#369])

[#359]: https://github.com/spdx/ntia-conformance-checker/pull/359
[#363]: https://github.com/spdx/ntia-conformance-checker/pull/363
[#365]: https://github.com/spdx/ntia-conformance-checker/pull/365
[#366]: https://github.com/spdx/ntia-conformance-checker/pull/366
[#368]: https://github.com/spdx/ntia-conformance-checker/pull/368
[#369]: https://github.com/spdx/ntia-conformance-checker/pull/369

## [5.0.0] - 2026-03-14

ntia-conformance-checker 5.0.0 requires Python 3.10 or newer.

### Changed

- Drop support for Python 3.9
- BREAKING CHANGE: All `get_components_without_*` functions now return a
  unified `list[tuple[str, str]]` where each tuple is
  `(component_name, spdx_id)` ([#341]).

  Consumers should extract the preferred value (name or SPDX ID) as needed.
  For example:

  ```python
  components = sbom_checker.get_components_without_versions()  # list[tuple[str, str]]
  names = [name for name, _ in components]  # list[str]
  ```

- Use type hinting generics for standard collections ([PEP 585])
  and use `X | Y` for union types ([PEP 604]) ([#339])

### Deprecated

- Deprecate `BaseChecker.parsing_error`,
  replacing it with `BaseChecker.parsing_errors` ([#357])

### Fixed

- BREAKING CHANGE: Fix validation messages that did not properly serialize
  in JSON output ([#331])

  The JSON output for validation messages now follows this structure:

  ```json
  "validationMessages": [
    {
      "message": "...",
      "spdxId": "...",
      "parentId": "...",
      "elementType": "..."
    }
  ]
  ```

[#331]: https://github.com/spdx/ntia-conformance-checker/pull/331
[#339]: https://github.com/spdx/ntia-conformance-checker/pull/339
[#341]: https://github.com/spdx/ntia-conformance-checker/pull/341
[#357]: https://github.com/spdx/ntia-conformance-checker/pull/357
[PEP 585]: https://peps.python.org/pep-0585/
[PEP 604]: https://peps.python.org/pep-0604/

## [4.1.2] - 2025-11-19

Note: Python 3.9 support will be dropped in the next major release.
This is likely the final version supporting it.

### Fixed

- Fix validation message order at command line ([#327])

[#327]: https://github.com/spdx/ntia-conformance-checker/pull/327

## [4.1.1] - 2025-11-18

This version primarily focused on improving the HTML output.

The HTML output is now organized into four distinct div blocks,
each with a specific CSS class for easy styling and targeting:

- Errors (parsing, etc.): `<div class="conformance-err">`
- Conformance results: `<div class="conformance-res">`
- Components missing required information: `<div class="conformance-mis">`
- Detailed validation information: `<div class="conformance-val">`

Note: Python 3.9 support will be dropped in the next major release.
This is likely the final version supporting it.

### Fixed

- Fix FSCT3Checker that do not report components without required information
  ([#326])

[#326]: https://github.com/spdx/ntia-conformance-checker/pull/326

## [4.1.0] - 2025-11-17

This version primarily focused on improving the HTML output.

Note: Python 3.9 support will be dropped in the next major release.
This is likely the final version supporting it.

### Added

- Use detected SPDX version if found ([#309])
- HTML output now has stylesheet classes for easier formatting ([#323])

### Changed

- Include components without required information in the HTML output ([#323])

### Fixed

- Make "--output quiet" print nothing except errors ([#308])
- Write HTML output to file with --output-file option ([#311])

[#308]: https://github.com/spdx/ntia-conformance-checker/pull/308
[#309]: https://github.com/spdx/ntia-conformance-checker/pull/309
[#311]: https://github.com/spdx/ntia-conformance-checker/pull/311
[#323]: https://github.com/spdx/ntia-conformance-checker/pull/323

## [4.0.0] - 2025-09-05

### Added

- Add support of SPDX 3.0 ([#277], [#282], [#284], [#290]).
  - Using [spdx-python-model] to parse and deserialize SPDX 3 documents.
  - The SPDX 3 support in v4.0.0 is completed during the [Google Summer of Code
    (GSoC) 2025][gsoc2025] program by @bact with the mentorship and support of
    @jspeed-meyers @goneall @jpewdev @rtgdk and the Linux Foundation.
- Add Makefile to simplify common development tasks ([#294])

[#277]: https://github.com/spdx/ntia-conformance-checker/pull/277
[#282]: https://github.com/spdx/ntia-conformance-checker/pull/282
[#284]: https://github.com/spdx/ntia-conformance-checker/pull/284
[#290]: https://github.com/spdx/ntia-conformance-checker/pull/290
[spdx-python-model]: https://github.com/spdx/spdx-python-model/
[gsoc2025]: https://summerofcode.withgoogle.com/programs/2025/projects/CeR3hQTq
[#294]: https://github.com/spdx/ntia-conformance-checker/pull/294

### Changed

- Print validation context along with validation message ([#274], [#276]).
- Drop support for Python 3.8.
  - spdx-python-model requires Python 3.9+.

[#274]: https://github.com/spdx/ntia-conformance-checker/pull/274
[#276]: https://github.com/spdx/ntia-conformance-checker/pull/276

### Fixed

- Add components without copyright texts and without concluded licenses in the
  FSCTv3 output report ([#288])
- Fix and improve type hints ([#272], [#281]). For example:
  - Fix `BaseChecker.validation_messages` type to `List[ValidationMessage]`.
  - Fix return type of `get_components_without_concluded_licenses`,
    `get_components_without_copyright_texts`, `get_components_without_suppliers`,
    and `get_components_without_versions`
    to honour the `return_tuples` parameter.
  - Note that the next major version may adopt [PEP 585] and [PEP 604]
    for less verbose type hinting, which will require Python 3.10.

[#288]: https://github.com/spdx/ntia-conformance-checker/pull/288
[#272]: https://github.com/spdx/ntia-conformance-checker/pull/272
[#281]: https://github.com/spdx/ntia-conformance-checker/pull/281

## [3.2.0] - 2025-03-12

### Added

- Add Sphinx documentation generation support ([#237]).

[#237]: https://github.com/spdx/ntia-conformance-checker/pull/237

## [3.1.0] - 2024-12-31

Refactor the `SBOMChecker` class to support multiple compliance checkers.

The internal working of the `SBOMChecker` class has been restructured and it is
now acts as a "dispatcher" or a factory that returns a subclass of
`BaseChecker` based on the given "compliance" argument during instantiation.

If no compliance argument is given, return an instance of `NTIAChecker`, which
is a conformance checker for the NTIA Minimum Elements, to maintain backward
compatibility.

See the [design documentation][new-sbomchecker] and discussion in
issue [#214][] for more details.

### Added

- Add FSCTv3 checker for Baseline Attributes in 2024 CISA Framing Software
  Component Transparency ([#224], [#226])

### Deprecated

- Deprecate `BaseChecker.ntia_minimum_elements_compliant`,
  replacing it with `BaseChecker.compliant` ([#214])

[new-sbomchecker]: https://docs.google.com/document/d/1pueRxlxoM9n1eG9g6AihjLvybEBTd77m22mRYBQltpg/edit?usp=sharing
[#214]: https://github.com/spdx/ntia-conformance-checker/issues/214
[#224]: https://github.com/spdx/ntia-conformance-checker/pull/224
[#226]: https://github.com/spdx/ntia-conformance-checker/pull/226

## [3.0.0] - 2024-08-16

### Changed

- BREAKING CHANGE: Find the DESCRIBES relationship by looking through attached
  packages ([#189])

[#189]: https://github.com/spdx/ntia-conformance-checker/pull/189

## [2.0.0] - 2024-04-29

### Changed

- BREAKING CHANGE: Fixed spelling of `ntia_mininum_elements_compliant` property
  ([#175])
- BREAKING CHANGE: Fix logic error in `get_components_without_suppliers`
  ([#176])
- BREAKING CHANGE: Revise the implementation of
  `check_dependency_relationships` ([#182])

[#175]: https://github.com/spdx/ntia-conformance-checker/pull/175
[#176]: https://github.com/spdx/ntia-conformance-checker/pull/176
[#182]: https://github.com/spdx/ntia-conformance-checker/pull/182

## [1.1.0] - 2023-12-28

### Changed

- Provide more information in `get_components_without_`* functions ([#169])

[#169]: https://github.com/spdx/ntia-conformance-checker/pull/169

## [1.0.0] - 2023-11-25

First major release, offers a promise of stability.

### Added

- Cut v1.0.0 release ([#163])

[#163]: https://github.com/spdx/ntia-conformance-checker/pull/163

## [0.2.0] - 2023-02-03

First release on PyPI.

Moving towards a production-grade release,
@jspeed-meyers rearchitects the codebase to object-oriented design,
updates command line interface to be more scripting-friendly,
and improves test coverage.
While @jspeed-meyers and @anthonyharrison setup for release to PyPI.

### Added

- Add testing coverage to PRs ([#36])
- Add functionality and tests for retrieving number of components ([#45])
- Add graceful exit when file does not exist ([#55])
- Add quiet mode ([#58])
- Add FAQ ([#60])
- Add CONTRIBUTING ([#61])
- Publish to PyPI ([#61], [#62])

## Changed

- Rearchitect to object-oriented design ([#41])

## Fixed

- Fix dependency in package metadata ([#47])
- Fix author check ([#56])

[#36]: https://github.com/spdx/ntia-conformance-checker/pull/36
[#41]: https://github.com/spdx/ntia-conformance-checker/pull/41
[#45]: https://github.com/spdx/ntia-conformance-checker/pull/45
[#47]: https://github.com/spdx/ntia-conformance-checker/pull/47
[#55]: https://github.com/spdx/ntia-conformance-checker/pull/55
[#56]: https://github.com/spdx/ntia-conformance-checker/pull/56
[#58]: https://github.com/spdx/ntia-conformance-checker/pull/58
[#60]: https://github.com/spdx/ntia-conformance-checker/pull/60
[#61]: https://github.com/spdx/ntia-conformance-checker/pull/61
[#62]: https://github.com/spdx/ntia-conformance-checker/pull/62

## [0.1.0] - 2023-01-06

First official release.

Special shoutout:

Credit to @linynjosh for bringing this project to life, implementing
an excellent test suite and comprehensive functionality related to checking
for minimum elements.
Thanks to @goneall, @licquia, and @kestewart for mentoring @linynjosh.

### Added

- Initial commit from Google Summer of Code 2022 ([#1]).

[#1]: https://github.com/spdx/ntia-conformance-checker/pull/1

[keepachangelog]: https://keepachangelog.com/en/1.1.0/
[semver]: https://semver.org/spec/v2.0.0.html

[Unreleased]: https://github.com/spdx/ntia-conformance-checker/compare/v6.1.1...HEAD
[6.1.1]: https://github.com/spdx/ntia-conformance-checker/releases/tag/v6.1.1
[6.1.0]: https://github.com/spdx/ntia-conformance-checker/releases/tag/v6.1.0
[6.0.0]: https://github.com/spdx/ntia-conformance-checker/releases/tag/v6.0.0
[5.0.3]: https://github.com/spdx/ntia-conformance-checker/releases/tag/v5.0.3
[5.0.2]: https://github.com/spdx/ntia-conformance-checker/releases/tag/v5.0.2
[5.0.1]: https://github.com/spdx/ntia-conformance-checker/releases/tag/v5.0.1
[5.0.0]: https://github.com/spdx/ntia-conformance-checker/releases/tag/v5.0.0
[4.1.2]: https://github.com/spdx/ntia-conformance-checker/releases/tag/v4.1.2
[4.1.1]: https://github.com/spdx/ntia-conformance-checker/releases/tag/v4.1.1
[4.1.0]: https://github.com/spdx/ntia-conformance-checker/releases/tag/v4.1.0
[4.0.0]: https://github.com/spdx/ntia-conformance-checker/releases/tag/v4.0.0
[3.2.0]: https://github.com/spdx/ntia-conformance-checker/releases/tag/v3.2.0
[3.1.0]: https://github.com/spdx/ntia-conformance-checker/releases/tag/v3.1.0
[3.0.0]: https://github.com/spdx/ntia-conformance-checker/releases/tag/v3.0.0
[2.0.0]: https://github.com/spdx/ntia-conformance-checker/releases/tag/v2.0.0
[1.1.0]: https://github.com/spdx/ntia-conformance-checker/releases/tag/v1.1.0
[1.0.0]: https://github.com/spdx/ntia-conformance-checker/releases/tag/v1.0.0
[0.2.0]: https://github.com/spdx/ntia-conformance-checker/releases/tag/v0.2.0
[0.1.0]: https://github.com/spdx/ntia-conformance-checker/releases/tag/v0.1.0
