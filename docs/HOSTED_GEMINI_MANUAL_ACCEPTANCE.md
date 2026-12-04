# Hosted Gemini and private-paper acceptance

> **Acceptance paused.** On December 5, 2026, the existing Render Singapore Free service received Google's unsupported-location response even for a minimal text request. Keep this procedure for after a server-side minimal and cited synthetic request both pass. No owner retest or credential change is requested.

This procedure uses the staging account already signed in by the workspace owner. It does not require sharing an account identifier, browser data, research text, or credentials. Record only the outcome fields at the end.

## Safety and budget

- Use only public, non-confidential papers that you are permitted to process. The unpaid Gemini service may use submitted content to improve Google products and may involve human review. Do not send private, sensitive, unpublished, or personally identifying material.
- The staging Gemini control should only be available to the already approved, eligible adult tester. The provider check, consent checkbox, account/workspace budget and global budget remain enforced by the server. Do not retry a budget or provider error repeatedly.
- For this qualification, use two text-based PDFs, each no larger than 10 MiB and 24 pages. Scanned/image-only documents are unsupported because local OCR is disabled.
- Do not export browser storage, cookies, request headers, OAuth callback URLs containing codes, API responses containing source text, or screenshots containing private research material.

## Run the current staging acceptance

Open the staging `/workspace` page in the browser where the approved Google account is already signed in and reload once to receive the correction with image `sha256:fae168dd…`. The new assistant shows a specific non-secret Gemini status. The anonymous status `sign_in_required` has already confirmed that the service-side provider, unpaid-profile gate, and a non-empty staging tester list initialized; it does not establish this account's eligibility. A static app shell alone is not proof of authentication.

1. **Confirm tester eligibility.** Open **Research assistant**. The source selector, provider status, external-processing consent, and retrieval-mode selector must be visible. Record only the displayed state: `available`, `account_not_eligible`, `provider_key_missing`, `free_tier_not_confirmed`, or `tester_allowlist_not_configured`. If it says `account_not_eligible`, the browser's signed-in identity does not match the configured staging tester set; stop and do not make a provider request. If it says `available`, continue. Never use browser developer tools to manufacture a session or alter eligibility.
2. **Upload two papers.** Open **Paper library** and use the single **Add papers** action. Drop or select two lawful, non-confidential, text-based papers in the upload dialog. Each must fit the displayed limit. Watch the actual byte progress and ingestion status until both report **Ready**. Record only the displayed sizes, page counts, and terminal statuses. A rejected/failed parser job is a failure to record, not a reason to relax limits.
3. **Verify the source library.** Confirm both titles/filenames appear. Open each original PDF in the application and visit a page. Return to the assistant.
4. **Ask an evidence-only baseline question.** Select both papers in the source selector. Ask one focused question whose answer can be checked in those papers, without pasting confidential text. Keep external processing unchecked and select **Search evidence only**. The result should be labelled as evidence candidates; this baseline must not be presented as a Gemini answer. The query “can u explain what is the main motive behind this paper” now also expands to abstract/introduction/objective terms before searching the literal wording.
5. **Verify direct PDF opening and citation navigation.** In **Paper library**, open a paper before selecting a citation; the source reader should appear once with page/zoom/fullscreen controls. Then return to the assistant and select an exact passage. Confirm the inspector names the cited page, shows its quotation, and displays the source page preview/highlight when available. Confirm the reader opens the same document/page. Do not judge a retrieval candidate as proof of scientific support.
6. **Request one Gemini answer.** Keep the two source papers selected. Check external-processing consent only after reviewing the warning. Choose the available retrieval mode and ask a short question. A successful live request must show an answer explicitly labeled as an unverified interpretation and at least one citation whose identifier resolves to a displayed source passage. A provider error, lexical-only result, empty answer, or mock-like fixed response is not a pass. If the request fails, report the bracketed diagnostic code and whether the label says Query embedding or Gemini answer. One novelty question with Keyword retrieval isolates generation while still calling Gemini. Choose Adaptive or Hybrid separately to verify embedding-assisted retrieval. Record mode, whether an answer appeared, citation count, and the visible evidence state only—do not copy the answer.
7. **Verify document embeddings.** With external processing still explicitly approved for these public papers, use **Add to semantic index** on one verified passage from each paper. Each successful action should confirm indexing. Then choose **Semantic** retrieval and ask a paraphrased question that does not repeat the source wording. Record whether results resolve to the correct paper and exact citations. This qualifies only the cited excerpts explicitly indexed; it does not imply that every page was embedded.
8. **Verify hybrid retrieval and conversation persistence.** Start a new conversation, ask one short question with Hybrid retrieval, and confirm a cited Gemini response is returned. Open **Research history**, select the saved conversation, and ask a follow-up about the second selected paper. Confirm both turns remain in the same saved conversation, citations remain navigable, and reopening the workspace/history retains the turns. The current implementation may pass only the immediately prior question as follow-up context; do not infer that it supplies a complete transcript unless the live UI behavior and server record demonstrate that.
9. **Verify deletion and revocation.** In **Paper library**, delete one of the two test papers and confirm the deletion prompt. Confirm the document disappears, its PDF and citation previews no longer open, and a fresh search cannot retrieve its deleted passage. Reopen the saved conversation and confirm deleted-source excerpts/citations are absent or unavailable. Delete the second paper after the checks if it is disposable. Do not delete real research unless intended.
10. **Verify persistence after re-entry.** Sign out using the application control, then sign in again with the same Google account. Confirm the personal workspace and any intentionally retained paper/history records return. If these were disposable public test papers, delete them after verification.

## Record only sanitized outcomes

For each step, mark **Pass**, **Fail**, or **Not run**. You may report HTTP status codes and UI state names, but do not paste URLs containing OAuth codes, headers, UUIDs, cookies, paper text, screenshots with research data, provider output, or any credentials.

| Check | Outcome | Safe note |
| --- | --- | --- |
| Signed-in Gemini state |  | Report only the state name, never an account ID |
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
