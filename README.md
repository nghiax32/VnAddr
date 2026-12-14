# VnAddr

**English** | [Tiếng Việt](#tiếng-việt)

A Python library that converts Vietnamese addresses from the old administrative system (63 provinces, 3 levels) to the system in force since 1 July 2025 (34 provinces, 2 levels), down to the village, with the mapping built from the legal documents themselves.

## Why

Since 1 July 2025, Vietnam has 34 provincial-level and 3,321 commune-level administrative units, and the district level no longer exists. Every system that stores addresses (CRM, logistics, KYC, e-commerce, public data) holds records in the old format that need converting.

The new names and codes are published in Decision 19/2025/QĐ-TTg. Which old communes became which new ones is set out in 34 resolutions of the National Assembly Standing Committee, one per province, written as legal prose, for example:

> *Sắp xếp toàn bộ diện tích tự nhiên, quy mô dân số của xã E và một phần diện tích tự nhiên, quy mô dân số của xã F thành xã mới có tên gọi là xã G.*
> (The whole area and population of commune E and **part** of commune F are merged into a new commune named G.)

The Statistics Office also publishes an official conversion table from old communes to new ones (a spreadsheet of about 10,600 rows, with codes), but it does not say which article or clause each change comes from.

Villages (thôn, xóm, tổ dân phố) change too. They are not administrative units: People's Councils merge and rename them (provincial councils before 2025, each commune's council in 2026), sometimes more than once. For example, An Lễ village in the old Liên Minh commune (Vụ Bản district, Nam Định) became Nhất Giáp and is now Hào Kiệt village, Liên Minh commune, Ninh Bình. Converting only the province and commune leaves the old village name in the address.

Several libraries already convert addresses; VnAddr differs in tracing every commune row to both official sources, in how it reports communes that were split, and in converting villages as well.

## What it returns

For a free-text address such as `70 nguyễn sỹ sách, p.15, Tân Bình, Tp.HCM`, the result gives the new province, commune and village, a status, the candidates considered and the legal source of the mapping:

| Status | Meaning |
|---|---|
| `unchanged` | The commune was not reorganised |
| `renamed` | Only the name changed |
| `merged_full` | The whole old commune belongs to one new commune |
| `split_partial` | The old commune was split and one part is known: the village of the address leads to one of the new communes, or the data lists a single part |
| `ambiguous` | The old commune was split and the input does not say which part |
| `not_found` | The address could not be recognised |

- **One source per mapping row.** Each result carries the resolution, article and clause it comes from, in the form `<number>/NQ-UBTVQH15, Điều 1, khoản 2`.
- **Candidates, not a single guess.** When a commune was split, every new commune it went into is returned with a score and a reason.
- **Village history.** When a village was merged or renamed, the result lists each name it went through, with the resolution and effective date.

## Quickstart

```bash
pip install vn-addr            # optional: vn-addr[polars], vn-addr[pandas], vn-addr[duckdb]
```

```python
from vn_addr import convert

r = convert("Phường Phúc Xá, Quận Ba Đình, Hà Nội")
r.status  # Status.MERGED_FULL
r.formatted()  # 'Phường Hồng Hà, Thành phố Hà Nội'
r.source  # '1656/NQ-UBTVQH15, Điều 1, khoản 14'

r = convert("70 nguyễn sỹ sách, p.15, Tân Bình, Tp.HCM")
r.status  # Status.AMBIGUOUS: Phường 15 of Tân Bình was split
[(c.unit.formatted(), c.source) for c in r.candidates]
# [('70 nguyễn sỹ sách, Phường Tân Bình, Thành phố Hồ Chí Minh', '1685/NQ-UBTVQH15, Điều 1, khoản 60'),
#  ('70 nguyễn sỹ sách, Phường Tân Sơn, Thành phố Hồ Chí Minh', '1685/NQ-UBTVQH15, Điều 1, khoản 61')]

r = convert("An Lễ, xã Liên Minh, huyện Vụ Bản, Nam Định")
r.formatted()  # 'Thôn Hào Kiệt, Xã Liên Minh, Tỉnh Ninh Bình'
r.village_history
# ('Thôn An Lễ -> Thôn Nhất Giáp (63/2021/NQ-HĐND, Phụ lục, trang 12 của PDF, 2021-12-12)',
#  'Thôn Nhất Giáp -> Thôn Hào Kiệt (..., Điều 1, khoản 3, 2026-07-01)')

r = convert("Tổ 5, Phường Phúc Xá, Quận Ba Đình, Hà Nội")
r.formatted()  # 'Tổ 5, Phường Hồng Hà, Thành phố Hà Nội': text not recognised is kept as written
r.notes  # ('the village data does not cover Phường Phúc Xá yet: "Tổ 5" is kept as written, not checked',)
```

A column of a Polars or pandas DataFrame, each distinct address converted once:

```python
import polars as pl
from vn_addr import convert_batch

df = convert_batch(
    pl.DataFrame({"address": ["Phúc Xá, Ba Đình, Hà Nội", "Phường Đa Kao, Quận 1, TP.HCM"]})
)
df.select("new_status", "new_ward_code", "new_candidates")
# merged_full  00097  00097
# ambiguous    null   26737;26740
```

