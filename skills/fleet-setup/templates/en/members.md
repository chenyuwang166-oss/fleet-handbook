# Member roster

Create roles from real work. Use Model A and Model B as assignment placeholders until the reader supplies the models and their providers. Record verified invocation methods under “How to call”. Under “Delivers to”, record the deliverable's file path rather than a person or role. A tool's name does not identify the model provider.

| Role | Department | Reports to | Assigned | How to call | Does | Delivers to |
|---|---|---|---|---|---|---|
| Project manager | Project team | Human | Model A | Current host; reader to confirm | Assign work, combine results, arrange independent review | fleet/deliveries/summary.md |
| Writer | Project team | Project manager | Model B | Reader to fill in and test | Return evidence-backed results against the brief | fleet/deliveries/draft.md |
| Reviewer | Project team | Project manager | Model A | Reader to fill in and test | Read source materials and review the writer's delivery | fleet/deliveries/review.md |

This is an unfilled skeleton. Dispatch work only after provider details are confirmed and invocation tests pass. With one provider, use current members for the work and peer check, and under independent review enter “Second provider not connected yet. Independent cross-provider review pending.” With two or more providers, the independent reviewer's provider must differ from the actual author's. With one provider, a peer checks any part the manager wrote, and independent review of that part stays pending. With two or more providers, the independent reviewer for that part must come from a provider other than the manager’s. Authors do not accept their own work. All delivery paths above are relative to the project root; keep `fleet/deliveries/` unchanged.

## Model assignment table

The project manager assigns work, writes task briefs, and accepts results; members execute the work. Fill in the table for actual work, using roles from the roster above. For execution by a program alone, write “No model needed” in the model column.

| Kind of work | Executing role | Model and provider | Program or invocation method | Accepted by |
|---|---|---|---|---|
| Organizing source materials and first drafts | Writer | Model B; 〔待定：Model and provider〕 | 〔待定：Verified invocation method〕 | Project manager, based on independent review |
| Scripts and batch processing | Writer | 〔待定：Model and provider, or No model needed〕 | 〔待定：Project program and run command〕 | Project manager, based on independent review |
| Independent review | Reviewer | Model A; 〔待定：Model and provider; provider must differ from the author's〕 | 〔待定：Verified invocation method〕 | Project manager |
