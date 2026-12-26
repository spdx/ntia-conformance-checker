# SPDX 3 example files used in tests

| Filename | Test-related characteristic | Adapted from source |
|-|-|-|
| [has_no_sbom.json](./has_no_sbom.json) | Has neither `/Core/Bom` nor `/Software/Sbom`. | [software/example1](https://github.com/spdx/spdx-examples/tree/master/software/example1) in spdx-examples. |
| [has_sbom.json](./has_sbom.json) | Has `/Software/Sbom` | [software/example13](https://github.com/spdx/spdx-examples/tree/master/software/example13) in spdx-examples.|
| [no_elements_missing.json](./no_elements_missing.json) | No elements are missing. Note that the SBOM has no `/Software/Package`, but as the SBOM has its subclass `/Dataset/DatasetPackage` it should be treated as a regular SBOM. | [dataset/example01](https://github.com/spdx/spdx-examples/tree/master/dataset/example01) in spdx-examples, with a package URL added to the package. |
| [package_dependency_relationship.json](./package_dependency_relationship.json) | Has a `/Software/Package` `dependsOn` `/Software/Package` relationship without relying on `/Software/Sbom.rootElement` package listing. | Small purpose-built fixture; packages have package URLs. |
| [missing_supplier_name.json](./missing_supplier_name.json) | Missing `suppliedBy` property in the `/Dataset/DatasetPackage`. | no_elements_missing.json with `suppliedBy` removed, with a package URL added to the package. |
| [missing_version.json](./missing_version.json) | Missing `packageVersion` in the `/Dataset/DatasetPackage`. | no_elements_missing.json with `packageVersion` removed, with a package URL added to the package. |
| [missing_unique_identifiers.json](./missing_unique_identifiers.json) | Missing `spdxId` property in the "data.csv" `/Software/File`. | no_elements_missing.json with `spdxId` removed. |
| [two_sboms.json](./two_sboms.json) | The `SpdxDocument` has two `/Software/Sbom` in `rootElement`, both with an SBOM type. The second SBOM's package has no supplier and no version. | no_elements_missing.json with a second `/Software/Sbom` and `/Software/Package` added. |
| [two_sboms_second_without_type.json](./two_sboms_second_without_type.json) | As two_sboms.json, but the second `/Software/Sbom` has no `software_sbomType`. | two_sboms.json with `software_sbomType` removed from the second SBOM. |
