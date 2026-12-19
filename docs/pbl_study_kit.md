# IRMS user study kit

## Preparation

Recruit 15–20 volunteers across students and faculty. Include a lab assistant or HOD interview where possible. Explain the purpose, voluntary participation and how results will be used. Obtain the institution's required consent. Assign anonymous codes such as P01. Keep names out of the response sheet.

## Interview prompts

1. How are resource requests recorded and approved today?
2. Where do scheduling clashes or missing returns occur?
3. How long does a typical request take?
4. Which exceptions require staff intervention?
5. What would make this workflow useful or difficult?

Record the date, role, consent and anonymous notes. Summarize themes and distinguish observations from suggestions.

## Task session

1. Ask the participant to find a suitable lab and request an available slot.
2. Ask them to find the request status and explain what it means.
3. Record completion, elapsed seconds and observed difficulties.
4. If practical, time the same task in the existing process with the same participant.
5. Give the standard System Usability Scale questionnaire after the tasks. Use the five-point responses from strongly disagree to strongly agree.

The questionnaire is available in [this SUS form](https://www.asarif.com/notes/scales/System_Usability_Scale.pdf). Record its ten responses in order. See [scoring guidance](https://www.ux4all.org/en/methods/sus/).

## Recording and analysis

Copy `docs/pbl_study_template.csv` and enter one row per participant. Use student, faculty or staff for role and yes or no for completed. Leave unavailable timings or all ten SUS answers blank. Avoid names and email addresses.

Run `python scripts/documentation/analyze_pbl_study.py path/to/responses.csv`.

Report sample size, completion, timing and mean SUS with the number of responses. Check matched participants before interpreting a before-and-after difference. Record limitations and participant feedback.

## Team evidence

Complete the contribution matrix and weekly log in `docs/pbl_evidence.md` using actual team records. Attach commit references where available. Record the release tag and license decision after the team confirms them.
