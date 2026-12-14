# Coverage

Written by `pipeline.validate` from the tables in `data/interim/parsed/`.

## Checks

| Check | Problems | Recorded for review | Open |
|---|---:|---:|---:|
| units | 0 | 0 | 0 |
| totals | 0 | 0 | 0 |
| new communes | 5 | 5 | 0 |
| old communes | 1 | 1 | 0 |
| history | 0 | 0 | 0 |

## Problems

| Check | Province | Item | Detail | Status |
|---|---|---|---|---|
| new communes | 31 | Bạch Long Vĩ | 11948 has no row in the crosswalk | recorded |
| new communes | 44 | Cồn Cỏ | 19742 has no row in the crosswalk | recorded |
| new communes | 48 | Hoàng Sa | 20333 has no row in the crosswalk | recorded |
| new communes | 51 | Lý Sơn | 21548 has no row in the crosswalk | recorded |
| new communes | 79 | Côn Đảo | 26732 has no row in the crosswalk | recorded |
| old communes | 42 | 18796 Xã Kỳ Lợi | moved whole and also elsewhere: Phường Sông Trí (part); Phường Vũng Áng (full); Phường Hoành Sơn (part) | recorded |

## Accepted discrepancies

Reviewed in `pipeline/accepted_discrepancies.csv`.

