# Portfolio Planner: user research

We record participants by role only, with no names or contact details.
Only real conversations count as evidence here; AI role-play and sample
data in the mock-up do not.

| Session | Participant | Status |
|---|---|---|
| 1. Interview | Student applying for software engineering internships | Done |
| 2. Mock-up walkthrough | Same student | Not done yet |
| 3. Reviewer interview | TA or career advisor who reviews resumes | Not done yet |

## 1. Interview with a student applying for internships

- **Participant:** a university student (not a teammate) applying for
  software engineering internships. They have several course and personal
  projects, some of them team projects. They were deciding which projects
  to show for a backend internship, in what order, and what to emphasize.
- **When:** on or before Nov 19, 2026, before the mock-up existed.

### Notes

1. **How do you currently choose and describe your projects?**
   I read the job posting, choose projects that seem relevant, and look
   through their READMEs or reports. Sometimes I paste that material into a
   chat tool to improve the wording. However, I often choose based on
   memory rather than clear evidence. I also need to check that the
   highlights describe my contribution rather than the entire team's work.
2. **What is the most difficult part?**
   Finding the supporting details. I might remember implementing a feature
   but forget why we chose that approach or where we recorded the results.
   Better wording alone would not help much. I would want the tool to
   identify which project supports a requirement, show the relevant source,
   and explain what information is still missing.
3. **Would you be willing to upload project materials?**
   I would try it, but I would not want to organize every project before
   getting started. Some projects only have an incomplete README, with other
   details scattered across reports and documents. Ideally, I could upload
   one project and paste one job description to see useful results. If the
   application requires many files and a complete project profile first, I
   might leave before seeing its value.
4. **Why would you use this instead of ChatGPT?**
   For rewriting a few sentences, a general chat tool is enough. This
   application would need to reduce the work of finding sources, copying
   context, and checking claims. For example, I should be able to open a job
   requirement and see the relevant project passage. Those citations should
   remain available when I change the target role or revise the plan.
5. **What if your README is incomplete or missing?**
   The application could ask me to explain the project's purpose, my
   responsibilities, and its results. However, incomplete documentation
   should not be treated as evidence that I lack a skill. It should also
   avoid writing a README for me and then citing that generated text as
   proof. A project statement is useful, but it must remain clearly labeled
   as self-reported.
6. **Would a dependency file count as evidence of a skill?**
   It would be a clue. Having React in a project does not establish that I
   worked on its React components or that I am proficient in it. The
   application should distinguish between what the project declares and
   what I personally accomplished. It should not turn the first into a
   claim about the second.
7. **How should the application handle contributions to team projects?**
   Before generating highlights, it could ask which parts I completed
   independently, which were shared, and which I cannot confidently
   attribute. Commit counts might provide context, but they should not
   become contribution percentages. Design, testing, and discussions may
   involve few commits, while a single commit can contain substantial work.
   Team achievements should not automatically become individual
   achievements.
8. **How would you want a reviewer to participate?**
   A reviewer should be able to comment on a specific highlight and inspect
   its source. For example, they might point out that a feature was
   completed by the whole team or that a number has no clear supporting
   reference. I would not want every comment to trigger a complete rewrite.
   Confirmed content should be lockable, and proposed changes should remain
   separate until I accept or reject them.
9. **What would make you stop using the application?**
   If preparing the materials takes longer than writing the descriptions
   myself, I would probably stop. The same applies if the output sounds
   professional but every sentence still requires extensive checking. I
   would also lose trust if "no evidence retrieved" became "you do not have
   this skill." The application should explain that the current materials
   do not provide support.

### What we changed because of it

| What they said | Change in the plan | Where it shows |
|---|---|---|
| Wants results from one project and one posting; would leave if a full profile is required first (Q3) | Step 1 is "add a project", not "build the library". The README checklist and statement form never block | Proposal step 1; mock-up Project library |
| Wants to say which parts were theirs, shared, or unclear before highlights are written (Q7) | New Mine / Shared / Not sure marks for team projects. Personal highlights need Mine; Not sure is never personal | Proposal steps 1, 3, 4 and "What code does"; new claim-trap case; mock-up Project library and Portfolio plan |
| Commit counts must not become percentages (Q7) | Commit counts are context only; unavailable history is not shown as zero | Proposal step 1; mock-up Project library |
| One comment should not trigger a full rewrite (Q8) | The student picks which comments a revision addresses; nothing else changes | Proposal step 5; mock-up Review and revisions |
| Reviewer should see the source of a highlight (Q8) | Reviewer comments are attached to a highlight shown beside its passage | Mock-up reviewer view |
| "No evidence retrieved" must not mean "no skill" (Q9) | The gap message says it describes the current materials, not the student's skills | Mock-up Role and evidence |

Already in our plan before the interview, and confirmed by it:
self-reported labels for statements (Q5), never writing and citing a README
(Q5), dependencies as clues only (Q6), locks and separate revision proposals
(Q8), and source-linked citations as the reason to use this over a general
chat tool (Q4).

## 2. Mock-up walkthrough (not done yet)

Show the same student the [clickable mock-up](mockups/html/index.html).
Tell them it uses a fictional student and fixed sample output, with no
real model behind it. Give each task without explaining the screen first,
and note where they hesitate.

1. **Project library.** "Add a file to Course Planner API. Which files will
   the app use as evidence?" Do they understand the difference between
   "Used as evidence" and "Read by code for facts"?
2. **Team project.** "Open Dorm Energy Dashboard and say which parts were
   yours." Do Mine, Shared and Not sure match how they think about team
   work?
3. **Evidence.** "Find the passage that supports R3. Then find a
   requirement with no support. What does the screen tell you about it?"
   Does the gap read as missing materials, not a missing skill?
4. **Plan.** "Which highlight would you not send as it is? Change one and
   lock one." Do they find the dropped highlights? Do they understand
   "Needs your review" and "Check failed"?
5. **Review.** Switch to Reviewer, comment on one highlight, switch back,
   pick comments and propose a revision. Before they accept: "What will
   change, and what will stay?"

Measure: the time from opening the mock-up to reading the first cited
passage, how many sample highlights they would rewrite, and whether they
would still reach for a chat tool instead.

### Walkthrough record

- Date: pending
- Tasks done without help: pending
- Confusing labels, wrong turns, missing information: pending
- Their feedback, in their words: pending
- What we changed in the mock-up and the proposal: pending

## 3. Reviewer interview (not done yet)

Talk to a TA, senior student or career advisor who gives feedback on
resumes or portfolios.

1. When you review a student's project descriptions, how do you decide
   whether a claim is really theirs?
2. What do you need on screen to leave a useful comment quickly?
3. What would you not want to see of a student's material, and what would
   you need to see?
4. Would "ready" and "needs changes" be enough, or do you need something
   else?
5. When would reviewing in a separate tool be more work than reading a PDF?