In SQL, with DuckDB:

```python
import duckdb
import vn_addr.duckdb

con = duckdb.connect()
vn_addr.duckdb.register(con)
con.sql("SELECT address, vn_addr_convert(address).new_ward_code FROM customers")
```

From the command line:

```bash
vn-addr convert "Phường Đa Kao, Quận 1, TP.HCM"     # --json for the full result
vn-addr batch customers.csv --column address -o customers_new.parquet
vn-addr info                                        # data version and table sizes
```

## Architecture

```mermaid
flowchart TD
    A[Decision 19/2025<br/>new names and codes] --> D[build entities<br/>34 provinces, 3,321 communes]
    U[Resolutions after 1 July 2025<br/>listed from vanban.chinhphu.vn] --> UC[OCR the scans,<br/>parse unit changes]
    UC --> D
    S[Statistics Office<br/>conversion table, XLSX] --> W[build crosswalk<br/>old commune → new commune]
    W -.->|compare| D
    B[34 NA Standing Committee<br/>resolutions of 2025] --> E[extract text,<br/>parse resolution sentences]
    E --> CC[cross-check with the<br/>conversion table]
    W --> CC
    Q[NA Standing Committee resolutions<br/>of 2019–2021 and 2023–2025] --> E2[extract text,<br/>parse earlier rounds]
    E2 --> CH[commune history<br/>2019 → 2025]
    W --> CH
    H[People's Council<br/>resolutions on villages] --> HV[OCR tables, crawl commune portals,<br/>parse villages]
    HV --> VV[validate villages]
    D --> V[validate<br/>coverage report]
    W --> V
    CC --> V
    CH --> V
    VV --> V
    X[Other libraries] --> K[cross-check<br/>diff report]
    V --> K
    V --> P[(Versioned data<br/>shipped in the package)]
    I[Free-text address] --> N[normalize]
    N --> R[parse components]
    R --> M[match: exact, then fuzzy<br/>within the province]
    M --> T[convert old to new]
    P --> M
    P --> T
    T --> O[Result: status, best,<br/>candidates, source]
```

- **Two official sources for every commune row:** the Statistics Office's conversion table gives the old → new pairs with codes, and the resolution gives the article and clause. The resolutions are parsed and checked against the table, including whether the old commune was merged whole or in part (10,560 of the 10,566 rows are matched to a clause). Where the two disagree, one rule applies throughout: where an old commune went, and whether whole or in part, follows the resolution, the legal act; codes and names follow Decision 19/2025 and the table. Each such decision is written into the data (`note` in `ward_mapping`, and the table `source_conflicts`). The trade-off is that the table carries no document number or date, so each downloaded copy is recorded by its SHA-256 and later corrections from the Statistics Office have to be tracked.
- **Villages come from a second set of sources:** People's Council resolutions (provincial before 2025, communal in 2026), as appendix tables or numbered clauses, with an effective date for each change, so a village renamed twice is followed to its current name. The trade-off is uneven coverage: these resolutions are spread over many provincial and commune websites, some only as scans that need OCR, and where data is missing the village name is kept as written and the result says it was not converted.
- **The build pipeline is separate from the package:** fetching, extraction and parsing run once per data release and are not installed with the library. The package only ships the validated data, loaded on first use rather than at import.
- **Matching goes from cheap to expensive:** exact lookup on (province, district, commune), then (province, commune), then without diacritics, and only then fuzzy matching, limited to the province already identified. Limiting the search keeps it fast and avoids matching a name from another province; the trade-off is that a province that cannot be recognised has to be resolved first, by fuzzy matching on the province names.
- **Old-format input needs the old district:** names such as `Phường 15` exist in many districts, so the parser keeps the district even though the new system no longer has one.
- **Data is versioned by date**, currently `2026.09.20-r6`, so a later change to a unit (such as the communes made wards in 2026) becomes a new data release, and the same input with the same data version always gives the same result.

## Results

**Data** (version `2026.09.20-r6`, the units in force on 20 September 2026): 34 provinces and 3,321 communes, 10,035 old communes, 10,565 old → new commune rows, all with the article and clause of a 2025 resolution (7 decisions where the resolution and the conversion table differ: 3 follow the resolution, one of which leaves a row of the table out, and 4 differ only in the spelling of a name), the communes of 2019 followed to 2025 (all but 4, whose 2023 resolution has not been found), and 7,610 villages: the 2021 round of the old Nam Định province and the 2026 resolutions of 141 communes in 22 provinces, read from the websites of 3,091 communes in 33 provinces. Details and checks are in [data/README.md](data/README.md).

