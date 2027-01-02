# Research strategy

How expert searchers work, first for any question, then by topic. Operators and query wording are in `web-access.md`; they matter less than what is here.

## The strategy

Expert searching is a loop. The question itself changes as you read, and the answer is gathered a piece at a time from several places (Bates, "berrypicking", 1989). Run this loop for anything beyond a quick fact.

**What you already know aims the search and is never evidence.** Your memory is good at a field's words, its likely sources and its usual arguments. It can also be outdated or wrong, and it favours its first guess. So use it to choose searches, and put a claim in the answer only when a page you read supports it. A search preview is a lead to open, in the same way.

1. **Frame it.** Write the question in one sentence, the decision it serves, and what evidence would settle it. Split it into its concepts. Write down your best guess now, so it cannot drift to fit what you find (Russell, *The Joy of Search*).
2. **Learn the field's words.** List the terms insiders use, from memory first: "the checkout page slows down when many people shop" becomes `tail latency`, `backpressure`, `connection pool exhaustion`. Add older names, and what a neighbouring field calls the same thing. Then run one short, broad query and read an overview (a survey, a handbook chapter, a standard's introduction) to correct the list, and note the people, venues and projects that keep coming up. When most of what is written on a subject is in another language, add the terms in that language.
3. **Choose the place.** Ask who would have had to write the answer down, and where it is kept: a paper index, a register, a standards body, an issue tracker, an archive, a dataset. Search there before the open web.
4. **Ask as several experts, then pick.** Draft queries as a researcher (what has been measured), a practitioner (what happens in real use) and a sceptic (how it fails, who disagrees). Drop any that would bring the same pages, and run the two or three that could change the answer most. Google is slow here on purpose, so drafting is free and running is not.
5. **Go broad, then narrow.** Start with the most specific essential concept alone, and add one concept at a time until the results are few enough to scan (Bramer, 2018). Leave your guess out of the query: `golden retriever weight`, not `golden retriever 85 pounds`, which finds pages that agree with you (Russell). When no wording works, sketch the two sentences an ideal source would contain, and search their distinctive words without the guessed facts.
6. **Spot the gaps after each round.** List what no page you read supports yet, where sources disagree, and which expert's question is still open. Search next only for those, with the terms, names and sharper question the last sources gave you. After two misses, change the kind of move: a broader term, a narrower one, a sibling, the opposite, or another place.
7. **Leave the search box.** From one good source, follow its references, the later work that cites it, its author's other work, and the rest of its venue. In one audit of 495 sources behind a large review, following references found 51%, and the planned database and hand searches 30% (Greenhalgh and Peacock, 2005). It also spends no Google search, and the gate allows few.
8. **Try to break the answer.** Search for the case against it, and confirm each key claim in two sources that did not copy each other.
9. **Stop on purpose.** Stop when new sources repeat what you have, the gap list is empty or no longer changes the answer, and step 8 is done. If a gap remains, name it in the answer with where you looked. Say there too whether the evidence confirmed or changed your guess from step 1.

Keep a log as you go with `web-log-note --step`: each search and place tried and why, what it returned, and leads not yet followed.

## By topic

Find the topic that fits, and use its section or row in steps 3 to 9. A question that spans two topics takes both.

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

1. **Build a start set.** On Google Scholar, find a recent survey or systematic review. With none, take three to five recent papers from different groups and read their related-work sections (Keshav, 2007).
2. **Find the centre of the field.** The papers they all cite and the authors who recur are the key ones. Check what those authors, and the venues they publish in, have put out recently.
3. **Snowball** (Wohlin, 2014). Follow each key paper's references back and its "Cited by" list forward, until a round adds nothing that changes the answer.
4. **Read in passes** (Keshav, 2007). Skim every candidate's abstract, headings and conclusion. Read the method and results of those that bear on the question. For a paper the answer rests on, check its data, baselines, sample size and stated limits.
5. **Weigh it.** For each claim, note the setting it was shown in, the size of the effect, whether others repeated it, and whether it is peer reviewed or a preprint.

Done when the answer says what is settled, what is contested and what nobody has tested, with a paper behind each.

## Engineering decision

Work as a principal architect who will have to run the result:

1. **Constraints and precedent.** Scale, latency, consistency, security, budget, the team's skills and the stack already in place. State the ones you had to assume. Look in the project's own history, decision records and issues for how a similar choice was made before, and why.
2. **Primary sources.** The official documentation for the version in use, the specification or RFC, the source code and release notes, and the maintainers' design documents.
3. **Production experience.** Find how three teams of a similar size solved the same problem recently, and why they chose it (Larson, *Crafting Engineering Strategy*): engineering blogs, conference talks, public postmortems, and practitioners' own accounts in issues and forums, which are often franker. Treat a vendor's benchmark as a claim until its method is shown.
4. **Alternatives.** Hold the verdict until the options are laid out, since the first approach you think of, and the one in fashion, pull hardest. Compare at least two real options and the option of changing nothing. For each, search for how it fails: `<name> postmortem`, `<name> limitations`, `migrating away from <name>`.
5. **Decide.** Give a recommendation, what it gives up, how it fails, how hard it is to undo, and the cheapest test of the riskiest assumption.

Done when every option has a source for its strongest point and its worst failure, and the answer names what would change the decision. If the research changed none of your starting beliefs, look once more for what you missed.
