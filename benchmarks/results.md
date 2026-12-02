# Throughput

Written by `benchmarks/run.py`: one process, one thread.
Python 3.12.3, 11th Gen Intel(R) Core(TM) i5-1135G7 @ 2.40GHz, 8 logical CPUs.

| Measure | Result |
|---|---:|
| first call (reads the data) | 0.16 s |
| one address at a time (1,800 distinct) | 2,376 addresses/s |

Batch of 1,000,000 rows, rows per second:

| Rows drawn from | Polars | pandas | DuckDB |
|---|---:|---:|---:|
| 1,800 distinct addresses | 710,086 | 831,477 | 44,368 |
| 100,000 distinct addresses | 26,078 | 25,905 | 16,780 |
