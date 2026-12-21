## Content sourcing

The pipeline uses only legal, credible sources. It links to or embeds them, stores full text only where the license allows, and recommends paid books with purchase or library links instead of fetching them.

| Provider | Used for | Access | Integration |
| --- | --- | --- | --- |
| OpenStax | Full intro textbooks (chemistry, physics, biology, math, more) | Free, CC BY | Catalog lookup, link to book and chapter pages |
| LibreTexts | Open textbooks across sciences and humanities | Free, CC licenses | Search, link to chapters |
| MIT OpenCourseWare | Lecture notes, problem sets, video lectures | Free, CC BY-NC-SA | Link; videos via YouTube |
| Open Library | Book metadata, ISBNs, borrowable ebooks via Internet Archive lending | Free metadata; borrow | `search.json` API; `ebook_access` decides Borrow badge |
| Project Gutenberg (via Gutendex) | Public domain classics, including Latin texts | Public domain | Gutendex API; text may be stored and excerpted |
| Perseus Digital Library | Latin and Greek texts with morphology | Open license | Link; excerpts per license |
| arXiv, Semantic Scholar, OpenAlex | Papers for advanced topics (for example quantum cryptography) | Free metadata; arXiv full text open | Public APIs |
| Wikipedia and Wikibooks | Orientation and definitions, never the core text | CC BY-SA | MediaWiki API |
| YouTube | Lectures, demonstrations, technique videos | Embed only | YouTube Data API v3 for search and details; embedded player |
| Web search | Articles, tutorials, reputable guides | Varies | Provider’s built-in web search tool, or a search API (Brave or Tavily) when the provider has none |
| Google Books | Metadata, previews, purchase links for paid books | Buy | Books API |
| User files | PDFs and EPUBs the user owns | Yours | Imported on device |

### Source policy (MUST)

1. **Allowlist and denylist.** The source resolver accepts the providers above plus web results from domains that pass the credibility check. It rejects shadow libraries and piracy sites (for example Anna’s Archive, Library Genesis, Z-Library, Sci-Hub) and any URL that serves copyrighted books or papers without the rights holder’s permission.
2. **Licensing.** Each `Source` records its license and access. Full text is stored or excerpted only for public domain and openly licensed works. Everything else is linked or embedded.
3. **User files stay private.** Imported files stay on the device. Sending one to the backend for chapter mapping requires an explicit per-file opt-in, and the backend deletes it after the job.
4. **Verification.** Every URL is fetched before it enters a course: HTTP 200, title matches, not paywalled unless marked Buy. YouTube videos are checked for availability, embeddability, duration and captions. Failures are dropped and replaced.
5. **Ranking.** Candidates are scored on credibility (publisher, author, edition recency, adoption), fit to the learner’s level and goal, format preference, cost and license. Each course gets one **core text** (free when a strong free option exists) plus supporting readings and videos.
6. **Grounding.** AI-written lessons cite a `SourceRef` for each major claim. Claims the model cannot tie to a source are flagged for the critic stage.

### Generated material: copyright and safety (MUST)

- AI-written lessons explain in their own words. They may quote a copyrighted source only briefly, with a citation, and must not reproduce or closely paraphrase chapters, so lessons point learners to the book rather than replace it.
- Public domain and openly licensed texts may be excerpted at length, with license and attribution shown.
- The intake step declines courses whose purpose is to cause harm, such as making weapons, explosives or illegal drugs, or attacking systems the learner does not own. It explains why and offers a related safe course where one exists (for example defensive security instead of intrusion).
- Hands-on lessons carry a `safety` callout when materials or methods carry real risk, such as solvents and pigments in painting or any chemistry demonstration. Chemistry courses use simulations and videos instead of home experiments unless an experiment is clearly safe with household materials.