| Scope | Check | Computed | Stated | Reason |
|---|---|---:|---:|---|
| thai-nguyen-2020 | province_total | 177 | 178 | Tổng số xã cấp tỉnh lệch 1 so với câu tổng kết của nghị quyết: chưa tìm được nghị quyết 469/NQ-UBTVQH15 (thành lập thành phố Phổ Yên, 2022). Không có trên Công báo (dải id 29000-45600 đã quét đủ) và trên vanban.chinhphu.vn. Đã duyệt và chấp nhận ngày 27/11/2026. |
| binh-duong | not_followed | 4 | 0 | 4 xã của thị xã Tân Uyên (Hội Nghĩa, Phú Chánh, Tân Vĩnh Hiệp, Vĩnh Tân) chưa nối được tới 2025: chưa tìm được nghị quyết 725/NQ-UBTVQH15 (thành lập thành phố Tân Uyên, 2023), văn bản đổi các xã này thành phường. Không có trên Công báo (dải id 29000-45600 đã quét đủ), trên vanban.chinhphu.vn và trên cổng thông tin của tỉnh. Đã duyệt và chấp nhận ngày 27/11/2026. |
| bac-giang-2020 | district_count huyện Yên Dũng | 0 | 18 | Số xã theo huyện lệch vì huyện đã được sắp xếp lại về sau: huyện Yên Dũng nhập vào thành phố Bắc Giang (1191/NQ-UBTVQH15, Điều 1, khoản 1). Số xã được đếm theo huyện ở trạng thái sau, nên không so được theo từng huyện; tổng cấp tỉnh khớp (209/209). Đã duyệt ngày 14/12/2026. |
| cao-bang-2020 | district_count huyện Phục Hòa | 0 | 7 | Số xã theo huyện lệch vì huyện đã được sắp xếp lại về sau: huyện Phục Hòa, huyện Quảng Uyên và xã Quốc Toản (huyện Trà Lĩnh) lập huyện Quảng Hòa; phần còn lại của huyện Trà Lĩnh nhập vào huyện Trùng Khánh (897/NQ-UBTVQH14, Điều 1, khoản 1 và 2). Số xã được đếm theo huyện ở trạng thái sau, nên không so được theo từng huyện; tổng cấp tỉnh khớp (161/161). Đã duyệt ngày 14/12/2026. |
| cao-bang-2020 | district_count huyện Quảng Uyên | 0 | 11 | Số xã theo huyện lệch vì huyện đã được sắp xếp lại về sau: huyện Phục Hòa, huyện Quảng Uyên và xã Quốc Toản (huyện Trà Lĩnh) lập huyện Quảng Hòa; phần còn lại của huyện Trà Lĩnh nhập vào huyện Trùng Khánh (897/NQ-UBTVQH14, Điều 1, khoản 1 và 2). Số xã được đếm theo huyện ở trạng thái sau, nên không so được theo từng huyện; tổng cấp tỉnh khớp (161/161). Đã duyệt ngày 14/12/2026. |
| cao-bang-2020 | district_count huyện Trà Lĩnh | 0 | 8 | Số xã theo huyện lệch vì huyện đã được sắp xếp lại về sau: huyện Phục Hòa, huyện Quảng Uyên và xã Quốc Toản (huyện Trà Lĩnh) lập huyện Quảng Hòa; phần còn lại của huyện Trà Lĩnh nhập vào huyện Trùng Khánh (897/NQ-UBTVQH14, Điều 1, khoản 1 và 2). Số xã được đếm theo huyện ở trạng thái sau, nên không so được theo từng huyện; tổng cấp tỉnh khớp (161/161). Đã duyệt ngày 14/12/2026. |
| cao-bang-2020 | district_count huyện Trùng Khánh | 21 | 14 | Số xã theo huyện lệch vì huyện đã được sắp xếp lại về sau: huyện Phục Hòa, huyện Quảng Uyên và xã Quốc Toản (huyện Trà Lĩnh) lập huyện Quảng Hòa; phần còn lại của huyện Trà Lĩnh nhập vào huyện Trùng Khánh (897/NQ-UBTVQH14, Điều 1, khoản 1 và 2). Số xã được đếm theo huyện ở trạng thái sau, nên không so được theo từng huyện; tổng cấp tỉnh khớp (161/161). Đã duyệt ngày 14/12/2026. |
| ha-tinh-2020 | district_count huyện Thạch Hà | 33 | 22 | Số xã theo huyện lệch vì huyện đã được sắp xếp lại về sau: xã Hộ Độ (huyện Lộc Hà) nhập vào thành phố Hà Tĩnh, phần còn lại của huyện Lộc Hà nhập vào huyện Thạch Hà (1283/NQ-UBTVQH15, Điều 1, khoản 1 và 2). Số xã được đếm theo huyện ở trạng thái sau, nên không so được theo từng huyện; tổng cấp tỉnh khớp (216/216). Đã duyệt ngày 14/12/2026. |
| ha-tinh-2020 | district_count huyện Lộc Hà | 1 | 12 | Số xã theo huyện lệch vì huyện đã được sắp xếp lại về sau: xã Hộ Độ (huyện Lộc Hà) nhập vào thành phố Hà Tĩnh, phần còn lại của huyện Lộc Hà nhập vào huyện Thạch Hà (1283/NQ-UBTVQH15, Điều 1, khoản 1 và 2). Số xã được đếm theo huyện ở trạng thái sau, nên không so được theo từng huyện; tổng cấp tỉnh khớp (216/216). Đã duyệt ngày 14/12/2026. |
| lam-dong-2020 | district_count huyện Cát Tiên | 0 | 9 | Số xã theo huyện lệch vì huyện đã được sắp xếp lại về sau: huyện Cát Tiên, huyện Đạ Tẻh và huyện Đạ Huoai nhập thành huyện Đạ Huoai (1245/NQ-UBTVQH15, Điều 1, khoản 1). Số xã được đếm theo huyện ở trạng thái sau, nên không so được theo từng huyện; tổng cấp tỉnh khớp (142/142). Đã duyệt ngày 14/12/2026. |
| lam-dong-2020 | district_count huyện Đạ Tẻh | 0 | 9 | Số xã theo huyện lệch vì huyện đã được sắp xếp lại về sau: huyện Cát Tiên, huyện Đạ Tẻh và huyện Đạ Huoai nhập thành huyện Đạ Huoai (1245/NQ-UBTVQH15, Điều 1, khoản 1). Số xã được đếm theo huyện ở trạng thái sau, nên không so được theo từng huyện; tổng cấp tỉnh khớp (142/142). Đã duyệt ngày 14/12/2026. |
| lam-dong-2020 | district_count huyện Đạ Huoai | 27 | 9 | Số xã theo huyện lệch vì huyện đã được sắp xếp lại về sau: huyện Cát Tiên, huyện Đạ Tẻh và huyện Đạ Huoai nhập thành huyện Đạ Huoai (1245/NQ-UBTVQH15, Điều 1, khoản 1). Số xã được đếm theo huyện ở trạng thái sau, nên không so được theo từng huyện; tổng cấp tỉnh khớp (142/142). Đã duyệt ngày 14/12/2026. |
| quang-nam-2020 | district_count huyện Quế Sơn | 19 | 13 | Số xã theo huyện lệch vì huyện đã được sắp xếp lại về sau: huyện Nông Sơn nhập vào huyện Quế Sơn (1241/NQ-UBTVQH15, Điều 1, khoản 1). Số xã được đếm theo huyện ở trạng thái sau, nên không so được theo từng huyện; tổng cấp tỉnh khớp (241/241). Đã duyệt ngày 14/12/2026. |
| quang-nam-2020 | district_count huyện Nông Sơn | 0 | 6 | Số xã theo huyện lệch vì huyện đã được sắp xếp lại về sau: huyện Nông Sơn nhập vào huyện Quế Sơn (1241/NQ-UBTVQH15, Điều 1, khoản 1). Số xã được đếm theo huyện ở trạng thái sau, nên không so được theo từng huyện; tổng cấp tỉnh khớp (241/241). Đã duyệt ngày 14/12/2026. |
| thanh-hoa-2020 | district_count thành phố Thanh Hóa | 48 | 34 | Số xã theo huyện lệch vì huyện đã được sắp xếp lại về sau: huyện Đông Sơn nhập vào thành phố Thanh Hóa (1238/NQ-UBTVQH15, Điều 1, khoản 1). Số xã được đếm theo huyện ở trạng thái sau, nên không so được theo từng huyện; tổng cấp tỉnh khớp (559/559). Đã duyệt ngày 14/12/2026. |
| thanh-hoa-2020 | district_count huyện Đông Sơn | 0 | 14 | Số xã theo huyện lệch vì huyện đã được sắp xếp lại về sau: huyện Đông Sơn nhập vào thành phố Thanh Hóa (1238/NQ-UBTVQH15, Điều 1, khoản 1). Số xã được đếm theo huyện ở trạng thái sau, nên không so được theo từng huyện; tổng cấp tỉnh khớp (559/559). Đã duyệt ngày 14/12/2026. |
| thua-thien-hue-2020 | district_count huyện Phú Lộc | 27 | 17 | Số xã theo huyện lệch vì huyện đã được sắp xếp lại về sau: huyện Nam Đông nhập vào huyện Phú Lộc (1314/NQ-UBTVQH15, Điều 3, khoản 1). Số xã được đếm theo huyện ở trạng thái sau, nên không so được theo từng huyện; tổng cấp tỉnh khớp (141/141). Đã duyệt ngày 14/12/2026. |
| thua-thien-hue-2020 | district_count huyện Nam Đông | 0 | 10 | Số xã theo huyện lệch vì huyện đã được sắp xếp lại về sau: huyện Nam Đông nhập vào huyện Phú Lộc (1314/NQ-UBTVQH15, Điều 3, khoản 1). Số xã được đếm theo huyện ở trạng thái sau, nên không so được theo từng huyện; tổng cấp tỉnh khớp (141/141). Đã duyệt ngày 14/12/2026. |

