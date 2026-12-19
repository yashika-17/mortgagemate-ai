# Synthetic robustness report

All documents here are SYNTHETIC (fake people, fake numbers) and were damaged by `app/degrade.py` with a fixed seed. Real photographs will behave differently: see the known limitations in the README.

Generated 2026-12-20. 99 documents.

## Overall

| Correct | Flagged for review | Unreadable | Confident but wrong |
|---:|---:|---:|---:|
| 45 | 26 | 28 | **0** |

## By kind of damage

| Group | Documents | Correct | Flagged | Unreadable | Confident but wrong |
|---|---:|---:|---:|---:|---:|
| Undamaged | 2 | 2 | 0 | 0 | 0 |
| Mild damage | 20 | 20 | 0 | 0 | 0 |
| Moderate damage | 20 | 7 | 13 | 0 | 0 |
| Severe damage | 20 | 0 | 8 | 12 | 0 |
| Turned pages (90/180/270 degrees, and EXIF rotation) | 12 | 12 | 0 | 0 | 0 |
| Broken files | 22 | 4 | 2 | 16 | 0 |
| Wrong document type | 3 | 0 | 3 | 0 | 0 |

## Every case

| Case | Result | Verdict | First reason |
|---|---|---|---|
| `pay_stub/clean` | correct | OK |  |
| `pay_stub/blur/mild` | correct | OK |  |
| `pay_stub/blur/moderate` | flagged | NEEDS_REVIEW | image too blurry, please re-photograph in good light and hold the camera steady |
| `pay_stub/blur/severe` | unreadable | UNREADABLE | image too blurry, please re-photograph in good light and hold the camera steady |
| `pay_stub/rotation/mild` | correct | OK |  |
| `pay_stub/rotation/moderate` | correct | OK |  |
| `pay_stub/rotation/severe` | unreadable | UNREADABLE | the text could not be read from this image; please re-scan or re-photograph it |
| `pay_stub/perspective/mild` | correct | OK |  |
| `pay_stub/perspective/moderate` | correct | OK |  |
| `pay_stub/perspective/severe` | flagged | NEEDS_REVIEW | page is tilted about 13 degrees, please re-scan it straight |
| `pay_stub/noise/mild` | correct | OK |  |
| `pay_stub/noise/moderate` | flagged | NEEDS_REVIEW | some numbers were hard to read; please check every amount against the original |
| `pay_stub/noise/severe` | unreadable | UNREADABLE | image is grainy, please re-scan or re-photograph in better light |
| `pay_stub/jpeg/mild` | correct | OK |  |
| `pay_stub/jpeg/moderate` | correct | OK |  |
| `pay_stub/jpeg/severe` | flagged | NEEDS_REVIEW | image is heavily compressed (blocky), please send the original file instead of a forwarded or screenshot copy |
| `pay_stub/low_resolution/mild` | correct | OK |  |
| `pay_stub/low_resolution/moderate` | flagged | NEEDS_REVIEW | image resolution is low (470x665), please scan at 200 dpi or higher |
| `pay_stub/low_resolution/severe` | unreadable | UNREADABLE | image resolution too low (200x283), please scan at 200 dpi or higher |
| `pay_stub/shadow/mild` | correct | OK |  |
| `pay_stub/shadow/moderate` | flagged | NEEDS_REVIEW | the edges of the page may be cut off, please make sure the whole page is in the picture |
| `pay_stub/shadow/severe` | flagged | NEEDS_REVIEW | the edges of the page may be cut off, please make sure the whole page is in the picture |
| `pay_stub/glare/mild` | correct | OK |  |
| `pay_stub/glare/moderate` | correct | OK |  |
| `pay_stub/glare/severe` | flagged | NEEDS_REVIEW | some numbers were hard to read; please check every amount against the original |
| `pay_stub/cropping/mild` | correct | OK |  |
| `pay_stub/cropping/moderate` | flagged | NEEDS_REVIEW | the edges of the page may be cut off, please make sure the whole page is in the picture |
| `pay_stub/cropping/severe` | unreadable | UNREADABLE | the page looks blank; please upload the page that has the content |
| `pay_stub/fax/mild` | correct | OK |  |
| `pay_stub/fax/moderate` | flagged | NEEDS_REVIEW | image resolution is low (620x878), please scan at 200 dpi or higher |
| `pay_stub/fax/severe` | unreadable | UNREADABLE | image resolution is low (372x526), please scan at 200 dpi or higher |
| `pay_stub/turned-90` | correct | OK |  |
| `pay_stub/exif-90` | correct | OK |  |
| `pay_stub/turned-180` | correct | OK |  |
| `pay_stub/exif-180` | correct | OK |  |
| `pay_stub/turned-270` | correct | OK |  |
| `pay_stub/exif-270` | correct | OK |  |
| `pay_stub/broken/zero_byte_pdf` | unreadable | UNREADABLE | the file is empty; please upload it again |
| `pay_stub/broken/zero_byte_png` | unreadable | UNREADABLE | the file is empty; please upload it again |
| `pay_stub/broken/truncated_pdf` | flagged | NEEDS_REVIEW | document type matches but the evidence is weak |
| `pay_stub/broken/truncated_png` | unreadable | UNREADABLE | the file could not be opened as a picture; please upload a PDF, PNG or JPEG |
| `pay_stub/broken/garbage_with_pdf_header` | unreadable | UNREADABLE | the file could not be opened (it may be damaged or not a real PDF, PNG or JPEG); please upload it again |
| `pay_stub/broken/random_bytes` | unreadable | UNREADABLE | the file could not be opened (it may be damaged or not a real PDF, PNG or JPEG); please upload it again |
| `pay_stub/broken/password_protected_pdf` | unreadable | UNREADABLE | the PDF is password protected; please upload an unlocked copy |
| `pay_stub/broken/blank_pdf_page` | unreadable | UNREADABLE | the page looks blank; please upload the page that has the content |
| `pay_stub/broken/blank_png_page` | unreadable | UNREADABLE | the page looks blank; please upload the page that has the content |
| `pay_stub/broken/png_labelled_as_pdf` | correct | OK |  |
| `pay_stub/broken/pdf_labelled_as_png` | correct | OK |  |
| `bank_statement/clean` | correct | OK |  |
| `bank_statement/blur/mild` | correct | OK |  |
| `bank_statement/blur/moderate` | flagged | NEEDS_REVIEW | image too blurry, please re-photograph in good light and hold the camera steady |
| `bank_statement/blur/severe` | unreadable | UNREADABLE | image too blurry, please re-photograph in good light and hold the camera steady |
| `bank_statement/rotation/mild` | correct | OK |  |
| `bank_statement/rotation/moderate` | correct | OK |  |
| `bank_statement/rotation/severe` | unreadable | UNREADABLE | page is tilted about 13 degrees, please re-scan it straight |
| `bank_statement/perspective/mild` | correct | OK |  |
| `bank_statement/perspective/moderate` | correct | OK |  |
| `bank_statement/perspective/severe` | flagged | NEEDS_REVIEW | page is tilted about 14 degrees, please re-scan it straight |
| `bank_statement/noise/mild` | correct | OK |  |
| `bank_statement/noise/moderate` | flagged | NEEDS_REVIEW | two readings of this page gave different numbers; please check every amount against the original |
| `bank_statement/noise/severe` | unreadable | UNREADABLE | image is grainy, please re-scan or re-photograph in better light |
| `bank_statement/jpeg/mild` | correct | OK |  |
| `bank_statement/jpeg/moderate` | correct | OK |  |
| `bank_statement/jpeg/severe` | flagged | NEEDS_REVIEW | image is heavily compressed (blocky), please send the original file instead of a forwarded or screenshot copy |
| `bank_statement/low_resolution/mild` | correct | OK |  |
| `bank_statement/low_resolution/moderate` | flagged | NEEDS_REVIEW | image resolution is low (470x665), please scan at 200 dpi or higher |
| `bank_statement/low_resolution/severe` | unreadable | UNREADABLE | image resolution too low (200x283), please scan at 200 dpi or higher |
| `bank_statement/shadow/mild` | correct | OK |  |
| `bank_statement/shadow/moderate` | flagged | NEEDS_REVIEW | the edges of the page may be cut off, please make sure the whole page is in the picture |
| `bank_statement/shadow/severe` | flagged | NEEDS_REVIEW | the edges of the page may be cut off, please make sure the whole page is in the picture |
| `bank_statement/glare/mild` | correct | OK |  |
| `bank_statement/glare/moderate` | flagged | NEEDS_REVIEW | two readings of this page gave different numbers; please check every amount against the original |
| `bank_statement/glare/severe` | flagged | NEEDS_REVIEW | the scan looks incomplete: no 'beginning balance' line with an amount was found (part of the page may be cut off, faded or misread); please check the original |
| `bank_statement/cropping/mild` | correct | OK |  |
| `bank_statement/cropping/moderate` | flagged | NEEDS_REVIEW | the edges of the page may be cut off, please make sure the whole page is in the picture |
| `bank_statement/cropping/severe` | unreadable | UNREADABLE | the page looks blank; please upload the page that has the content |
| `bank_statement/fax/mild` | correct | OK |  |
| `bank_statement/fax/moderate` | flagged | NEEDS_REVIEW | image resolution is low (620x878), please scan at 200 dpi or higher |
| `bank_statement/fax/severe` | unreadable | UNREADABLE | image resolution is low (372x526), please scan at 200 dpi or higher |
| `bank_statement/turned-90` | correct | OK |  |
| `bank_statement/exif-90` | correct | OK |  |
| `bank_statement/turned-180` | correct | OK |  |
| `bank_statement/exif-180` | correct | OK |  |
| `bank_statement/turned-270` | correct | OK |  |
| `bank_statement/exif-270` | correct | OK |  |
| `bank_statement/broken/zero_byte_pdf` | unreadable | UNREADABLE | the file is empty; please upload it again |
| `bank_statement/broken/zero_byte_png` | unreadable | UNREADABLE | the file is empty; please upload it again |
| `bank_statement/broken/truncated_pdf` | flagged | NEEDS_REVIEW | document type could not be determined from its text |
| `bank_statement/broken/truncated_png` | unreadable | UNREADABLE | the file could not be opened as a picture; please upload a PDF, PNG or JPEG |
| `bank_statement/broken/garbage_with_pdf_header` | unreadable | UNREADABLE | the file could not be opened (it may be damaged or not a real PDF, PNG or JPEG); please upload it again |
| `bank_statement/broken/random_bytes` | unreadable | UNREADABLE | the file could not be opened (it may be damaged or not a real PDF, PNG or JPEG); please upload it again |
| `bank_statement/broken/password_protected_pdf` | unreadable | UNREADABLE | the PDF is password protected; please upload an unlocked copy |
| `bank_statement/broken/blank_pdf_page` | unreadable | UNREADABLE | the page looks blank; please upload the page that has the content |
| `bank_statement/broken/blank_png_page` | unreadable | UNREADABLE | the page looks blank; please upload the page that has the content |
| `bank_statement/broken/png_labelled_as_pdf` | correct | OK |  |
| `bank_statement/broken/pdf_labelled_as_png` | correct | OK |  |
| `pay_stub/uploaded-as-bank_statement` | flagged | NEEDS_REVIEW | uploaded as bank_statement but the text looks like pay_stub |
| `bank_statement/uploaded-as-pay_stub` | flagged | NEEDS_REVIEW | uploaded as pay_stub but the text looks like bank_statement |
| `w2/uploaded-as-pay_stub` | flagged | NEEDS_REVIEW | uploaded as pay_stub but the text looks like w2 |
