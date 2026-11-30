# Accuracy on eval/dataset.csv

1800 synthetic addresses (`eval/make_dataset.py`), written by `eval/run_eval.py`.
Versions: vn-addr 0.0.0, vietnamadminunits 1.0.4, onflow 1.1.2.
Online geocoding of the other libraries is turned off (see `eval/run_eval.py`).

| Category | vn-addr | vietnamadminunits | onflow |
|---|---:|---:|---:|
| clean | 100.0% | 99.3% | 99.3% |
| no_accent | 98.7% | 98.7% | 100.0% |
| abbreviation | 100.0% | 100.0% | 96.7% |
| typo | 96.0% | 2.7% | 2.7% |
| no_district | 98.0% | 0.0% | 6.7% |
| reordered | 100.0% | 97.3% | 100.0% |
| no_commas | 100.0% | 100.0% | 99.3% |
| with_street | 100.0% | 100.0% | 100.0% |
| upper_case | 100.0% | 100.0% | 100.0% |
| new_system | 97.3% | 0.0% | 1.3% |
| not_in_district | 100.0% | 100.0% | 97.3% |
| **all but split** | **99.1%** | **72.5%** | **73.0%** |

Split communes (150 rows): the answer is one of the parts, and all the parts are returned.

| | vn-addr | vietnamadminunits | onflow |
|---|---:|---:|---:|
| one part | 100.0% | 100.0% | 100.0% |
| all parts | 100.0% | 0.0% | 0.0% |

| | vn-addr | vietnamadminunits | onflow |
|---|---:|---:|---:|
| addresses per second (one thread) | 2858 | 2065 | 78 |
