# Research by topic

How an expert in each field looks things up. Find the topic that fits the question, and follow its section on top of the query rules in `web-access.md`. A question that spans two topics takes both. Name the topic you chose in the answer only when the user could have meant another.

| The question is about | Go to first | Done when |
|---|---|---|
| What science knows, a method, an algorithm | [Research question](#research-question) | its own steps are done |
| Building, choosing or running technology | [Engineering decision](#engineering-decision) | its own steps are done |
| An error or odd behaviour | The exact message in quotes without your own paths and names, then the project's issue tracker, release notes and source for the installed version | the cause explains every symptom, and the fix is for that version |
| Something to buy | The maker's specification, then long-term owner reviews and independent tests, then live prices at two or more sellers | the price, the main complaint and the runner-up are known |
| A place to stay, eat or visit | The place's own page for hours and price, recent reviews on two review sites, a map for distance, and local-language searches | dates, total price with fees, and the worst recurring complaint are known |
| Health | Clinical guidelines and systematic reviews, then the regulator's page for a medicine | the guideline's body, year and population match the person asked about |
| Law, tax, visas, official rules | The government or regulator page for that jurisdiction, then the text of the rule | the rule's effective date covers the user's date |
| News, or anything still moving | The first report and the people involved, then two outlets that did their own reporting | the time of each claim is known, and what is unconfirmed is marked so |
| A company, person or market | Filings, registers and the company's own pages, then reporting that is not a rewritten press release | each figure has its year and who counted it |

## Research question

Work as a PhD researcher reviewing the literature:

1. **Pin the question.** Split it into concepts, and write down what evidence would settle it.
2. **Build a start set.** On Google Scholar, find a recent survey or systematic review, and three to five key papers from different groups.
3. **Snowball** (Wohlin, 2014). Follow each paper's references back and its "Cited by" list forward, until a round adds nothing that changes the answer.
4. **Read in passes** (Keshav, 2007). Skim every candidate's abstract, headings and conclusion. Read the method and results of those that bear on the question. For a paper the answer rests on, check its data, baselines, sample size and stated limits.
5. **Weigh it.** For each claim, note the setting it was shown in, the size of the effect, whether others repeated it, and whether it is peer reviewed or a preprint.

Done when the answer says what is settled, what is contested and what nobody has tested, with a paper behind each.

## Engineering decision

Work as a principal architect who will have to run the result:

1. **Constraints first.** Scale, latency, consistency, security, budget, the team's skills and the stack already in place. State the ones you had to assume.
2. **Primary sources.** The official documentation for the version in use, the specification or RFC, the source code and release notes, and the maintainers' design documents.
3. **Production experience.** Engineering blogs, conference talks and public postmortems from teams of a similar size. Treat a vendor's benchmark as a claim until its method is shown.
4. **Alternatives.** Compare at least two real options and the option of changing nothing. For each, search for how it fails: `<name> postmortem`, `<name> limitations`, `migrating away from <name>`.
5. **Decide.** Give a recommendation, what it gives up, how it fails, how hard it is to undo, and the cheapest test of the riskiest assumption.

Done when every option has a source for its strongest point and its worst failure, and the answer names what would change the decision.
