# data/real/ : your own documents, on your computer only

Put real documents here (PDF, PNG or JPEG) to see how MortgageMate reads them.
**Everything in this folder except this README is ignored by Git** (see `.gitignore`), so it
cannot be committed by accident. Never move real files anywhere else in the repository.

Run the pipeline over them (nothing is sent anywhere; the AI model step is not used):

    python -m app.eval_pipeline --folder data/real

The report is written to `data/real/reports/` (also ignored). It names files by a short hash, not
by their real names, and it cannot say "wrong", because it has no answer key. Check the OK ones yourself.

To forget a document: delete the file, and delete `data/real/reports/`.
To delete a document uploaded to the running app, including its extracted text and fields:
`DELETE /borrowers/{borrower_id}/documents/{document_id}`.

Reminder: the optional AI step (`MORTGAGEMATE_LLM=on`) sends redacted text to an outside service.
Read `docs/LLM_DATA_HANDLING.md` before turning it on for real documents.