## By province

Communes: in `ward_new.csv`, and as stated by the 2025 resolution. Reached: communes with a row in the crosswalk. Old communes: codes of the crosswalk moved into the province. Communes of 2019: rows of `commune_history.csv` ending in the province.

| Code | Province | Communes | Stated | Reached | Old communes | Communes of 2019 | Villages |
|---|---|---:|---:|---:|---:|---:|---|
| 01 | Hà Nội | 126 | 126 | 126 | 526 | 583 | 2026 round: 5 communes with a resolution, 5 more with a plan or another document only |
| 04 | Cao Bằng | 56 | 56 | 56 | 161 | 210 | 2026 round: 6 communes with a resolution, 1 more with a plan or another document only |
| 08 | Tuyên Quang | 124 | 124 | 124 | 330 | 336 | none |
| 11 | Điện Biên | 45 | 45 | 45 | 129 | 131 | 2026 round: 1 communes with a resolution, 0 more with a plan or another document only |
| 12 | Lai Châu | 38 | 38 | 38 | 106 | 107 | none |
| 14 | Sơn La | 75 | 75 | 75 | 200 | 203 | 2026 round: 4 communes with a resolution, 0 more with a plan or another document only |
| 15 | Lào Cai | 99 | 99 | 99 | 319 | 341 | none |
| 19 | Thái Nguyên | 92 | 92 | 92 | 280 | 301 | 2026 round: 13 communes with a resolution, 4 more with a plan or another document only |
| 20 | Lạng Sơn | 65 | 65 | 65 | 194 | 223 | 2026 round: 12 communes with a resolution, 0 more with a plan or another document only |
| 22 | Quảng Ninh | 54 | 54 | 54 | 171 | 185 | none |
| 24 | Bắc Ninh | 99 | 99 | 99 | 313 | 354 | none |
| 25 | Phú Thọ | 148 | 148 | 148 | 479 | 623 | 2026 round: 0 communes with a resolution, 2 more with a plan or another document only |
| 31 | Hải Phòng | 114 | 114 | 113 | 374 | 487 | 2026 round: 31 communes with a resolution, 27 more with a plan or another document only |
| 33 | Hưng Yên | 104 | 104 | 104 | 381 | 447 | 2026 round: 5 communes with a resolution, 24 more with a plan or another document only |
| 37 | Ninh Bình | 129 | 129 | 129 | 399 | 490 | 2021 round (Nam Định): 195 old communes of 10 districts; 2026 round: 21 communes with a resolution, 12 more with a plan or another document only |
| 38 | Thanh Hóa | 166 | 166 | 166 | 547 | 636 | 2026 round: 9 communes with a resolution, 5 more with a plan or another document only |
| 40 | Nghệ An | 130 | 130 | 130 | 412 | 480 | 2026 round: 1 communes with a resolution, 0 more with a plan or another document only |
| 42 | Hà Tĩnh | 69 | 69 | 69 | 209 | 264 | 2026 round: 3 communes with a resolution, 7 more with a plan or another document only |
| 44 | Quảng Trị | 78 | 78 | 77 | 264 | 300 | 2026 round: 1 communes with a resolution, 0 more with a plan or another document only |
| 46 | Huế | 40 | 40 | 40 | 133 | 153 | none |
| 48 | Đà Nẵng | 94 | 94 | 93 | 280 | 301 | 2026 round: 1 communes with a resolution, 0 more with a plan or another document only |
| 51 | Quảng Ngãi | 96 | 96 | 95 | 272 | 283 | 2026 round: 5 communes with a resolution, 3 more with a plan or another document only |
| 52 | Gia Lai | 135 | 135 | 135 | 373 | 381 | 2026 round: 5 communes with a resolution, 1 more with a plan or another document only |
| 56 | Khánh Hòa | 65 | 65 | 65 | 194 | 205 | none |
| 66 | Đắk Lắk | 102 | 102 | 102 | 286 | 296 | 2026 round: 1 communes with a resolution, 1 more with a plan or another document only |
| 68 | Lâm Đồng | 124 | 124 | 124 | 329 | 344 | 2026 round: 1 communes with a resolution, 1 more with a plan or another document only |
| 75 | Đồng Nai | 95 | 95 | 95 | 270 | 281 | none |
| 79 | Hồ Chí Minh | 168 | 168 | 167 | 441 | 495 | none |
| 80 | Tây Ninh | 96 | 96 | 96 | 280 | 286 | 2026 round: 2 communes with a resolution, 2 more with a plan or another document only |
| 82 | Đồng Tháp | 102 | 102 | 102 | 305 | 314 | none |
| 86 | Vĩnh Long | 124 | 124 | 124 | 354 | 378 | none |
| 91 | An Giang | 102 | 102 | 102 | 298 | 300 | 2026 round: 4 communes with a resolution, 2 more with a plan or another document only |
| 92 | Cần Thơ | 103 | 103 | 103 | 263 | 267 | 2026 round: 9 communes with a resolution, 77 more with a plan or another document only |
| 96 | Cà Mau | 64 | 64 | 64 | 164 | 162 | 2026 round: 1 communes with a resolution, 0 more with a plan or another document only |
