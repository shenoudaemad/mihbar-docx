| المستند | محبرة: كلمات مطابقة (F1) | محبرة: ترتيب | محبرة: حروف | LibreOffice: F1 | LibreOffice: ترتيب | LibreOffice: حروف |
|---|---:|---:|---:|---:|---:|---:|
| 01_paragraph | **100.0%** | **100.0%** | 100.0% | 40.5% | 49.2% | 100.0% |
| 02_mixed | **100.0%** | **87.1%** | 90.8% | 77.0% | 79.0% | 98.5% |
| 03_numbers | **97.4%** | **93.0%** | 96.4% | 95.7% | 89.5% | 94.2% |
| 04_tashkeel | **10.2%** | **10.3%** | 53.3% | 12.1% | 10.3% | 49.2% |
| 05_table | **100.0%** | **100.0%** | 100.0% | 100.0% | 100.0% | 100.0% |
| 06_list | **97.5%** | **100.0%** | 99.5% | 97.5% | 100.0% | 99.5% |
| 07_multi | **100.0%** | **100.0%** | 100.0% | 66.3% | 74.7% | 100.0% |
| 08_punctuation | **100.0%** | **100.0%** | 100.0% | 100.0% | 100.0% | 100.0% |
| 09_wrap | **100.0%** | **100.0%** | 100.0% | 58.0% | 66.7% | 100.0% |
| 10_report | **100.0%** | **100.0%** | 100.0% | 100.0% | 98.7% | 99.5% |
| **المتوسط** | **90.5%** | **89.0%** | **94.0%** | **74.7%** | **76.8%** | **94.1%** |

| المستند | كلمات المرجع | محبرة: صفحات / زمن | LibreOffice: صفحات / زمن | ملاحظة |
|---|---:|---:|---:|---|
| 01_paragraph | 63 | 1 / 244 ms | 1 / 1224 ms | LibreOffice splits most words in its text layer (`العربي ة`, `أص عب`). |
| 02_mixed | 62 | 1 / 251 ms | 1 / 1226 ms | poppler reads the Latin-heavy line left-to-right, so its words come back reversed. |
| 03_numbers | 57 | 1 / 189 ms | 1 / 1172 ms | the space-separated phone number has its groups reversed by UAX#9 in both engines. |
| 04_tashkeel | 29 | 1 / 170 ms | 1 / 1108 ms | poppler shreds vocalized text into mark fragments in both engines. |
| 05_table | 35 | 1 / 215 ms | 1 / 1196 ms | identical in both. |
| 06_list | 59 | 1 / 270 ms | 1 / 1221 ms | identical in both; list markers are stripped before scoring. |
| 07_multi | 75 | 1 / 263 ms | 1 / 1231 ms | LibreOffice splits words in the bold runs. |
| 08_punctuation | 35 | 1 / 250 ms | 1 / 1216 ms | identical in both. |
| 09_wrap | 102 | 1 / 233 ms | 1 / 1168 ms | LibreOffice splits words on almost every line. |
| 10_report | 78 | 1 / 236 ms | 1 / 1150 ms | identical in both. |
