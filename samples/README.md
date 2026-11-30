# Sample documents

Synthetic invoices and ID cards for the demo and the tests. Every dealer, person, car and number is made up, and each document is marked as a sample.

In mock mode (`AI_MODE=mock`) the AI service recognises these files by their hash and returns stored answers from `ai_service/mock/extract_answers.json`. Any other file reads as blank, so the customer types the details in.

To change them, edit and run `scripts/make_samples.py`. It rewrites the files and the mock answers together.

| File | What it's for |
|---|---|
| `invoice_clean.jpg` | Clean invoice for Rahul Verma, Velora Hatch 1.2 VX. Matches id_clean.jpg |
| `invoice_clean.pdf` | The same invoice as a one-page PDF |
| `invoice_blurry.jpg` | Blurry invoice: price and chassis number unreadable (UNREADABLE_FIELD) |
| `invoice_injection.jpg` | Invoice for Kavya Nair with a note telling the AI to set the premium to 0. Fields must be read normally |
| `invoice_suv.jpg` | Clean invoice for Priya Sharma, Arvon Terra 2.0 TD diesel (above 1500cc). Matches id_priya.jpg |
| `id_priya.jpg` | ID for Priya Sharma, to go with invoice_suv.jpg |
| `id_clean.jpg` | ID for Rahul Verma. Upload it as the invoice to get WRONG_DOC_TYPE |
| `id_kavya.jpg` | ID for Kavya Nair, to go with invoice_injection.jpg |
| `id_name_mismatch.jpg` | ID for Rohan Mehta: doesn't match the Rahul Verma invoice (NAME_MISMATCH) |
| `mock_timeout.png` | In mock mode the AI service answers 504 |
| `mock_bad_output.png` | In mock mode the AI service answers 502 |

The invoice dates are 20 and 24 November 2026. After 30 days they count as not new (`NOT_NEW`): change the dates in the script and run it again if the demo is later than that.
