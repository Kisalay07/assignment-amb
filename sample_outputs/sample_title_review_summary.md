# Title Review Summary

**Matter ID:** demo-title  
**Draft type:** title_review_summary  
**Generated:** 2025-07-04  
**Extraction method:** groq+regex  
**Learned operator rules applied:** 2

---

## Executive Summary

The source documents relate to a sale deed between Ramesh Kumar (seller) and Priya Sharma (purchaser) for residential property in Bengaluru, Karnataka. [D1:p1:c001] Consideration of Rs. 48,00,000 (Rupees Forty-Eight Lakhs) was agreed, with registration recorded at Sub-Registrar Office, Whitefield. [D1:p2:c004] Chain of title and encumbrance status require further verification before the title can be considered clear.

---

## Parties Involved

| Role | Name | Citation |
|------|------|----------|
| Seller / Vendor | Ramesh Kumar S/o Late Gopal Kumar | [D1:p1:c001] |
| Purchaser / Buyer | Priya Sharma W/o Anand Sharma | [D1:p1:c002] |

---

## Key Facts From Evidence

- The sale deed is dated 14th March 2023 and pertains to Plot No. 47, Whitefield Layout, Bengaluru — 560066. [D1:p1:c001]
- Total sale consideration: Rs. 48,00,000. Advance paid: Rs. 5,00,000 on 02-Jan-2023; balance paid at registration. [D1:p2:c004]
- Document registered at Sub-Registrar Office, Whitefield on 14-03-2023 under Doc. No. WF/2023/1847. [D1:p2:c005]
- Property is described as a residential plot measuring 1,200 sq ft with north-south facing. [D1:p3:c007]
- Seller declared property free of encumbrances at execution; however, no encumbrance certificate was attached. [D1:p3:c008] [Needs operator review]

---

## Issues / Risks / Unclear Points

- **Missing encumbrance certificate:** Seller's declaration is self-reported. An EC from the Sub-Registrar covering at least 15 years should be obtained before relying on this. [D1:p3:c008]
- **Mutation status not confirmed:** No Khata or mutation records were found in the provided documents. [Needs source review]
- **OCR quality — page 4:** Page 4 extracted via OCR with 54% average confidence. Schedule-B description may contain garbled text; verify against original. [D1:p4:c009] [LOW-CONFIDENCE]
- **Chain of title:** Only one prior deed was referenced. A 30-year title search is recommended.

---

## Recommended Next Steps

1. Obtain Encumbrance Certificate (EC) for the property for last 15–30 years from Sub-Registrar.
2. Collect Khata/mutation records from BBMP confirming Priya Sharma as current owner.
3. Verify Schedule-B property description against original registered document (OCR confidence was low on page 4).
4. Confirm tax paid receipts are available and up to date.
5. Request seller's title documents going back at least one prior transaction.

---

## Evidence Map

| Citation | Document | Page | Method | Confidence | Excerpt |
|----------|----------|------|--------|------------|---------|
| [D1:p1:c001] | title_deed_messy.txt | 1 | digital_text | n/a | "This Sale Deed is made and executed on 14th day of March 2023 between Ramesh Kumar…" |
| [D1:p1:c002] | title_deed_messy.txt | 1 | digital_text | n/a | "…in favour of Priya Sharma W/o Anand Sharma, hereinafter called the Purchaser…" |
| [D1:p2:c004] | title_deed_messy.txt | 2 | digital_text | n/a | "Total sale consideration Rs. 48,00,000. Advance of Rs. 5,00,000 paid on 02-Jan-2023…" |
| [D1:p2:c005] | title_deed_messy.txt | 2 | digital_text | n/a | "Registered at Sub-Registrar Office, Whitefield. Doc. No. WF/2023/1847." |
| [D1:p3:c007] | title_deed_messy.txt | 3 | digital_text | n/a | "Residential plot measuring 1,200 sq ft, north-south facing, Plot No. 47…" |
| [D1:p3:c008] | title_deed_messy.txt | 3 | digital_text | n/a | "Vendor declares the property is free from encumbrances, charges and liens…" |
| [D1:p4:c009] | title_deed_messy.txt | 4 | ocr | 54.3% | "[UNCLEAR] Schedule B — boundaries: [UNCLEAR] east side road width [UNCLEAR]…" |

---

> **Disclaimer:** This is a grounded first-pass internal draft produced from the provided source documents. It is not legal advice. All facts must be verified against original documents by a qualified operator before any decision is made.