**Accuracy** on 1,800 synthetic addresses ([eval/](eval/), each category 150 addresses made from the official lists; the other libraries' online geocoding turned off):

| Category | VnAddr | vietnamadminunits 1.0.4 | onflow-location-platform 1.1.2 |
|---|---:|---:|---:|
| clean | 100.0% | 100.0% | 100.0% |
| no diacritics | 98.7% | 98.7% | 98.7% |
| abbreviations (`p.`, `q.`, `tp.`) | 100.0% | 100.0% | 96.7% |
| one-letter typo | 95.3% | 3.3% | 3.3% |
| district left out | 94.7% | 0.0% | 6.0% |
| components in the other order | 100.0% | 96.0% | 100.0% |
| no commas, with a street, upper case | 100.0% | 99.8% | 99.3% |
| already in the 2025 units | 96.7% | 0.0% | 0.7% |
| commune under a district without it (right answer: none) | 100.0% | 100.0% | 96.7% |
| **all of the above** | **98.7%** | **72.5%** | **72.7%** |
| split commune: the answer is one of the parts | 100% | 100% | 100% |
| split commune: all the parts are returned | 100% | 0% | 0% |

The remaining misses are mostly addresses that are ambiguous as written, such as `Phường 11, Thành phố Hồ Chí Minh` without its district, which VnAddr reports as `ambiguous`. The other two libraries convert addresses written in the old units, which is why they score low on addresses already in the 2025 units.

| | VnAddr | vietnamadminunits | onflow-location-platform |
|---|---|---|---|
| Source of each answer | resolution, article, clause | not in the result | not in the result |
| Split commune | every part, `ambiguous` | one ward, by online geocoding when there is a street | one ward, by online geocoding when there is a street |
| Villages | followed through each change | no | no |
| Batch | Polars, pandas, DuckDB | pandas | pandas |

**Throughput** ([benchmarks/](benchmarks/), one thread, Intel Core i5-1135G7): about 2,400 addresses per second one at a time; a batch of one million rows drawn from 1,800 distinct addresses runs at 710,000 rows per second with Polars and 831,000 with pandas, and from 100,000 distinct addresses at about 26,000 rows per second. The first call reads the data in 0.16 s.

## Known limits

- **Village coverage is partial.** Village data covers the 2021 round of the old Nam Định province and the 2026 resolutions of 141 communes in 22 provinces (21 of the 129 Ninh Bình communes); most communes publish only a plan or nothing, and elsewhere the village name is kept as written.
- **A split commune needs the village to be resolved.** There is no street or coordinate data, so an address in a split commune without a known village returns every part as `ambiguous`.
- **The district matters for some names.** Numbered wards (`Phường 11`) and names found in both the old and the 2025 units of one province are `ambiguous` without the district.
- **Typos are matched within the district or the province.** Fuzzy matching uses a cutoff of 83 within a known district and 88 within a province: a one-letter typo is found in 95% of the evaluation addresses, and a commune name put under a district without it matches another commune in 0.7% of a separate sample.
- **Changes after the data date need a new release.** The data covers the changes up to 20 September 2026; later resolutions (such as the boundary between Hà Nội and Phú Thọ, proposed in Government resolution 351/NQ-CP) come in a later data version.

## Goals

**Product**

1. Build the old → new commune mapping for all 34 provinces from the Statistics Office's conversion table, with the resolution, article and clause on every row.
2. Build the old → new village mapping from People's Council resolutions, following every change in order, for each province whose resolutions are published.
3. Convert free-text addresses, including messy ones (no diacritics, abbreviations, typos, missing levels), and return a status, candidates and source.
4. Convert in batch: a vectorised API for Polars and pandas, and a DuckDB UDF (`vn_addr_convert`).
5. Provide a CLI to convert a single address or a CSV file.
6. Publish an evaluation dataset of messy addresses and the accuracy of VnAddr and other libraries on it.

**Engineering**

- Validate the data: every new commune resolves to a code in Decision 19/2025, every old commune is mapped at least once, and the national total is 3,321. Gaps are listed in a coverage report, not skipped. Village coverage is reported per province.
- Never raise an exception on bad input; return `not_found` instead.
- Measure throughput: operations per second for single addresses and rows per second for a batch of one million.
- Keep the core light: `rapidfuzz` is the only required dependency; Polars, pandas and DuckDB are optional.

**Out of scope**

- Using another library's data as the source of the mapping. Other libraries are used only for cross-checking.
- Real addresses of people or companies in the evaluation dataset. It is generated from standard addresses, or taken from public sources.
- Checking that a house number or street exists.

## Design principles

- **Trace, don't trust.** A mapping row without a source document and clause is not shipped. Data is generated by the pipeline, never typed by hand.
- **Say ambiguous, don't guess.** When part of an old commune went to several new ones and the address does not say which part, the result is `ambiguous` with all candidates. A confident wrong answer is worse than an honest "not sure", because it silently corrupts migrated data.
- **Codes are strings.** Province codes have 2 digits and commune codes 5 (`01` Hà Nội, `79` Hồ Chí Minh City); leading zeros are kept.

## Sources

| Document | Content | Used for |
|---|---|---|
| Decision 19/2025/QĐ-TTg | List and codes of the 34 provinces and 3,321 communes | New entities |
| Resolutions after 1 July 2025: 237/NQ-UBTVQH16 and 388/NQ-UBTVQH16 (communes made wards in Đồng Nai and Bắc Ninh), 30/2026/QH16, 36/2026/QH16 and 39/2026/QH16 (Đồng Nai, Quảng Ninh and Bắc Ninh made cities) | Changes to the units of Decision 19/2025; codes are kept | Current type of each new entity, and the date it changed |
| 34 resolutions of the NA Standing Committee (in force 16 June 2025) | Which old communes form each new commune | Article and clause of each commune row; cross-check |
| Earlier resolutions of the NA Standing Committee: 2019–2021 (…/NQ-UBTVQH14, 70 documents) and 2023–2025 (…/NQ-UBTVQH15, 60 documents) | Communes merged, renamed or made wards, boundaries adjusted, districts merged or formed | Each commune of 2019 followed to 2025, for addresses written before the 2025 reorganisation |
| Conversion table, old to new communes (Statistics Office, danhmuchanhchinh.nso.gov.vn) | Old commune (name, code, district) → new commune, whole or part | Commune mapping and list of old communes |
| Resolution 202/2025/QH15 | Reorganisation of provinces (63 → 34) | Not read: the province mapping comes from the conversion table |
| Official Letter 1027/CTK-CSCL (Statistics Office, Ministry of Finance) | Official list and corrections to names and codes | Not applied: it predates Decision 19/2025 (30 June 2025), whose list is used as published |
| Decision 124/2004/QĐ-TTg and later updates | Old list (63 provinces, 3 levels) | Not yet found in machine-readable form; old communes come from the conversion table |
| Resolutions of People's Councils on villages: provincial before 2025 (for example 63/2021/NQ-HĐND, Nam Định), communal in 2026 | Which villages are merged or renamed, and when | Village mapping |

Legal documents and the Statistics Office's tables are public data. The data is compared with that of [vietnamadminunits](https://github.com/tranngocminhhieu/vietnamadminunits) (MIT), and the accuracy with vietnamadminunits and [onflow-location-platform](https://pypi.org/project/onflow-location-platform/) (MIT); neither is a source of the mapping. The code is released under the MIT license ([LICENSE](LICENSE)).

## Tech stack

Python · rapidfuzz · Polars · pandas · DuckDB · pdfplumber · Beautiful Soup · uv · hatchling

| Role | Library | Required |
|---|---|---|
| Fuzzy matching | rapidfuzz | yes |
| Batch conversion | Polars, pandas | optional |
| SQL conversion | DuckDB | optional |
| Text extraction (pipeline only) | pdfplumber, Beautiful Soup | not installed with the package |

---

# Tiếng Việt

Thư viện Python chuyển địa chỉ Việt Nam từ hệ hành chính cũ (63 tỉnh, 3 cấp) sang hệ áp dụng từ ngày 01/07/2025 (34 tỉnh, 2 cấp), xuống tới cấp thôn, với bảng mapping được xây dựng từ chính các văn bản pháp lý.

## Vì sao

Từ ngày 01/07/2025, Việt Nam có 34 đơn vị hành chính cấp tỉnh và 3.321 đơn vị hành chính cấp xã, cấp huyện không còn. Mọi hệ thống lưu địa chỉ (CRM, logistics, KYC, thương mại điện tử, dữ liệu công) đều đang giữ dữ liệu theo hệ cũ cần chuyển đổi.

Tên và mã mới được ban hành trong Quyết định 19/2025/QĐ-TTg. Xã cũ nào trở thành xã mới nào được quy định trong 34 nghị quyết của Ủy ban Thường vụ Quốc hội, mỗi tỉnh một văn bản, viết dưới dạng văn xuôi pháp lý, ví dụ:

> *Sắp xếp toàn bộ diện tích tự nhiên, quy mô dân số của xã E và **một phần** diện tích tự nhiên, quy mô dân số của xã F thành xã mới có tên gọi là xã G.*

Cục Thống kê có công bố bảng chuyển đổi chính thức từ xã cũ sang xã mới (file Excel khoảng 10.600 dòng, có mã), nhưng bảng không ghi mỗi thay đổi dựa trên điều, khoản nào.

Thôn, xóm, tổ dân phố cũng thay đổi. Đây không phải đơn vị hành chính: HĐND quyết định sáp nhập, đổi tên (HĐND tỉnh với các đợt trước 2025, HĐND từng xã với đợt 2026), có nơi nhiều lần. Ví dụ, thôn An Lễ của xã Liên Minh cũ (huyện Vụ Bản, Nam Định) trở thành thôn Nhất Giáp, hiện nay là thôn Hào Kiệt, xã Liên Minh, tỉnh Ninh Bình. Chỉ chuyển tỉnh và xã thì địa chỉ vẫn mang tên thôn cũ.

Đã có một số thư viện chuyển đổi địa chỉ; VnAddr khác ở chỗ mỗi dòng mapping cấp xã truy được về cả hai nguồn chính thức, ở cách báo kết quả cho các xã bị chia tách, và ở việc chuyển cả cấp thôn.

## Kết quả trả về

Với một địa chỉ tự do như `70 nguyễn sỹ sách, p.15, Tân Bình, Tp.HCM`, kết quả gồm tỉnh, xã và thôn mới, trạng thái, các ứng viên đã xét và nguồn pháp lý của mapping:

| Trạng thái | Ý nghĩa |
|---|---|
| `unchanged` | Xã không thuộc diện sắp xếp |
| `renamed` | Chỉ đổi tên |
| `merged_full` | Toàn bộ xã cũ thuộc một xã mới |
| `split_partial` | Xã cũ bị chia tách và biết được một phần: thôn trong địa chỉ dẫn tới một trong các xã mới, hoặc dữ liệu chỉ ghi một phần |
| `ambiguous` | Xã cũ bị chia tách và địa chỉ không cho biết thuộc phần nào |
| `not_found` | Không nhận diện được địa chỉ |

- **Mỗi dòng mapping có một nguồn.** Mỗi kết quả kèm nghị quyết, điều và khoản làm căn cứ, dạng `<số>/NQ-UBTVQH15, Điều 1, khoản 2`.
- **Trả danh sách ứng viên, không đoán một kết quả.** Khi một xã bị chia tách, mọi xã mới nhận một phần của nó đều được trả về kèm điểm và lý do.
- **Lịch sử thôn.** Khi thôn bị sáp nhập hoặc đổi tên, kết quả liệt kê từng tên thôn đã qua, kèm nghị quyết và ngày hiệu lực.

## Bắt đầu nhanh

```bash
pip install vn-addr            # tùy chọn: vn-addr[polars], vn-addr[pandas], vn-addr[duckdb]
```

```python
from vn_addr import convert

r = convert("Phường Phúc Xá, Quận Ba Đình, Hà Nội")
r.status  # Status.MERGED_FULL
r.formatted()  # 'Phường Hồng Hà, Thành phố Hà Nội'
r.source  # '1656/NQ-UBTVQH15, Điều 1, khoản 14'

r = convert("70 nguyễn sỹ sách, p.15, Tân Bình, Tp.HCM")
r.status  # Status.AMBIGUOUS: Phường 15 quận Tân Bình bị chia tách
[(c.unit.formatted(), c.source) for c in r.candidates]
# [('70 nguyễn sỹ sách, Phường Tân Bình, Thành phố Hồ Chí Minh', '1685/NQ-UBTVQH15, Điều 1, khoản 60'),
#  ('70 nguyễn sỹ sách, Phường Tân Sơn, Thành phố Hồ Chí Minh', '1685/NQ-UBTVQH15, Điều 1, khoản 61')]

r = convert("An Lễ, xã Liên Minh, huyện Vụ Bản, Nam Định")
r.formatted()  # 'Thôn Hào Kiệt, Xã Liên Minh, Tỉnh Ninh Bình'
r.village_history
# ('Thôn An Lễ -> Thôn Nhất Giáp (63/2021/NQ-HĐND, Phụ lục, trang 12 của PDF, 2021-12-12)',
#  'Thôn Nhất Giáp -> Thôn Hào Kiệt (..., Điều 1, khoản 3, 2026-07-01)')

r = convert("Tổ 5, Phường Phúc Xá, Quận Ba Đình, Hà Nội")
r.formatted()  # 'Tổ 5, Phường Hồng Hà, Thành phố Hà Nội': phần không nhận ra được giữ nguyên
r.notes  # ('the village data does not cover Phường Phúc Xá yet: "Tổ 5" is kept as written, not checked',)
```

Một cột của DataFrame Polars hoặc pandas, mỗi địa chỉ khác nhau chỉ chuyển một lần:

```python
import polars as pl
from vn_addr import convert_batch

df = convert_batch(
    pl.DataFrame({"address": ["Phúc Xá, Ba Đình, Hà Nội", "Phường Đa Kao, Quận 1, TP.HCM"]})
)
df.select("new_status", "new_ward_code", "new_candidates")
# merged_full  00097  00097
# ambiguous    null   26737;26740
```

Trong SQL, với DuckDB:

```python
import duckdb
import vn_addr.duckdb

con = duckdb.connect()
vn_addr.duckdb.register(con)
con.sql("SELECT address, vn_addr_convert(address).new_ward_code FROM customers")
```

Từ dòng lệnh:

```bash
vn-addr convert "Phường Đa Kao, Quận 1, TP.HCM"     # --json để xem đủ kết quả
vn-addr batch customers.csv --column address -o customers_new.parquet
vn-addr info                                        # version dữ liệu và kích thước các bảng
```

## Kiến trúc

```mermaid
flowchart TD
    A[Quyết định 19/2025<br/>tên và mã mới] --> D[build entities<br/>34 tỉnh, 3.321 xã]
    U[Nghị quyết sau 01/7/2025<br/>rà trên vanban.chinhphu.vn] --> UC[OCR bản scan,<br/>parse thay đổi đơn vị]
    UC --> D
    S[Bảng chuyển đổi<br/>của Cục Thống kê, XLSX] --> W[build crosswalk<br/>xã cũ → xã mới]
    W -.->|đối chiếu| D
    B[34 nghị quyết UBTVQH<br/>đợt 2025] --> E[extract text,<br/>parse câu sắp xếp]
    E --> CC[đối chiếu với<br/>bảng chuyển đổi]
    W --> CC
    Q[Nghị quyết UBTVQH<br/>đợt 2019–2021 và 2023–2025] --> E2[extract text,<br/>parse các đợt trước]
    E2 --> CH[chuỗi xã<br/>2019 → 2025]
    W --> CH
    H[Nghị quyết HĐND<br/>về thôn, tổ dân phố] --> HV[OCR bảng, crawl cổng xã,<br/>parse thôn]
    HV --> VV[validate thôn]
    D --> V[validate<br/>coverage report]
    W --> V
    CC --> V
    CH --> V
    VV --> V
    X[Thư viện khác] --> K[cross-check<br/>diff report]
    V --> K
    V --> P[(Dữ liệu có version<br/>đóng gói trong package)]
    I[Địa chỉ tự do] --> N[normalize]
    N --> R[tách thành phần]
    R --> M[match: exact, rồi fuzzy<br/>trong phạm vi tỉnh]
    M --> T[chuyển cũ sang mới]
    P --> M
    P --> T
    T --> O[Kết quả: status, best,<br/>candidates, source]
```

- **Mỗi dòng cấp xã có hai nguồn chính thức:** bảng chuyển đổi của Cục Thống kê cho cặp xã cũ → xã mới kèm mã, nghị quyết cho điều, khoản. Nghị quyết được parse và đối chiếu với bảng, kể cả việc xã cũ được nhập toàn bộ hay một phần (10.560/10.566 dòng được nối với một khoản). Chỗ hai nguồn lệch nhau được xử lý theo một quy tắc duy nhất: xã cũ đi về đâu, toàn bộ hay một phần thì theo nghị quyết, là văn bản pháp lý; mã và tên theo Quyết định 19/2025 và bảng chuyển đổi. Mỗi quyết định được ghi vào dữ liệu (cột `note` của `ward_mapping` và bảng `source_conflicts`). Trade-off là bảng không có số hiệu hay ngày ban hành, nên mỗi bản tải về được ghi sha256 và phải theo dõi các lần đính chính của Cục Thống kê.
- **Thôn lấy từ một nguồn thứ hai:** nghị quyết HĐND (tỉnh với các đợt trước 2025, xã với đợt 2026), dạng bảng phụ lục hoặc các khoản đánh số, mỗi thay đổi có ngày hiệu lực, nên thôn đổi tên hai lần vẫn được lần tới tên hiện hành. Trade-off là độ phủ không đều: các nghị quyết này nằm rải rác trên cổng của nhiều tỉnh và xã, có văn bản chỉ là bản scan phải OCR, và chỗ thiếu dữ liệu thì tên thôn được giữ như input, kết quả ghi rõ là chưa chuyển đổi.
- **Pipeline build dữ liệu tách khỏi package:** fetch, extract và parse chạy một lần cho mỗi bản dữ liệu và không được cài cùng thư viện. Package chỉ chứa dữ liệu đã validate, load khi dùng lần đầu chứ không load lúc import.
- **Match đi từ rẻ đến đắt:** exact lookup theo (tỉnh, huyện, xã), rồi (tỉnh, xã), rồi bản bỏ dấu, sau cùng mới fuzzy match, giới hạn trong tỉnh đã xác định. Giới hạn phạm vi giúp chạy nhanh và tránh khớp nhầm tên ở tỉnh khác; trade-off là nếu chưa nhận ra tỉnh thì phải xác định tỉnh trước, bằng fuzzy match trên danh sách tên tỉnh.
- **Địa chỉ theo hệ cũ cần cả huyện cũ:** những tên như `Phường 15` có ở nhiều quận, nên parser giữ lại huyện dù hệ mới không còn cấp này.
- **Dữ liệu có version theo ngày**, hiện là `2026.09.20-r6`, nên một thay đổi đơn vị về sau (như các xã lên phường năm 2026) thành một bản dữ liệu mới, và cùng input với cùng version dữ liệu luôn cho cùng kết quả.

## Kết quả đo

**Dữ liệu** (phiên bản `2026.09.20-r6`, các đơn vị hiện hành ngày 20/9/2026): 34 tỉnh và 3.321 xã, 10.035 xã cũ, 10.565 dòng xã cũ → xã mới, dòng nào cũng có điều, khoản của nghị quyết 2025 (7 quyết định ở chỗ nghị quyết và bảng chuyển đổi khác nhau: 3 quyết định theo nghị quyết, trong đó một quyết định bỏ một dòng của bảng, và 4 quyết định chỉ khác cách viết tên), các xã năm 2019 được nối tới 2025 (trừ 4 xã, chưa tìm được nghị quyết năm 2023 của chúng), và 7.610 thôn: đợt 2021 của tỉnh Nam Định cũ và nghị quyết năm 2026 của 141 xã ở 22 tỉnh, đọc từ cổng thông tin của 3.091 xã ở 33 tỉnh. Chi tiết và các phép kiểm tra ở [data/README.md](data/README.md).

**Độ chính xác** trên 1.800 địa chỉ tự sinh ([eval/](eval/), mỗi loại 150 địa chỉ sinh từ danh mục chính thức; tắt geocoding trực tuyến của các thư viện khác):

| Loại | VnAddr | vietnamadminunits 1.0.4 | onflow-location-platform 1.1.2 |
|---|---:|---:|---:|
| chuẩn | 100,0% | 100,0% | 100,0% |
| không dấu | 98,7% | 98,7% | 98,7% |
| viết tắt (`p.`, `q.`, `tp.`) | 100,0% | 100,0% | 96,7% |
| sai một chữ cái | 95,3% | 3,3% | 3,3% |
| thiếu huyện | 94,7% | 0,0% | 6,0% |
| đảo thứ tự các thành phần | 100,0% | 96,0% | 100,0% |
| không dấu phẩy, có tên đường, viết hoa | 100,0% | 99,8% | 99,3% |
| đã ở hệ 2025 | 96,7% | 0,0% | 0,7% |
| xã đặt dưới huyện không có xã đó (đáp án đúng: không có) | 100,0% | 100,0% | 96,7% |
| **tất cả các loại trên** | **98,7%** | **72,5%** | **72,7%** |
| xã bị chia tách: kết quả là một trong các phần | 100% | 100% | 100% |
| xã bị chia tách: trả đủ mọi phần | 100% | 0% | 0% |

Phần lớn chỗ trượt còn lại là địa chỉ mơ hồ ngay từ cách viết, như `Phường 11, Thành phố Hồ Chí Minh` không có quận, VnAddr trả `ambiguous`. Hai thư viện kia chuyển địa chỉ viết theo hệ cũ, nên điểm thấp ở loại địa chỉ đã ở hệ 2025.

| | VnAddr | vietnamadminunits | onflow-location-platform |
|---|---|---|---|
| Nguồn của mỗi kết quả | nghị quyết, điều, khoản | không có trong kết quả | không có trong kết quả |
| Xã bị chia tách | mọi phần, `ambiguous` | một xã, chọn bằng geocoding trực tuyến khi có tên đường | một xã, chọn bằng geocoding trực tuyến khi có tên đường |
| Thôn | theo từng lần thay đổi | không | không |
| Theo lô | Polars, pandas, DuckDB | pandas | pandas |

**Tốc độ** ([benchmarks/](benchmarks/), một luồng, Intel Core i5-1135G7): khoảng 2.400 địa chỉ mỗi giây khi chuyển từng địa chỉ; batch một triệu dòng lấy từ 1.800 địa chỉ khác nhau chạy 710.000 dòng mỗi giây với Polars và 831.000 với pandas, từ 100.000 địa chỉ khác nhau khoảng 26.000 dòng mỗi giây. Lần gọi đầu đọc dữ liệu mất 0,16 giây.

## Giới hạn

- **Cấp thôn mới có một phần.** Dữ liệu thôn gồm đợt 2021 của tỉnh Nam Định cũ và nghị quyết 2026 của 141 xã ở 22 tỉnh (21/129 xã của Ninh Bình); phần lớn xã chỉ đăng kế hoạch hoặc không đăng gì, nơi chưa có dữ liệu thì tên thôn được giữ như input.
- **Xã bị chia tách cần thôn để phân giải.** Chưa có dữ liệu đường phố hay tọa độ, nên địa chỉ ở xã bị chia mà không có thôn đã biết sẽ trả mọi phần, trạng thái `ambiguous`.
- **Một số tên cần có huyện.** Phường đánh số (`Phường 11`) và tên có ở cả hệ cũ lẫn hệ 2025 trong cùng một tỉnh sẽ là `ambiguous` nếu thiếu huyện.
- **Lỗi gõ được khớp trong phạm vi huyện hoặc tỉnh.** Fuzzy match dùng ngưỡng 83 khi đã biết huyện và 88 trong phạm vi tỉnh: sai một chữ cái được nhận ra ở 95% địa chỉ đánh giá, và tên xã đặt dưới một huyện không có xã đó bị khớp nhầm sang xã khác ở 0,7% một mẫu riêng.
- **Thay đổi sau ngày dữ liệu cần bản mới.** Dữ liệu gồm các thay đổi tới ngày 20/9/2026; nghị quyết về sau (như điều chỉnh địa giới Hà Nội – Phú Thọ, đang ở hồ sơ trình theo Nghị quyết 351/NQ-CP của Chính phủ) sẽ có trong bản dữ liệu sau.

## Mục tiêu

**Sản phẩm**

1. Xây bảng mapping xã cũ → xã mới cho cả 34 tỉnh từ bảng chuyển đổi của Cục Thống kê, mỗi dòng có nghị quyết, điều, khoản nguồn.
2. Xây bảng mapping thôn cũ → thôn mới từ nghị quyết HĐND, đi theo đúng thứ tự từng lần thay đổi, cho mỗi tỉnh có công khai văn bản.
3. Chuyển đổi địa chỉ tự do, kể cả địa chỉ bẩn (không dấu, viết tắt, sai chính tả, thiếu cấp), trả về trạng thái, ứng viên và nguồn.
4. Chuyển đổi theo lô: API vectorized cho Polars và pandas, UDF cho DuckDB (`vn_addr_convert`).
5. CLI để chuyển một địa chỉ hoặc một file CSV.
6. Công bố bộ dữ liệu đánh giá gồm địa chỉ bẩn, cùng accuracy của VnAddr và các thư viện khác trên bộ đó.

**Kỹ thuật**

- Validate dữ liệu: mọi xã mới resolve được sang mã trong Quyết định 19/2025, mọi xã cũ được map ít nhất một lần, tổng cả nước là 3.321. Chỗ thiếu được liệt kê trong coverage report, không bỏ qua. Độ phủ cấp thôn được báo theo từng tỉnh.
- Không raise exception vì input xấu; trả `not_found`.
- Đo throughput: số thao tác mỗi giây cho từng địa chỉ và số dòng mỗi giây cho batch một triệu dòng.
- Giữ phần lõi gọn nhẹ: `rapidfuzz` là dependency bắt buộc duy nhất; Polars, pandas và DuckDB là tùy chọn.

**Ngoài phạm vi**

- Dùng dữ liệu của thư viện khác làm nguồn mapping. Thư viện khác chỉ dùng để cross-check.
- Dùng địa chỉ thật của cá nhân hay công ty trong bộ dữ liệu đánh giá. Bộ dữ liệu được sinh từ địa chỉ chuẩn, hoặc lấy từ nguồn công khai.
- Kiểm tra số nhà hay tên đường có tồn tại hay không.

## Nguyên tắc thiết kế

- **Truy được nguồn mới dùng.** Dòng mapping nào không có văn bản và điều khoản nguồn thì không được đóng gói. Dữ liệu do pipeline sinh ra, không gõ tay.
- **Nói là mơ hồ, không đoán.** Khi một phần xã cũ thuộc về nhiều xã mới và địa chỉ không cho biết thuộc phần nào, kết quả là `ambiguous` kèm mọi ứng viên. Một kết quả sai mà tự tin tệ hơn một câu "chưa chắc" trung thực, vì nó làm hỏng dữ liệu migrate mà không ai hay.
- **Mã là chuỗi.** Mã tỉnh có 2 chữ số, mã xã có 5 chữ số (`01` Hà Nội, `79` TP. Hồ Chí Minh); giữ nguyên số 0 ở đầu.

## Nguồn dữ liệu

| Văn bản | Nội dung | Dùng cho |
|---|---|---|
| Quyết định 19/2025/QĐ-TTg | Danh mục và mã số 34 tỉnh, 3.321 xã | Entity hệ mới |
| Nghị quyết sau 01/7/2025: 237/NQ-UBTVQH16 và 388/NQ-UBTVQH16 (xã lên phường ở Đồng Nai và Bắc Ninh), 30/2026/QH16, 36/2026/QH16 và 39/2026/QH16 (Đồng Nai, Quảng Ninh và Bắc Ninh thành thành phố) | Thay đổi đơn vị của Quyết định 19/2025; mã giữ nguyên | Loại hiện hành của từng entity hệ mới, kèm ngày thay đổi |
| 34 nghị quyết của UBTVQH (hiệu lực 16/06/2025) | Xã cũ nào hợp thành từng xã mới | Điều, khoản của từng dòng cấp xã; đối chiếu |
| Nghị quyết UBTVQH các đợt trước: 2019–2021 (…/NQ-UBTVQH14, 70 văn bản) và 2023–2025 (…/NQ-UBTVQH15, 60 văn bản) | Nhập, đổi tên xã, xã lên phường, điều chỉnh địa giới; nhập, thành lập huyện | Chuỗi từng xã từ 2019 tới 2025, cho địa chỉ ghi trước đợt sắp xếp 2025 |
| Bảng chuyển đổi ĐVHC mới - cũ (Cục Thống kê, danhmuchanhchinh.nso.gov.vn) | Xã cũ (tên, mã, huyện) → xã mới, nhập toàn bộ hay một phần | Mapping cấp xã và danh mục xã cũ |
| Nghị quyết 202/2025/QH15 | Sắp xếp cấp tỉnh (63 → 34) | Chưa đọc: mapping cấp tỉnh lấy từ bảng chuyển đổi |
| Công văn 1027/CTK-CSCL (Cục Thống kê) | Danh sách chính thức và đính chính tên, mã | Không áp: ký trước Quyết định 19/2025 (30/6/2025), danh mục được đọc nguyên như quyết định |
| Quyết định 124/2004/QĐ-TTg và các bản cập nhật | Danh mục cũ (63 tỉnh, 3 cấp) | Chưa tìm được bản máy đọc được; danh mục xã cũ lấy từ bảng chuyển đổi |
| Nghị quyết HĐND về thôn, tổ dân phố: HĐND tỉnh với các đợt trước 2025 (ví dụ 63/2021/NQ-HĐND của Nam Định), HĐND xã với đợt 2026 | Thôn nào được sáp nhập, đổi tên, và từ khi nào | Mapping cấp thôn |

Văn bản pháp luật và các bảng của Cục Thống kê là dữ liệu công. Dữ liệu được đối chiếu với dữ liệu của [vietnamadminunits](https://github.com/tranngocminhhieu/vietnamadminunits) (MIT), độ chính xác được so với vietnamadminunits và [onflow-location-platform](https://pypi.org/project/onflow-location-platform/) (MIT); cả hai không phải nguồn của mapping. Code phát hành theo giấy phép MIT ([LICENSE](LICENSE)).

## Công nghệ

Python · rapidfuzz · Polars · pandas · DuckDB · pdfplumber · Beautiful Soup · uv · hatchling

| Vai trò | Thư viện | Bắt buộc |
|---|---|---|
| Fuzzy match | rapidfuzz | có |
| Chuyển đổi theo lô | Polars, pandas | tùy chọn |
| Chuyển đổi bằng SQL | DuckDB | tùy chọn |
| Extract text (chỉ trong pipeline) | pdfplumber, Beautiful Soup | không cài cùng package |
