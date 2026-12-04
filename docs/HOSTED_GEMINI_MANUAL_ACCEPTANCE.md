# Hosted Gemini and private-paper acceptance

This procedure uses the staging account already signed in by the workspace owner. It does not require sharing an account identifier, browser data, research text, or credentials. Record only the outcome fields at the end.

## Safety and budget

- Use only public, non-confidential papers that you are permitted to process. The unpaid Gemini service may use submitted content to improve Google products and may involve human review. Do not send private, sensitive, unpublished, or personally identifying material.
- The staging Gemini control should only be available to the already approved, eligible adult tester. The provider check, consent checkbox, account/workspace budget and global budget remain enforced by the server. Do not retry a budget or provider error repeatedly.
- For this qualification, use two text-based PDFs, each no larger than 10 MiB and 24 pages. Scanned/image-only documents are unsupported because local OCR is disabled.
- Do not export browser storage, cookies, request headers, OAuth callback URLs containing codes, API responses containing source text, or screenshots containing private research material.

## Run the current staging acceptance

Open the staging `/workspace` page in the browser where the approved Google account is already signed in. Confirm the page shows the authenticated workspace and not the account-entry screen. If it asks you to sign in again, complete Google sign-in directly in that browser; never send a code or session value to anyone.

1. **Confirm tester eligibility.** Open **Research assistant**. The Gemini consent and retrieval-mode controls must be present. If they are absent, stop here: this session is not currently eligible or the running deployment does not expose Gemini. Do not use browser developer tools to manufacture a session or alter eligibility.
2. **Upload two papers.** Open **Paper library** and select two lawful, non-confidential, text-based papers. Each must fit the displayed limit. Upload them, then refresh ingestion status until both report **Ready**. Record only the two displayed sizes, page counts and terminal statuses. A rejected/failed parser job is a failure to record, not a reason to relax limits.
3. **Verify the source library.** Confirm both titles/filenames appear. Open each original PDF in the application and visit a page. Return to the assistant.
4. **Ask a lexical baseline question.** Select both papers in the source selector. Ask one focused question whose answer can be checked in those papers, without pasting confidential text. Keep external processing unchecked and submit. The result should be labelled as evidence candidates; this baseline must not be presented as a Gemini answer.
5. **Verify citation navigation.** For a returned exact passage, select **Show exact highlight**. Confirm the inspector names the cited page and displays the source page with the passage highlight. Confirm **Open PDF at page …** opens the same document/page. Do not judge a retrieval candidate as proof of scientific support.
6. **Request one Gemini answer.** Keep the two source papers selected. Check the external-processing consent only after reviewing the warning. Choose the available retrieval mode and ask a short question. A successful live request must display **Gemini interpretation** and at least one citation whose identifier resolves to a displayed source passage. The result must state that support remains unverified; a provider error, lexical fallback, empty answer, or mock-like fixed response is not a pass. Record mode, whether an answer appeared, citation count, and the visible evidence state only—do not copy the answer.
7. **Verify document embeddings.** With external processing still explicitly approved for these public papers, use **Index excerpt for semantic search** on one verified passage from each paper. Each successful action should confirm indexing. Then choose **Semantic search** and ask a paraphrased question that does not repeat the source wording. Record whether results resolve to the correct paper and exact citations. This qualifies only the cited excerpts explicitly indexed; it does not imply that every page was embedded.
8. **Verify hybrid retrieval and conversation persistence.** Start a new conversation, ask one short question with hybrid retrieval, and confirm a cited Gemini interpretation is returned. Select the saved conversation from the history list. Ask a follow-up about the second selected paper. Confirm both turns remain in the same saved conversation, citations remain navigable, and reopening the workspace/history retains the turns. The application currently supplies the prior question as follow-up context; do not infer that it supplies the complete transcript.
9. **Verify deletion and revocation.** In **Paper library**, delete one of the two test papers and confirm the deletion prompt. Confirm the document disappears, its PDF and citation previews no longer open, and a fresh search cannot retrieve its deleted passage. Reopen the saved conversation and confirm deleted-source excerpts/citations are absent or unavailable. Delete the second paper after the checks if it is disposable. Do not delete real research unless intended.
10. **Verify persistence after re-entry.** Sign out using the application control, then sign in again with the same Google account. Confirm the personal workspace and any intentionally retained paper/history records return. If these were disposable public test papers, delete them after verification.

## Record only sanitized outcomes

For each step, mark **Pass**, **Fail**, or **Not run**. You may report HTTP status codes and UI state names, but do not paste URLs containing OAuth codes, headers, UUIDs, cookies, paper text, screenshots with research data, provider output, or any credentials.

| Check | Outcome | Safe note |
| --- | --- | --- |
| Signed-in session recognized as eligible |  | Controls shown / absent |
| Two supported PDFs uploaded |  | Sizes and page counts only |
| Both ingestion jobs became ready |  | Ready / failed / timeout |
| Private PDF viewing worked |  | Pass / fail |
| Exact citation highlight worked |  | Page number only |
| Genuine Gemini answer returned |  | Answer visible / provider error; no answer text |
| Evidence citation resolved |  | Count only |
| Explicit document embedding succeeded |  | Count indexed only |
| Paraphrased dense query retrieved expected paper |  | Correct / incorrect / empty |
| Hybrid answer and citations returned |  | Pass / fail |
| Conversation follow-up persisted |  | Same thread / separate / missing |
| Workspace recovered after re-login |  | Pass / fail |
| Deleted source became unavailable |  | Pass / fail |

This is owner-operated browser acceptance. It does not establish multi-account isolation; that requires a separately authorized second account and must be tested without exposing either account's identifiers or data.
